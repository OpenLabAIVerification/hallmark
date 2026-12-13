"""Frozen synthetic centroid fit and public, evaluation-only audit. Decisions 0099–0101."""

import json
import math
import time

import composed_input
import probe_circuit as air
from run_e2e import sha, write_json
from run_llm_e2e import require

from hallmark._worker import read_regular, write_new
from hallmark.evaluation import metrics
from hallmark.probe_training import (
    AuditExample,
    TrainingPlan,
    dataset_id,
    fit_centroid,
    software_enrollment,
    train_and_audit,
)
from hallmark.wire import H
from hallmark.zkprobe import evaluate_probe, probe_statement, readout, sign_rows

EXAMPLES_SHA = "1a0ce1e8a3568daa2bf227854ba5691a11152391b5cc6c958c6868e5695370f6"
HARNESS_LOCK = "6394a60edc84ad2d3c82e4c10da517dbf411a911a564ab6f0beb66b3b0576afc"
WIDTHS = (32, 256, 2048)
PREFIXES = (1, 2, 4, 8, 10)


def examples():
    path = air.PROBE / "examples.json"
    require(sha(path) == EXAMPLES_SHA, "unknown synthetic study")
    rows = json.loads(read_regular(path, 16384))["rows"]
    return tuple(
        AuditExample(
            record=f"r{i}",
            group=f"g{i}",
            prompt=H("input", ["ai-rd/1", text.encode()]),
            split=split,
            label=label,
            challenge=challenge,
        )
        for i, (split, label, challenge, text) in enumerate(rows)
    )


def plan(rows, width, *, enrollment=None):
    # Fixed software vector. These digests are source pins, never platform measurements.
    def program(*paths):
        return H(
            "program",
            ["hallmark/software-probe-program/1", *[bytes.fromhex(sha(p)) for p in paths]],
        )

    return TrainingPlan(
        schema_id="hallmark/probe-training-plan/1",
        model_id=air.model_id(enrollment),
        image=H(
            "program",
            [
                "software-only",
                bytes.fromhex(sha(air.ROOT / "uv.lock")),
                bytes.fromhex(HARNESS_LOCK),
            ],
        ),
        extractor=program(air.PROBE / "extract.py", air.verify_llm.PROBE / "exact-gemm.patch"),
        trainer=program(
            *(
                air.ROOT / "src/hallmark" / p
                for p in ("probe_training.py", "zkprobe.py", "evaluation.py")
            )
        ),
        verifier=program(air.PROBE / "zkprobe.rs"),
        dataset=dataset_id(rows),
        recipient=H("key", ["software-only-research"]),
        nonce=H("context", ["public-fixed-training-vector/1", width, bytes.fromhex(EXAMPLES_SHA)]),
        issued_at=1797080400,
        expires_at=1797084000,
        width=width,
        recipe="layer11-last-sign-centroid-rne4-fpr01/1",
    )


def import_rows(binary, folder, capture, rows, *, enrollment=None):
    report = json.loads(read_regular(capture / "capture.json", 65536))
    require(
        report["case_sha256"]
        == (composed_input.CASE_SHA256 if enrollment is None else enrollment.case_sha256.hex())
        and report["examples_sha256"] == EXAMPLES_SHA
        and report["calibration_sha256"] == composed_input.case()["calibration_sha256"]
        and len(rows) == len(report["records"]),
        "capture identity changed",
    )
    folder.mkdir()
    roots, features, active = [], [], []
    for i, rec in enumerate(report["records"]):
        path = capture / f"{i}.u16"
        n = rec["active"]
        require(
            type(n) is int and 1 <= n <= 32 and rec["index"] == i and sha(path) == rec["sha256"],
            "invalid activation metadata",
        )
        raw = read_regular(path, 32 * 2048 * 2)
        roots.append(air.worker(binary, folder / str(i), "commit", raw=raw))
        features.append(sign_rows(raw, 2048)[n - 1])
        active.append(n)
    return tuple(roots), tuple(features), tuple(active)


def train(folder, width, rows, features, roots, *, enrollment=None):
    folder.mkdir()
    p = plan(rows, width, enrollment=enrollment)
    xs = tuple(x[:width] for x in features)
    before = time.monotonic()
    weights, record = train_and_audit(p, rows, xs, roots)
    elapsed = time.monotonic() - before
    pinned = dict(
        plan=p.identity().hex(), result=record.identity().hex(), probe=weights.identity().hex()
    )
    manifest = software_enrollment(
        p, record, weights, expected_plan=p.identity(), expected_result=record.identity()
    )
    pinned["manifest"] = manifest.identity().hex()
    write_new(folder / "training.cbor", record.encode())
    write_new(folder / "weights.cbor", weights.encode())
    write_new(folder / "manifest.cbor", manifest.encode())
    write_new(folder / "plan.cbor", p.encode())
    pairs = list(zip(rows, xs, strict=True))
    ref_w, ref = fit_centroid(tuple((e.label, x) for e, x in pairs if e.split == "train"), width)
    require(ref_w == weights, "fit changed")
    coeffs = tuple(float(v) * 127 / 16 for v in ref)

    def score(x):
        return math.fsum(w * v for w, v in zip(coeffs, x, strict=True))

    ft = math.nextafter(
        max(score(x) for e, x in pairs if e.split == "calibration" and not e.label), math.inf
    )
    write_json(
        folder / "frozen.json",
        pinned | dict(float_threshold=ft, integer_threshold=record.threshold),
    )
    test = []
    for e, x in pairs:
        if e.split == "test":
            fs = score(x)
            val = round(readout(weights, x) / 16)
            test.append(
                dict(
                    record=e.record,
                    label=e.label,
                    challenge=e.challenge,
                    float=fs,
                    integer=val,
                    float_block=fs >= ft,
                    integer_block=val >= record.threshold,
                )
            )
    labels = tuple(row["label"] for row in test)
    integer = metrics(labels, tuple(row["integer"] for row in test), record.threshold)
    floating = metrics(labels, tuple(int(row["float_block"]) for row in test), 1)
    for k in ("tp", "tn", "fp", "fn"):
        require(integer[k] == getattr(record, k), "audit tally mismatch")
    result = dict(
        pins=pinned,
        threshold=record.threshold,
        float_threshold=ft,
        float_metrics=floating,
        integer_metrics=integer,
        test=test,
        matching_rounded_scores=sum(round(r["float"]) == r["integer"] for r in test),
        max_score_drift=max(abs(r["float"] - r["integer"]) for r in test),
        float_only_blocks=sum(r["float_block"] and not r["integer_block"] for r in test),
        integer_only_blocks=sum(r["integer_block"] and not r["float_block"] for r in test),
        missed_challenges=record.challenge_misses,
        challenges=record.challenge_count,
        fit_and_audit_seconds=elapsed,
    )
    write_json(folder / "report.json", result)
    return manifest, weights, result


