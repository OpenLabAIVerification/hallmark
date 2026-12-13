"""One caller, full proof-only checks and negative controls for decisions 0107 and 0110."""

import argparse
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import composed_input
import flashprove_composed
import flashprove_readout as hp
import probe_audit as audit
import probe_circuit as air
import prove_screening as screening
import reference_files
import run_zkprobe as zk
import sash_pause
import verify_llm
from run_e2e import sha
from run_llm_e2e import require

from hallmark._worker import (
    digest,
    json_new,
    read_regular,
    sandbox_profile,
    stream_regular,
    write_new,
)
from hallmark.ai_rd import ScreeningInput, ToolCall
from hallmark.controls import CheckedControl, ControlRoster
from hallmark.errors import HallmarkError
from hallmark.integrity import parse_json
from hallmark.mandatory_prompt import SignedMandatoryPrompt
from hallmark.wire import H
from hallmark.zkprobe import evaluate_probe, probe_statement

ROOT = zk.ROOT
STUDY = screening.data.STUDY


PAUSE_PINS = sash_pause.FIXTURE.with_name("pause-enrollments.json")


def pause_policy(caller):
    """The caller is local. No key, case or probe enrollment comes from the proving job."""
    authority = parse_json(read_regular(caller / "caller.json", 1024).decode())
    raw, _, enrollment, body = sash_pause.enrollment(authority["start"])
    signed = read_regular(caller / "case.cbor", 16384)
    key = bytes.fromhex(authority["case_key"])
    verify_llm.parameter_authority(
        signed,
        key,
        case_sha256=enrollment.case_sha256,
        verifier=enrollment.verifier,
        stage="controls",
    )
    policy = dict(
        prompt_policy=caller / "policy.cbor",
        prompt_key=authority["prompt_key"],
        prompt_id=body.identity().hex(),
        case_key_sha256=digest(key),
        enrollment_sha256=digest(signed),
    )
    verify_llm.prompt_authority(
        read_regular(policy["prompt_policy"], 16384),
        bytes.fromhex(policy["prompt_key"]),
        policy["prompt_id"],
        json.loads(raw),
    )
    return raw, enrollment, policy


def verify_pause(out, caller, results, policy):
    out.mkdir()
    sash_pause.verify(out, caller, results)
    (verified,) = (out / "runs").glob("llm-verify-*")
    root, llm = zk.inference_facts(verified, policy["prompt_id"])
    auth = llm["verification"]["parameter_authority"]
    require(
        auth["kind"] == "ed25519"
        and auth["enrollment_sha256"] == policy["enrollment_sha256"]
        and auth["trusted_key_sha256"] == policy["case_key_sha256"],
        "changed pause caller",
    )
    # Account for the exact archive used by the fresh verifier, independent of the France grid.
    worker = verified / "verification"
    roster = worker / "proof-inventory.json"
    members = parse_json(read_regular(roster, 1 << 20).decode())
    archive = worker / "proofs.tar.gz"
    require(reference_files.check_archive(archive, members) == 69, "incomplete pause grid")
    llm["proof_json_bytes"] = sum(
        row["bytes"] for k, row in members.items() if k.endswith(".proof.json")
    )
    llm["archive"] = dict(sha256=sha(archive), inventory_sha256=sha(roster), supplied=True)
    return root, llm


def sources(paused=False):
    paths = [
        Path(__file__),
        Path(zk.__file__),
        Path(hp.__file__),
        Path(screening.__file__),
        STUDY / "protocol.json",
        screening.PINS,
        hp.PROBE / "hp21.patch",
        hp.PROBE / "profile.json",
        ROOT / "research/AUTHORITY.json",
    ]
    if paused:
        paths += [
            Path(sash_pause.__file__),
            Path(sash_pause.staging.__file__),
            sash_pause.FIXTURE,
            sash_pause.SHAPES,
            sash_pause.PLAN,
            PAUSE_PINS,
        ]
    return (
        zk.pin_sources()
        | flashprove_composed.source_inventory()
        | {str(p.relative_to(ROOT)): sha(p) for p in paths}
    )


