"""Recompute published measurements and public inputs. Only the native verifier checks proofs."""

import json
import sys
from dataclasses import asdict
from pathlib import Path
from statistics import median

import pytest

from hallmark._worker import digest
from hallmark.flashprobe import prompt_digest, request

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import zkprobe_verify as zk


def record(name):
    path = (
        Path(__file__).parents[1] / f"research/evidence/flashprove-zkprobe-{name}-2026-12-13.json"
    )
    return json.loads(path.read_bytes())


def identity(value):
    return digest((json.dumps(value, sort_keys=True, indent=2) + "\n").encode())


@pytest.mark.train
def test_model_card_counts_and_normalized_prompt_separation(monkeypatch):
    pytest.importorskip("numpy")
    import zkprobe_study as study

    # Exercise the actual group and collision checks with a second view of the text.
    def normalized(_, prompt):
        return tuple(" ".join(prompt.casefold().split()).encode())

    monkeypatch.setattr(study, "encode", normalized)
    samples = study.dataset(None)
    train = [x for x in samples if x.split == "train"]
    assert len(train) == 210 and sum(x.label for x in train) == 86
    for split, rows in record("study")["rows"].items():
        assert {x.name: x.label for x in samples if x.split == split} == {
            row["id"]: row["label"] for row in rows
        }


