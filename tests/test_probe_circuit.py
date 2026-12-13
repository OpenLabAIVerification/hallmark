"""Public inputs to the Circle proof and the proof-only held-out join."""

import json
import os
import struct
import sys
from pathlib import Path

import pytest

from hallmark.zkprobe import ProbeManifest, ProbeWeights, evaluate_probe, probe_statement

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import probe_audit as audit
import probe_circuit as air


def result():
    v = dict(
        axis="layer",
        coord_ok=True,
        shape_ok=True,
        present=True,
        roots_equal=True,
        error=None,
        in_root="12" * 32,
        out_root="12" * 32,
    )
    link = {
        "from": "B0L11",
        "to": "B0L12",
        "axis": "layer",
        "axis_ok": True,
        "layer": [11, 12],
        "block": [0, 0],
        "chains": True,
        "verdict": v,
    }
    links = [None] * 22
    links[11] = link
    return dict(
        all_chain=True,
        verified=dict(all=True, accepted=23),
        failures=[],
        missing=[],
        links_passed=22,
        links=links,
    )


@pytest.mark.parametrize(
    "patch",
    [
        dict(all_chain=False),
        dict(verified={"all": True, "accepted": 22}),
        dict(failures=[0]),
        dict(missing=[1]),
        dict(links_passed=21),
    ],
)
def test_incomplete_inference_never_supplies_a_root(patch):
    assert air.edge(result()) == b"\x12" * 32
    with pytest.raises(ValueError):
        air.edge(result() | patch)


@pytest.mark.parametrize(
    "patch",
    [
        dict(axis="block"),
        dict(present=False),
        dict(coord_ok=1),
        dict(shape_ok=False),
        dict(roots_equal=False),
        dict(in_root="34" * 32),
        dict(in_root="AA" * 32, out_root="AA" * 32),
        dict(in_root="12" * 31, out_root="12" * 31),
        dict(error="not verified"),
    ],
)
def test_wrong_boundary_is_fatal(patch):
    r = result()
    r["links"][11]["verdict"].update(patch)
    with pytest.raises(ValueError):
        air.edge(r)


def test_heldout_join_requires_every_named_record_exactly_once():
    roster = [(x, int(x in "cd")) for x in "abcd"]
    answers = [(x, int(x in "ac")) for x in "abcd"]
    tally = dict(tp=1, tn=1, fp=1, fn=1)
    assert audit.checked_counts(tally, roster, answers) == tally
    for changes in (dict(tp=True), dict(tp=-1), dict(extra=0), dict(fp=2)):
        with pytest.raises(ValueError):
            audit.checked_counts(tally | changes, roster, answers)
    for wrong in (
        answers[:-1],
        answers[::-1],
        answers[1:] + answers[:1],
        [("a", True), *answers[1:]],
    ):
        with pytest.raises(ValueError):
            audit.checked_counts(tally, roster, wrong)


def test_study_plan_matches_the_independent_pin():
    rows = audit.examples()
    pins = json.loads((air.PROBE / "enrollments.json").read_bytes())
    for d in audit.WIDTHS:
        assert audit.plan(rows, d).identity().hex() == pins[str(d)]["plan"]


def rounding_boundary_cases():
    # Test the two ties at ±2.5 and one unit past each. The selected feature
    # is negative at position 1 and positive at position 32.
    for shift in range(1, 13):
        half = 1 << (shift - 1)
        yield 1, 1, 1 - 5 * half, shift, -2
        yield 1, 1, -5 * half, shift, -3
        yield 32, 1, 5 * half - 1, shift, 2
        yield 32, 1, 5 * half, shift, 3


@pytest.mark.skipif(
    "ZKPROBE_PARITY_BINARY" not in os.environ, reason="needs the pinned Rust worker"
)
@pytest.mark.parametrize(
    "active,weight,bias,shift,score",
    [
        (1, 3, 0, 1, -2),
        (32, 1, 0, 1, 0),
        (32, 3, 0, 1, 2),
        (1, -128, 0, 0, 128),
        (32, 1, -2049, 12, 0),
        (32, 1, 6143, 12, 2),
        *rounding_boundary_cases(),
    ],
)
def test_real_air_matches_integer_ties_and_endpoints(tmp_path, active, weight, bias, shift, score):
    binary = Path(os.environ["ZKPROBE_PARITY_BINARY"]).resolve(strict=True)
    raw = struct.pack("<H", 0xBF80) * 2048 + struct.pack("<H", 0x3F80) * (31 * 2048)
    root = air.worker(binary, tmp_path / "commit", "commit", raw=raw)
    weights = ProbeWeights(
        schema_id="hallmark/linear-probe/1",
        coefficients=(weight,) + (0,) * 31,
        bias=bias,
        shift=shift,
    )
    m = ProbeManifest(
        schema_id="hallmark/zkprobe/1",
        model_id=b"m" * 32,
        quantization_profile="sash-bf16-sign/1",
        layer_index=11,
        pooling_mode="last",
        width=32,
        probe_weights_digest=weights.identity(),
        threshold=score,
        probe_training_audit_ref=b"a" * 32,
    )
    assert evaluate_probe(m, weights, raw, active) == (score, 0)
    s = probe_statement(
        m,
        weights,
        enrolled=m.identity(),
        model_id=m.model_id,
        beta=b"b" * 32,
        root=root,
        active=active,
        score=score,
        allow=0,
    )
    _, checked = air.proof_pair(binary, tmp_path / "pair", s, raw)
    assert checked["allow"] == 0
    reject = air.worker(
        binary, tmp_path / "lie", "prove", statement=s | dict(score=score + 1), raw=raw, reject=True
    )
    assert "ConstraintsNotSatisfied" in reject["error"]


