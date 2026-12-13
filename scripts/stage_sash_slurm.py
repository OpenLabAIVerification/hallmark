"""Prepare the public #205 SASH job. Staging never submits or uploads anything."""

import hashlib
import json
import os
import tempfile
from pathlib import Path

import composed_input
import run_llm_gpu as gpu
import run_zkprobe as zk
from run_llm_e2e import require
from stage_flashprove_slurm import ROOT, stage

from hallmark._worker import json_new, read_regular, write_new

SASH = Path("research/probes/sash")
FILES = (
    Path("Makefile"),
    Path("scripts/run_llm_e2e.py"),
    Path("scripts/run_e2e.py"),
    Path("research/probes/flashprove/slurm/cuda13-linux.lock"),
    *(
        SASH / n
        for n in (
            "kernel-guard.patch",
            "check_exact_gemm.py",
            "exact-gemm.patch",
            "prepare_native.py",
            "check_response.py",
            "prove_response.py",
            "response-case.json",
            "response-plan.txt",
            "slurm/tools.lock",
            "slurm/run.sh",
            "slurm/inputs.py",
        )
    ),
)


def reference_parameters(work, cache):
    for local, filename, pin in [
        (
            "reference-manifest.json",
            "reference-manifest.json",
            {"sha256": zk.MANIFEST, "bytes": 522298},
        ),
        ("proofs.tar.gz", "llm-proofs.tar.gz", None),
    ]:
        if pin is None:
            pin = json.loads((work / "reference-manifest.json").read_bytes())["assets"][filename]
            json_new(work / "proof-inventory.json", pin["members"])
        zk.acquire(zk.RELEASE + filename, work / local, pin, cache / local if cache else None)
    gpu.kernel_parameters(work, work)


def instruction_parameters(work, shapes):
    """Use only the caller's public parameters, independent of both proof archives."""
    tags = [f"B0L{i}" for i in range(22)] + ["head"]
    require(shapes.keys() == set(tags), "invalid parameter roster")
    files = {}
    for tag in tags:
        target = work / f"{tag}.fixed.json"
        json_new(target, {"params": shapes[tag]["params"]})
        files[f"params/{target.name}"] = target
    pins = gpu.e2e.archive(files, work / "kernel-params.tar.gz")
    json_new(work / "kernel-params-inventory.json", pins)


def prepare(out, cache, calibration, *, instruction=None):
    expected = composed_input.case()["calibration_sha256"]
    ranges = read_regular(calibration, 1 << 20)
    require(hashlib.sha256(ranges).hexdigest() == expected, "changed enrolled calibration")
    extra = {}
    if instruction is not None:
        caller_case, plan, shapes = instruction
        extra = {SASH / "response-case.json": caller_case, SASH / "response-plan.txt": plan}
    stage(out, [name for name in FILES if name not in extra])
    for path, data in extra.items():
        write_new(out / path, data)
    write_new(out / "attn-ranges.json", ranges)
    with tempfile.TemporaryDirectory(dir=out) as name:
        work = Path(name)
        if instruction is None:
            reference_parameters(work, cache)
        else:
            instruction_parameters(work, shapes)
        for name in ("kernel-params.tar.gz", "kernel-params-inventory.json"):
            (work / name).rename(out / name)
    # Rebase the two worker paths onto a private job directory. Keep the H200 scripts unchanged.
    generator = (ROOT / SASH / "generate_kernels.py").read_text()
    require(
        generator.count('Path("/persist")') == 1 and generator.count('Path("/work/') == 3,
        "changed generator layout",
    )
    generator = generator.replace('Path("/persist")', "Path.cwd()").replace(
        'Path("/work/', 'Path.cwd().joinpath("'
    )
    worker = (ROOT / SASH / "benchmark_gpu.py").read_text()
    require(worker.count("H200") == 2, "changed worker device check")
    write_new(out / "generate.py", generator.encode())
    write_new(out / "benchmark.py", worker.replace("H200", "H100").encode())
    manifest = out / "stage.sha256"
    with manifest.open("a") as f:
        for name in (
            "attn-ranges.json",
            "generate.py",
            "benchmark.py",
            "kernel-params.tar.gz",
            "kernel-params-inventory.json",
            *extra,
        ):
            raw = read_regular(out / name, 4 << 20)
            f.write(f"{hashlib.sha256(raw).hexdigest()}  {name}\n")
    return hashlib.sha256(manifest.read_bytes()).hexdigest()


if __name__ == "__main__":
    calibration = os.getenv("SASH_CALIBRATION")
    require(calibration, "set SASH_CALIBRATION to the enrolled Mac attn-ranges.json")
    (ROOT / "runs").mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(dir=ROOT / "runs", prefix="sash-stage-"))
    print("Outputs:", out, flush=True)
    cache = os.getenv("ZKPROBE_INPUTS")
    print("Manifest SHA-256", prepare(out, Path(cache) if cache else None, Path(calibration)))
