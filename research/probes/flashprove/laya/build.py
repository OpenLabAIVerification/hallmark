"""One reproducible build recipe for Mac and a Slurm compute node. Run in a new directory."""

import json
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "model.json").read_bytes())["table"]
MAC = platform.system() == "Darwin"


def compile_all(tree, cuda):
    flags = [
        "clang++" if MAC else "g++",
        "-std=c++20",
        "-O3",
        "-DBLK_FIELD=2",
        "-fstack-protector-strong",
        "-Wall",
        "-Wextra",
        "-pthread",
        "-I",
        tree / "blocks",
        f'-DHLY_CONFIG="{PINS["configuration"]}"',
        f'-DHLY_ID="{PINS["commitment"]}"',
    ]
    if MAC:
        gpu = ["-framework", "Accelerate"]
    else:
        gpu = [
            "-DHLY_CUDA",
            "-I",
            cuda / "include",
            "-L",
            cuda / "lib",
            f"-Wl,-rpath,{cuda}/lib",
            "-lcublas",
            "-lcudart",
        ]
    for name, file, extra in [
        ("commit", "commit.cpp", []),
        ("verify", "engine.cpp", ["-DHLY_VERIFY"]),
        ("prove", "engine.cpp", gpu),
    ]:
        subprocess.run([*flags, HERE / file, "-o", name, *extra], check=True)
    subprocess.run(["./commit"], check=True)


def exporter(uv):
    # Reuse the two locked binary wheel entries from 0094. No torch or model imports.
    platform_id = "macos-arm64" if MAC else "linux-x86_64"
    full = HERE.parent / f"tinyllama/requirements/scales-{platform_id}.txt"
    entries = full.read_text().replace("\\\n", "").splitlines()
    subset = [s for s in entries if s.startswith(("numpy==", "safetensors=="))]
    if len(subset) != 2:
        raise ValueError("incomplete export lock")
    Path("export.txt").write_text("\n".join(subset) + "\n")
    subprocess.run([uv, "venv", "-p", "3.13", "venv"], check=True)
    subprocess.run(
        [
            uv,
            "pip",
            "install",
            "-p",
            "venv/bin/python",
            "--no-deps",
            "--only-binary=:all:",
            "--require-hashes",
            "-r",
            "export.txt",
        ],
        check=True,
    )


if __name__ == "__main__":
    compile_all(Path(sys.argv[1]), Path(sys.argv[2]))
    exporter(sys.argv[3])
