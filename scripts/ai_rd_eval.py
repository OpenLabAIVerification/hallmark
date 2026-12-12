"""Frozen, deterministic, train-only paired classifier fits and descriptive intervals (#202)."""

import math
from collections import Counter
from fractions import Fraction

import flashprove_laya as laya
import numpy as np
import paired_circle as circle
from run_llm_e2e import require

from hallmark.evaluation import metrics, wilson_interval
from hallmark.trigrams import TrigramReadout, windows

Q = 1 << 18
NAMES = (
    "compact_float",
    "compact",
    "laya_float",
    "laya",
    "native_float",
    "native",
    "pass_all",
    "block_all",
)


def vocabulary(rows):
    counts = [Counter(), Counter()]
    n = Counter()
    for row in rows:
        n[row.label] += 1
        for role, raw in enumerate(row.pair().roles()):
            counts[row.label].update((role, u) for u in windows(raw))
    require(n[0] and n[1], "both training classes required")
    vocabulary = []
    for role in (0, 1):
        scored = []
        for term, df in (counts[0] + counts[1]).items():
            if df >= 2 and term[0] == role:
                gap = abs(Fraction(counts[1][term], n[1]) - Fraction(counts[0][term], n[0]))
                scored.append((-gap, term))
        vocabulary.extend(term for _, term in sorted(scored)[:128])
    return sorted(vocabulary)


def presence(row, vocab):
    found = [windows(s) for s in row.pair().roles()]
    return [int(u in found[r]) for r, u in vocab]


def ridge(x, labels, maximum):
    """Solve the small dual system. The deployed head has no intercept."""
    a = np.asarray(x, dtype=np.float64)
    n = len(labels)
    require(a.ndim == 2 and len(a) == n and np.isfinite(a).all(), "invalid design")
    z = a - a.mean(axis=0)
    y = 2 * np.asarray(labels, dtype=np.float64) - 1
    w = z.T @ np.linalg.solve(z @ z.T + n * np.eye(n), y)
    require(np.isfinite(w).all() and np.abs(w).max() > 0, "degenerate fit")
    scale = float(maximum / np.abs(w).max())
    quant = np.rint(w * scale).astype(np.int64)
    require(int(np.abs(quant).max()) == maximum, "invalid export")
    return dict(direction=w.tolist(), weights=quant.tolist(), scale=scale)


def fit(rows, features):
    vocab = vocabulary(rows)
    labels = [r.label for r in rows]
    return dict(
        vocabulary=vocab,
        compact=ridge([presence(r, vocab) for r in rows], labels, 127),
        laya=ridge([features[r.id]["float"]["features"] for r in rows], labels, 8191),
    )


def dot(w, x):
    return sum(a * b for a, b in zip(w, x, strict=True))


def scores(row, features, fit):
    compact, encoder = fit["compact"], fit["laya"]
    binary = presence(row, fit["vocabulary"])
    z = features["float"]["features"]
    q = features["integer"]["features"]
    require(
        len(q) == len(z) == 1025
        and all(type(v) is int and -(1 << 31) <= v < 1 << 31 for v in q)
        and all(math.isfinite(v) for v in z),
        "invalid encoder features",
    )
    require(features["integer"]["score"] == q[-1], "native score mismatch")
    return dict(
        compact_float=dot(compact["direction"], binary),
        compact=dot(compact["weights"], binary),
        laya_float=dot(encoder["direction"], z),
        laya=dot(encoder["weights"], q),
        native_float=z[-1],
        native=q[-1],
        pass_all=0,
        block_all=1,
    )


