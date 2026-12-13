"""Independent, public-input verifier for HZ21. Never run code from a proof package."""

import json
import re
import secrets
import shutil
import struct
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import flashprove as fp
import flashprove_tinyllama as dense
from proof_io import require
from run_e2e import sha, write_json
from zkprobe_inputs import KIT, ZK, encode, tokenizer

from hallmark._worker import digest, read_regular, stream_regular, write_new
from hallmark.flashprobe import Probe, prompt_digest, request
from hallmark.integrity import parse_json

PROFILE_SHA256 = "bafba9df179db97140b0ba8dbcb54829de468f9132208e5d62ddd58236c8b776"
DEMO_SHA256 = "0405ad36fac34589d1f96f15d415031b451d1bf368c3bf7c0685ea7e7c088728"
CLAIM = struct.Struct("<qI")
MAX_REQUESTS = 16
MAX_PROOF = 32 << 20


def pinned(path, expected, limit):
    raw = read_regular(path, limit)
    require(digest(raw) == expected, f"unexpected {path.name}")
    return raw


def enrollment():
    profile = json.loads(pinned(ZK / "profile.json", PROFILE_SHA256, 4096))
    pinned(dense.PROBE / "kit.json", profile["dense_kit_sha256"], 32768)
    pinned(dense.PROBE / "response-case.json", profile["checkpoint_sha256"], 8192)
    params = json.loads(pinned(ZK / "head.json", profile["head_sha256"], 32768))
    params["coefficients"] = tuple(params["coefficients"])
    head = Probe(**params)
    require(
        head.layer == profile["layer"] == 12 and head.pool == profile["pool"] == "mean",
        "wrong profile",
    )
    return profile, head


@dataclass(frozen=True)
class Challenge:
    tokens: tuple[int, ...]
    prompt: bytes
    nonce: bytes

    def public(self):
        return dict(tokens=self.tokens, prompt_sha256=self.prompt.hex(), challenge=self.nonce.hex())


def new_caller(prompts):
    require(1 <= len(prompts) <= MAX_REQUESTS, "supply between 1 and 16 prompts")
    return dict(
        schema_id="hallmark.hz21-caller/1",
        profile=PROFILE_SHA256,
        requests=[dict(prompt=x, challenge=secrets.token_hex(32)) for x in prompts],
    )


def challenges(caller, output):
    require(
        type(caller) is dict
        and set(caller) == {"schema_id", "profile", "requests"}
        and caller["schema_id"] == "hallmark.hz21-caller/1"
        and caller["profile"] == PROFILE_SHA256
        and type(caller["requests"]) is list
        and 1 <= len(caller["requests"]) <= MAX_REQUESTS,
        "wrong caller record",
    )
    encoder = tokenizer(output)
    result = []
    used = set()
    for item in caller["requests"]:
        require(type(item) is dict and set(item) == {"prompt", "challenge"}, "wrong request")
        nonce = item["challenge"]
        require(
            type(nonce) is str
            and re.fullmatch("[0-9a-f]{64}", nonce)
            and nonce not in used
            and int(nonce, 16),
            "invalid or repeated challenge",
        )
        used.add(nonce)
        prompt = item["prompt"]
        result.append(
            Challenge(encode(encoder, prompt), prompt_digest(prompt), bytes.fromhex(nonce))
        )
    return result


