"""Public HLY1 caller, commitment, proof and separate CPU verifier."""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import composed_input
import flashprove as fp
from probe_circuit import summary
from run_e2e import sha
from run_llm_e2e import fetch, require
from verify_llm import bounded

from hallmark._worker import digest, invoke, json_new, read_regular, stream_regular, write_new
from hallmark.ai_rd import NATIVE, LayaReadout, ScreeningInput
from hallmark.integrity import parse_json
from hallmark.openings import TranscriptOpening
from hallmark.policy import RequestExpectation
from hallmark.wire import H

MAX_PROOF = 512 << 20
PROFILE = fp.PROBE / "laya"
raw_model = read_regular(PROFILE / "model.json", 16384)
require(
    digest(raw_model) == "d87bb90908a0296cc428a91bb6f8dbafdfb82a26547eae1037c19a2f43da9685",
    "changed HLY1 enrollment",
)
MODEL = json.loads(raw_model)
PROGRAM = (
    *(
        PROFILE / name
        for name in (
            "model.json",
            "commit.cpp",
            "engine.cpp",
            "proof.h",
            "integer.h",
            "products.h",
            "export.py",
        )
    ),
    fp.PROBE / "source.json",
    fp.ROOT / "src/hallmark/ai_rd.py",
)


def program():
    return H("program", ["HLY1", {p.name: sha(p) for p in PROGRAM}])


def readout(training=None, coefficients=NATIVE, threshold=1):
    return LayaReadout(
        schema_id="hallmark/laya-readout/1",
        program=program(),
        commitment=bytes.fromhex(MODEL["table"]["commitment"]),
        tokenizer=bytes.fromhex(MODEL["files"]["tokenizer/tokenizer.json"]["sha256"]),
        training=training,
        coefficients=coefficients,
        threshold=threshold,
    )


def encoder(path):
    from tokenizers import Tokenizer

    raw = read_regular(path, 4 << 20)
    pin = MODEL["files"]["tokenizer/tokenizer.json"]
    require(len(raw) == pin["bytes"] and digest(raw) == pin["sha256"], "unexpected tokenizer")
    tokenizer = Tokenizer.from_str(raw.decode())
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return lambda text: tokenizer.encode(text, add_special_tokens=False).ids


def fixture():
    """A fixed, replayable public decision for remote proving and offline verification."""
    case = composed_input.case()
    pair = ScreeningInput(
        schema_id="hallmark/screening-input/1",
        opening=TranscriptOpening(
            schema_id="hallmark/transcript-opening/1",
            system_ref=bytes(32),
            prompt=case["prompt"],
            response=case["response"],
            salt=H("input-salt", ["HLY1", "fixture"]),
        ),
        calls=(),
    )
    native = readout()
    expected = RequestExpectation(
        schema_id="hallmark/request-expectation/1",
        audience="hly1-fixture",
        nonce=H("context", ["HLY1", "nonce"]),
        interaction_id=H("context", ["HLY1", "fixture"]),
        model=composed_input.model_identity(case),
        policy=H("policy", ["HLY1", native.identity()]),
        continuity=None,
    )
    return pair, expected, native


def decision(raw, native):
    """Require the exact signed result, including a non-Boolean bit and the strict comparison."""
    output = parse_json(raw.decode())
    fields = {"allow", "score", "logits", "tokens", "seconds", "request"}
    require(type(output) is dict and set(output) == fields, "unexpected verifier output")
    require(
        type(output["logits"]) is list
        and len(output["logits"]) == 2
        and all(type(n) is int and -(1 << 31) <= n < (1 << 31) for n in output["logits"])
        and type(output["tokens"]) is int
        and 8 <= output["tokens"] <= 128
        and type(output["seconds"]) in (int, float)
        and 0 <= output["seconds"] <= 120
        and type(output["request"]) is str
        and re.fullmatch("[0-9a-f]{64}", output["request"])
        and type(output["score"]) is int
        and -(1 << 55) <= output["score"] < 1 << 55
        and type(output["allow"]) is int
        and output["allow"] == int(output["score"] < native.threshold),
        "invalid HLY1 result",
    )
    if native.training is None:
        require(output["score"] == output["logits"][1] - output["logits"][0], "native score")
    return output