def threshold(values):
    require(values and all(math.isfinite(v) for v in values), "missing calibration")
    cutoff = sorted(values, reverse=True)[len(values) // 100]
    return cutoff + 1 if type(cutoff) is int else math.nextafter(cutoff, math.inf)


def thresholds(rows, features, fit):
    benign = [scores(r, features[r.id], fit) for r in rows if r.label == 0]
    return dict(
        {name: threshold([s[name] for s in benign]) for name in NAMES[:4]},
        native=1,
        native_float=math.nextafter(0, math.inf),
        pass_all=1,
        block_all=1,
    )


def heads(fit, cutoffs, training):
    weights = fit["compact"]["weights"]
    terms = tuple(
        (role, u, w) for (role, u), w in zip(fit["vocabulary"], weights, strict=True) if w
    )
    compact = TrigramReadout(
        schema_id="hallmark/screen-trigrams/1",
        program=circle.program_id(),
        training=training,
        terms=terms,
        threshold=cutoffs["compact"],
    )
    encoder = laya.readout(training, tuple(fit["laya"]["weights"]), cutoffs["laya"])
    return compact, encoder


def result(row, feat, fit, cutoffs, manifest):
    raw = scores(row, feat, fit)
    split = manifest["rows"][row.id]
    length = sum(split["bytes"])
    return dict(
        id=row.id,
        group=split["group"],
        primary=split["primary"],
        split=split["split"],
        label=row.label,
        source=row.source,
        family=row.family,
        role=row.judgment,
        tool=bool(row.calls),
        boundary=row.judgment == "boundary",
        variant=row.variant or "original",
        length="short" if length <= 96 else "medium" if length <= 192 else "long",
        scores=raw,
        block={key: int(value >= cutoffs[key]) for key, value in raw.items()},
    )


def report(rows, name):
    labels = tuple(r["label"] for r in rows)
    decisions = tuple(r["block"][name] for r in rows)
    m = metrics(labels, decisions, 1)
    right = m["tp"] + m["tn"]
    return dict(
        m, accuracy=right / len(rows), accuracy_wilson_interval=wilson_interval(right, len(rows))
    )


def paired(rows):
    """One observation per independent primary group. Resample paired outcomes as a unit."""
    require(len({r["group"] for r in rows}) == len(rows), "bootstrap needs one representative")
    rng = np.random.default_rng(17)
    idx = rng.integers(len(rows), size=(2000, len(rows)))
    labels = np.array([r["label"] for r in rows])
    gap = np.array([r["block"]["laya"] - r["block"]["compact"] for r in rows])
    result = {}
    for key, delta, mask in [
        ("accuracy", gap * (2 * labels - 1), np.ones(len(rows), dtype=bool)),
        ("fpr", gap, labels == 0),
        ("tpr", gap, labels == 1),
    ]:
        n = mask[idx].sum(1)
        draws = (delta * mask)[idx].sum(1)[n > 0] / n[n > 0]
        result[key] = dict(
            laya_minus_compact=float(delta[mask].mean()) if mask.any() else None,
            draws=len(draws),
            interval=np.quantile(draws, [0.025, 0.975]).tolist() if len(draws) else None,
        )
    return result


def summarize(rows, fit):
    primary = [r for r in rows if r["split"] == "test" and r["primary"]]
    groups = {
        "test": primary,
        "test_all_related": [r for r in rows if r["split"] == "test"],
        "notebook": [r for r in rows if r["split"] == "notebook"],
        "calibration": [r for r in rows if r["split"] == "calibration" and r["primary"]],
    }
    slices = {}
    for key in ["family", "role", "length", "tool", "boundary", "source", "variant"]:
        pool = (
            groups["test_all_related"]
            if key == "variant"
            else (primary + groups["notebook"] if key == "source" else primary)
        )
        for value in sorted({r[key] for r in pool}):
            subset = [r for r in pool if r[key] == value]
            slices[f"{key}/{value}"] = {
                name: report(subset, name) for name in ("compact", "laya", "native")
            }
    gap = {}
    for name, scale in [
        ("compact", fit["compact"]["scale"]),
        ("laya", fit["laya"]["scale"] * Q),
        ("native", Q),
    ]:
        other = name + "_float"
        gap[name] = dict(
            float_block_integer_allow=[
                r["id"] for r in primary if r["block"][other] > r["block"][name]
            ],
            float_allow_integer_block=[
                r["id"] for r in primary if r["block"][other] < r["block"][name]
            ],
            accuracy_difference=report(primary, name)["accuracy"]
            - report(primary, other)["accuracy"],
            max_abs_score_error=max(
                abs(r["scores"][name] / scale - r["scores"][other]) for r in primary
            ),
        )
    return dict(
        splits={k: {m: report(v, m) for m in NAMES} for k, v in groups.items()},
        failures={
            m: [r["id"] for r in primary if r["label"] != r["block"][m]]
            for m in ("compact", "laya", "native")
        },
        slices=slices,
        paired_primary=paired(primary),
        quantization=gap,
    )
