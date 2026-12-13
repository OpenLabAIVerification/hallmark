"""Export only the pinned choice scorer into HLY1. No model or repository code is loaded."""

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

MODEL = json.loads(Path(__file__).with_name("model.json").read_bytes())
D = 1024
Q = 1 << 18


def fixed(x):
    y = np.rint(x.astype(np.float64) * Q)
    if not ((y >= -(1 << 31)) & (y < 1 << 31)).all():
        raise ValueError("Q18 overflow")
    return y.astype("<i4")


def rows(x):
    """Power-of-two scales make rounding the F16 source exact and independent of BLAS."""
    if x.ndim != 2 or x.dtype != np.float16 or not np.isfinite(x).all():
        raise ValueError("expected finite F16 matrix")
    largest = np.abs(x).max(axis=1)
    shift = np.where(largest == 0, 28, np.minimum(28, 15 - np.frexp(largest)[1]))
    y = np.rint(np.ldexp(x.astype(np.float32), shift[:, None]))
    if (shift < 0).any() or (np.abs(y) > 32767).any():
        raise ValueError("projection overflow")
    return shift.astype("<i4"), y.astype("<i2")


def tables():
    for base in (160000, 10000):
        for i in range(128):
            for j in range(32):
                angle = i / base ** (j / 32)
                yield round(math.cos(angle) * 2**29)
                yield round(math.sin(angle) * 2**29)
    for i in range(-8 * 4096, 8 * 4096 + 1):
        a = i / 4096
        yield round((a / 2) * (1 + math.erf(a / math.sqrt(2))) * Q)
    for i in range(24 * 4096 + 1):
        yield round(math.exp(-i / 4096) * 2**24)


def write(model, stream):
    remaining = set(model.keys())

    def get(name, *shape):
        t = model.get_tensor(name)
        if t.shape != shape or t.dtype != np.float16:
            raise ValueError(f"wrong tensor {name}")
        remaining.remove(name)
        return t

    def bias(name, n):
        b = fixed(get(name, n)) if name else np.zeros(n, dtype="<i4")
        b.tofile(stream)

    def norm(name, has_bias=False):
        fixed(get(name + ".weight", D)).tofile(stream)
        bias(name + ".bias" if has_bias else None, D)

    def project(name, n, k=D, has_bias=False):
        prefix = name + ("_" if name.endswith("in_proj") else ".")
        shift, w = rows(get(prefix + "weight", n, k))
        shift.tofile(stream)
        bias(prefix + "bias" if has_bias else None, n)
        w.tofile(stream)

    stream.write(b"HLY1")
    np.fromiter(tables(), dtype="<i4").tofile(stream)
    for array in rows(get("encoder.embeddings.tok_embeddings.weight", 50368, D)):
        array.tofile(stream)
    norm("encoder.embeddings.norm")
    for i in range(28):
        p = f"encoder.layers.{i}."
        if i:
            norm(p + "attn_norm")
        project(p + "attn.Wqkv", 3 * D)
        project(p + "attn.Wo", D)
        norm(p + "mlp_norm")
        project(p + "mlp.Wi", 5248)
        project(p + "mlp.Wo", D, 2624)
    norm("encoder.final_norm")
    fixed(get("type_emb.weight", 3, D)[0]).tofile(stream)
    for i in range(2):
        p = f"head.layers.{i}."
        norm(p + "norm1", True)
        project(p + "self_attn.in_proj", 3 * D, has_bias=True)
        project(p + "self_attn.out_proj", D, has_bias=True)
        norm(p + "norm2", True)
        project(p + "linear1", 4096, has_bias=True)
        project(p + "linear2", D, 4096, True)
    norm("scorer.0", True)
    project("scorer.1", D, has_bias=True)
    project("scorer.3", 1, has_bias=True)
    if remaining != {"temperature"} | {
        f"act_head.{i}.{part}" for i in (0, 2) for part in ("weight", "bias")
    }:
        raise ValueError("unaccounted tensors")


def identity(path):
    with path.open("rb") as f:
        return {
            "bytes": path.stat().st_size,
            "sha256": hashlib.file_digest(f, "sha256").hexdigest(),
        }


def export(source, output):
    if identity(source) != MODEL["files"]["model.safetensors"]:
        raise ValueError("unrecognized Laya checkpoint")
    from safetensors import safe_open

    with safe_open(source, framework="numpy") as model, output.open("xb") as stream:
        write(model, stream)
    return identity(output)


if __name__ == "__main__":
    print(json.dumps(export(Path(sys.argv[1]), Path(sys.argv[2]))))
