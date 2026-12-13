"""Integer-model worker in the separately hash-locked FlashProve CPU environment."""

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import integer_model
import numpy as np
import torch

DENSE = Path(__file__).resolve().parents[1] / "tinyllama"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(weights, output):
    pins = json.loads((DENSE / "kit.json").read_bytes())
    gguf = weights / pins["gguf"]["name"]
    if gguf.stat().st_size != pins["gguf"]["bytes"] or sha(gguf) != pins["gguf"]["sha256"]:
        raise ValueError("unrecognized GGUF")
    settings = dict(blocks="gguf", setup_folder=str(weights), shards=[str(gguf)], verify_sums=True)
    folder = output / "model"
    folder.mkdir()
    config = folder / "integer_model.json"
    config.write_text(json.dumps(dict(weights="blocks", weight_settings=settings)))
    expected = {"integer_model.json": sha(config)}
    for name in ("policy.txt", "KL.bin", "wsums.txt", "fold.txt"):
        if name in {"policy.txt", "KL.bin"}:
            shutil.copyfile(DENSE / "kit" / name, folder / name)
        expected[name] = pins["files"][name]
    return integer_model.load_from_folder(folder, "cpu", {"sha256": expected})


def run(weights, output):
    work = json.loads((output / "tokens.json").read_bytes())
    layers = work["layers"]
    model = load(weights, output)
    features, choices = [], []
    for i, ids in enumerate(work["ids"]):
        start = time.monotonic()
        r = len(ids)
        if not 1 <= r <= 62 or not all(type(t) is int and 3 <= t < 32000 for t in ids):
            raise ValueError("invalid input ids")

        # No concatenation across requests. Keep exact column sums and final rows
        # only. A second pass on the full proof window checks causal alignment.
        def forward(tokens, r=r):
            observed = {}

            def record(name, index, tensor):
                if name == "x" and index in layers:
                    if tensor.dtype != torch.int64 or tuple(tensor.shape) != (len(tokens), 2048):
                        raise ValueError("changed residual representation")
                    observed[index] = torch.stack((tensor[1 : r + 1].sum(dim=0), tensor[r]))

            y = model.extend(model.new_sequence(), tokens, record=record)
            return int(y[r]), torch.stack([observed[layer] for layer in layers]).numpy()

        choice, rows = forward([1, *ids])
        if i == 0 or work["check_all"]:
            nxt, full = forward([1, *ids, choice] + [0] * (62 - r))
            if choice != nxt or not np.array_equal(rows, full):
                raise ValueError("prefix and full proof window disagree")
        features.append(rows)
        choices.append(choice)
        print(
            i,
            r,
            choice,
            hashlib.sha256(rows.tobytes()).hexdigest(),
            time.monotonic() - start,
            flush=True,
        )
    with (output / "features.npz").open("xb") as stream:
        np.savez(stream, rows=np.stack(features), choices=np.array(choices, dtype=np.int64))


if __name__ == "__main__":
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    with torch.inference_mode():
        run(*(Path(x).resolve() for x in sys.argv[1:]))