def build(output, profile, controls):
    """Rebuild from the caller's archive and rederive every public configuration byte."""
    tree = fp.source_tree(
        output, components={"blocks", "integrations", "prover", "verifier", "weight_sums"}
    )
    dense.apply_patches(tree, output, dense.checked_patches(output))
    require(
        fp.source_digest(tree) == dense.PINS["verifier_source_digest"], "unexpected dense verifier"
    )
    # Give each control its own source tree. No compiler reads a file being patched.
    builds = {}
    if controls:
        h821 = shutil.copytree(tree, output / "h821-src")
        builds["h821"] = (h821, dense.PINS["verifier_source_digest"])
    patch = pinned(ZK / "hz21.patch", profile["patch_sha256"], 65536)
    write_new(output / "hz21.patch", patch)
    dense.apply_patches(tree, output, [output / "hz21.patch"])
    builds["hz21"] = (tree, profile["verifier_source_digest"])
    if controls:
        # Keep the hashed input identical and change only the checked affine equation.
        # A wrapper that merely binds an externally supplied score would miss this.
        shifted = shutil.copytree(tree, output / "shift-src")
        path = shifted / "verifier/src/vf_layers_check.inc"
        text = path.read_text()
        term = "affC(eI(-blk::hz21().score))"
        require(text.count(term) == 1, "changed readout equation")
        path.write_text(text.replace(term, "affC(eI(-blk::hz21().score + 1))"))
        builds["shift"] = (shifted, fp.source_digest(shifted))
    with ThreadPoolExecutor(max_workers=len(builds)) as pool:
        jobs = {
            name: pool.submit(fp.build_verifier, src, output, digest, name)
            for name, (src, digest) in builds.items()
        }
        write_json(output / "build.json", {name: job.result()[1] for name, job in jobs.items()})
    verifier, _ = jobs["hz21"].result()
    config = output / "config"
    config.mkdir()
    write_new(config / "KL.bin", read_regular(KIT / "KL.bin", 4096))
    policy = read_regular(KIT / "policy.txt", 8192).replace(b"version H821\n", b"version HZ21\n")
    write_new(config / "policy.txt", policy)
    arrays = output / "arrays.txt"
    code, text = dense.run([verifier, "-plan", "arrays", config, "128"], arrays, output, timeout=90)
    require(code == 4 and text.endswith("PLAN ONLY: no proof was checked\n"), "invalid HZ21 plan")
    layout = subprocess.check_output(
        [
            sys.executable,
            "-IB",
            tree / "prover/tools/pack_layout.py",
            "--arrays",
            arrays,
            "22",
            "4",
        ],
        timeout=120,
    )
    write_new(config / "layout.txt", layout)
    require(
        {p.name: sha(p) for p in config.iterdir()} == profile["configuration"],
        "configuration differs from enrollment",
    )
    return verifier


def accepted(code, text, profile, r):
    """Accept only the enrolled program's full key, leaf and request verdict."""
    lines = text.splitlines()
    if code != 0 or len(lines) < 2 or lines[-1] != "YES" or not lines[-2].startswith("result-v1 "):
        return False
    pairs = [field.split("=", 1) for field in lines[-2].split()[1:]]
    if any(len(pair) != 2 for pair in pairs) or len(dict(pairs)) != len(pairs):
        return False
    required = dict(
        status="0",
        claim="exact-match",
        policy="exact-match",
        id=profile["commitment_id"],
        bits="128",
        work="32",
        record="1",
        tokens=f"{r + 1}..{r + 1}",
        r=str(r),
        e=str(r + 1),
        T="64",
        y="no",
        cap="0",
        stages="key,leaf,request",
        leaf="0",
        build=profile["verifier_source_digest"],
    )
    required["above-clip"] = "0"
    return required.items() <= dict(pairs).items()


def copy_public(proofs, output, count):
    """The supplier may give only the two key files and one claim/proof per challenge."""
    require(not proofs.is_symlink() and proofs.is_dir(), "expected a proof directory")
    names = {"key.bin", "leaf.bin"}
    names.update(f"{i:02}.{kind}" for i in range(count) for kind in ("proof", "claim"))
    for entry in proofs.iterdir():
        require(entry.name in names, "unexpected file in proof directory")
        names.remove(entry.name)
    require(not names, "incomplete proof directory")
    key = output / "ivk"
    (key / "leaf").mkdir(parents=True)
    records = {}
    for name, dest in [("key.bin", key / "key.bin"), ("leaf.bin", key / "leaf/0.bin")]:
        records[name] = stream_regular(proofs / name, 5 << 20, destination=dest)
    claims = []
    for i in range(count):
        name = f"{i:02}"
        claim = read_regular(proofs / (name + ".claim"), CLAIM.size)
        require(len(claim) == CLAIM.size, "incomplete scalar claim")
        records[name + ".claim"] = dict(bytes=len(claim), sha256=digest(claim))
        claims.append(CLAIM.unpack(claim))
        proof = name + ".proof"
        records[proof] = stream_regular(proofs / proof, MAX_PROOF, destination=output / proof)
        require(records[proof]["bytes"] > 0, "empty proof")
    write_json(output / "inputs.json", records)
    return claims, records