def fresh_archive(inputs, supplied):
    """Substitute only an independently matching 69-file grid. Compression can differ."""
    inventory = json.loads(read_regular(inputs / "proof-inventory.json", 1 << 20))
    path = inputs / "proofs.tar.gz"
    if supplied is not None:
        path.rename(inputs / "reference.tar.gz")
        stream_regular(supplied, 512 << 20, destination=path)
        require(reference_files.check_archive(path, inventory) == 69, "unrecognized grid")
    return dict(
        sha256=sha(path),
        inventory_sha256=sha(inputs / "proof-inventory.json"),
        supplied=supplied is not None,
    )


def hp_identity():
    return H(
        "program",
        [
            "hallmark/hp21-dense/1",
            bytes.fromhex(hp.PROFILE_SHA256),
            bytes.fromhex(composed_input.CASE_SHA256),
        ],
    )


def hp_tokens(raw, case):
    ids = case["prompt_ids"] + case["answer_ids"]
    require(
        raw == hp.base.request_bytes()
        and len(raw) == 264
        and list(struct.unpack_from(f"<{len(ids)}I", raw)) == ids
        and struct.unpack_from("<II", raw, 256) == (len(case["prompt_ids"]) - 1, len(ids) - 1)
        and ids[-1] == 2,
        "HP21 token window mismatch",
    )


def verify_hp21(out, cases, case):
    """Keep the original negative suite. Time a fresh dense acceptance with RSS separately."""
    out.mkdir()
    record = hp.run(cases, out)
    require(
        record["passed"] is True
        and all(len(record["cases"][name]["rejected"]) == 12 for name in hp.CASES),
        "incomplete HP21 checks",
    )
    public = out / "dense/public"
    hp_tokens(read_regular(public / "example.req", 264), case)
    proof_only = out / "fresh"
    proof_only.mkdir()
    held = hp.public_case("dense", public, proof_only)
    require(held == record["files"]["dense"], "HP21 files changed")
    binary = out / "hp21/cp_verify"
    require(sha(binary) == record["builds"]["checked"]["sha256"], "HP21 verifier changed")
    identity = hp.PROFILE["dense"]["commitment_id"]
    # cp_verify forks separate key, leaf and request checks. Bound the group together.
    policy = proof_only / "sandbox.sb"
    write_new(policy, (sandbox_profile(binary, proof_only) + "\n(allow process-fork)\n").encode())
    logs = proof_only / "verification"
    verify_llm.bounded(
        [
            "/usr/bin/sandbox-exec",
            "-f",
            policy,
            binary,
            "config",
            "ivk",
            "example.req",
            "example.y",
            "example.proof",
            "-id",
            identity,
        ],
        logs,
        {"PATH": "/usr/bin:/bin", "TMPDIR": str(proof_only), "LANG": "C"},
        300,
        cwd=proof_only,
    )
    cost = json.loads(read_regular(logs / "cost.json", 4096))
    text = read_regular(logs / "output.log", 65536).decode()
    require(
        hp.accepted("dense", cost["exit_code"], text)
        and all(sha(proof_only / k) == v for k, v in held.items()),
        "fresh HP21 verification failed",
    )
    row = record["cases"]["dense"]
    hp.validate_claim("dense", row["score"], row["allow"], identity)
    return record | dict(verification=cost)


def admission(roster, pair, expected, raw, case, now):
    # The case was enrolled before accepting prover files. Bind both opened roles.
    pair = pair._validated()
    expected = expected._validated()
    require(
        pair.opening.prompt == case["prompt"]
        and pair.opening.response == case["response"]
        and pair.opening.system_ref == bytes(32)
        and expected.model == composed_input.model_identity(case),
        "LLM/classifier request mismatch",
    )
    return roster.admit(
        pair,
        expected,
        signed=raw,
        tokenizer=verify_llm.tokenizer_pin(case),
        tokens=case["prompt_ids"],
        now=now,
    )


