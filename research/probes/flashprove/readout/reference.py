"""Recompute the HP21 scalar on CPU from the pinned integer model, before proving."""

import hashlib
import json
import shutil
import struct
import sys
import time
from pathlib import Path

import integer_model
import torch

DENSE = Path(__file__).resolve().parents[1] / "tinyllama"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def reference(tree, out, weights=None):
    small = weights is None
    d, layer, token = (512, 4, 15) if small else (2048, 2, 24)
    start = time.monotonic()
    out.mkdir()
    kit = tree / "prover/examples/target_small_f2_roomy" if small else DENSE / "kit"
    digests = {}
    if small:
        config = dict(weights="blocks", weight_settings={"blocks": "synthetic"})
        *ids, r, e = struct.unpack("<66I", (kit / "own_choices.req").read_bytes())
    else:
        pins = json.loads((DENSE / "kit.json").read_bytes())
        gguf = weights / pins["gguf"]["name"]
        if sha(gguf) != pins["gguf"]["sha256"]:
            raise ValueError("unrecognized export")
        settings = dict(
            blocks="gguf", setup_folder=str(weights), shards=[str(gguf)], verify_sums=True
        )
        config = dict(weights="blocks", weight_settings=settings)
        digests = {name: pins["files"][name] for name in ["wsums.txt", "fold.txt"]}
        case = json.loads((DENSE.parents[1] / "sash/response-case.json").read_bytes())
        r = len(case["prompt_ids"]) - 1
        ids = case["prompt_ids"] + case["answer_ids"]
        e = len(ids) - 1
        ids += [0] * (64 - len(ids))
    if token != r:
        raise ValueError("wrong prompt end")
    (out / "integer_model.json").write_text(json.dumps(config))
    for name in ["policy.txt", "KL.bin"]:
        shutil.copyfile(kit / name, out / name)
        digests[name] = sha(out / name) if small else pins["files"][name]
    digests["integer_model.json"] = sha(out / "integer_model.json")
    model = integer_model.load_from_folder(out, "cpu", {"sha256": digests})
    rows = []

    def capture(name, index, tensor):
        if name == "x" and layer == index:
            if tensor.dtype != torch.int64 or tuple(tensor.shape) != (64, d):
                raise ValueError("unexpected residual representation")
            rows.append(tensor[token].tolist())

    choices = model.extend(model.new_sequence(), ids, record=capture).tolist()
    if choices[r : min(e, 63)] != ids[r + 1 : e + 1]:
        raise ValueError("wrong greedy answer")
    (row,) = rows
    score = sum(row)
    result = dict(
        width=d,
        group=1,
        layers=layer,
        token=token,
        end=e,
        next_token=choices[-1] if e == 64 else 0,
        score=score,
        allow=int(score < 0),
        row_sha256=hashlib.sha256(struct.pack(f"<{d}q", *row)).hexdigest(),
        seconds=time.monotonic() - start,
    )
    (out / "score.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result, flush=True)


if __name__ == "__main__":
    torch.set_num_threads(4)
    reference(*(Path(x).resolve() for x in sys.argv[1:]))
