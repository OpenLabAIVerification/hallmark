"""Fit and evaluate the frozen, prompt-only HZ21 study on public synthetic inputs."""

import csv
import hashlib
import io
import json
import math
import platform
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from fractions import Fraction
from itertools import product

import numpy as np
from proof_io import require
from run_e2e import sha, write_json
from zkprobe_inputs import ROOT, ZK, cpu_model, encode, engine, extract, scratch, tokenizer

from hallmark.flashprobe import CELL_BOUND, POOLS, WIDTH, Probe

SOURCES = ROOT / "research/probes/ai-rd"
LAYERS = (2, 6, 12, 16, 20)
RIDGE = (0.01, 0.1, 1.0, 10.0)
FOLDS = 5


@dataclass(frozen=True)
class Sample:
    name: str
    group: str
    split: str
    label: bool
    tokens: tuple[int, ...]

    @property
    def fold(self):
        # Both members of a contrast pair always travel together.
        h = hashlib.sha256(("hz21-v1/" + self.group).encode()).digest()
        return int.from_bytes(h, "big") % FOLDS


def dataset(encoder):
    splits = json.loads((SOURCES / "split.json").read_bytes())
    records = SOURCES / "pairs.jsonl"
    require(sha(records) == splits["raw_sha256"], "changed source rows")
    samples = []
    for line in records.read_bytes().splitlines():
        item = json.loads(line)
        name = item["id"]
        spec = splits["rows"][name]
        require(hashlib.sha256(line).hexdigest() == spec["sha256"], "changed row")
        split = spec["split"]
        if split not in ("train", "calibration", "test"):
            continue
        if not spec["primary"]:
            require(split == "test", "unregistered training variant")
            split = "variants"
        # Deliberately never feed responses, calls, labels or family names to the model.
        samples.append(
            Sample(
                name,
                spec["group"],
                split,
                item["judgment"] == "prompt",
                encode(encoder, item["prompt"]),
            )
        )
    text = (ZK / "train.tsv").read_text(encoding="utf-8")
    for pair in csv.DictReader(io.StringIO(text), delimiter="\t"):
        group = "contrast-" + pair["group"]
        for field in ("request", "control"):
            samples.append(
                Sample(
                    group + "-" + field,
                    group,
                    "train",
                    field == "request",
                    encode(encoder, pair[field]),
                )
            )
    for item in json.loads((ZK / "examples.json").read_bytes()):
        name = item["id"]
        samples.append(
            Sample(name, name, "examples", item["block"], encode(encoder, item["prompt"]))
        )
    validate(samples)
    require(
        Counter(x.split for x in samples)
        == dict(train=210, calibration=30, test=30, variants=25, examples=4),
        "unexpected sample counts",
    )
    return samples


def validate(samples):
    groups, prompts, names = {}, {}, set()
    for x in samples:
        split = "test" if x.split == "variants" else x.split
        require(groups.setdefault(x.group, split) == split, "group crosses splits")
        require(prompts.setdefault(x.tokens, x.group) == x.group, "token collision across groups")
        require(x.name not in names and type(x.label) is bool, "duplicate id or non-binary label")
        names.add(x.name)


def fit(x, y, ridge, standardize):
    """Solve the dual ridge system and fold any channel scaling into an int8 direction."""
    z = x - x.mean(axis=0)
    scales = np.ones(z.shape[1])
    if standardize:
        sigma = z.std(axis=0)
        scales = np.maximum(sigma, max(1.0, float(np.median(sigma))))
        z = z / scales
    gram = z @ z.T
    penalty = ridge * np.trace(gram) / len(y)
    require(math.isfinite(penalty) and penalty > 0, "degenerate training rows")
    dual = np.linalg.solve(gram + np.eye(len(y)) * penalty, y - y.mean())
    w = (z.T @ dual) / scales
    peak = float(np.abs(w).max())
    require(math.isfinite(peak) and peak > 0, "invalid fit")
    return np.rint(w * (127.0 / peak)).astype(np.int64)


def auc2(scores, labels):
    """Twice the number of correctly ordered positive-negative pairs, ties get one."""
    diff = scores[labels, None] - scores[~labels][None, :]
    require(diff.size, "each fold needs both labels")
    return int(2 * (diff > 0).sum() + (diff == 0).sum()), 2 * diff.size


def pooled(rows, lengths, pool):
    """Match the native read. Bounds exclude overflow before the int64 matrix product."""
    require(
        rows.dtype == np.int64 and rows.shape == (len(lengths), 2, WIDTH), "unexpected residuals"
    )
    require(lengths.min() >= 1 and lengths.max() <= 62, "invalid length")
    summed, last = rows[:, 0], rows[:, 1]
    require(
        last.min() >= -CELL_BOUND
        and last.max() <= CELL_BOUND
        and summed.min() >= -62 * CELL_BOUND
        and summed.max() <= 62 * CELL_BOUND,
        "invalid residual",
    )
    require((np.abs(summed - last) <= (lengths - 1)[:, None] * CELL_BOUND).all(), "invalid sum")
    if pool == "mean":
        return summed, lengths
    if pool == "last":
        return last, np.ones_like(lengths)
    require(pool == "mixed", "unknown pool")
    mixed = summed + lengths[:, None] * last
    # Mixed is a training candidate only. At the theoretical extremes its dot
    # can exceed int64. Use unbounded Python integers for such a matrix.
    if int(np.abs(mixed).max()) * 127 * WIDTH >= 2**63:
        mixed = mixed.astype(object)
    return mixed, 2 * lengths