def control_results(llm, statement, classifications, readout, *, enrollment=None):
    """Consume only successful native calls from this process."""
    v = llm["verification"]
    signed = v["mandatory_prompt"]
    require(v["passed"] is True and signed["present"] is True, "missing mandatory prompt")
    tags = classifications["classifiers"]
    b = bytes.fromhex(classifications["context"])
    results = (
        CheckedControl("sash", air.model_id(enrollment), 1, root=bytes.fromhex(llm["root"])),
        CheckedControl("prompt", bytes.fromhex(signed["policy_id"]), 1),
        CheckedControl(
            "probe",
            bytes(statement["manifest"]),
            statement["allow"],
            bytes(statement["beta"]),
            bytes(statement["root"]),
        ),
        CheckedControl("compact", bytes.fromhex(tags[0]), classifications["compact"]["allow"], b),
        CheckedControl(
            "laya",
            bytes.fromhex(tags[1]),
            classifications["laya"]["verification"]["result"]["allow"],
            b,
        ),
    )
    if readout is not None:
        results += (CheckedControl("hp21", hp_identity(), readout["cases"]["dense"]["allow"]),)
    return results


def verdict(roster, results, beta):
    bits = roster.join(results, beta)
    return dict(
        integrity=True,
        controls=bits,
        release=all(bits.values()),
        serving_enforced=False,
        pre_release_timing=False,
    )


def join_rejections(roster, pair, expected, raw, case, results, beta):
    errors = {}

    def refuse(label, fn, *args):
        try:
            fn(*args)
        except HallmarkError as exc:
            errors[label] = exc.code
        except ValueError as exc:
            require(
                str(exc) in {"LLM/classifier request mismatch", "HP21 token window mismatch"},
                "unanticipated rejection",
            )
            errors[label] = str(exc)
        else:
            raise ValueError(f"{label} accepted")

    now = int(time.time())

    def replay(p=pair, exp=expected, signed=raw, tokens=case, at=now, policy=roster):
        other = admission(policy, p, exp, signed, tokens, at)
        verdict(policy, results, other)

    for name, p, exp in screening.altered_requests(pair, expected):
        refuse(name, replay, p, exp)
    tool = pair.model_copy(update={"calls": (ToolCall(name="list", arguments="{}"),)})
    refuse("unproved-call", replay, tool)
    signed = SignedMandatoryPrompt.decode(raw)
    refuse("expired", replay, pair, expected, raw, case, signed.body.expires_at)
    changed = signed.model_copy(update={"signature": screening.laya.flip(signed.signature, 0)})
    refuse("signature", replay, pair, expected, changed.encode())
    other = roster.model_copy(update={"prompt_key": screening.laya.flip(roster.prompt_key, 0)})
    refuse(
        "key",
        replay,
        pair,
        expected.model_copy(update={"policy": other.identity()}),
        raw,
        case,
        now,
        other,
    )
    ids = case["prompt_ids"]
    for name, index in [("stripped-prefix", 0), ("stripped-reminder", signed.body.stride)]:
        changed = case | dict(prompt_ids=ids[:index] + ids[index + 1 :])
        refuse(name, replay, pair, expected, raw, changed)
    for i, r in enumerate(results):
        refuse("missing-" + r.kind, verdict, roster, results[:i] + results[i + 1 :], beta)
        swapped = replace(r, enrollment=results[(i + 1) % len(results)].enrollment)
        refuse(
            "swapped-" + r.kind, verdict, roster, (*results[:i], swapped, *results[i + 1 :]), beta
        )
    refuse("wrong-order", verdict, roster, tuple(reversed(results)), beta)
    wrong = replace(results[2], root=screening.laya.flip(results[2].root, 0))
    refuse("residual-edge", verdict, roster, (*results[:2], wrong, *results[3:]), beta)
    if roster.hp21 is not None:
        for index, name in [(0, "prompt"), (len(ids) * 4, "answer"), (256, "start"), (260, "end")]:
            refuse(
                "hp21-" + name, hp_tokens, screening.laya.flip(hp.base.request_bytes(), index), case
            )
    return errors


