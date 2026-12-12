"""Rebuild HP21 on CPU and verify both public cases and their negative controls."""

import argparse
import json
import re
import shutil
import struct
import tempfile
import time
from pathlib import Path

import flashprove as fp
import flashprove_tinyllama as dense
import flashprove_tinyllama_proof as base
from run_e2e import sha, write_json
from run_llm_e2e import require

from hallmark._worker import digest, read_regular, stream_regular, write_new

PROBE = fp.PROBE / "readout"
PROFILE_SHA256 = "1348dbd4181cdab1b5fa818a787386c24d1e9120eddba3820a8866216199d58e"
profile_bytes = read_regular(PROBE / "profile.json", 16384)
require(digest(profile_bytes) == PROFILE_SHA256, "changed HP21 enrollment")
PROFILE = json.loads(profile_bytes)
CASES = ("small", "dense")


def validate_claim(case, score, allow, identity):
    """Require the profile pinned to the executable independently of the proof package."""
    require(case in CASES, "unenrolled HP21 case")
    expected = PROFILE[case]
    require(
        type(score) is int
        and type(allow) is int
        and score == expected["score"]
        and allow == expected["allow"] == int(score < PROFILE["threshold"])
        and identity == expected["commitment_id"]
        and re.fullmatch("[0-9a-f]{64}", identity),
        "unenrolled HP21 decision",
    )


def public_case(case, source, out):
    """Only copy bounded files. This is the entire input to the native verifier."""
    for name in base.PUBLIC:
        to = out / name
        to.parent.mkdir(exist_ok=True, parents=True)
        stream_regular(source / name, 32 << 20, destination=to)
    pins = PROFILE[case]
    for name, value in pins["configuration"].items():
        require(sha(out / "config" / name) == value, "wrong HP21 configuration")
    request = read_regular(out / "example.req", 264)
    require(digest(request) == pins["request_sha256"], "wrong request")
    if case == "dense":
        require(request == base.request_bytes() and base.CASE["answer_ids"][-1] == 2, "wrong EOS")
    require(
        read_regular(out / "example.y", 4) == struct.pack("<I", pins["next_token"]),
        "wrong output token",
    )
    return {name: sha(out / name) for name in base.PUBLIC}


def accepted(case, code, stdout):
    """The exit status, YES, build and exact native statement must all agree."""
    lines = stdout.strip().splitlines()
    if code != 0 or len(lines) < 2 or lines[-1] != "YES" or not lines[-2].startswith("result-v1 "):
        return False
    pairs = [p.split("=", 1) for p in lines[-2].split()[1:]]
    if any(len(p) != 2 for p in pairs) or len(dict(pairs)) != len(pairs):
        return False
    fields = dict(pairs)
    pins = PROFILE[case]
    expected = dict(
        status="0",
        claim="exact-match",
        policy="exact-match",
        id=pins["commitment_id"],
        bits="128",
        work="32",
        record="1",
        tokens="16..63" if case == "small" else "25..32",
        r=str(pins["token"]),
        e=str(pins["end"]),
        T="64",
        y="yes" if case == "small" else "no",
        stages="key,leaf,request",
        build=PROFILE["verifier_source_digest"],
    )
    return expected.items() <= fields.items()