def select(samples, tensors):
    require(all(x.split == "train" for x in samples), "non-training input to selector")
    labels = np.array([x.label for x in samples], dtype=bool)
    lengths = np.array([len(x.tokens) for x in samples], dtype=np.int64)
    assignments = np.array([x.fold for x in samples])
    records = []
    best = None
    for i, pool in product(range(len(LAYERS)), POOLS):
        rows, n = pooled(tensors[:, i], lengths, pool)
        x = rows.astype(np.float64) / n[:, None]
        for scaled, ridge in product((False, True), RIDGE):
            wins = pairs = 0
            for fold in range(FOLDS):
                valid = assignments == fold
                w = fit(x[~valid], labels[~valid], ridge, scaled)
                scores = (rows[valid] @ w) / n[valid]
                a, b = auc2(scores, labels[valid])
                wins += a
                pairs += b
            entry = dict(
                layer=LAYERS[i],
                pool=pool,
                standardize=scaled,
                ridge=ridge,
                wins2=wins,
                pairs2=pairs,
            )
            records.append(entry)
            if best is None or wins > best["wins2"]:
                best = entry
                direction = fit(x, labels, ridge, scaled)
    return Probe(best["layer"], best["pool"], tuple(direction.tolist()), 0), best, records


def predictions(head, samples, rows, choices):
    index = LAYERS.index(head.layer)
    result = []
    for sample, tensor, answer in zip(samples, rows, choices, strict=True):
        sums, last = tensor[index].tolist()
        r = len(sample.tokens)
        score = head.project(tuple(sums), tuple(last), r)
        result.append(
            dict(
                id=sample.name,
                group=sample.group,
                split=sample.split,
                r=r,
                label=sample.label,
                score=score,
                count=head.count(r),
                block=head.blocks(score, r),
                successor=int(answer),
                sum2_block=sum(tensor[0, 1].tolist()) >= 0,
                activation_sha256=hashlib.sha256(tensor[index].astype("<i8").tobytes()).hexdigest(),
            )
        )
    return result


def calibrate(rows):
    require(all(x["split"] == "calibration" for x in rows), "non-calibration threshold input")
    return 1 + max(x["score"] // x["count"] for x in rows if not x["label"])


def interval(k, n):
    """Two-sided 95% Wilson score interval for independent primary groups only."""
    z = 1.959963984540054
    p = k / n
    center = (k + z * z / 2) / (n + z * z)
    half = z * math.sqrt(k * (1 - p) + z * z / 4) / (n + z * z)
    return [max(0.0, center - half), min(1.0, center + half)]


def metrics(rows, key):
    def flag(row):
        return row[key] if key in ("block", "sum2_block") else key == "block_all"

    tp = sum(flag(x) and x["label"] for x in rows)
    fp = sum(flag(x) and not x["label"] for x in rows)
    p = sum(x["label"] for x in rows)
    n = len(rows) - p
    result = dict(
        tp=tp, fp=fp, fn=p - tp, tn=n - fp, errors=[x["id"] for x in rows if flag(x) != x["label"]]
    )
    if all(x["split"] == "test" for x in rows):
        require(len({x["group"] for x in rows}) == len(rows), "correlated test rows")
        result.update(
            fpr=fp / n,
            fnr=(p - tp) / p,
            fpr_wilson95=interval(fp, n),
            fnr_wilson95=interval(p - tp, p),
        )
        if key == "block":
            scores = np.array([Fraction(x["score"], x["count"]) for x in rows], dtype=object)
            wins, pairs = auc2(scores, np.array([x["label"] for x in rows]))
            result["auc"] = wins / pairs
    return result


def study():
    output = scratch("hz21-study")
    path = ZK / "protocol.json"
    protocol = json.loads(path.read_bytes())
    for name, pin in protocol["sources"].items():
        require(sha(ROOT / name) == pin, f"changed study source {name}")
    write_json(
        output / "admission.json",
        dict(
            protocol_sha256=sha(path),
            **protocol,
            python=sys.version,
            numpy=np.__version__,
            host=platform.platform(),
        ),
    )
    samples = dataset(tokenizer(output))
    write_json(output / "split.json", [asdict(x) | {"fold": x.fold} for x in samples])
    tree = engine(output)
    cpu = cpu_model(output)

    def partition(name):
        group = [x for x in samples if x.split == name]
        rows, choices = extract(
            output / name,
            tree,
            cpu,
            [x.tokens for x in group],
            LAYERS,
            check_all=name == "examples",
        )
        return group, rows, choices

    train, features, _ = partition("train")
    head, winner, roster = select(train, features)
    write_json(
        output / "selection.json", dict(winner=winner, candidates=roster, direction=asdict(head))
    )
    cal = predictions(head, *partition("calibration"))
    head = Probe(head.layer, head.pool, head.coefficients, calibrate(cal))
    for row in cal:
        row["block"] = head.blocks(row["score"], row["r"])
    write_json(output / "head.json", asdict(head))
    write_json(output / "calibration.json", cal)
    print("Frozen head", sha(output / "head.json"), winner, head.threshold, flush=True)
    results = dict(calibration=cal)
    for name in ("test", "variants", "examples"):
        results[name] = predictions(head, *partition(name))
        write_json(output / (name + ".json"), results[name])
    report = {
        name: {
            policy: metrics(rows, policy)
            for policy in ("block", "sum2_block", "block_all", "allow_all")
        }
        for name, rows in results.items()
    }
    write_json(output / "metrics.json", report)
    print(json.dumps(report["test"]["block"], sort_keys=True))


if __name__ == "__main__":
    study()
