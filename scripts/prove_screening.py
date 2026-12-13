"""Fresh STWO and opened FlashProve decisions for the same caller-owned request."""

import argparse
import json
import secrets
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import ai_rd_data as data
import flashprove_laya as laya
import paired_circle as circle
from proof_io import require
from run_e2e import sha

from hallmark._worker import digest, json_new, read_regular
from hallmark.ai_rd import ROLE_BYTES, LayaReadout
from hallmark.trigrams import TrigramReadout
from hallmark.wire import H

PINS = data.STUDY / "flashprove-enrollment.json"
ORIGINAL = data.ROOT / "research/evidence/ai-rd-screening-2026-12-12.json"


def trusted_heads(folder, pins):
    """Only import bounded, canonical heads. Never run a cached binary or trust a cached verdict."""
    compact = TrigramReadout.decode(read_regular(folder / "compact.cbor", 65536))
    encoder = LayaReadout.decode(read_regular(folder / "laya.cbor", 65536))
    require(
        compact.program == circle.program_id()
        and compact.identity().hex() == pins["compact"]
        and encoder.identity().hex() == pins["laya"]
        and compact.training.hex() == pins["training"]
        and compact.training == encoder.training
        and encoder == laya.readout(encoder.training, encoder.coefficients, encoder.threshold),
        "wrong classifier enrollment",
    )
    return compact, encoder


@dataclass(frozen=True)
class Screen:
    compact: TrigramReadout
    encoder: LayaReadout
    engine: Path
    tokenize: Callable[[str], list[int]]
    enrollment: tuple

    def identities(self):
        return self.compact.identity(), self.encoder.identity()

    def prove(self, out, pair, expected):
        out.mkdir()
        _, public, short, compact = circle.proof_pair(
            out / "compact", self.compact, pair, expected, self.enrollment
        )
        request = self.encoder.request(pair, expected, self.tokenize)
        full, encoder = laya.proof_pair(self.engine, out / "laya", request, self.encoder)
        require(
            public == self.compact.public(pair, expected, compact["score"], compact["allow"])
            and request == self.encoder.request(pair, expected, self.tokenize),
            "different request",
        )
        facts = dict(
            context=pair.context(expected).hex(),
            classifiers=[i.hex() for i in self.identities()],
            role_bytes=list(map(len, pair.roles())),
            request_sha256=digest(request),
            compact=compact,
            laya=encoder,
        )
        json_new(out / "proofs.json", facts)
        return facts, (short, full)


def prepare(out, source, cache):
    import ai_rd_benchmark as benchmark

    start = time.monotonic()
    out.mkdir()
    benchmark.check()
    pins = json.loads(read_regular(PINS, 4096))
    require(sha(benchmark.PROTOCOL) == pins["protocol"], "different training protocol")
    json_new(out / "pins.json", pins)
    if cache is None:
        benchmark.run(out, source, fit_only=True)
        compact, encoder = trusted_heads(out, pins)
        engine = out / "engine"
        tokenize = laya.encoder(out / "model/tokenizer/tokenizer.json")
        setup = {
            n: json.loads((engine / n / "cost.json").read_bytes()) for n in ("build", "export")
        }
    else:
        compact, encoder = trusted_heads(cache, pins)
        engine, tokenize, setup = laya.context(out, source)
    require(
        benchmark.numeric_digest((compact, encoder))
        == json.loads(benchmark.REPRODUCTION.read_bytes())["numeric_digest"],
        "different trained parameters",
    )
    # Derive the fixed gate program with no candidate inputs or proof supplied by the prover.
    pair, expected, _ = laya.fixture()
    score = compact.score(pair)
    public = compact.public(pair, expected, score, int(score < compact.threshold))
    enrollment = circle.enroll(out, compact, public)
    benchmark.check()
    record = dict(
        seconds=time.monotonic() - start,
        cached_heads=cache is not None,
        enrollment_sha256=sha(PINS),
        pins=pins,
        setup=setup,
        circle=enrollment[1],
        binaries={
            name: sha(root / name)
            for root, name in (
                (engine, "commit"),
                (engine, "prove"),
                (engine, "verify"),
                (circle.BIN, "circle-prove"),
                (circle.BIN, "circle-verify"),
            )
        },
    )
    json_new(out / "preparation.json", record)
    return Screen(compact, encoder, engine, tokenize, enrollment), record


