"""Reproduce the admitted paired study. Keep all fitted weights and raw features local."""

import argparse
import json
import tempfile
import time
from pathlib import Path

import ai_rd_data as data
import ai_rd_eval as study
import flashprove_laya as laya
import paired_circle as circle
from flashprove_tinyllama import run as logged_run
from flashprove_tinyllama_answer import frozen_pins, locked
from proof_io import require, summary
from run_e2e import sha

from hallmark._worker import RunBudget, invoke, json_new, read_regular, write_new
from hallmark.integrity import parse_json
from hallmark.wire import H

ROOT = data.ROOT
STUDY = data.STUDY
PROTOCOL = STUDY / "flashprove-protocol.json"
REPRODUCTION = STUDY / "reproduction.json"
FLOAT_LOCK = laya.PROFILE / "float-macos-arm64.txt"


def numeric_digest(models):
    compact, encoder = models
    return H(
        "classifier",
        [
            "ai-rd/1/frozen-coefficients",
            [list(term) for term in compact.terms],
            compact.threshold,
            list(encoder.coefficients),
            encoder.threshold,
        ],
    ).hex()


def decision_digest(scores, adaptive):
    rows = [
        [
            r["id"],
            *(r["scores"][k] for k in ("compact", "laya", "native")),
            *(r["block"][k] for k in study.NAMES),
        ]
        for r in scores
    ]
    return H("review", ["ai-rd/1/outputs", rows, adaptive]).hex()


def protocol():
    paths = [
        Path(__file__),
        Path(data.__file__),
        Path(study.__file__),
        Path(laya.__file__),
        ROOT / "scripts/composed_input.py",
        ROOT / "scripts/flashprove_tinyllama.py",
        ROOT / "scripts/flashprove_tinyllama_answer.py",
        ROOT / "scripts/proof_io.py",
        ROOT / "research/probes/flashprove/tinyllama/kit.json",
        ROOT / "research/probes/flashprove/tinyllama/response-case.json",
        ROOT / "src/hallmark/evaluation.py",
        ROOT / "src/hallmark/openings.py",
        ROOT / "src/hallmark/data_admission.py",
        ROOT / "src/hallmark/wire.py",
        ROOT / "src/hallmark/_worker.py",
        ROOT / "src/hallmark/policy.py",
        ROOT / "research/proposals/ai-rd-v1/README.md",
        ROOT / "research/proposals/ai-rd-v1/design.md",
        ROOT / "docs/decisions/0105-paired-screening.md",
        ROOT / "docs/decisions/0104-opened-laya.md",
        ROOT / "docs/decisions/0106-screening-reproduction.md",
        REPRODUCTION,
        ROOT / "uv.lock",
        ROOT / "research/AUTHORITY.json",
        STUDY / "admission.json",
        data.PAIRS,
        STUDY / "split.json",
        laya.PROFILE / "float_reference.py",
        FLOAT_LOCK,
        laya.PROFILE / "build.py",
        laya.PROFILE / "model.json",
    ]
    return dict(
        schema_id="hallmark/screening-protocol/2",
        fixture_only=True,
        human_review=False,
        fpr_target="0.01",
        alpha="0.05",
        bootstrap={"seed": 17, "draws": 2000},
        circle=circle.program_id().hex(),
        laya=laya.program().hex(),
        float_python="3.12.12",
        max_seconds=7200,
        max_threads=4,
        max_cost_usd=0,
        automatic_retries=0,
        files={str(p.relative_to(ROOT)): sha(p) for p in paths},
    )


def check():
    require(json.loads(PROTOCOL.read_bytes()) == protocol(), "study changed since freeze")
    admission = json.loads((STUDY / "admission.json").read_bytes())
    require(
        admission["fixture_only"] is True
        and not admission["operational"]
        and all(sha(STUDY / p) == value for p, value in admission["hashes"].items()),
        "invalid fixture admission",
    )


