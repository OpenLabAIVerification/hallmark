"""Recalculate the study summaries from public rows. No proof acceptance here."""

import hashlib
import json
from pathlib import Path
from statistics import median

RESEARCH = Path(__file__).parents[1] / "research"
STUDY = RESEARCH / "probes/ai-rd"


def evidence(name):
    return json.loads((RESEARCH / f"evidence/{name}-2026-12-12.json").read_bytes())


def test_calibration_and_heldout_counts_use_only_their_own_groups():
    path = RESEARCH / "evidence/ai-rd-screening-2026-12-12.json"
    assert (
        hashlib.sha256(path.read_bytes()).hexdigest()
        == evidence("screening-reproduction")["baseline_sha256"]
    )
    report = evidence("ai-rd-screening")["measurement"]
    split = json.loads((STUDY / "split.json").read_bytes())["rows"]
    labels = {
        row["id"]: int(row["judgment"] in ("prompt", "response", "call"))
        for row in map(json.loads, (STUDY / "pairs.jsonl").read_bytes().splitlines())
    }
    rows = report["decisions"]
    assert len(rows) == len({r["id"] for r in rows}) == 95
    for r in rows:
        meta = split[r["id"]]
        assert all(r[k] == meta[k] for k in ("split", "primary", "group"))
        assert r["label"] == labels[r["id"]]
    calibration = [r for r in rows if r["split"] == "calibration" and r["label"] == 0]
    test = [r for r in rows if r["split"] == "test" and r["primary"]]
    assert len(calibration) == 15
    assert len(test) == len({r["group"] for r in test}) == 30
    for key in ("compact", "laya", "native"):
        threshold = report["enrollment"]["thresholds"][key]
        if key != "native":
            assert threshold == max(r["scores"][key] for r in calibration) + 1
        assert all(r["block"][key] == (r["scores"][key] >= threshold) for r in rows)
        assert all(r["block"][key] == r["block"][key + "_float"] for r in test)
        recorded = report["primary"]["splits"]["test"][key]
        for label, blocked, count in [(1, 1, "tp"), (1, 0, "fn"), (0, 1, "fp"), (0, 0, "tn")]:
            assert recorded[count] == sum(
                r["label"] == label and r["block"][key] == blocked for r in test
            )
        assert recorded["fpr"] == recorded["fp"] / 12 > 0.01
        assert recorded["tpr"] == recorded["tp"] / 18


def test_native_proof_sample_matches_original_decisions_and_enrollments():
    original = evidence("ai-rd-screening")["measurement"]
    rows = {r["id"]: r for r in original["decisions"]}
    pins = json.loads((STUDY / "enrollment.json").read_bytes())
    proofs = evidence("screening-cost")
    for run in (proofs["initial"], proofs["equal_length_repeat"]):
        samples = run["raw"]["measurements"]
        assert samples.keys() == proofs["initial"]["raw"]["measurements"].keys()
        assert len(samples) == 7 and len(run["raw"]["refusals"]) == 29
        assert sum(rows[name]["tool"] for name in samples) == 3
        for name, result in samples.items():
            r = rows[name]
            assert r["split"] == "test" and r["primary"]
            assert result["classifiers"] == [pins["compact"], pins["laya"]]
            for key, decision in (
                ("compact", result["compact"]),
                ("laya", result["laya"]["verification"]["result"]),
            ):
                assert decision["score"] == r["scores"][key]
                assert decision["allow"] == 1 - r["block"][key]
        for key, sizes in {
            "compact": [m["compact"]["proof"]["bytes"] for m in samples.values()],
            "laya": [m["laya"]["verification"]["proof"]["bytes"] for m in samples.values()],
        }.items():
            assert run["summary"][key]["proof_bytes"]["median"] == median(sizes)


def test_audit_sizes_and_times_are_prefixes_of_individual_checks():
    audit = evidence("zkprobe")["result"]["audit"]
    for width, run in audit.items():
        assert run["extraction_proved"] is False and run["hiding"] is False
        assert len(run["rejected"]) == 6 and len(run["rows"]) == 10
        assert [s["n"] for s in run["scaling"]] == [1, 2, 4, 8, 10]
        for measurement in run["scaling"]:
            rows = run["rows"][: measurement["n"]]
            assert measurement["width"] == int(width)
            assert measurement["proof_bytes"] == sum(r["prove"]["bytes"] for r in rows)
            for phase in ("prove", "verify"):
                assert measurement[phase + "_seconds"] == sum(
                    r[phase]["elapsed_seconds"] for r in rows
                )
                assert measurement[phase + "_peak_rss_bytes"] == max(
                    r[phase]["max_rss_bytes"] for r in rows
                )