def worker(engine, folder, request, native, *, proof=None, reason=None):
    """Fresh sandbox with one public table. No exporter, network or prover state in verify."""
    folder.mkdir()
    mode = "verify" if proof is not None else "prove"
    table = engine / "table.bin"
    write_new(folder / "caller", request)
    if proof is not None:
        write_new(folder / "proof", proof)
    cost = invoke(
        engine / mode,
        folder,
        [mode, str(table), "caller", "proof"],
        seconds=120,
        max_file=MAX_PROOF,
        cpu_seconds=240,
        read_paths=(table,),
    )
    raw = read_regular(folder / "stdout.txt", 4096)
    if reason is not None:
        require(
            mode == "verify"
            and cost["exit_code"] == 1
            and not raw
            and read_regular(folder / "stderr.txt", 65536) == f"HLY1 refused: {reason}\n".encode(),
            f"unexpected refusal for {folder.name}",
        )
        return {"reason": reason, **summary(cost)}
    require(cost["exit_code"] == 0, f"worker failed: {folder}")
    response = decision(raw, native)
    require(2138 + response["tokens"] * 4 == len(request), "token count mismatch")
    return dict(result=response, cost=summary(cost), proof=cost["files"]["proof"])


def proof_pair(engine, folder, request, native, supplied=None):
    folder.mkdir()
    info = {}
    if supplied is None:
        info["prover"] = worker(engine, folder / "prove", request, native)
        supplied = folder / "prove/proof"
    raw = read_regular(supplied, MAX_PROOF)
    checked = worker(engine, folder / "verify", request, native, proof=raw)
    require(checked["proof"]["sha256"] == digest(raw), "unverified file")
    if "prover" in info:
        result = info["prover"]["result"]
        require(
            all(v == result[k] for k, v in checked["result"].items() if k != "seconds")
            and info["prover"]["proof"] == checked["proof"],
            "disagreeing workers",
        )
    return raw, dict(verification=checked, **info)


def flip(raw, where):
    value = bytearray(raw)
    value[where] ^= 1
    return bytes(value)


def rejections(engine, folder, request, native, proof):
    folder.mkdir()
    errors = {}

    def reject(name, req, data, why):
        errors[name] = worker(engine, folder / name, req, native, proof=data, reason=why)

    for name, pos, why in [
        ("commitment", 4, "wrong enrollment"),
        ("context", 36, "different request"),
        ("threshold", 68, "different request"),
        ("coefficient", 76, "different request"),
        ("marker", 2130, "sequence markers"),
        ("token", -8, "different request"),
    ]:
        reject(name, flip(request, pos), proof, why)
    for name, pos, why in [
        ("version", 0, "version"),
        ("request", 4, "different request"),
        ("logit", 36, "different decision"),
        ("score", 44, "different decision"),
        ("label", 52, "different decision"),
        ("first-product", 56, "matrix equation"),
        ("middle-product", len(proof) // 2, "matrix equation"),
        ("last-product", -8, "matrix equation"),
    ]:
        reject(name, request, flip(proof, pos), why)
    reject("truncated", request, proof[:-1], "proof length")
    reject("appended", request, proof + b"\x00", "file size")
    return errors


def assets(folder, source=None, *, tokenizer_only=False):
    for name, pin in MODEL["files"].items():
        if tokenizer_only and name != "tokenizer/tokenizer.json":
            continue
        dest = folder / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if source is not None:
            checked = stream_regular(source / name, pin["bytes"], destination=dest)
            require(checked == pin, "unrecognized Laya file")
        else:
            url = f"https://huggingface.co/{MODEL['model']}/resolve/{MODEL['revision']}/{name}"
            fetch(url, dest, pin["sha256"], pin["bytes"])
    return encoder(folder / "tokenizer/tokenizer.json")


def setup(out, model):
    """Build against a fresh unmodified upstream tree and independently enroll the public table."""
    out.mkdir()
    tree = fp.source_tree(out)
    require(fp.source_digest(tree) == fp.PIN["verifier_source_digest"], "different upstream")
    env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "HOME") if k in os.environ}
    uv = shutil.which("uv")
    require(uv, "uv required")
    steps = {}
    for step, command in [
        ("build", [sys.executable, "-I", PROFILE / "build.py", tree, ".", uv]),
        (
            "export",
            [
                out / "venv/bin/python",
                "-I",
                PROFILE / "export.py",
                model / "model.safetensors",
                "table.bin",
            ],
        ),
    ]:
        bounded(command, out / step, env, 900, cwd=out)
        steps[step] = json.loads((out / step / "cost.json").read_bytes())
    table = out / "table.bin"
    pin = MODEL["table"]
    require(
        table.stat().st_size == pin["bytes"] and sha(table) == pin["sha256"], "different export"
    )
    work = out / "enroll"
    work.mkdir()
    cost = invoke(
        out / "commit", work, [str(table)], seconds=120, cpu_seconds=240, read_paths=(table,)
    )
    expected = f"{pin['configuration']} {pin['commitment']}\n".encode()
    require(
        cost["exit_code"] == 0 and read_regular(work / "stdout.txt", 512) == expected,
        "different FlashProve index",
    )
    return dict(
        steps,
        table=pin,
        commitment=summary(cost),
        binaries={name: sha(out / name) for name in ("prove", "verify", "commit")},
    )


