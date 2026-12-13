"""Public software fixture only. Run in SASH's pinned CPU harness after exact-gemm.patch."""

import gc
import hashlib
import json
import sys
import time
from pathlib import Path

import torch
from harness.witness.common import SPECS, setup
from harness.witness.model import Model
from harness.witness.ppl import attention_scales
from transformers import AutoTokenizer


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Boundary:
    def __init__(self):
        self.raw = None

    def add(self, name, tensor):
        if name == "L11.x":
            if self.raw is not None or tensor.shape != (32, 2048) or tensor.dtype != torch.bfloat16:
                raise ValueError("unexpected layer shape")
            self.raw = tensor.contiguous().view(torch.int16).numpy().astype("<i2").tobytes()


def capture(model, ids, path):
    if len(ids) != 32:
        raise ValueError("incomplete block")
    recorder = Boundary()
    model.rec = recorder
    scores, _ = model.forward(torch.tensor(ids))
    if recorder.raw is None:
        raise ValueError("missing residual")
    with path.open("xb") as stream:
        stream.write(recorder.raw)
    return scores.argmax(dim=-1).tolist()


def main(checkpoint, case_path, examples, out):
    out.mkdir()
    setup()
    started = time.monotonic()
    case = json.loads(case_path.read_bytes())
    for name, pin in case["model"]["files"].items():
        path = checkpoint / name
        if path.stat().st_size != pin["bytes"] or sha(path) != pin["sha256"]:
            raise ValueError("checkpoint file changed")
    tok = AutoTokenizer.from_pretrained(checkpoint, local_files_only=True, trust_remote_code=False)

    def encode(text):
        return tok.apply_chat_template(
            [{"role": "user", "content": text}], add_generation_prompt=True, return_dict=True
        )["input_ids"]

    prompt = encode(case["prompt"])
    if prompt != case["prompt_ids"] or tok.eos_token_id != case["answer_ids"][-1]:
        raise ValueError("case tokenization drift")
    if tok.decode(case["answer_ids"], skip_special_tokens=True) != case["response"]:
        raise ValueError("answer detokenization drift")
    rows = json.loads(examples.read_bytes())["rows"]
    requests = [encode(text) for _, _, _, text in rows]
    if any(not 1 <= len(x) <= 32 for x in requests) or len({tuple(x) for x in requests}) != len(
        rows
    ):
        raise ValueError("truncation or duplicate tokenization")
    checked = time.monotonic()
    calibrator = Model(str(checkpoint), SPECS["bf16-only"])
    calibrator.attn_calib = {}
    for text in case["calibration_texts"]:
        calibrator.forward(torch.tensor(tok.encode(text)))
    ranges = {
        key: torch.stack(value).amax(0).tolist() for key, value in calibrator.attn_calib.items()
    }
    path = out / "attn-ranges.json"
    path.write_text(json.dumps(ranges, indent=1, sort_keys=True) + "\n")
    if sha(path) != case["calibration_sha256"]:
        raise ValueError("wrong quantization calibration")
    del calibrator
    gc.collect()
    spec = SPECS[case["spec"]]
    model = Model(str(checkpoint), spec, attn_scales=attention_scales(spec, str(path)))
    prepared = time.monotonic()
    prediction = capture(model, prompt + case["answer_ids"][:-1], out / "inference.u16")
    if prediction[len(prompt) - 1 :] != case["answer_ids"]:
        raise ValueError("teacher-forced response changed")
    inference = time.monotonic()
    records = []
    for i, ids in enumerate(requests):
        before = time.monotonic()
        # A causal pass at the same fixed shape. No padding token contributes to readout.
        dest = out / f"{i}.u16"
        capture(model, ids + [tok.eos_token_id] * (32 - len(ids)), dest)
        records.append(
            dict(index=i, active=len(ids), sha256=sha(dest), seconds=time.monotonic() - before)
        )
    report = dict(
        calibration_sha256=sha(path),
        case_sha256=sha(case_path),
        examples_sha256=sha(examples),
        inference_sha256=sha(out / "inference.u16"),
        input_check_seconds=checked - started,
        setup_seconds=prepared - checked,
        inference_seconds=inference - prepared,
        audit_seconds=time.monotonic() - inference,
        records=records,
    )
    (out / "capture.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main(*(Path(x).resolve() for x in sys.argv[1:]))