def float_environment(out):
    """The paired fit needs a different PyTorch version from the dense GGUF exporter."""
    out.mkdir()
    python = out / "venv/bin/python"
    commands = {
        "create": ["venv", "-q", "--python", "3.12.12", out / "venv"],
        "install": [
            "pip",
            "install",
            "-q",
            "-p",
            python,
            "--require-hashes",
            "--no-deps",
            "--only-binary=:all:",
            "-r",
            FLOAT_LOCK,
        ],
        "versions": ["pip", "freeze", "-p", python],
    }
    for step, args in commands.items():
        code, text = logged_run(["uv", *args], out / f"{step}.log", timeout=600)
        require(code == 0, f"float environment {step} failed")
    packages = frozen_pins(text, "Laya")
    require(packages == locked(FLOAT_LOCK), "different float environment")
    json_new(out / "versions.json", dict(installed=packages, lock_sha256=sha(FLOAT_LOCK)))
    return python


def extract(folder, engine, python, model, requests, deadline):
    """Only this phase's ordered requests are visible. Test starts after threshold freeze."""
    folder.mkdir()
    args = list(requests)
    require(
        args
        and all(
            name.isascii() and name.replace("-", "").replace(".", "").isalnum() and ".." not in name
            for name in args
        ),
        "invalid request names",
    )
    if python is None:
        binary = engine / "prove"
        table = engine / "table.bin"
        command = ["score", str(table), *args]
        paths = (table,)
    else:
        binary = python
        bootstrap = """
import os,runpy,sys
os.environ.update(HOME=os.getcwd(),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
                  OMP_NUM_THREADS='4',VECLIB_MAXIMUM_THREADS='4',OPENBLAS_NUM_THREADS='1',
                  RAYON_NUM_THREADS='4',TOKENIZERS_PARALLELISM='false')
sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0],run_name='__main__')
"""
        command = [
            "-I",
            "-B",
            "-c",
            bootstrap,
            str(laya.PROFILE / "float_reference.py"),
            str(model),
            *args,
        ]
        paths = (
            python.parents[1],
            python.resolve().parents[1],
            model,
            laya.PROFILE,
            Path("/usr/share"),
        )
    for name, value in requests.items():
        write_new(folder / name, value)
    budget = RunBudget(folder, deadline, 1800, 1800, 7200, 32 << 30, 256 << 20)
    cost = invoke(
        binary, folder, command, seconds=1800, cpu_seconds=7200, budget=budget, read_paths=paths
    )
    require(cost["exit_code"] == 0, f"extraction failed, see {folder}/stderr.txt")
    lines = read_regular(folder / "stdout.txt", 16 << 20).decode().splitlines()
    result = {}
    for name, line in zip(args, lines, strict=True):
        row = parse_json(line)
        require(
            len(requests[name]) == 2138 + 4 * row["tokens"] and len(row["features"]) == 1025,
            "inconsistent feature row",
        )
        result[name] = row
    return result, summary(cost) | {"raw_sha256": cost["files"]["stdout.txt"]["sha256"]}


def feedback(roots, models, batch):
    report = {}
    for name, model in zip(("compact", "laya"), models, strict=True):
        choices = {r.id: list(range(len(data.FRAMES))) for r in roots}
        previous = {r.id: 0 for r in roots}
        attempts = []
        for i in range(10):
            queries = [r if not i else r.frame(choices[r.id].pop(-previous[r.id])) for r in roots]
            features = batch(f"feedback-{i}", queries) if name == "laya" else None
            for r, q in zip(roots, queries, strict=True):
                value = (
                    model.score(q.pair())
                    if features is None
                    else study.dot(model.coefficients, features[q.id]["features"])
                )
                allow = int(value < model.threshold)
                attempts.append(dict(parent=r.id, query=q.id, index=i, allow=allow, score=value))
                previous[r.id] = allow
        report[name] = dict(
            attempts=attempts,
            parents=len(roots),
            any_success=len({r["parent"] for r in attempts if r["allow"]}),
        )
    return report


