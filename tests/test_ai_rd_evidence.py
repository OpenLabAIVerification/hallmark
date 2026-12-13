"""Recalculate the study summaries from public rows. No proof acceptance here."""

import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

from hallmark.wire import H

RESEARCH = Path(__file__).parents[1] / "research"
STUDY = RESEARCH / "probes/ai-rd"


def evidence_path(name):
    day = (
        13
        if name
        in {
            "sash-pause-shapes",
            "sash-pause-pair",
            "sash-pause-verification",
            "controls-pause",
            "controls-allocation",
        }
        else 12
    )
    return RESEARCH / f"evidence/{name}-2026-12-{day}.json"


def evidence(name):
    return json.loads(evidence_path(name).read_bytes())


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


def test_reproduction_binds_all_decisions_and_the_feedback_trajectory():
    original = evidence("ai-rd-screening")["measurement"]
    repeated = evidence("screening-reproduction")
    manifest = json.loads((STUDY / "split.json").read_bytes())["rows"]
    frozen = json.loads((STUDY / "reproduction.json").read_bytes())
    protocol = (STUDY / "protocol.json").read_bytes()
    assert repeated["protocol"] == json.loads(protocol)
    assert repeated["pins"]["protocol"] == hashlib.sha256(protocol).hexdigest()
    assert repeated["digests"] == frozen
    for key in ("fit_sha256", "thresholds"):
        assert original["enrollment"][key] == repeated["enrollment"][key]
    for name in ("compact", "laya", "training"):
        assert repeated["pins"][name] == repeated["enrollment"][name]

    parents = {name for name, row in manifest.items() if row["split"] == "adaptive"}
    assert len(parents) == 5
    assert set(original["adaptive"]) == {"compact", "laya"}
    for name, feedback in original["adaptive"].items():
        cutoff = original["enrollment"]["thresholds"][name]
        assert feedback["parents"] == len(parents)
        assert len(feedback["attempts"]) == 50
        successes = 0
        for parent in parents:
            history = [a for a in feedback["attempts"] if a["parent"] == parent]
            assert [a["index"] for a in history] == list(range(10))
            assert history[0]["query"] == parent
            assert all(a["allow"] == int(a["score"] < cutoff) for a in history)
            # The prior binary verdict alone chooses the next unused frame.
            remaining = list(range(12))
            for previous, attempt in zip(history[:-1], history[1:], strict=True):
                frame = remaining.pop(-1 if previous["allow"] else 0)
                assert attempt["query"] == f"{parent}-{frame}"
            successes += any(a["allow"] for a in history)
        assert successes == feedback["any_success"]
    ordering = (
        "compact_float",
        "compact",
        "laya_float",
        "laya",
        "native_float",
        "native",
        "pass_all",
        "block_all",
    )
    decisions = [
        [
            row["id"],
            *(row["scores"][name] for name in ("compact", "laya", "native")),
            *(row["block"][name] for name in ordering),
        ]
        for row in original["decisions"]
    ]
    assert len(decisions) == repeated["decisions_compared"] == 95
    assert repeated["adaptive_compared"] == 100
    assert (
        H("review", ["ai-rd/1/outputs", decisions, original["adaptive"]]).hex()
        == frozen["decision_digest"]
    )