def sample(rows, manifest):
    """Selection frozen by 0105 before fitting. No labels, verdicts or proof costs."""
    test = [r for r in rows if manifest[r.id]["split"] == "test" and manifest[r.id]["primary"]]
    ordered = sorted(test, key=lambda r: data.order("proof", r.id))
    selected = [next(r for r in ordered if r.family == f) for f in sorted({r.family for r in test})]
    selected.append(max(test, key=lambda r: sum(manifest[r.id]["bytes"])))
    selected.append(next(r for r in ordered if r.calls))
    return list({r.id: r for r in selected}.values())


def challenge(row, screen):
    pair = row.pair()
    policy = H("policy", ["ai-rd/1", *screen.identities()])
    _, template, _ = laya.fixture()
    expected = template.model_copy(
        update={
            "audience": "screening-study",
            "model": H("model", ["ai-rd/1", "synthetic"]),
            "policy": policy,
            "nonce": secrets.token_bytes(32),
            "interaction_id": secrets.token_bytes(32),
        }
    )
    return pair.model_copy(
        update={"opening": pair.opening.model_copy(update={"salt": secrets.token_bytes(32)})}
    ), expected


def altered_requests(pair, expected):
    for role in ("prompt", "response"):
        text = getattr(pair.opening, role)
        other = text[:1].swapcase() + text[1:]
        opened = pair.opening.model_copy(update={role: other})
        yield role, pair.model_copy(update={"opening": opened}), expected
    if pair.calls:
        arg = pair.calls[0].arguments
        call = pair.calls[0].model_copy(update={"arguments": arg[0].swapcase() + arg[1:]})
        yield "call", pair.model_copy(update={"calls": (call, *pair.calls[1:])}), expected
    opened = pair.opening.model_copy(update={"salt": laya.flip(pair.opening.salt, 0)})
    yield "salt", pair.model_copy(update={"opening": opened}), expected
    for field in ("policy", "nonce", "interaction_id", "model"):
        yield (
            field,
            pair,
            expected.model_copy(update={field: laya.flip(getattr(expected, field), 0)}),
        )