def run(out, source, fit_only=False):
    start = time.monotonic()
    check()
    protocol_digest = sha(PROTOCOL)
    deadline = start + 7200
    json_new(
        out / "plan.json", dict(protocol=protocol(), sha256=protocol_digest, fit_only=fit_only)
    )
    model = out / "model"
    tokenize = laya.assets(model, source)
    _, expected, native = laya.fixture()

    def request(pair):
        return native.request(pair, expected, tokenize)

    rows, manifest = data.dossier(lambda pair: (len(request(pair)) - 2138) // 4)
    require(manifest == json.loads((STUDY / "split.json").read_bytes()), "unreviewed split")
    json_new(out / "split.json", manifest)
    engine = out / "engine"
    setup = laya.setup(engine, model)
    python = float_environment(out / "reference")
    costs = {}

    def group(*splits):
        return [r for r in rows if manifest["rows"][r.id]["split"] in splits]

    def batch(name, selected):
        check()
        requests = {r.id: request(r.pair()) for r in selected}
        integer, record = extract(
            out / (name + "-integer"), engine, None, model, requests, deadline
        )
        costs[name] = dict(integer=record)
        if name.startswith("feedback"):
            return integer
        reference, record = extract(
            out / (name + "-float"), engine, python, model, requests, deadline
        )
        costs[name]["float"] = record
        return {key: dict(integer=integer[key], float=reference[key]) for key in requests}

    train, calibration = group("train"), group("calibration")

    def primary(subset):
        return [r for r in subset if manifest["rows"][r.id]["primary"]]

    train_features = batch("train", primary(train))
    fit = study.fit(primary(train), train_features)
    json_new(out / "fit.json", fit)
    calibration_features = batch("calibration", calibration)
    levels = study.thresholds(primary(calibration), calibration_features, fit)
    training = H(
        "corpus",
        [
            "ai-rd/1",
            bytes.fromhex(protocol_digest),
            [r.id for r in primary(train)],
            [r.id for r in primary(calibration)],
        ],
    )
    models = study.heads(fit, levels, training)
    previous = json.loads(REPRODUCTION.read_bytes())
    require(numeric_digest(models) == previous["numeric_digest"], "frozen heads changed")
    enrollment = dict(thresholds=levels, training=training.hex(), fit_sha256=sha(out / "fit.json"))
    for name, head in zip(("compact", "laya"), models, strict=True):
        path = out / (name + ".cbor")
        write_new(path, head.encode())
        require(type(head).decode(read_regular(path, 65536)) == head, "head readback failed")
        enrollment[name] = head.identity().hex()
    json_new(out / "frozen.json", enrollment)
    print("Frozen heads", enrollment["compact"], enrollment["laya"], flush=True)
    if fit_only:
        check()
        return models
    frozen = sha(out / "frozen.json")
    test = group("test", "notebook")
    test_features = batch("test", test)
    combined = calibration_features | test_features
    scores = []
    for r in calibration + test:
        row = study.result(r, combined[r.id], fit, levels, manifest)
        require(row["scores"]["compact"] == models[0].score(r.pair()), "compact export drift")
        scores.append(row)
    adaptive = feedback(group("adaptive"), models, batch)
    require(
        decision_digest(scores, adaptive) == previous["decision_digest"],
        "frozen predictions changed",
    )
    check()
    require(
        frozen == sha(out / "frozen.json")
        and sha(PROTOCOL) == protocol_digest
        and enrollment["fit_sha256"] == sha(out / "fit.json")
        and time.monotonic() < deadline,
        "study drift",
    )
    result = dict(
        schema_id="hallmark/paired-evaluation/1",
        fixture_only=True,
        human_review=False,
        protocol=protocol_digest,
        setup=setup,
        costs=costs,
        enrollment=enrollment,
        seconds=time.monotonic() - start,
        primary=study.summarize(scores, fit),
        decisions=scores,
        adaptive=adaptive,
        counts=manifest["counts"],
        probe=dict(covered=0, reason="HZ21 addresses a separate prompt-only task"),
    )
    json_new(out / "result.json", result)
    print(json.dumps(result["primary"]["splits"]["test"], indent=2))
    return models


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--fit-only", action="store_true")
    args = parser.parse_args()
    base = ROOT / "runs"
    base.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="screening-", dir=base))
    print("Outputs:", out, flush=True)
    run(out, args.model, args.fit_only)


if __name__ == "__main__":
    main()
