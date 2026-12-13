"""Independent float32 choice scorer with pinned local weights and library code only."""

import hashlib
import json
import struct
import sys
from pathlib import Path

import torch
from safetensors.torch import load_file
from torch import nn
from transformers import ModernBertConfig, ModernBertModel


def modules(folder):
    pins = json.loads(Path(__file__).with_name("model.json").read_bytes())["files"]
    for name in ("model.safetensors", "encoder/config.json"):
        with (folder / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != pins[name]["sha256"]:
                raise ValueError(f"unrecognized {name}")
    config = ModernBertConfig.from_dict(json.loads((folder / "encoder/config.json").read_bytes()))
    config._attn_implementation = "eager"
    if config.sliding_window != 64:
        raise ValueError("unexpected attention window")
    encoder = ModernBertModel(config)
    layer = nn.TransformerEncoderLayer(1024, 16, 4096, 0, batch_first=True, norm_first=True)
    head = nn.TransformerEncoder(layer, 2, enable_nested_tensor=False)
    scorer = nn.Sequential(nn.LayerNorm(1024), nn.Linear(1024, 1024), nn.GELU(), nn.Linear(1024, 1))
    state = load_file(folder / "model.safetensors", device="cpu")
    for module, name in [(encoder, "encoder."), (head, "head."), (scorer, "scorer.")]:
        module.load_state_dict(
            {k[len(name) :]: v for k, v in state.items() if k.startswith(name)}, strict=True
        )
        module.eval()
    return encoder, head, scorer, state["type_emb.weight"][0].float()


@torch.inference_mode()
def score(model, path):
    encoder, head, scorer, choice = model
    data = path.read_bytes()
    t, a, b = struct.unpack_from("<3i", data, 2126)
    if not (8 <= t <= 128 and 0 < a < b < t - 1):
        raise ValueError("sequence shape")
    ids = torch.tensor([struct.unpack(f"<{t}i", data[2138:])])
    x = encoder(input_ids=ids, attention_mask=torch.ones_like(ids)).last_hidden_state
    markers = head(x + choice)[0, [a, b]]
    z = scorer[:3](markers)
    logits = scorer[3](z).flatten()
    features = (z[1] - z[0]).tolist() + [float(logits[1] - logits[0])]
    return {"logits": logits.tolist(), "features": features, "tokens": t}


if __name__ == "__main__":
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    model = modules(Path(sys.argv[1]))
    for path in sys.argv[2:]:
        print(json.dumps(score(model, Path(path)), allow_nan=False), flush=True)