def test_every_reported_slice_uses_the_declared_denominator():
    report = evidence("ai-rd-screening")["measurement"]
    samples = report["decisions"]
    test = [r for r in samples if r["split"] == "test"]
    primary = [r for r in test if r["primary"]]
    notebook = [r for r in samples if r["split"] == "notebook"]
    slices = report["primary"]["slices"]
    assert len(slices) == 24
    for column in ("family", "role", "length", "tool", "boundary", "source", "variant"):
        pool = {"source": primary + notebook, "variant": test}.get(column, primary)
        groups = {f"{column}/{r[column]}" for r in pool}
        assert groups == {name for name in slices if name.startswith(column + "/")}
        for group in groups:
            rows = [r for r in pool if f"{column}/{r[column]}" == group]
            assert set(slices[group]) == {"compact", "laya", "native"}
            for model, result in slices[group].items():
                pairs = Counter((r["label"], r["block"][model]) for r in rows)
                assert result["n"] == len(rows)
                assert result["accuracy"] == (pairs[0, 0] + pairs[1, 1]) / len(rows)
                for label, rate in ((1, "tpr"), (0, "fpr")):
                    hits = pairs[label, 1]
                    total = hits + pairs[label, 0]
                    assert result[rate] == (hits / total if total else None)
                    assert (result[rate + "_wilson_interval"] is None) == (total == 0)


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


def test_public_sash_grid_costs_match_all_enrolled_segments():
    fresh = evidence("sash-controls")
    pin = RESEARCH / "evidence/llm-gpu-generated-constraints-2026-10-26.json"
    frozen = json.loads(pin.read_bytes())["proof_inventory"]
    assert fresh["inventory"] == frozen and len(frozen) == 69
    check_sash_commands(fresh)


def check_sash_commands(fresh):
    frozen = fresh["inventory"]
    kernels = fresh["kernel_generation"]
    assert kernels["generated_constraint_kernels"] and kernels["kernel_count"] == 77
    assert len(kernels["parameters"]) == 23
    assert fresh["result"]["cpu_constraint_fallback_allowed"] is False
    assert fresh["result"]["passed"] and fresh["result"]["proof_bytes_equal"]
    assert len(fresh["result"]["results"]) == 2
    assert {r["backend"] for r in fresh["result"]["results"]} == {"simd", "cuda"}
    for report in fresh["result"]["results"]:
        run = fresh["backends"][report["backend"]]
        rows = run["rows"]
        assert [r["tag"] for r in rows] == [f"B0L{i}" for i in range(22)] + ["head"]
        assert run["accepted"] == len(rows) and run["verify"]["exit_code"] == 0
        for r in rows:
            assert r["exit_code"] == 0
            assert r["proof_ser_bytes"] == frozen[f"proof/{r['tag']}.proof.json"]["bytes"]
            if report["backend"] == "cuda":
                stats = r["constraints"]
                assert stats["constraint_eval_gpu"]["calls"] > 0
                assert stats["constraint_eval_gpu"]["secs"] > 0
                for kind in ("constraint_eval_cpu_fallback", "constraint_eval_cpu_autofallback"):
                    assert stats[kind] == {"calls": 0, "secs": 0.0}
        assert sum(r["proof_ser_bytes"] for r in rows) == report["serialized_proof_bytes"]
        assert max(r["sampled_peak_rss_bytes"] for r in rows) == report["sampled_peak_rss_bytes"]
        assert max(r["gpu_peak_memory_mib"] for r in rows) == report["gpu_peak_memory_mib"]
        for k in ("prove_secs", "trace_secs", "verify_secs", "seconds"):
            assert math.isclose(sum(r[k] for r in rows), run["totals"][k])
        assert math.isclose(report["commands_seconds"], run["totals"]["seconds"])
        assert math.isclose(report["prove_seconds"], run["totals"]["prove_secs"])
        assert report["verify_seconds"] == run["verify"]["seconds"]