@pytest.mark.skipif(
    "ZKPROBE_PARITY_BINARY" not in os.environ, reason="needs the pinned Rust worker"
)
def test_full_width_native_probe_binds_unscored_rows_and_canonicalizes_zero(tmp_path):
    binary = Path(os.environ["ZKPROBE_PARITY_BINARY"]).resolve(strict=True)
    # Mix tiles and both endpoints of the channel axis at a nonterminal position.
    signs = [-1 if (i * 43 + i // 32) % 7 < 2 else 1 for i in range(2048)]
    row = struct.pack("<2048H", *(0xFF7F if sign < 0 else 0x7F7F for sign in signs))
    raw = bytes(4096 * 14) + row + bytes(4096 * 17)
    root = air.worker(binary, tmp_path / "commit", "commit", raw=raw)
    negative_zero = raw[:-2] + b"\x00\x80"
    assert air.worker(binary, tmp_path / "zero", "commit", raw=negative_zero) == root
    weights = ProbeWeights(
        schema_id="hallmark/linear-probe/1",
        coefficients=tuple((i * 61) % 256 - 128 for i in range(2048)),
        bias=1 << 24,
        shift=0,
    )
    m = ProbeManifest(
        schema_id="hallmark/zkprobe/1",
        model_id=b"m" * 32,
        quantization_profile="sash-bf16-sign/1",
        layer_index=11,
        pooling_mode="last",
        width=2048,
        probe_weights_digest=weights.identity(),
        threshold=(1 << 25) - 1,
        probe_training_audit_ref=b"a" * 32,
    )
    score = weights.bias + sum(x * w for x, w in zip(signs, weights.coefficients, strict=True))
    assert evaluate_probe(m, weights, raw, 15) == (score, 1)
    statement = probe_statement(
        m,
        weights,
        enrolled=m.identity(),
        model_id=m.model_id,
        beta=b"b" * 32,
        root=root,
        active=15,
        score=score,
        allow=1,
    )
    _, checked = air.proof_pair(binary, tmp_path / "pair", statement, negative_zero)
    assert checked["allow"] == 1
    other = raw[:-2] + b"\x80\x00"
    assert evaluate_probe(m, weights, other, 15) == (score, 1)
    failed = air.worker(
        binary, tmp_path / "other", "prove", statement=statement, raw=other, reject=True
    )
    assert "wrong residual opening" in failed["error"]


@pytest.mark.skipif(
    "ZKPROBE_PARITY_BINARY" not in os.environ, reason="needs the pinned Rust worker"
)
@pytest.mark.parametrize("sign", [-1, 1])
def test_native_accumulator_extrema_and_strict_threshold(tmp_path, sign):
    binary = Path(os.environ["ZKPROBE_PARITY_BINARY"]).resolve(strict=True)
    raw = struct.pack("<H", 0xBF80 if sign > 0 else 0x3F80) * (32 * 2048)
    root = air.worker(binary, tmp_path / "commit", "commit", raw=raw)
    w = ProbeWeights(
        schema_id="hallmark/linear-probe/1",
        coefficients=(-128,) * 2048,
        bias=sign * (1 << 24),
        shift=0,
    )
    score = sign * ((1 << 24) + 128 * 2048)
    manifest = ProbeManifest(
        schema_id="hallmark/zkprobe/1",
        model_id=b"m" * 32,
        quantization_profile="sash-bf16-sign/1",
        layer_index=11,
        pooling_mode="last",
        width=2048,
        probe_weights_digest=w.identity(),
        threshold=score,
        probe_training_audit_ref=b"a" * 32,
    )
    proofs = []
    for bit in (0, 1):
        m = manifest.model_copy(update={"threshold": score + bit})
        assert evaluate_probe(m, w, raw, 32) == (score, bit)
        statement = probe_statement(
            m,
            w,
            enrolled=m.identity(),
            model_id=m.model_id,
            beta=b"b" * 32,
            root=root,
            active=32,
            score=score,
            allow=bit,
        )
        data, _ = air.proof_pair(binary, tmp_path / str(bit), statement, raw)
        proofs.append((statement, data))
    for i, (statement, _) in enumerate(proofs):
        air.worker(
            binary,
            tmp_path / f"swapped-{i}",
            "verify",
            statement=statement,
            proof=proofs[1 - i][1],
            reject=True,
        )