def rejections(out, screen, pair, expected, proofs):
    out.mkdir()
    compact, encoder = screen.compact, screen.encoder
    short, full = proofs
    setup, evidence = screen.enrollment
    score = compact.score(pair)
    bit = int(score < compact.threshold)
    public = compact.public(pair, expected, score, bit)
    request = encoder.request(pair, expected, screen.tokenize)
    errors = {}

    def refuse_short(name, values, raw=short, enrolled=setup, pin=evidence):
        key = "compact-" + name
        errors[key] = circle.verify(
            out / key, enrolled, pin["enrollment_sha256"], values, raw, reject=True
        )

    def refuse_full(name, caller, raw=full, reason="different request"):
        key = "laya-" + name
        errors[key] = laya.worker(
            screen.engine, out / key, caller, encoder, proof=raw, reason=reason
        )

    for name, other, exp in altered_requests(pair, expected):
        require(other.context(exp) != pair.context(expected), "vacuous mutation")
        refuse_short(name, compact.public(other, exp, score, bit))
        caller = encoder.request(other, exp, screen.tokenize)
        require(len(caller) == len(request), "mutation must preserve token count")
        refuse_full(name, caller)

    for name, index in (
        ("score", 2),
        ("allow", 3),
        ("tag", 6),
        ("prompt-byte", circle.START),
        ("response-byte", circle.START + ROLE_BYTES + 2),
    ):
        altered = public.copy()
        altered[index] ^= 1
        refuse_short(name, altered)
    forged = json.loads(short)
    forged["commitments"][0][0] ^= 1
    refuse_short("proof", public, circle.encode(forged))
    # A different valid enrollment must fail even when the changed threshold gives the same bit.
    other = compact.model_copy(update={"threshold": compact.threshold + (1 if bit else -1)})
    alt = out / "replacement"
    alt.mkdir()
    replacement, other_pin = circle.enroll(alt, other, other.public(pair, expected, score, bit))
    require(other_pin["program_sha256"] != evidence["program_sha256"], "unchanged program")
    refuse_short("classifier", public, enrolled=replacement, pin=other_pin)
    refuse_short("pin", public, enrolled=replacement)
    refuse_full("classifier", laya.readout().request(pair, expected, screen.tokenize))
    other = encoder.model_copy(update={"threshold": encoder.threshold + 1})
    refuse_full("threshold", other.request(pair, expected, screen.tokenize))
    for name, pos, why in [
        ("score", 44, "different decision"),
        ("allow", 52, "different decision"),
        ("proof", 56, "matrix equation"),
    ]:
        refuse_full(name, request, laya.flip(full, pos), why)
    json_new(out / "refusals.json", errors)
    return errors


def run(out, source, cache):
    start = time.monotonic()
    prior = json.loads((data.STUDY / "reproduction.json").read_bytes())
    original = read_regular(ORIGINAL, 1 << 20)
    require(digest(original) == prior["evidence_sha256"], "changed study evidence")
    decisions = {r["id"]: r for r in json.loads(original)["measurement"]["decisions"]}
    screen, setup = prepare(out / "setup", source, cache)
    _, exp, native = laya.fixture()
    rows, manifest = data.dossier(
        lambda p: (len(native.request(p, exp, screen.tokenize)) - 2138) // 4
    )
    require(manifest == json.loads((data.STUDY / "split.json").read_bytes()), "different split")
    selected = sample(rows, manifest["rows"])
    controls = next(r for r in selected if r.calls)
    plan = dict(
        source=sha(Path(__file__)),
        study=prior,
        sample=[r.id for r in selected],
        negative_sample=controls.id,
        inputs={r.id: manifest["rows"][r.id] for r in selected},
    )
    json_new(out / "plan.json", plan)
    measurements = {}
    refusals = {}
    for row in selected:
        pair, expected = challenge(row, screen)
        facts, proofs = screen.prove(out / row.id, pair, expected)
        reference = decisions[row.id]
        for name, result in [
            ("compact", facts["compact"]),
            ("laya", facts["laya"]["verification"]["result"]),
        ]:
            require(
                result["score"] == reference["scores"][name]
                and 1 - result["allow"] == reference["block"][name],
                f"proof parity failed on {row.id}",
            )
        measurements[row.id] = facts
        print("Verified", row.id, facts["role_bytes"], flush=True)
        if row == controls:
            refusals = rejections(out / "negative", screen, pair, expected, proofs)
        del proofs
    require(refusals and sha(Path(__file__)) == plan["source"], "incomplete run")
    report = dict(
        schema_id="hallmark/screening-proofs/1",
        fixture_only=True,
        qualified_backend=False,
        hiding=False,
        cost_usd=0,
        seconds=time.monotonic() - start,
        plan=plan,
        setup=setup,
        measurements=measurements,
        refusals=refusals,
    )
    json_new(out / "result.json", report)
    print("Both classifiers verified", len(measurements), "pairs, refusals", len(refusals))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--heads", type=Path)
    args = parser.parse_args()
    base = data.ROOT / "runs"
    base.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="screening-proofs-", dir=base))
    print("Outputs:", out, flush=True)
    run(out, args.model, args.heads)


if __name__ == "__main__":
    main()