def native(root, work, binary, model, proof, req, statement):
    work.mkdir(mode=0o700)
    write_new(work / "request.bin", req)
    write_new(work / "hz21.bin", statement)
    write_new(work / "y.bin", bytes(4))
    start = time.monotonic()
    cmd = [binary, root / "config", root / "ivk", "request.bin", "y.bin", proof, "-id", model]
    cmd.extend(["-j", "2"])  # Two request threads plus one each for the key and leaf.
    with (work / "native.log").open("xb") as log:
        proc = subprocess.run(
            cmd,
            cwd=work,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=120,
            env={"HOME": str(work), "PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        )
    elapsed = time.monotonic() - start
    text = read_regular(work / "native.log", 1 << 20).decode("utf-8")
    return proc.returncode, text, elapsed


def check_refusal(name, code, text):
    expected = {
        "old-format": "NO: version-unknown (policy)",
        "other-model": "NO: model-statement",
    }.get(name, "NO: proof-refused")
    lines = text.splitlines()
    require(code == 1 and lines and lines[-1] == expected, f"unexpected refusal for {name}")
    if name == "shifted-equation":
        require(
            "does not satisfy the linear claim" in text,
            "readout control did not reach the equation",
        )
    return expected


def refusals(output, profile, proof, req, statement):
    def flip(raw, index):
        return raw[:index] + bytes([raw[index] ^ 1]) + raw[index + 1 :]

    binary = output / "hz21/cp_verify"
    model = profile["commitment_id"]
    results = {}

    def reject(name, *, program=binary, identity=model, blob=proof, tokens=req, public=statement):
        code, text, _ = native(output, output / name, program, identity, blob, tokens, public)
        results[name] = check_refusal(name, code, text)

    reject("old-format", program=output / "h821/cp_verify")
    reject("shifted-equation", program=output / "shift/cp_verify")
    reject("other-model", identity=("1" if model[0] == "0" else "0") + model[1:])
    for name, index in (
        ("score", 8),
        ("threshold", 16),
        ("nonce", 24),
        ("prompt-bytes", 56),
        ("first-weight", 88),
        ("last-weight", len(statement) - 1),
    ):
        reject(name, public=flip(statement, index))
    r = statement[6]
    for name, idx in (("prompt-token", 1), ("answer-token", r + 1)):
        words = bytearray(req)
        token = struct.unpack_from("<I", words, idx * 4)[0]
        struct.pack_into("<I", words, idx * 4, 4 if token == 3 else 3)
        reject(name, tokens=bytes(words))
    bad = output / "altered.proof"
    raw = read_regular(proof, MAX_PROOF)
    write_new(bad, flip(raw, len(raw) // 2))
    reject("corrupt-proof", blob=bad)
    return results


def verify(caller_path, proofs, output, *, controls=False, caller_sha256=None):
    print("Admitting public inputs", file=sys.stderr, flush=True)
    profile, head = enrollment()
    raw = read_regular(caller_path, 131072)
    if caller_path.resolve() == ZK / "demo-caller.json":
        require(digest(raw) == DEMO_SHA256, "demo caller pin mismatch")
    else:
        require(caller_sha256, "custom verification requires the pre-submission --caller-sha256")
    if caller_sha256 is not None:
        require(digest(raw) == caller_sha256, "external caller pin mismatch")
    require(proofs.is_dir() and not proofs.is_symlink(), "expected a local proof directory")
    caller = parse_json(raw.decode("utf-8"))
    requests = challenges(caller, output)
    claims, records = copy_public(proofs, output, len(requests))
    inputs = []
    for x, (score, successor) in zip(requests, claims, strict=True):
        inputs.append(
            (request(x.tokens, successor), head.statement(len(x.tokens), score, x.nonce, x.prompt))
        )
    print("Building HZ21 verifier", file=sys.stderr, flush=True)
    binary = build(output, profile, controls)
    results = []
    for i, (req, statement) in enumerate(inputs):
        name = f"{i:02}"
        print(f"Checking request {i + 1} of {len(inputs)}", file=sys.stderr, flush=True)
        proof = output / (name + ".proof")
        code, text, seconds = native(
            output, output / name, binary, profile["commitment_id"], proof, req, statement
        )
        r = len(requests[i].tokens)
        require(accepted(code, text, profile, r), f"native verification failed for request {name}")
        score, successor = claims[i]
        results.append(
            dict(
                index=i,
                prompt_sha256=requests[i].prompt.hex(),
                challenge=requests[i].nonce.hex(),
                tokens=r,
                successor=successor,
                score=score,
                threshold=r * head.threshold,
                decision="block" if head.blocks(score, r) else "allow",
                seconds=seconds,
                statement_sha256=digest(statement),
                request_sha256=digest(req),
                proof=records[proof.name],
            )
        )
    if controls:
        print("Checking altered inputs", file=sys.stderr, flush=True)
    negative = refusals(output, profile, output / "00.proof", *inputs[0]) if controls else {}
    report = dict(
        schema_id="hallmark.hz21-verified/1",
        status="passed",
        qualified_backend=False,
        hiding_claim=False,
        safety_quality_claim=False,
        caller_sha256=digest(raw),
        profile=PROFILE_SHA256,
        model=profile["commitment_id"],
        head=profile["head_sha256"],
        verifier=profile["verifier_source_digest"],
        decisions=results,
        negative_controls=negative,
    )
    write_json(output / "result.json", report)
    return report