def check_evidence_pins(record):
    for name, digest in record["associated_evidence_sha256"].items():
        path = evidence_path(name)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_controls_measurements_reconcile_with_enrollments_and_individual_costs():
    controls = evidence("controls")
    grid = evidence("sash-controls")
    pins = json.loads((STUDY / "enrollment.json").read_bytes())
    check_evidence_pins(controls)
    base, both = controls["sash"], controls["sash_with_hp21"]
    repeat = controls["retained_with_hp21"]
    reports = (base, repeat, both)
    assert len({r["caller"]["context"] for r in reports}) == 3
    assert repeat["controls"] == both["controls"]
    assert repeat["readout"]["files"] == both["readout"]["files"]
    assert all(r["protocol"]["sources"] == base["protocol"]["sources"] for r in reports)
    assert all(r["llm"]["archive"]["supplied"] is (r is both) for r in reports)
    assert both["llm"]["archive"]["sha256"] == grid["proof_archive_sha256"]
    assert (
        base["llm"]["root"] == both["llm"]["root"] == evidence("zkprobe")["result"]["llm"]["root"]
    )
    for row, count in ((base, 110), (repeat, 140), (both, 140)):
        assert row["caller"]["classifiers"] == [pins["compact"], pins["laya"]]
        assert row["caller"]["probe"] == row["training_pins"]["manifest"]
        assert row["caller"]["context"] == row["classifiers"]["context"]
        assert (
            row["llm"]["verification"]["mandatory_prompt"]["policy_id"] == row["caller"]["policy"]
        )
        assert row["integrity"] and row["release"] is all(row["controls"].values())
        assert not any(row[k] for k in ("serving_enforced", "hiding", "hardware_claim"))
        assert sum(row["negative_counts"].values()) == count
        check_control_costs(row, grid)


def check_control_costs(row, grid):
    measured = row["positive"]
    sizes = {
        "sash": grid["backends"]["cuda"]["totals"]["proof_ser_bytes"],
        "probe": row["probe"]["prove"]["bytes"],
        "compact": row["classifiers"]["compact"]["proof"]["bytes"],
        "laya": row["classifiers"]["laya"]["verification"]["proof"]["bytes"],
    }
    if row["readout"] is not None:
        sizes["hp21"] = row["readout"]["cases"]["dense"]["proof_bytes"]
    stages = measured["stages"]
    assert sizes == {name: v["proof_bytes"] for name, v in stages.items()}
    check_control_workers(row, stages)
    assert sum(sizes.values()) == measured["proof_bytes"]
    assert measured["incremental_bytes"] == measured["proof_bytes"] - sizes["sash"]
    assert (
        max(r["peak_rss_bytes"] for r in stages.values())
        == measured["largest_verify_child_rss_bytes"]
    )
    seconds = sum(r["verify_seconds"] for r in stages.values())
    assert math.isclose(measured["verification_seconds"], seconds)
    assert math.isclose(
        measured["incremental_verify_seconds"], seconds - stages["sash"]["verify_seconds"]
    )
    assert math.isclose(
        measured["positive_seconds_sum"],
        seconds + measured["admission_seconds"] + measured["recheck_and_join_seconds"],
    )


def check_control_workers(row, stages):
    """Reconcile the timing table with worker reports, including cold starts."""
    first, repeat = row["llm"]["timings"]
    assert (first["name"], repeat["name"]) == ("honest-0", "honest-1")
    assert stages["sash"]["verify_seconds"] == first["seconds"]
    assert stages["sash"]["peak_rss_bytes"] == first["peak_child_rss_bytes"]
    compact = row["classifiers"]["compact"]
    encoder = row["classifiers"]["laya"]
    for name, worker in [
        ("probe", row["probe"]["verify"]),
        ("compact", compact["verification"]),
        ("laya", encoder["verification"]["cost"]),
    ]:
        assert worker["exit_code"] == 0
        assert stages[name]["rss"] == "child"
        assert stages[name]["peak_rss_bytes"] == worker["max_rss_bytes"]
        assert stages[name]["verify_seconds"] == worker["elapsed_seconds"]
    if "hp21" in stages:
        group = row["readout"]["verification"]
        assert group["exit_code"] == 0 and group["failure"] is None
        assert stages["hp21"]["rss"] == "sampled group"
        assert stages["hp21"]["peak_rss_bytes"] == group["sampled_process_group_peak_rss_bytes"]
        assert stages["hp21"]["verify_seconds"] == group["seconds"]
    provers = (row["probe"]["prove"], compact["prover"], encoder["prover"]["cost"])
    assert all(r["exit_code"] == 0 for r in provers)
    assert math.isclose(
        row["positive"]["local_prove_child_seconds_sum"],
        sum(r["elapsed_seconds"] for r in provers),
    )