def costs(llm, probe, classifiers, hp21, admission_seconds, finish_seconds):
    """One positive verification per fact, excluding setup, negatives and redundant checks."""
    compact, laya = classifiers["compact"], classifiers["laya"]
    stages = {
        "sash": (
            llm["proof_json_bytes"],
            llm["timings"][0]["seconds"],
            llm["timings"][0]["peak_child_rss_bytes"],
        )
    }
    for name, length, verified in [
        ("probe", probe["prove"]["bytes"], probe["verify"]),
        ("compact", compact["proof"]["bytes"], compact["verification"]),
        ("laya", laya["verification"]["proof"]["bytes"], laya["verification"]["cost"]),
    ]:
        stages[name] = (length, verified["elapsed_seconds"], verified["max_rss_bytes"])
    if hp21 is not None:
        cost = hp21["verification"]
        stages["hp21"] = (
            hp21["cases"]["dense"]["proof_bytes"],
            cost["seconds"],
            cost["sampled_process_group_peak_rss_bytes"],
        )
    proof = sum(row[0] for row in stages.values())
    verify = sum(row[1] for row in stages.values())
    return dict(
        stages={
            name: dict(
                proof_bytes=s,
                verify_seconds=t,
                peak_rss_bytes=m,
                rss="sampled group" if name == "hp21" else "child",
            )
            for name, (s, t, m) in stages.items()
        },
        proof_bytes=proof,
        verification_seconds=verify,
        incremental_bytes=proof - stages["sash"][0],
        incremental_verify_seconds=verify - stages["sash"][1],
        admission_seconds=admission_seconds,
        recheck_and_join_seconds=finish_seconds,
        positive_seconds_sum=verify + admission_seconds + finish_seconds,
        largest_verify_child_rss_bytes=max(row[2] for row in stages.values()),
        local_prove_child_seconds_sum=probe["prove"]["elapsed_seconds"]
        + compact["prover"]["elapsed_seconds"]
        + laya["prover"]["cost"]["elapsed_seconds"],
    )


