"""One local FlashProve key, fresh public requests, no activations in the proof package.

Runs on the GPU worker in the pinned CPU-model environment. The caller never
accepts this process's verdict. Each statement is checked again independently.
"""

import hashlib
import json
import os
import resource
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = Path.cwd()
sys.path[:0] = [
    str(HERE),
    str(HERE.parents[3] / "src/hallmark"),
    str(BASE / "src/integrations/vllm/integer_model"),
]

import torch  # noqa: E402
from activations import load, sha  # noqa: E402
from flashprobe import Probe, request  # noqa: E402

STAGE = BASE / "stage"
KEY = BASE / "dense-proof"
VERIFY_THREADS = 8  # The key and leaf use one additional thread each on the 16-CPU worker.


def timed(args, work, name):
    start = time.monotonic()
    with (work / f"{name}.log").open("xb") as stream:
        done = subprocess.run(
            args,
            cwd=work,
            env=dict(os.environ, HOME=str(KEY / "home"), TMPDIR=str(KEY / "tmp")),
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=300,
        )
    duration = time.monotonic() - start
    if done.returncode:
        raise RuntimeError(f"{name} returned {done.returncode}")
    return duration


def estimate(model, head, ids):
    """The score and successor are claims. Honest precomputation is optional for soundness."""
    observed = []

    def record(name, index, tensor):
        if name == "x" and index == head.layer:
            if tensor.dtype != torch.int64 or tuple(tensor.shape) != (len(ids) + 1, 2048):
                raise ValueError("unexpected stream")
            sums = tuple(tensor[1:].sum(dim=0).tolist())
            observed.append(head.project(sums, tuple(tensor[-1].tolist()), len(ids)))

    y = model.extend(model.new_sequence(), [1, *ids], record=record)
    (score,) = observed
    return score, int(y[-1])


def prove(model, head, item, name, public, logs, commitment):
    ids = tuple(item["tokens"])
    nonce, prompt = bytes.fromhex(item["challenge"]), bytes.fromhex(item["prompt_sha256"])
    request(ids, 0)
    work = BASE / name
    work.mkdir(mode=0o700)
    (work / "in").mkdir()
    start = time.monotonic()
    score, successor = estimate(model, head, ids)
    req = work / "in/example.req"
    req.write_bytes(request(ids, successor))
    statement = head.statement(len(ids), score, nonce, prompt)
    (work / "hz21.bin").write_bytes(statement)
    times = dict(prepass=time.monotonic() - start)
    proof = work / "out/example.proof"
    y = work / "out/example.y"
    try:
        times["prove"] = timed(
            [
                STAGE / "hc/cp_prove",
                "-isk",
                KEY / "isk",
                "-public-weights",
                STAGE / "public-seed.bin",
                "-in",
                work / "in",
                "-out",
                work / "out",
            ],
            work,
            "prove",
        )
        if y.read_bytes() != bytes(4):
            raise ValueError("unexpected next token file")
        times["verify"] = timed(
            [
                STAGE / "hc/cp_verify",
                KEY / "config",
                KEY / "ivk",
                req,
                y,
                proof,
                "-id",
                commitment,
                "-j",
                str(VERIFY_THREADS),
            ],
            work,
            "verify",
        )
        if (work / "verify.log").read_bytes().splitlines()[-1] != b"YES":
            raise ValueError("native verifier refused the request")
    finally:
        for path in work.glob("*.log"):
            shutil.copyfile(path, logs / f"{name}-{path.name}")
    shutil.copyfile(proof, public / f"{name}.proof")
    (public / f"{name}.claim").write_bytes(struct.pack("<qI", score, successor))
    return dict(
        name=name,
        seconds=times,
        proof_bytes=proof.stat().st_size,
        proof_sha256=sha(proof),
        statement_sha256=hashlib.sha256(statement).hexdigest(),
        request_sha256=sha(req),
    )


def main(caller, output):
    jobs = json.loads(caller.read_bytes())
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 16:
        raise ValueError("expected 1 to 16 public challenges")
    if len({x["challenge"] for x in jobs}) != len(jobs):
        raise ValueError("repeated challenge")
    profile = json.loads((HERE / "profile.json").read_bytes())
    if sha(HERE / "head.json") != profile["head_sha256"]:
        raise ValueError("wrong classifier")
    params = json.loads((HERE / "head.json").read_bytes())
    params["coefficients"] = tuple(params["coefficients"])
    head = Probe(**params)
    commitment = profile["commitment_id"]
    if (KEY / "commitment-id.txt").read_text().strip() != commitment:
        raise ValueError("wrong enrollment")
    start = time.monotonic()
    model = load(STAGE / "weights", BASE / "cpu")
    costs = dict(
        load_seconds=time.monotonic() - start, verify_request_threads=VERIFY_THREADS, cases=[]
    )
    public = output / "pending"
    public.mkdir()
    shutil.copyfile(KEY / "ivk/key.bin", public / "key.bin")
    shutil.copyfile(KEY / "ivk/leaf/0.bin", public / "leaf.bin")
    for index, item in enumerate(jobs):
        row = prove(model, head, item, f"{index:02}", public, output, commitment)
        costs["cases"].append(row)
        print(json.dumps(row), flush=True)
    costs["peak_child_kib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    (output / "timing.json").write_text(json.dumps(costs, indent=2) + "\n")
    public.rename(output / "proofs")


if __name__ == "__main__":
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    with torch.inference_mode():
        main(*(Path(x).resolve() for x in sys.argv[1:]))