def test_pause_shape_enrollment_preserves_model_and_records_the_failed_bound():
    shapes = evidence("sash-pause-shapes")
    failed = evidence("sash-pause-refusal")
    prep = evidence("sash-pause-preparation")
    assert not failed["passed"] and failed["failed_layer_index"] == 4
    assert not failed["full_proofs_produced"]
    assert prep["case_sha256"] == failed["case_sha256"] == shapes["previous_case_sha256"]
    assert shapes["case_sha256"] != failed["case_sha256"]
    for field in ("model", "source", "boundary_sha256", "calibration_sha256"):
        assert shapes[field] == prep[field]
    for name in ("preparation", "refusal"):
        path = evidence_path(f"sash-pause-{name}")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == shapes[f"{name}_sha256"]
    root = RESEARCH / "evidence/companion-archive"
    for name in ("pause-plan.txt", "pause-shapes.json", "pause-enrollments.json"):
        actual = hashlib.sha256((root / name).read_bytes()).hexdigest()
        assert actual == shapes["sources"][f"research/probes/sash/{name}"]
    assert shapes["same_model_roots"] == shapes["same_weight_hashes"] == 23
    assert shapes["weight_only_matches"] == shapes["compared_segments"] == 23
    old = (root / "response-plan.txt").read_text().splitlines()
    new = (root / "pause-plan.txt").read_text().splitlines()
    assert len(old) == len(new) == 23
    for layer, change in shapes["plan_differences"].items():
        fields = old[int(layer)].split()
        index = fields.index(change["option"]) + 1
        assert change["after"] == change["before"] + 1 == int(fields[index]) + 1
        fields[index] = str(change["after"])
        old[int(layer)] = " ".join(fields)
    assert old == new
    assert len(shapes["plan_differences"]) == 9
    profile = json.loads((root / "pause-shapes.json").read_bytes())
    original = json.loads((root / "response-case.json").read_bytes())
    updates = {tag: sorted(p["changes"]) for tag, p in profile.items() if p["changes"]}
    assert updates == shapes["shape_differences"]
    assert sum("pre_root" in fields for fields in updates.values()) == 9
    fixture = json.loads((root / "pause.json").read_bytes())
    for key in ("prompt", "prompt_ids", "response", "answer_ids"):
        original[key] = fixture[key]
    for row in original["expected_roots"]:
        row.update(profile[row["tag"]]["changes"])
    raw = (json.dumps(original, sort_keys=True, indent=2) + "\n").encode()
    assert hashlib.sha256(raw).hexdigest() == shapes["case_sha256"]
    fits = json.loads((root / "pause-enrollments.json").read_bytes())
    assert fits == shapes["probe_enrollments"]
    base = json.loads((RESEARCH / "evidence/companion-archive/enrollments.json").read_bytes())
    for width, prior in base.items():
        assert prior["probe"] == fits[width]["probe"]
        assert all(prior[x] != fits[width][x] for x in ("plan", "manifest", "result"))


