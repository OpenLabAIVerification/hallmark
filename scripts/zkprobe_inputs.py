"""Public inputs for HZ21. No calibration corpus, remote model code or proof data."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import flashprove as fp
import flashprove_tinyllama as dense
from proof_io import bounded, fetch, require
from run_e2e import sha, write_json

from hallmark._worker import digest, read_regular
from hallmark.flashprobe import prompt_digest, request

ROOT = fp.ROOT
ZK = fp.PROBE / "zkprobe"
KIT = dense.PROBE / "kit"
MODEL = json.loads((dense.PROBE / "response-case.json").read_bytes())["model"]
PINS = json.loads((dense.PROBE / "kit.json").read_bytes())
MAX_MEMORY = 28 * 1024**3


def scratch(label, root=None):
    parent = Path(root or os.environ.get("ZKPROBE_RUNS", ROOT / "runs")).resolve()
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix=label + "-", dir=parent))
    print("Working directory", path, file=sys.stderr, flush=True)
    return path


def model_file(name, output):
    pin = MODEL["files"][name]
    local = os.environ.get("ZKPROBE_MODEL_DIR")
    if local:
        path = Path(local).resolve() / name
        require(
            path.stat().st_size == pin["bytes"] and sha(path) == pin["sha256"], f"unexpected {name}"
        )
    else:
        path = output / name
        fetch(
            f"https://huggingface.co/{MODEL['id']}/resolve/{MODEL['revision']}/{name}",
            path,
            pin["sha256"],
            pin["bytes"],
        )
    return path


def tokenizer(output):
    from tokenizers import Tokenizer

    pin = MODEL["files"]["tokenizer.json"]
    raw = read_regular(model_file("tokenizer.json", output), pin["bytes"])
    require(digest(raw) == pin["sha256"], "wrong tokenizer")
    encoder = Tokenizer.from_str(raw.decode("utf-8"))
    encoder.no_padding()
    encoder.no_truncation()
    return encoder


def encode(encoder, prompt):
    prompt_digest(prompt)
    ids = tuple(encoder.encode(prompt, add_special_tokens=False).ids)
    request(ids, 0)  # Reject reserved ids and overflow before any inference.
    return ids


def engine(output):
    tree = fp.source_tree(output)
    dense.apply_patches(tree, output, dense.checked_patches(output))
    require(
        fp.source_digest(tree) == dense.PINS["verifier_source_digest"], "unexpected dense verifier"
    )
    return tree


def cpu_model(output):
    """Keep torch and its GGUF reader outside the caller and verifier environments."""
    from flashprove_tinyllama_answer import environment

    weights = os.environ.get("ZKPROBE_WEIGHTS")
    if weights:
        weights = Path(weights).resolve()
    else:
        weights = output / "weights"
        weights.mkdir()
        for name in ("fold.txt", "wsums.txt"):
            shutil.copyfile(KIT / name, weights / name)
        files = [model_file(name, output) for name in ("model.safetensors", "config.json")]
        require(files[0].parent == files[1].parent, "inconsistent model directory")
        python, versions = environment(output, "scales")
        write_json(output / "export-environment.json", versions)
        bounded(
            [
                python,
                "-I",
                dense.PROBE / "export_gguf.py",
                files[0].parent,
                weights / PINS["gguf"]["name"],
            ],
            output / "export",
            cpu_env(output),
            600,
            memory_stop=MAX_MEMORY,
        )
    python, versions = environment(output, "integer_model")
    write_json(output / "cpu-environment.json", versions)
    return python, weights


def cpu_env(output):
    return dict(
        PATH=os.environ["PATH"],
        HOME=str(output),
        PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="4",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="4",
    )


def extract(output, tree, cpu, ids, layers, *, check_all=False):
    """Separate process, fresh sequences, fixed arithmetic, no fitted scales."""
    import numpy as np

    python, weights = cpu
    output.mkdir()
    write_json(output / "tokens.json", dict(ids=ids, layers=layers, check_all=check_all))
    env = cpu_env(output)
    env["PYTHONPATH"] = str(tree / "integrations/vllm/integer_model")
    bounded(
        [python, "-sB", ZK / "activations.py", weights, output],
        output / "worker",
        env,
        5400,
        memory_stop=MAX_MEMORY,
    )
    with np.load(output / "features.npz", allow_pickle=False) as data:
        rows, choices = data["rows"], data["choices"]
    require(
        rows.shape == (len(ids), len(layers), 2, 2048)
        and rows.dtype == np.int64
        and choices.shape == (len(ids),)
        and choices.dtype == np.int64,
        "incomplete integer trace",
    )
    return rows, choices