def run(out, *, inputs_cache=None, model=None, heads=None, hp21=None, grid=None, pause=None):
    if pause is not None:
        require(grid is None and hp21 is None, "pause cannot use France or HP21 inputs")
        require(all(p is not None for p in pause), "set SASH_CALLER and SASH_RESULTS")
    start = time.monotonic()
    require(
        (platform.system(), platform.machine()) == ("Darwin", "arm64"), "requires Apple Silicon"
    )
    require(
        sys.version_info[:3] == (3, 12, 12)
        and subprocess.check_output(["uv", "--version"], text=True, timeout=10).split()[:2]
        == ["uv", "0.9.18"],
        "requires Python 3.12.12 and uv 0.9.18",
    )
    require(shutil.disk_usage(out).free >= 24 << 30, "requires 24 GiB free")
    pins = sources(pause is not None)
    protocol = dict(
        schema_id="hallmark/controls-plan/1",
        sources=pins,
        sash_release=zk.MANIFEST if pause is None else None,
        host=platform.platform(),
        python=platform.python_version(),
        rust=verify_llm.TOOLCHAIN,
        threads=4,
        max_seconds=7200,
        cost_usd=0,
        cached_heads=heads is not None,
        require_hp21=hp21 is not None,
        supplied_grid=grid is not None or pause is not None,
        pause=pause is not None,
    )
    json_new(out / "protocol.json", protocol)
    inputs = out / "inputs"
    if pause is None:
        caller_case = enrollment = None
        case = composed_input.case()
        pin_file = air.PROBE / "enrollments.json"
    else:
        caller_case, enrollment, policy = pause_policy(pause[0])
        case = json.loads(caller_case)
        pin_file = PAUSE_PINS
    size = zk.assets(inputs, inputs_cache, reference=pause is None)
    if pause is None:
        archive = fresh_archive(inputs, grid)
    print("Rebuilding enrolled classifiers and probe", flush=True)
    screen, setup = screening.prepare(out / "screening", model, heads)
    records, extraction = zk.capture(out / "extraction", inputs, caller_case=caller_case)
    raw = read_regular(records / "inference.u16", 131072)
    capture = json.loads(read_regular(records / "capture.json", 1 << 20))
    require(capture["inference_sha256"] == digest(raw), "changed residual input")
    binary = air.build(inputs / "source.tar.gz", out / "engine")
    exe_sha = sha(binary)
    enrollments = json.loads(read_regular(pin_file, 8192))
    fits, _, _, _ = audit.fit_all(binary, out, records, pins=enrollments, enrollment=enrollment)
    manifest, weights, training = fits[2048]
    if pause is None:
        policy = zk.schedule(out, case)
    compact, encoder = screen.identities()
    roster = ControlRoster(
        schema_id="hallmark/controls/1",
        model=composed_input.model_identity(case),
        sash=air.model_id(enrollment),
        prompt_key=bytes.fromhex(policy["prompt_key"]),
        prompt=bytes.fromhex(policy["prompt_id"]),
        probe=bytes.fromhex(enrollments["2048"]["manifest"]),
        compact=compact,
        laya=encoder,
        hp21=hp_identity() if hp21 is not None else None,
    )
    expected, opening = composed_input.request(roster)
    if pause is not None:
        # Same enrolled model and freshly generated salt, distinct public transcript.
        opening = opening.model_copy(
            update={"prompt": case["prompt"], "response": case["response"]}
        )
    pair = ScreeningInput(schema_id="hallmark/screening-input/1", opening=opening, calls=())
    for name, artifact in [("roster", roster), ("expected", expected), ("pair", pair)]:
        write_new(out / (name + ".cbor"), artifact.encode())
    before = time.monotonic()
    signed = read_regular(policy["prompt_policy"], 16384)
    beta = admission(roster, pair, expected, signed, case, int(time.time()))
    admission_seconds = time.monotonic() - before
    caller = dict(
        roster=roster.identity().hex(),
        context=beta.hex(),
        policy=roster.prompt.hex(),
        signed_sha256=digest(signed),
        expected_sha256=digest(expected.encode()),
        pair_sha256=digest(pair.encode()),
        case_sha256=capture["case_sha256"],
        model=roster.model.hex(),
        probe=roster.probe.hex(),
        classifiers=[compact.hex(), encoder.hex()],
        hp21=hp.PROFILE_SHA256 if hp21 else None,
    )
    json_new(out / "caller.json", caller)
    print("Checking the signed schedule and 23 linked inference proofs", flush=True)
    if pause is None:
        root, llm = zk.verify_inference(inputs, policy)
        llm["proof_json_bytes"] = size
        llm["archive"] = archive
    else:
        root, llm = verify_pause(out / "pause", *pause, policy)
    v = llm["verification"]
    require(
        v["response"] == opening.response
        and v["proofs"] == 23
        and v["residual_links"] == 22
        and v["mandatory_prompt"]["trusted_key_sha256"] == digest(roster.prompt_key)
        and v["mandatory_prompt"]["reminders"] == 1,
        "wrong inference facts",
    )
    readout = None
    if hp21 is not None:
        print("Checking HP21 readout and matching the complete token window", flush=True)
        readout = verify_hp21(out / "readout", hp21, case)
    n = len(case["prompt_ids"])
    score, allow = evaluate_probe(manifest, weights, raw, n)
    statement = probe_statement(
        manifest,
        weights,
        enrolled=roster.probe,
        model_id=roster.sash,
        beta=beta,
        root=root,
        active=n,
        score=score,
        allow=allow,
    )
    print("Proving the residual readout and both paired decisions", flush=True)
    data, probe = air.proof_pair(binary, out / "probe", statement, raw)
    classifiers, proofs = screen.prove(out / "classifiers", pair, expected)
    results = control_results(llm, statement, classifiers, readout, enrollment=enrollment)
    before = time.monotonic()
    require(
        beta
        == admission(
            roster,
            pair,
            expected,
            read_regular(policy["prompt_policy"], 16384),
            case,
            int(time.time()),
        ),
        "caller changed",
    )
    decision = verdict(roster, results, beta)
    finish_seconds = time.monotonic() - before
    positive = costs(llm, probe, classifiers, readout, admission_seconds, finish_seconds)
    json_new(out / "positive.json", dict(decision=decision, costs=positive))
    print("Checking substitutions, mutations and cross-request replay", flush=True)
    negatives = dict(
        probe=air.rejection_suite(binary, out / "negative-probe", statement, raw, data),
        classifiers=screening.rejections(out / "negative-screen", screen, pair, expected, proofs),
        join=join_rejections(roster, pair, expected, signed, case, results, beta),
    )
    counts = dict(
        sash=sum(v[key] for key in v if key.endswith("_mutations_rejected")),
        **{k: len(rows) for k, rows in negatives.items()},
    )
    if readout is not None:
        counts["hp21"] = sum(len(r["rejected"]) for r in readout["cases"].values())
    require(
        counts["sash"] == 38
        and counts["probe"] == 20
        and counts["classifiers"] == 27
        and counts["join"] == (31 if hp21 else 25),
        "incomplete negative suite",
    )
    require(
        pins == sources(pause is not None)
        and sha(binary) == exe_sha
        and time.monotonic() - start < 7200,
        "controls run changed or timed out",
    )
    require(
        verdict(
            roster,
            results,
            admission(
                roster,
                pair,
                expected,
                read_regular(policy["prompt_policy"], 16384),
                case,
                int(time.time()),
            ),
        )
        == decision,
        "final decision changed",
    )
    if pause is not None:
        require(
            pause_policy(pause[0]) == (caller_case, enrollment, policy),
            "pause authorization changed",
        )
    report = dict(
        schema_id="hallmark/controls-result/1",
        **decision,
        caller=caller,
        protocol=protocol,
        qualified_backend=False,
        hiding=False,
        hardware_claim=False,
        seconds=time.monotonic() - start,
        negative_counts=counts,
        negatives=negatives,
        preparation=setup,
        positive=positive,
        llm=llm,
        readout=readout,
        probe=probe,
        probe_executable_sha256=exe_sha,
        extraction=extraction,
        capture={k: v for k, v in capture.items() if k != "records"},
        training_pins=training["pins"],
        classifiers=classifiers,
    )
    json_new(out / "result.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pause", action="store_true", help="use the independent signed training instruction"
    )
    args = parser.parse_args()
    (ROOT / "runs").mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(dir=ROOT / "runs", prefix="controls-"))
    print("Outputs:", out, flush=True)

    def option(key):
        value = os.getenv(key)
        return Path(value).resolve() if value else None

    try:
        report = run(
            out,
            inputs_cache=option("ZKPROBE_INPUTS"),
            model=option("LAYA_MODEL"),
            heads=option("AI_RD_RUN"),
            hp21=option("FLASHPROVE_READOUT_CASES"),
            grid=option("SASH_GRID"),
            pause=(option("SASH_CALLER"), option("SASH_RESULTS")) if args.pause else None,
        )
    except BaseException as exc:
        json_new(out / "failure.json", dict(type=type(exc).__name__))
        raise
    print(
        json.dumps(
            {
                k: report[k]
                for k in ("integrity", "controls", "release", "negative_counts", "positive")
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