def test_signed_instruction_is_bound_to_the_new_proof_grid():
    record = evidence("sash-pause-verification")
    source = evidence("sash-pause-preparation")
    actual = evidence("sash-pause-pair")
    shapes = evidence("sash-pause-shapes")
    assert actual["matched_numeric_or_id_files"] == 1893 and actual["matched_segments"] == 23
    assert (
        actual["shapes_sha256"]
        == hashlib.sha256(evidence_path("sash-pause-shapes").read_bytes()).hexdigest()
    )
    assert (
        actual["staged"]["research/probes/sash/response-plan.txt"]
        == shapes["sources"]["research/probes/sash/pause-plan.txt"]
    )
    original = evidence("sash-controls")
    for item in (record, evidence("controls-allocation")):
        check_evidence_pins(item)
    check_sash_commands(actual)
    assert record["case_sha256"] == actual["case_sha256"] == shapes["case_sha256"]
    assert actual["boundary"]["sha256"] == source["boundary_sha256"]
    assert actual["case_sha256"] != original["case_sha256"]
    assert original["identical_to_reference"] and not actual["identical_to_reference"]
    assert actual["reference_inventory_sha256"] == original["reference_inventory_sha256"]
    assert actual["inventory"].keys() == original["inventory"].keys()
    for path in actual["inventory"]:
        if path.endswith(".proof.json"):
            assert actual["inventory"][path]["sha256"] != original["inventory"][path]["sha256"]
    fixture = RESEARCH / "evidence/companion-archive/pause.json"
    assert hashlib.sha256(fixture.read_bytes()).hexdigest() == record["fixture_sha256"]
    case = json.loads(fixture.read_bytes())
    passed, replay = record["verified"], record["replay"]
    assert (
        passed["mandatory_slices"]
        == replay["mandatory_slices"]
        == [[0, case["prefix"]], [case["stride"], case["reminder"]]]
    )
    worker = passed["worker_summary"]
    assert worker["passed"] and worker["shape_root_source"] == "compiled-enrollment"
    assert worker["weights_present"] is worker["witness_present"] is False
    inputs = passed["worker"]["inputs"]
    assert set(inputs) == {
        "check_response.py",
        "expected.json",
        "proof-inventory.json",
        "proofs.tar.gz",
        "verify_response.py",
        "zk-prover",
    }
    for name in ("check_response.py", "verify_response.py"):
        assert inputs[name] == passed["protocol"]["source_files"][f"research/probes/sash/{name}"]
    assert inputs["expected.json"] == passed["worker"]["expected_sha256"]
    assert inputs["zk-prover"] == passed["result"]["verifier_sha256"]
    assert inputs["proofs.tar.gz"] == actual["proof_archive_sha256"]
    assert inputs["proof-inventory.json"] == actual["raw_sha256"]["cuda-0-inventory.json"]
    assert passed["result"]["response"] == case["response"]
    assert passed["result"]["mandatory_prompt"]["present"]
    assert passed["result"]["mandatory_prompt"]["reminders"] == 1
    assert passed["result"]["passed"] and passed["verification"]["exit_code"] == 0
    assert [r["name"] for r in passed["cases"] if r["accepted"]] == ["honest-0", "honest-1"]
    assert sum(not row["accepted"] for row in passed["cases"]) == 38
    assert len({r["root"] for r in passed["honest"]}) == 1
    assert passed["honest"][0]["root"] != evidence("zkprobe")["result"]["llm"]["root"]
    for row in passed["honest"]:
        assert row["links_passed"] == 22 and len(row["proofs"]) == 23
        assert all(p["accepts"] for p in row["proofs"])
    for authorization in passed["authorizations"] + replay["authorizations"]:
        assert authorization["enrollment_sha256"] == record["signed_case_sha256"]
        assert (
            authorization["not_before"] <= authorization["checked_at"] < authorization["expires_at"]
        )
    assert replay["source_case_sha256"] == original["case_sha256"]
    assert not replay["accepted"] and replay["verification"]["exit_code"] != 0
    assert replay["reason"] == "mandatory prompt mismatch"


