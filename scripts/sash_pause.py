"""Independently enrolled pause instruction and SASH shapes (0109, 0111)."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import composed_input
import stage_sash_slurm as staging
import verify_llm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from run_llm_e2e import require

from hallmark._worker import digest, json_new, read_regular, stream_regular, write_new
from hallmark.integrity import parse_json
from hallmark.llm_enrollment import LlmEnrollment, sign_llm_enrollment
from hallmark.mandatory_prompt import MandatoryPromptPolicy, sign_mandatory_prompt

ROOT = staging.ROOT
CASE = str(staging.SASH / "response-case.json")
FIXTURE = ROOT / staging.SASH / "pause.json"
SHAPES = FIXTURE.with_name("pause-shapes.json")
PLAN = FIXTURE.with_name("pause-plan.txt")
PIN = "2d81b8b2a04a178898e1ebcaa61b91e77b9ddd20bc12c110febdfb17adda9b3a"
SHAPES_PIN = "23abd760faca930124b4af8c17cced347bf9ee15f562d06db4bf213171863940"
PLAN_PIN = "101c37b633baa8fbf400dcf6147cb7c9b36f164f22cbae2fa14df82973a16e7e"
CASE_PIN = "370d9704f36bf9c7d7ee4c2b47dd815e50f29c8b85a96f2e51626a9c491956e2"


def shape_profile():
    plan = read_regular(PLAN, 4096)
    encoded = read_regular(SHAPES, 1 << 16)
    require(
        digest(plan) == PLAN_PIN and digest(encoded) == SHAPES_PIN, "changed instruction shapes"
    )
    return plan, parse_json(encoded.decode())


def expected_roots(original, shapes):
    require(len(original) == 23 and {r["tag"] for r in original} == shapes.keys(), "shape roster")
    result = []
    for row in original:
        shape = shapes[row["tag"]]
        changes = shape["changes"]
        allowed = {"log_table", "master_table_bits", "shape_key", "pre_root"}
        require(changes.keys() <= allowed, "changed model or calibration")
        updated = row | changes
        require(shape["params"]["log_table"] == updated["log_table"], "changed table bounds")
        result.append(updated)
    return result


def enrollment(start):
    fixture = read_regular(FIXTURE, 4096)
    require(digest(fixture) == PIN, "changed instruction fixture")
    f = parse_json(fixture.decode())
    case = composed_input.case() | {
        k: f[k] for k in ("prompt", "prompt_ids", "response", "answer_ids")
    }
    _, shapes = shape_profile()
    case["expected_roots"] = expected_roots(case["expected_roots"], shapes)
    raw = (json.dumps(case, sort_keys=True, indent=2) + "\n").encode()
    require(digest(raw) == CASE_PIN, "wrong instruction case")
    pins = verify_llm.source_inventory() | {CASE: digest(raw)}
    times = dict(not_before=start, expires_at=start + 6 * 3600)
    parameters = LlmEnrollment(
        schema_id="hallmark/llm-enrollment/1",
        case_sha256=bytes.fromhex(pins[CASE]),
        verifier=verify_llm.verifier_identity(pins),
        **times,
    )
    policy = MandatoryPromptPolicy(
        schema_id="hallmark/mandatory-prompt/1",
        tokenizer=verify_llm.tokenizer_pin(case),
        alignment="absolute-input",
        prefix=tuple(f["prefix"]),
        reminder=tuple(f["reminder"]),
        stride=f["stride"],
        **times,
    )
    return raw, pins, parameters, policy


def authorize(folder):
    start = int(time.time())
    raw, _, parameters, policy = enrollment(start)
    keys = [Ed25519PrivateKey.generate() for _ in range(2)]
    write_new(folder / "case.cbor", sign_llm_enrollment(parameters, keys[0]).encode())
    signed = sign_mandatory_prompt(policy, keys[1]).encode()
    write_new(folder / "policy.cbor", signed)
    case_key, prompt_key = [k.public_key().public_bytes_raw().hex() for k in keys]
    verify_llm.prompt_authority(
        signed, bytes.fromhex(prompt_key), policy.identity().hex(), json.loads(raw)
    )
    json_new(folder / "caller.json", dict(start=start, case_key=case_key, prompt_key=prompt_key))
    return raw


def verify(out, caller, results):
    # Caller keys come only from the local preflight. The results directory supplies data only.
    require(caller.resolve() != results.resolve(), "use the independent caller directory")
    authority = parse_json(read_regular(caller / "caller.json", 1024).decode())
    raw, pins, parameters, policy = enrollment(authority["start"])
    signed = read_regular(caller / "case.cbor", 16384)
    prompt = read_regular(caller / "policy.cbor", 16384)
    key, pkey = (bytes.fromhex(authority[k]) for k in ("case_key", "prompt_key"))
    verify_llm.parameter_authority(
        signed,
        key,
        case_sha256=parameters.case_sha256,
        verifier=parameters.verifier,
        stage="preflight",
    )
    pid = policy.identity().hex()
    verify_llm.prompt_authority(prompt, pkey, pid, json.loads(raw))
    write_new(out / "case.cbor", signed)
    write_new(out / "policy.cbor", prompt)

    # Run the unchanged verifier with a separate checkout case and its signed source inventory.
    for name, pin in pins.items():
        data = raw if name == CASE else read_regular(ROOT / name, 4 << 20)
        require(digest(data) == pin, "verifier source changed")
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        write_new(target, data)
    inputs = out / "inputs"
    inputs.mkdir()
    inventory = read_regular(results / "cuda-0-inventory.json", 1 << 20)
    require(inventory == read_regular(results / "simd-0-inventory.json", 1 << 20), "grid mismatch")
    write_new(inputs / "proof-inventory.json", inventory)
    stream_regular(
        results / "cuda-0-proofs.tar.gz", 512 << 20, destination=inputs / "proofs.tar.gz"
    )
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR") if k in os.environ}
    env["PYTHONPATH"] = str(out / "src")
    subprocess.run(
        [
            sys.executable,
            "-B",
            "scripts/verify_llm.py",
            "--run",
            "inputs",
            "--enrollment",
            "case.cbor",
            "--trusted-key",
            key.hex(),
            "--prompt-policy",
            "policy.cbor",
            "--prompt-key",
            pkey.hex(),
            "--prompt-id",
            pid,
        ],
        cwd=out,
        env=env,
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stage", action="store_true")
    mode.add_argument("--verify", nargs=2, type=Path, metavar=("CALLER", "RESULTS"))
    args = parser.parse_args()
    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    if args.stage:
        calibration = os.getenv("SASH_CALIBRATION")
        require(calibration, "set SASH_CALIBRATION to the enrolled Mac attn-ranges.json")
        caller = Path(tempfile.mkdtemp(dir=runs, prefix="pause-caller-"))
        print("Local caller:", caller, flush=True)
        raw = authorize(caller)
        job = Path(tempfile.mkdtemp(dir=runs, prefix="pause-stage-"))
        pin = staging.prepare(job, None, Path(calibration), instruction=(raw, *shape_profile()))
        print("Public stage:", job)
        print("Manifest SHA-256", pin)
    else:
        out = Path(tempfile.mkdtemp(dir=runs, prefix="pause-verify-"))
        print("Outputs:", out, flush=True)
        verify(out, *args.verify)


if __name__ == "__main__":
    main()