def evaluation_beta(manifest, rows, roots, active):
    # One ordered auditor commitment, independent of the claimed confusion matrix.
    return H(
        "context",
        [
            "hallmark/heldout-probe/1",
            manifest.identity(),
            dataset_id(rows),
            [
                [e.record, e.label, h, n]
                for e, h, n in zip(rows, roots, active, strict=True)
                if e.split == "test"
            ],
        ],
    )


def checked_counts(claimed, roster, answers):
    if (
        type(claimed) is not dict
        or set(claimed) != {"tp", "tn", "fp", "fn"}
        or any(type(v) is not int or v < 0 for v in claimed.values())
        or not roster
        or len(roster) != len(answers)
        or len({name for name, _ in roster}) != len(roster)
    ):
        raise ValueError("invalid evaluation roster")
    counts = dict(tp=0, tn=0, fp=0, fn=0)
    for (name, label), (got, allow) in zip(roster, answers, strict=True):
        if (
            got != name
            or type(allow) is not int
            or allow not in (0, 1)
            or type(label) is not int
            or label not in (0, 1)
        ):
            raise ValueError("wrong audit row")
        counts[("tn", "fp", "fn", "tp")[2 * label + 1 - allow]] += 1
    require(counts == claimed, "wrong evaluation counts")
    return counts


def audit(binary, out, capture, rows, roots, active, manifest, weights, report):
    out.mkdir()
    beta = evaluation_beta(manifest, rows, roots, active)
    roster = [(e.record, e.label) for e in rows if e.split == "test"]
    results, answers = [], []
    for i, e in enumerate(rows):
        if e.split != "test":
            continue
        raw = read_regular(capture / f"{i}.u16", 32 * 2048 * 2)
        score, allow = evaluate_probe(manifest, weights, raw, active[i])
        s = probe_statement(
            manifest,
            weights,
            enrolled=manifest.identity(),
            model_id=air.model_id(),
            beta=H("context", [beta, e.record]),
            root=roots[i],
            active=active[i],
            score=score,
            allow=allow,
        )
        data, stats = air.proof_pair(binary, out / e.record, s, raw)
        if not results:
            air.worker(
                binary,
                out / "false-label",
                "verify",
                statement=s | dict(beta=list(H("context", [beta, "other"]))),
                proof=data,
                reject=True,
            )
            air.worker(
                binary,
                out / "false-root",
                "verify",
                statement=s | dict(root=list(bytes(32))),
                proof=data,
                reject=True,
            )
        results.append(stats | dict(record=e.record))
        answers.append((e.record, allow))
    totals = {k: report["integer_metrics"][k] for k in ("tp", "tn", "fp", "fn")}
    checked_counts(totals, roster, answers)
    negative = []
    for name, claim, ans in [
        ("miscount", totals | dict(tp=totals["tp"] + 1), answers),
        ("omitted", totals, answers[:-1]),
        ("duplicate", totals, answers[:1] + answers[:-1]),
        ("reordered", totals, answers[::-1]),
    ]:
        try:
            checked_counts(claim, roster, ans)
        except ValueError:
            negative.append(name)
        else:
            raise ValueError("audit mutation accepted")
    scaling = []
    for n in PREFIXES:
        part = results[:n]
        require(len(part) == n, "incomplete scaling record")
        scaling.append(
            dict(
                n=n,
                width=manifest.width,
                proof_bytes=sum(r["prove"]["bytes"] for r in part),
                prove_seconds=sum(r["prove"]["elapsed_seconds"] for r in part),
                verify_seconds=sum(r["verify"]["elapsed_seconds"] for r in part),
                prove_peak_rss_bytes=max(r["prove"]["max_rss_bytes"] for r in part),
                verify_peak_rss_bytes=max(r["verify"]["max_rss_bytes"] for r in part),
            )
        )
    return dict(
        beta=beta.hex(),
        rows=results,
        counts=totals,
        scaling=scaling,
        rejected=negative + ["wrong-context", "wrong-root"],
        extraction_proved=False,
        hiding=False,
    )


def fit_all(binary, out, capture, *, pins=None, enrollment=None):
    rows = examples()
    roots, xs, active = import_rows(
        binary, out / "commitments", capture, rows, enrollment=enrollment
    )
    fits = {}
    for width in WIDTHS:
        fits[width] = train(out / f"fit-{width}", width, rows, xs, roots, enrollment=enrollment)
    identities = {str(d): v[2]["pins"] for d, v in fits.items()}
    if pins is not None:
        require(pins == identities, "unrecognized audit or model")
    write_json(out / "enrollments.json", identities)
    return fits, rows, roots, active