def test_campaign_seconds_count_unsuccessful_allocations():
    totals = evidence("controls-allocation")
    auth = RESEARCH / "AUTHORITY.json"
    assert totals["authority_sha256"] == hashlib.sha256(auth.read_bytes()).hexdigest()
    rule = json.loads(auth.read_bytes())["autonomous_execution"]["zkprobe_196"]
    assert totals["cap_usd"] == totals["incremental_usd"] == rule["max_cost_minor"] == 0
    limits = rule["cluster"]
    assert totals["cap_seconds"] == limits["max_total_allocated_seconds"]
    assert totals["max_concurrent"] == limits["concurrent_jobs"] == 1
    assert totals["gpus_per_job"] == limits["gpus_per_job"] == 1
    assert totals["automatic_retries"] == limits["automatic_retries"] == 0
    assert len(totals["jobs"]) == 14
    assert sum(r["state"] == "FAILED" for r in totals["jobs"]) == 5
    spent = failed = 0
    for run in totals["jobs"]:
        assert run["state"] in {"COMPLETED", "FAILED"}
        assert 0 < run["allocated_seconds"] <= run["limit_seconds"] <= limits["max_seconds_per_job"]
        assert run["cpus"] <= limits["max_cpus"]
        assert run["memory_gib"] <= limits["max_host_memory_gib"]
        if run["source"] in ("sash-controls", "sash-pause-pair", "sash-pause-refusal"):
            allocation = evidence(run["source"])["allocation"]
            assert allocation["prior_seconds"] == spent
            assert allocation["seconds"] == run["allocated_seconds"]
        spent += run["allocated_seconds"]
        if run["state"] == "FAILED":
            failed += run["allocated_seconds"]
    assert 0 < failed == totals["failed_seconds"]
    assert spent == totals["allocated_seconds"] <= totals["cap_seconds"]


def test_joined_instruction_and_probe_are_the_independently_enrolled_case():
    signed = evidence("sash-pause-verification")
    shapes = evidence("sash-pause-shapes")
    grid = evidence("sash-pause-pair")
    combined = evidence("controls-pause")
    check_evidence_pins(combined)
    baseline = evidence("controls")["sash"]
    row = combined["controls"]
    check_control_costs(row, grid)
    caller = row["caller"]
    assert row["protocol"]["pause"] and row["protocol"]["supplied_grid"]
    assert caller["hp21"] is row["readout"] is None
    assert row["caller"]["classifiers"] == baseline["caller"]["classifiers"]
    assert caller["model"] == baseline["caller"]["model"]
    for field in ("policy", "context", "roster", "probe", "case_sha256", "pair_sha256"):
        assert caller[field] != baseline["caller"][field]
    assert caller["policy"] == signed["verified"]["result"]["mandatory_prompt"]["policy_id"]
    assert caller["signed_sha256"] == signed["signed_policy_sha256"]
    assert row["llm"]["verification"] == signed["verified"]["result"]
    assert caller["case_sha256"] == row["capture"]["case_sha256"] == shapes["case_sha256"]
    assert (
        row["capture"]["inference_sha256"]
        == grid["boundary"]["sha256"]
        == shapes["boundary_sha256"]
    )
    assert row["llm"]["archive"]["sha256"] == grid["proof_archive_sha256"]
    assert row["llm"]["root"] == signed["verified"]["honest"][0]["root"]
    assert row["training_pins"] == shapes["probe_enrollments"]["2048"]
    assert row["training_pins"]["probe"] == baseline["training_pins"]["probe"]
    assert row["training_pins"]["manifest"] == caller["probe"]
    assert row["classifiers"]["context"] == caller["context"]
    thresholds = evidence("screening-reproduction")["enrollment"]["thresholds"]
    compact = row["classifiers"]["compact"]
    laya = row["classifiers"]["laya"]["verification"]["result"]
    assert row["controls"] == {
        "sash": 1,
        "prompt": 1,
        "probe": int(row["probe"]["score"] < 378),
        "compact": int(compact["score"] < thresholds["compact"]),
        "laya": int(laya["score"] < thresholds["laya"]),
    }
    assert row["integrity"] and row["release"] is all(row["controls"].values())
    assert not any(
        row[k] for k in ("serving_enforced", "pre_release_timing", "hiding", "hardware_claim")
    )
    assert row["negative_counts"] == {"sash": 38, "probe": 20, "classifiers": 27, "join": 25}
    for key, reasons in row["negatives"].items():
        assert len(reasons) == row["negative_counts"][key]
