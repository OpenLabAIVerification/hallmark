"""Opened SASH residual readout. See decision 0097 for the exact AIR relation."""

import struct
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import Field, field_validator

from hallmark.contracts import Int8
from hallmark.errors import HallmarkError
from hallmark.manifests import Digest32, _Artifact

STEPS = 32
CHANNELS = 2048
BOUND = 1 << 25
Width = Annotated[int, Field(ge=32, le=CHANNELS, multiple_of=32)]
Score = Annotated[int, Field(ge=-BOUND, lt=BOUND)]


class ProbeWeights(_Artifact):
    _domain = "model"
    schema_id: Literal["hallmark/linear-probe/1"]
    coefficients: Annotated[
        tuple[Int8, ...], Field(strict=False, min_length=32, max_length=CHANNELS)
    ]
    bias: Annotated[int, Field(ge=-(1 << 24), le=1 << 24)]
    shift: Annotated[int, Field(ge=0, le=12)]

    @field_validator("coefficients")
    @classmethod
    def tiled(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if len(value) % 32:
            raise ValueError("partial tile")
        return value


class ProbeManifest(_Artifact):
    _domain = "classifier"
    schema_id: Literal["hallmark/zkprobe/1"]
    model_id: Digest32
    quantization_profile: Literal["sash-bf16-sign/1"]
    layer_index: Annotated[int, Field(ge=0, le=21)]
    pooling_mode: Literal["last", "max", "mean32"]
    width: Width
    probe_weights_digest: Digest32
    threshold: Score
    probe_training_audit_ref: Digest32


def pack_bf16(pattern: int) -> int:
    """Canonical integer before M31 reduction. Reject exceptional upstream aliases."""
    if type(pattern) is not int or not 0 <= pattern < 65536:
        raise HallmarkError("INPUT_INVALID", "bind")
    exponent = (pattern >> 7) & 255
    fraction = pattern & 127
    if not exponent and not fraction:
        return 0
    if exponent in (0, 255):
        raise HallmarkError("INPUT_INVALID", "bind")
    return (-512 if pattern >> 15 else 512) * (128 + fraction) + exponent


def sign_rows(raw: bytes, width: int) -> list[tuple[int, ...]]:
    """Import the entire row-major boundary including unscored and masked positions."""
    if (
        type(raw) is not bytes
        or len(raw) != STEPS * CHANNELS * 2
        or type(width) is not int
        or not 32 <= width <= CHANNELS
        or width % 32
    ):
        raise HallmarkError("INPUT_INVALID", "bind")
    return [
        tuple(1 if pack_bf16(p) >= 0 else -1 for p in row)[:width]
        for row in struct.iter_unpack(f"<{CHANNELS}H", raw)
    ]


def active_length(n: int) -> None:
    if type(n) is not int or not 1 <= n <= STEPS:
        raise HallmarkError("INPUT_INVALID", "bind")


def readout(weights: ProbeWeights, row: tuple[int, ...]) -> int:
    """Score one quantized feature row. Exact arithmetic, no saturation."""
    weights = weights._validated()
    if (
        type(row) is not tuple
        or len(row) != len(weights.coefficients)
        or any(type(x) is not int or x not in (-1, 1) for x in row)
    ):
        raise HallmarkError("INPUT_INVALID", "bind")
    value = weights.bias
    for w, x in zip(weights.coefficients, row, strict=True):
        value += w * x
        if not -BOUND < value < BOUND:
            raise HallmarkError("INPUT_INVALID", "bind")
    return value


def evaluate_probe(
    manifest: ProbeManifest, weights: ProbeWeights, raw: bytes, active: int
) -> tuple[int, int]:
    """Integer oracle. The caller must additionally authenticate the manifest and root."""
    manifest = manifest._validated()
    active_length(active)
    if (
        weights.identity() != manifest.probe_weights_digest
        or len(weights.coefficients) != manifest.width
    ):
        raise HallmarkError("REQUEST_MISMATCH", "bind")
    rows = sign_rows(raw, manifest.width)[:active]
    divisor = 1 << weights.shift
    if manifest.pooling_mode == "last":
        total = readout(weights, rows[-1])
    elif manifest.pooling_mode == "max":
        total = max(readout(weights, row) for row in rows)
    else:
        total = sum(readout(weights, row) for row in rows)
        divisor *= STEPS
    score = round(Fraction(total, divisor))
    return score, int(score < manifest.threshold)


def probe_statement(
    manifest: ProbeManifest,
    weights: ProbeWeights,
    *,
    enrolled: bytes,
    model_id: bytes,
    beta: bytes,
    root: bytes,
    active: int,
    score: int,
    allow: int,
) -> dict[str, object]:
    """Construct the AIR input from independent pins and two untrusted output claims."""
    active_length(active)
    if (
        any(type(x) is not bytes or len(x) != 32 for x in (enrolled, model_id, beta, root))
        or manifest.identity() != enrolled
        or manifest.model_id != model_id
        or manifest.pooling_mode != "last"
        or manifest.layer_index != 11
        or weights.identity() != manifest.probe_weights_digest
        or len(weights.coefficients) != manifest.width
        or type(score) is not int
        or not -BOUND <= score < BOUND
        or type(allow) is not int
        or allow != int(score < manifest.threshold)
    ):
        raise HallmarkError("REQUEST_MISMATCH", "bind")
    return dict(
        version="hallmark/sash-companion/1",
        beta=list(beta),
        manifest=list(enrolled),
        layer=manifest.layer_index,
        active=active,
        root=list(root),
        weights=list(weights.coefficients),
        bias=weights.bias,
        shift=weights.shift,
        threshold=manifest.threshold,
        score=score,
        allow=allow,
    )