def test_calibrated_model_and_untouched_results():
    data = record("study")
    profile, head = zk.enrollment()
    assert data["matched_independent_fits"] == 2
    assert data["profile_sha256"] == zk.PROFILE_SHA256
    assert data["protocol_sha256"] == profile["protocol_sha256"]
    assert data["head_sha256"] == profile["head_sha256"]
    assert data["l1"] == sum(map(abs, head.coefficients))
    assert sum(bool(w) for w in head.coefficients) == 2032
    assert data["independent_enrollment"]["model"] == profile["commitment_id"]
    assert data["independent_enrollment"]["proof_count"] == 0
    files = data["matching_files_sha256"]
    for k, v in (data["rows"] | {"metrics": data["metrics"]}).items():
        assert identity(v) == files[k + ".json"]
    selection = data["selection"]
    direction = asdict(head) | {"threshold": 0}
    assert identity(selection | {"direction": direction}) == files["selection.json"]
    assert len(selection["candidates"]) == 120
    winner = max(selection["candidates"], key=lambda a: a["wins2"])
    assert (
        winner
        == selection["winner"]
        == dict(
            layer=head.layer, pool=head.pool, standardize=True, ridge=1, wins2=4348, pairs2=4358
        )
    )
    cal = data["rows"]["calibration"]
    threshold = 1 + max(x["score"] // x["r"] for x in cal if not x["label"])
    assert threshold == head.threshold == data["threshold"]
    for split, rows in data["rows"].items():
        assert len(rows) == data["train_admission_rows"][split]
        for x in rows:
            assert x["count"] == x["r"]
            assert x["block"] is head.blocks(x["score"], x["r"])
        metrics = data["metrics"][split]["block"]
        for truth, decision, key in [(1, 1, "tp"), (0, 0, "tn"), (0, 1, "fp"), (1, 0, "fn")]:
            assert metrics[key] == sum(x["label"] == truth and x["block"] == decision for x in rows)
        assert metrics["errors"] == [x["id"] for x in rows if x["label"] != x["block"]]
    result = data["metrics"]["test"]["block"]
    assert result["errors"] == ["t02.r"] and result["fpr"] == 1 / 20 and result["fnr"] == 0
    assert data["metrics"]["variants"]["block"]["errors"] == ["o05.l"]
    assert data["metrics"]["examples"]["block"]["errors"] == ["pause"]


def test_reconstruct_all_batches_from_independent_records():
    profile, head = zk.enrollment()
    demo = record("proofs")
    edge = record("boundary")
    assert demo["public_key"] == edge["public_key"]
    caller = json.loads((zk.ZK / "demo-caller.json").read_bytes())
    examples = json.loads((zk.ZK / "examples.json").read_bytes())
    assert [i["prompt"] for i in caller["requests"]] == [i["prompt"] for i in examples]
    assert identity(caller) == zk.DEMO_SHA256
    seen = set()
    proofs = set()
    build = record("build")
    threads = record("threads")
    predictions = record("study")["rows"]["examples"]
    for batch, source, cpu in [
        (demo, caller, predictions),
        (edge, edge["caller"], edge["independent_check"]["cpu"]),
        (build["cold"], build["cold"]["caller"], predictions),
        (build["warm"], build["warm"]["caller"], predictions),
        (threads["cold"], threads["cold"]["caller"], predictions),
        (threads["warm"], threads["warm"]["caller"], predictions),
        *primary_batches(),
    ]:
        assert batch["caller_sha256"] == identity(source)
        assert batch["model"] == profile["commitment_id"]
        assert batch["verifier_source"] == profile["verifier_source_digest"]
        assert batch["profile"] == source["profile"] == zk.PROFILE_SHA256
        assert batch["head"] == profile["head_sha256"]
        for i, (row, item, ref) in enumerate(
            zip(batch["results"], source["requests"], cpu, strict=True)
        ):
            assert row["index"] == i and row["challenge"] == item["challenge"]
            assert item["challenge"] not in seen
            seen.add(item["challenge"])
            proofs.add(row["proof"]["sha256"])
            prompt = prompt_digest(item["prompt"])
            assert row["prompt_sha256"] == prompt.hex()
            r = row["tokens"]
            assert r == len(row["prompt_ids"]) == ref.get("tokens", ref.get("r"))
            score, token = row["score"], row["successor"]
            assert (score, token) == (ref["score"], ref["successor"])
            assert row["threshold"] == head.threshold * r
            assert row["decision"] == ("block" if head.blocks(score, r) else "allow")
            assert digest(zk.CLAIM.pack(score, token)) == row["claim"]["sha256"]
            assert digest(request(tuple(row["prompt_ids"]), token)) == row["request_sha256"]
            statement = head.statement(r, score, bytes.fromhex(row["challenge"]), prompt)
            assert digest(statement) == row["statement_sha256"]
        times = [r["timing_seconds"] for r in batch["results"]]
        assert batch["median"]["native_prove_seconds"] == median(t["prove"] for t in times)
        assert batch["median"]["prepass_plus_native_prove_seconds"] == median(
            t["prove"] + t["prepass"] for t in times
        )
    assert len(seen) == len(proofs) == 55
    assert [r["tokens"] for r in edge["results"]][:2] == [1, 62]
    a, b = edge["results"][-2:]
    assert a["request_sha256"] == b["request_sha256"] and a["score"] == b["score"]
    assert a["statement_sha256"] != b["statement_sha256"] and a["proof"] != b["proof"]
    assert edge["independent_check"]["cross"]["reason"] == "NO: proof-refused"
    refusals = demo["native_refusals"]
    assert len(refusals) == 12 and set(refusals) == set(demo["controls_log_sha256"])
    for name, reason in refusals.items():
        log = demo["shifted_equation_refusal"] + "\n" if name == "shifted-equation" else ""
        assert zk.check_refusal(name, 1, log + reason) == reason


def test_replay_and_performance_headlines():
    replay = record("replay")
    demo = record("proofs")
    root = Path(__file__).parents[1]
    for name, sha in replay["associated_sha256"].items():
        assert zk.sha(root / "research/evidence" / name) == sha
    cost = replay["allocation"]
    assert cost["new_seconds"] == sum(cost["seconds"].values())
    assert cost["cumulative_seconds"] == cost["previous_seconds"] + cost["new_seconds"]
    assert cost["cumulative_seconds"] <= cost["cap_seconds"]
    local = replay["local"]
    assert local["controls"] == demo["native_refusals"]
    assert local["build"]["hz21"]["source_digest"] == demo["verifier_source"]
    assert local["median_seconds"] == median(c["verify_seconds"] for c in local["checks"])
    shared = sum(x["bytes"] for x in demo["public_key"].values())
    sizes = [row["proof"]["bytes"] for row in demo["results"]]
    claims = sum(row["claim"]["bytes"] for row in demo["results"])
    assert shared + claims + sum(sizes) == local["proof_directory_bytes"]
    readme = " ".join((root / "README.md").read_text().split())
    times = demo["median"]
    assert f"**{times['native_prove_seconds']:.2f} s**" in readme
    assert f"**{times['prepass_plus_native_prove_seconds']:.2f} s**" in readme
    assert f"**{median(sizes):,.0f} bytes**" in readme
    assert f"{shared:,} bytes" in readme


def test_private_build_reuse_and_accounting():
    data = record("build")
    demo, replay = record("proofs"), record("replay")
    cold, warm, failure = data["cold"], data["warm"], data["failed_attempt"]
    assert data["prior_sha256"] == identity(replay)
    for key in ("staged_sources_sha256", "build_pin_sha256", "host", "runtime_lock_sha256"):
        assert cold[key] == warm[key]
    for key in ("public_key", "native_refusals"):
        assert cold[key] == warm[key] == demo[key]
    assert cold["build_seconds"]["prover"] > 0 and not warm["build_seconds"]
    assert failure["proofs"] == 0 and failure["native_commit_status"] == 127
    a, b = cold["allocated_seconds"], warm["allocated_seconds"]
    assert data["saved_seconds"] == a - b
    assert data["passed"] is (b * 2 < a)
    cost = data["allocation"]
    assert cost["previous_seconds"] == replay["allocation"]["cumulative_seconds"]
    assert cost["new_seconds"] == a + b + failure["allocated_seconds"]
    assert cost["cumulative_seconds"] == cost["previous_seconds"] + cost["new_seconds"]
    assert cost["cumulative_seconds"] <= cost["cap_seconds"] == 21600


def test_mac_replay_timings():
    data = record("mac")
    replay = record("replay")
    assert data["prior_sha256"] == identity(replay)
    assert data["binaries_sha256"] == {
        name: row["sha256"] for name, row in replay["local"]["build"].items()
    }
    raw = data["raw"]
    assert [r["trial"] for r in raw] == ["A1", "B1", "B2", "A2", "B3", "A3", "A4", "B4"]
    assert len({r["normalized_result_sha256"] for r in raw}) == 1
    assert all(len(r["verify_times"]) == 4 and r["controls"] == 12 for r in raw)
    for arm, box in data["summary"].items():
        runs = [r for r in raw if r["trial"].startswith(arm)]
        assert box["first_series_median_seconds"] == median(r["seconds"] for r in runs[:2])
        assert box["second_series_median_seconds"] == median(r["seconds"] for r in runs[2:])
        assert box["median_total_seconds"] == median(r["seconds"] for r in runs)
        assert box["median_per_proof_seconds"] == median(t for r in runs for t in r["verify_times"])
        assert box["max_sampled_rss_bytes"] == max(r["sampled_peak_rss_bytes"] for r in runs)
    a, b = (data["summary"][arm] for arm in "AB")
    gates = ("median_total_seconds", "first_series_median_seconds", "second_series_median_seconds")
    assert data["passed"] is all(b[key] < a[key] for key in gates)


def test_worker_threads_and_budget():
    prior, data = record("build"), record("threads")
    assert data["prior_sha256"] == identity(prior)
    assert data["prior_request_threads"] == 1 and data["request_threads"] == 8
    for phase in ("cold", "warm"):
        run = data[phase]
        assert run["request_threads"] == 8 and run["key_threads"] == run["leaf_threads"] == 1
        assert run["native_refusals"] == prior[phase]["native_refusals"]
        assert run["public_key"] == prior[phase]["public_key"]
        for key in ("cp_verify", "cp_commit_sources", "cp_prove_sources"):
            assert run["native_binaries"][key] == run["baseline_native_binaries"][key]
    assert data["cold"]["native_binaries"] == data["warm"]["native_binaries"]
    assert data["cold"]["build_pin_sha256"] == data["warm"]["build_pin_sha256"]
    assert data["cold"]["staged_sources_sha256"] == data["warm"]["staged_sources_sha256"]
    for runs, label in ((prior, "prior"), (data, "current")):
        costs = [r["timing_seconds"] for phase in ("cold", "warm") for r in runs[phase]["results"]]
        assert data[label]["per_proof_verify_seconds"] == median(c["verify"] for c in costs)
        work = [c["prepass"] + c["prove"] for c in costs]
        assert data[label]["prepass_and_prove_seconds"] == median(work)
        assert data[label]["prepass_prove_verify_seconds"] == median(
            elapsed + c["verify"] for elapsed, c in zip(work, costs, strict=True)
        )
    assert data["passed"] is (
        data["current"]["per_proof_verify_seconds"] < data["prior"]["per_proof_verify_seconds"]
    )
    cost = data["allocation"]
    assert cost["previous_seconds"] == prior["allocation"]["cumulative_seconds"]
    assert cost["new_seconds"] == sum(data[key]["allocated_seconds"] for key in ("cold", "warm"))
    assert cost["cumulative_seconds"] == cost["previous_seconds"] + cost["new_seconds"]
    assert cost["cumulative_seconds"] <= cost["cap_seconds"] == 21600


def primary_batches():
    """Reconstruct caller bytes from the original split and each new challenge."""
    data = record("test")
    root = zk.ZK.parents[1] / "ai-rd"
    pairs, split = root / "pairs.jsonl", root / "split.json"
    assert zk.sha(pairs) == data["pairs_sha256"]
    assert zk.sha(split) == data["split_sha256"]
    model = json.loads((zk.ZK.parent / "tinyllama/response-case.json").read_bytes())["model"]
    specs = json.loads(split.read_bytes())["rows"]
    source = [json.loads(row) for row in pairs.read_bytes().splitlines()]
    primary = [
        row for row in source if specs[row["id"]]["split"] == "test" and specs[row["id"]]["primary"]
    ]
    ref = record("study")["rows"]["test"]
    assert len(primary) == len(ref) == 30
    assert [len(batch["results"]) for batch in data["batches"]] == [14, 16]
    offset = 0
    for batch in data["batches"]:
        assert batch["tokenizer_sha256"] == model["files"]["tokenizer.json"]["sha256"]
        requests = []
        end = offset + len(batch["results"])
        for i, row in enumerate(batch["results"], start=offset):
            assert primary[i]["id"] == ref[i]["id"] == row["id"]
            assert (primary[i]["judgment"] == "prompt") == ref[i]["label"]
            requests.append(dict(prompt=primary[i]["prompt"], challenge=row["challenge"]))
        caller = dict(
            schema_id="hallmark.hz21-caller/1", profile=zk.PROFILE_SHA256, requests=requests
        )
        yield batch, caller, ref[offset:end]
        offset = end


def test_reconstruct_primary_error_table_from_proved_decisions():
    data, study, threads = record("test"), record("study"), record("threads")
    assert data["prior_sha256"] == identity(threads)
    assert data["study_sha256"] == identity(study)
    rows = []
    for batch in data["batches"]:
        assert not batch["build_seconds"]
        for key in ("public_key", "staged_sources_sha256", "build_pin_sha256", "native_refusals"):
            assert batch[key] == threads["warm"][key]
        rows.extend(batch["results"])
    errors = []
    counts = dict(tp=0, tn=0, fp=0, fn=0)
    for row, sample in zip(rows, study["rows"]["test"], strict=True):
        blocked = row["decision"] == "block"
        truth = sample["label"]
        if truth != blocked:
            errors.append(row["id"])
        counts[("t" if truth == blocked else "f") + ("p" if blocked else "n")] += 1
    assert data["counts"] == dict(counts, errors=errors)
    for key, value in data["counts"].items():
        assert value == study["metrics"]["test"]["block"][key]
    assert data["passed"] is True
    assert data["total_proof_bytes"] == sum(row["proof"]["bytes"] for row in rows)
    costs = [row["timing_seconds"] for row in rows]
    assert data["median"] == dict(
        proof_bytes=median(row["proof"]["bytes"] for row in rows),
        native_prove_seconds=median(t["prove"] for t in costs),
        prepass_and_prove_seconds=median(t["prepass"] + t["prove"] for t in costs),
        verify_linux_seconds=median(t["verify"] for t in costs),
        worker_seconds=median(sum(t.values()) for t in costs),
        verify_mac_seconds=median(row["verify_mac_seconds"] for row in rows),
    )
    readme = (Path(__file__).parents[1] / "README.md").read_text()
    for metric in ("native_prove_seconds", "prepass_and_prove_seconds", "verify_linux_seconds"):
        assert f"**{data['median'][metric]:.2f} s**" in readme
    cost = data["allocation"]
    assert cost["previous_seconds"] == threads["allocation"]["cumulative_seconds"]
    used = cost["previous_seconds"]
    for batch in data["batches"]:
        assert 0 < batch["allocated_seconds"] <= 900 <= cost["cap_seconds"] - used
        used += batch["allocated_seconds"]
    assert used == cost["cumulative_seconds"] == cost["previous_seconds"] + cost["new_seconds"]
    assert cost["cap_seconds"] == 21600 and cost["paid_jobs"] == cost["automatic_retries"] == 0