def build(out):
    tree = fp.source_tree(out)
    dense.apply_patches(tree, out, dense.checked_patches(out))
    control, b0 = fp.build_verifier(tree, out, dense.PINS["verifier_source_digest"], "base")
    patch = read_regular(PROBE / "hp21.patch", 65536)
    require(digest(patch) == PROFILE["patch_sha256"], "changed HP21 patch")
    write_new(out / "hp21.patch", patch)
    dense.apply_patches(tree, out, [out / "hp21.patch"])
    check, b1 = fp.build_verifier(tree, out, PROFILE["verifier_source_digest"], "hp21")
    # Keep the transcript and table selector unchanged. Shift only the verifier's last equation.
    path = tree / "verifier/src/vf_layers_check.inc"
    text = path.read_text()
    term = "affC(eI(-blk::readout_score(d)))"
    require(text.count(term) == 1, "readout equation not found")
    path.write_text(text.replace(term, "affC(eI(1 - blk::readout_score(d)))"))
    wrong, b2 = fp.build_verifier(tree, out, fp.source_digest(tree), "wrong-score")
    path.write_text(text)
    require(fp.source_digest(tree) == PROFILE["verifier_source_digest"], "control source leaked")
    name = "accepted-proof"
    code, last = fp.direct(
        check, tree / "examples" / name, fp.PIN["examples"][name]["commitment_id"], out / "h821.log"
    )
    require(code == 1 and last == "NO: version-unknown (policy)", "HP21 accepted H821")
    return (check, control, wrong), dict(checked=b1, base=b0, wrong_score=b2, h821_refusal=last)


def verify(case, builds, work):
    verifier, control, wrong = builds
    pins = PROFILE[case]
    identity = pins["commitment_id"]
    held = work / "public"
    start = time.monotonic()
    log = work / "honest.log"
    code, last = fp.direct(verifier, held, identity, log)
    elapsed = time.monotonic() - start
    require(
        accepted(case, code, log.read_text().split("--- stderr ---")[0]), f"HP21 {case}: {last}"
    )
    rejected = {}

    def refuse(label, binary, folder, requested, reason):
        code, last = fp.direct(binary, folder, requested, work / f"{label}.log")
        require(code == 1 and last == reason, f"unexpected {label} result: {code} {last}")
        rejected[label] = last

    refuse("base-verifier", control, held, identity, "NO: version-unknown (policy)")
    refuse("wrong-equation", wrong, held, identity, "NO: proof-refused")
    for name, (file, change, other) in base.altered_copies(identity).items():
        copy = work / name
        shutil.copytree(held, copy)
        if file:
            change(copy / file)
        reason = base.REFUSALS[name]
        if case == "small" and name == "token-file":
            reason = "NO: reply-differs"
        refuse(name, verifier, copy, other or identity, reason)
    for name in ["score", "allow"]:
        claim = {k: pins[k] for k in ("score", "allow")}
        claim[name] ^= 1
        try:
            validate_claim(case, **claim, identity=identity)
        except ValueError:
            rejected[name] = "unenrolled HP21 decision"
        else:
            raise ValueError(f"{name} accepted")
    return dict(
        seconds=elapsed,
        score=pins["score"],
        allow=pins["allow"],
        proof_bytes=(held / "example.proof").stat().st_size,
        rejected=rejected,
    )


def run(folder, out):
    before = {name: sha(PROBE / name) for name in ("profile.json", "hp21.patch")}
    require(before["profile.json"] == PROFILE_SHA256, "profile drift")
    files = {}
    for case in CASES:
        pins = PROFILE[case]
        validate_claim(case, pins["score"], pins["allow"], pins["commitment_id"])
        files[case] = public_case(case, folder / f"{case}-proof/public", out / case / "public")
    binaries, builds = build(out)
    results = {case: verify(case, binaries, out / case) for case in CASES}
    require(all(sha(PROBE / name) == h for name, h in before.items()), "profile drift")
    record = dict(
        schema_id="hallmark/flashprove-readout-check/1",
        passed=True,
        qualified_backend=False,
        hiding=False,
        gpu_cost_usd=0,
        builds=builds,
        files=files,
        profile=PROFILE,
        pins=before,
        cases=results,
    )
    write_json(out / "result.json", record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", required=True, type=Path)
    (fp.ROOT / "runs").mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="flashprove-readout-", dir=fp.ROOT / "runs"))
    print(f"Outputs: {out}", flush=True)
    print(json.dumps(run(parser.parse_args().cases.resolve(), out)["cases"], indent=2))


if __name__ == "__main__":
    main()
