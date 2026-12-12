"""Fixed vectors for the signed BF16 readout and its proof input."""

import json
import struct
from pathlib import Path

import pytest
from pydantic import ValidationError

from hallmark.errors import HallmarkError
from hallmark.zkprobe import (
    BOUND,
    CHANNELS,
    STEPS,
    ProbeManifest,
    ProbeWeights,
    evaluate_probe,
    pack_bf16,
    probe_statement,
    readout,
    sign_rows,
)

RAW = struct.pack("<H", 0xBF80) * CHANNELS + struct.pack("<H", 0x3F80) * CHANNELS * (STEPS - 1)


def weights(**changes):
    return ProbeWeights.model_validate(
        dict(schema_id="hallmark/linear-probe/1", coefficients=[1] * 32, bias=0, shift=0) | changes
    )


def manifest(w, **changes):
    return ProbeManifest.model_validate(
        dict(
            schema_id="hallmark/zkprobe/1",
            model_id=b"m" * 32,
            quantization_profile="sash-bf16-sign/1",
            layer_index=11,
            pooling_mode="last",
            width=len(w.coefficients),
            probe_weights_digest=w.identity(),
            threshold=32,
            probe_training_audit_ref=b"a" * 32,
        )
        | changes
    )


def test_stable_schemas_and_round_trip():
    for obj, stem in [
        (weights(), "probe-weights"),
        (manifest(weights()), "zkprobe-manifest"),
    ]:
        path = Path(__file__).parents[1] / "docs/schemas" / f"{stem}-v1.json"
        assert type(obj).model_json_schema() == json.loads(path.read_text())
        assert type(obj).decode(obj.encode()) == obj
        assert type(obj).model_validate_json(obj.model_dump_json()) == obj


def test_canonical_sign_projection():
    assert [pack_bf16(v) for v in (0, 0x8000, 0x3F80, 0xBF80, 0x7F7F, 0xFF7F)] == [
        0,
        0,
        65663,
        -65409,
        130814,
        -130306,
    ]
    assert sign_rows(RAW, 32) == [(-1,) * 32] + [(1,) * 32] * 31


@pytest.mark.parametrize("p", [True, -1, 65536, 1, 0x807F, 0x7F80, 0xFF81])
def test_bad_bf16(p):
    with pytest.raises(HallmarkError):
        pack_bf16(p)


@pytest.mark.parametrize("active", [0, -1, 33, True])
def test_mask_reject(active):
    with pytest.raises(HallmarkError):
        evaluate_probe(manifest(weights()), weights(), RAW, active)


def test_pooling_and_equality():
    w = weights()
    assert evaluate_probe(manifest(w), w, RAW, 1) == (-32, 1)
    assert evaluate_probe(manifest(w), w, RAW, 2) == (32, 0)
    assert evaluate_probe(manifest(w, pooling_mode="max"), w, RAW, 1) == (-32, 1)
    assert evaluate_probe(manifest(w, pooling_mode="mean32"), w, RAW, 1) == (-1, 1)
    assert evaluate_probe(manifest(w, pooling_mode="mean32"), w, RAW, 32) == (30, 1)
    for invalid in [RAW[:-1], RAW + b"\0", RAW[:-2] + b"\x80\x7f"]:
        with pytest.raises(HallmarkError):
            evaluate_probe(manifest(w), w, invalid, 1)


@pytest.mark.parametrize(("a", "s"), [(-5, -2), (-3, -2), (-1, 0), (1, 0), (3, 2), (5, 2)])
def test_nearest_even(a, s):
    w = weights(shift=1, bias=a + 32)
    assert evaluate_probe(manifest(w, threshold=s), w, RAW, 1) == (s, 0)


def test_triangle_bound_and_strict_integer_types():
    w = weights(coefficients=[-128] * CHANNELS, bias=1 << 24)
    assert readout(w, (-1,) * CHANNELS) == (1 << 24) + 128 * CHANNELS < BOUND
    for changes in [
        dict(bias=(1 << 24) + 1),
        dict(coefficients=[128] * 32),
        dict(coefficients=[0] * 33),
        dict(shift=True),
        dict(shift=13),
    ]:
        with pytest.raises(ValidationError):
            weights(**changes)
    for row in [(1,), (0,) * 32, (True,) * 32]:
        with pytest.raises(HallmarkError):
            readout(weights(), row)
    with pytest.raises(HallmarkError):
        readout(w.model_copy(update={"bias": BOUND}), (-1,) * CHANNELS)


def test_fully_enrolled_statement():
    w = weights()
    m = manifest(w)
    args = dict(
        manifest=m,
        weights=w,
        enrolled=m.identity(),
        model_id=m.model_id,
        beta=b"b" * 32,
        root=b"r" * 32,
        active=2,
        score=32,
        allow=0,
    )
    assert probe_statement(**args)["weights"] == [1] * 32
    for changes in [
        dict(weights=weights(bias=1)),
        dict(beta=b"b" * 31),
        dict(root=bytearray(32)),
        dict(model_id=bytes(32)),
        dict(allow=False),
        dict(score=31),
        dict(active=0),
        dict(enrolled=bytes(32)),
    ]:
        with pytest.raises(HallmarkError):
            probe_statement(**(args | changes))
    for changes in [dict(layer_index=12), dict(pooling_mode="max"), dict(width=64)]:
        other = manifest(w, **changes)
        with pytest.raises(HallmarkError):
            probe_statement(**(args | dict(manifest=other, enrolled=other.identity())))
    for changes in [dict(threshold=30), dict(probe_training_audit_ref=bytes(32))]:
        with pytest.raises(HallmarkError):
            probe_statement(**(args | dict(manifest=manifest(w, **changes))))
