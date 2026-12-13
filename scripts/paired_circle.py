"""Direct Circle proof of both role-specific sets and the enrolled integer decision."""

import json
import time
from pathlib import Path

import circle_backend
from check_circle_engine import encode
from circle_circuit import Circuit, P
from probe_circuit import summary
from run_llm_e2e import require

from hallmark._worker import digest, invoke, json_new, read_regular, write_new
from hallmark.ai_rd import ROLE_BYTES
from hallmark.trigrams import BASE, OFFSET
from hallmark.wire import H

ROOT = circle_backend.ROOT
BIN = ROOT / "research/probes/circle/target/release"
MAX_FILE = 64 << 20
START = 38


def program_id():
    engine, _ = circle_backend.source_identity()
    hashes = [
        digest(p.read_bytes())
        for p in (Path(__file__), ROOT / "src/hallmark/trigrams.py", ROOT / "src/hallmark/ai_rd.py")
    ]
    return H("program", ["hallmark/screen-trigrams/1", engine, *hashes])


def zero(c, v):
    z = c.private(int(v.value == 0), 0, 1)
    inverse = c.private(pow(v.value, P - 2, P), 0, P - 1)
    c.boolean(z)
    c.assert_zero(c.multiply(v, z))
    c.equal(c.multiply(v, inverse), c.bit_not(z))
    return z


def pack(c, raw, length):
    occupied = []
    for value in raw:
        used = c.bit_not(zero(c, value))
        if occupied:
            c.assert_zero(c.multiply(used, c.bit_not(occupied[-1])))
        occupied.append(used)
    c.equal(c.sum(occupied), length)
    return [
        c.linear(c.linear(a, BASE, b, 1), BASE, d, 1)
        for a, b, d in zip(raw, raw[1:], raw[2:], strict=False)
    ]


def circuit(model, public):
    model._validated()
    require(
        len(public) == START + 2 * ROLE_BYTES and all(x <= 256 for x in public[START:]),
        "unbounded public bytes",
    )
    c = Circuit(public)
    _, _, claimed, allow, nr, ny, *rest = c.wires.copy()
    for b in rest[:32]:
        c.bits(b, 8)
    windows = (pack(c, rest[32 : 32 + ROLE_BYTES], nr), pack(c, rest[32 + ROLE_BYTES :], ny))
    score = c.zero
    for role, term, weight in model.terms:
        product = c.one
        for word in windows[role]:
            # One field gate for product * (word - term). Only the presence bit is signed-scored.
            value = product.value * (word.value - term) % P
            product = c._gate(1, word, product, 0, -term, 1, 0, value, 0, P - 1)
        score = c.linear(score, 1, zero(c, product), weight)
    c.equal(c.linear(score, constant=OFFSET), claimed)
    c.boolean(allow)
    c.bits(c.linear(score, 1, allow, 1 << 16, constant=-model.threshold), 16)
    return c


def command(folder, name, args, files):
    folder.mkdir()
    for key, value in files.items():
        write_new(folder / key, value)
    return invoke(BIN / name, folder, args, seconds=180, cpu_seconds=600, max_file=MAX_FILE)


def enroll(out, model, public):
    """Derive the program and preprocessing before any prover-supplied values are admitted."""
    start = time.monotonic()
    require(model.program == program_id(), "wrong compiler")
    circuit0 = circuit(model, public)
    require(circuit0.check_witness(), "unsatisfied gate")
    raw = encode(circuit0.program())
    compile_seconds = time.monotonic() - start
    cost = command(
        out / "enroll",
        "circle-prove",
        ["enroll", "program.json", "enrollment.json"],
        {"program.json": raw},
    )
    require(cost["exit_code"] == 0, "preprocessing failed")
    enrollment = read_regular(out / "enroll/enrollment.json", 65536)
    info = json.loads(enrollment)
    uses = info["external_multiplicities"]
    require(len(uses) == len(public) and all(n > 0 for n in uses[2:]), "unused input")
    evidence = dict(
        compile_seconds=compile_seconds,
        setup=summary(cost),
        gates=len(circuit0.gates),
        enrollment_sha256=digest(enrollment),
        program_sha256=digest(raw),
        classifier=model.identity().hex(),
        log_size=info["log_size"],
    )
    json_new(out / "enrolled.json", evidence)
    return enrollment, evidence


def verify(folder, enrollment, pin, public, proof, *, reject=False):
    args = ["enrollment.json", pin, "public.json", "proof.json"]
    cost = command(
        folder,
        "circle-verify",
        args,
        {"enrollment.json": enrollment, "public.json": encode(public), "proof.json": proof},
    )
    stdout = read_regular(folder / "stdout.txt", 4096)
    if reject:
        reason = read_regular(folder / "stderr.txt", 65536).strip()
        require(
            cost["exit_code"] == 1 and not stdout and reason.startswith(b"Error: "),
            "expected clean refusal: " + folder.name,
        )
        return dict(summary(cost), refusal=reason.decode()[:200])
    require(
        cost["exit_code"] == 0
        and json.loads(stdout)
        == {"status": "passed", "cryptographic_verification": True, "qualified_backend": False},
        "proof rejected",
    )
    require(cost["files"]["proof.json"]["sha256"] == digest(proof), "changed proof")
    return summary(cost)


def proof_pair(out, model, pair, expected, enrolled=None):
    out.mkdir()
    score = model.score(pair)
    public = model.public(pair, expected, score, int(score < model.threshold))
    enrollment, evidence = enrolled or enroll(out, model, public)
    require(
        evidence["classifier"] == model.identity().hex()
        and evidence["enrollment_sha256"] == digest(enrollment),
        "different classifier enrollment",
    )
    start = time.monotonic()
    c = circuit(model, public)
    raw = encode(c.program())
    require(digest(raw) == evidence["program_sha256"] and c.check_witness(), "program drift")
    witness = encode(c.witness())
    elapsed = time.monotonic() - start
    cost = command(
        out / "prove",
        "circle-prove",
        ["prove", "program.json", "enrollment.json", "public.json", "witness.json", "proof.json"],
        {
            "program.json": raw,
            "enrollment.json": enrollment,
            "public.json": encode(public),
            "witness.json": witness,
        },
    )
    require(cost["exit_code"] == 0, "STWO proof failed")
    proof = read_regular(out / "prove/proof.json", MAX_FILE)
    checked = verify(out / "verify", enrollment, evidence["enrollment_sha256"], public, proof)
    result = dict(
        enrolled=evidence,
        public_sha256=digest(encode(public)),
        witness_seconds=elapsed,
        witness_bytes=len(witness),
        prover=summary(cost),
        verification=checked,
        score=score,
        allow=public[3],
        proof=cost["files"]["proof.json"],
    )
    return (enrollment, evidence), public, proof, result