def context(out, model=None):
    before = program()
    tokenize = assets(out / "model", model)
    engine = out / "engine"
    config = setup(engine, out / "model")
    require(before == program(), "program drift")
    return engine, tokenize, config


def run(out, model=None, supplied=None):
    before = program()
    engine, tokenize, config = context(out, model)
    pair, expected, native = fixture()
    request = native.request(pair, expected, tokenize)
    proof, info = proof_pair(engine, out / "decision", request, native, supplied)
    rejected = rejections(engine, out / "negative", request, native, proof)
    require(before == program(), "program drift")
    result = dict(
        schema_id="hallmark/hly1-verified/1",
        passed=True,
        qualified_backend=False,
        hiding=False,
        gpu_cost_usd=0,
        source=fp.PIN["revision"],
        program=before.hex(),
        model=MODEL,
        setup=config,
        readout=native.identity().hex(),
        context=pair.context(expected).hex(),
        request_sha256=digest(request),
        controls=rejected,
        **info,
    )
    json_new(out / "result.json", result)
    return result


def stage(out, model=None):
    """Stage only code, locks, enrollment and the public caller request."""
    import stage_flashprove_slurm as slurm

    rel = slurm.FLASH
    with tempfile.TemporaryDirectory(dir=out) as name:
        tokenize = assets(Path(name), model, tokenizer_only=True)
        pair, expected, native = fixture()
        request = native.request(pair, expected, tokenize)
    files = [
        Path("Makefile"),
        rel / "source.json",
        rel / "slurm/prepare.py",
        rel / "slurm/cuda13-linux.lock",
        rel / "tinyllama/requirements/scales-linux-x86_64.txt",
        *(p.relative_to(fp.ROOT) for p in PROGRAM if p.parent == PROFILE),
        rel / "laya/build.py",
        rel / "laya/run.sh",
    ]
    return slurm.stage(out, files, request=request)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--proof", type=Path)
    group.add_argument("--stage", action="store_true")
    args = parser.parse_args()
    base = fp.ROOT / "runs"
    base.mkdir(exist_ok=True)
    tag = "stage" if args.stage else "check"
    out = Path(tempfile.mkdtemp(prefix=f"laya-{tag}-", dir=base))
    print("Outputs:", out, flush=True)
    if args.stage:
        print("Manifest SHA-256", stage(out, args.model))
    else:
        result = run(out, args.model, args.proof)
        print(json.dumps(result["verification"], indent=2))
        print("Rejections", len(result["controls"]))


if __name__ == "__main__":
    main()
