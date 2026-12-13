"""Make a new, public-input-only Slurm stage. This command never submits jobs."""

import hashlib
import tempfile
from pathlib import Path

from hallmark._worker import read_regular, write_new

ROOT = Path(__file__).resolve().parents[1]
FLASH = Path("research/probes/flashprove")
FILES = (
    Path("Makefile"),
    Path("research/probes/sash/response-case.json"),
    FLASH / "source.json",
    *(FLASH / "slurm" / n for n in ("prepare.py", "run.sh", "cuda13-linux.lock")),
    *(FLASH / "readout" / n for n in ("hp21.patch", "profile.json")),
    *(
        FLASH / "tinyllama" / n
        for n in (
            "patches.json",
            "prover.patch",
            "tools.patch",
            "verifier.patch",
            "kit.json",
            "enrollment.json",
            "export_gguf.py",
            "gpu_job.sh",
            "requirements/scales-linux-x86_64.txt",
        )
    ),
    *(
        FLASH / "tinyllama/kit" / n
        for n in (
            "policy.txt",
            "KL.bin",
            "layout.txt",
            "fold.txt",
            "wsums.txt",
        )
    ),
)


def stage(folder, files=FILES, *, request=None):
    pins = []
    for path in files:
        (folder / path).parent.mkdir(exist_ok=True, parents=True)
        raw = read_regular(ROOT / path, 4 << 20)
        write_new(folder / path, raw)
        pins.append(f"{hashlib.sha256(raw).hexdigest()}  {path}\n")
    if request is not None:
        write_new(folder / "caller", request)
        pins.append(f"{hashlib.sha256(request).hexdigest()}  caller\n")
    data = "".join(pins).encode()
    write_new(folder / "stage.sha256", data)
    return hashlib.sha256(data).hexdigest()


if __name__ == "__main__":
    (ROOT / "runs").mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(dir=ROOT / "runs", prefix="flashprove-stage-"))
    print(f"Manifest SHA-256 {stage(out)}")
    print(f"Outputs: {out}")
