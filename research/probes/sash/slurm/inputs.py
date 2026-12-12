"""Public inputs only. All weights, witness tensors and binary builds stay in job scratch."""

import json
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from run_llm_e2e import PROBE, require, sha, witness_archive, write_json

ROOT = Path.cwd()
CASE = json.loads((PROBE / "response-case.json").read_bytes())


def fetch(url, dest, pin):
    subprocess.run(
        ["curl", "-qfsSL", "--proto", "=https", "--max-time", "480", "-o", dest, url],
        check=True,
    )
    require(
        dest.stat().st_size == pin["bytes"] and sha(dest) == pin["sha256"],
        f"changed input {dest.name}",
    )


def source():
    pin = CASE["source"]
    fetch(pin["url"], ROOT / "source.tar.gz", pin)
    with tarfile.open("source.tar.gz") as tar:
        tar.extractall("unpack", filter="data")
    (tree,) = Path("unpack").iterdir()
    tree.rename("source")
    Path("source/.source-commit").write_text(pin["revision"] + "\n")
    print(pin["revision"])


def model():
    pin = CASE["model"]
    Path("model").mkdir()
    for name, spec in pin["files"].items():
        url = f"https://huggingface.co/{pin['id']}/resolve/{pin['revision']}/{name}"
        fetch(url, ROOT / "model" / name, spec)


def job():
    witness_archive(ROOT / "native", CASE, ROOT)
    # Keep the generator's report intact. The final report also binds both binaries.
    generated = (ROOT / "kernel-build.json").rename(ROOT / "kernel-generation.json")
    build = json.loads(generated.read_bytes())
    build["binaries"] = {name: sha(ROOT / name) for name in ("zk-prover-simd", "zk-prover-cuda")}
    write_json(ROOT / "kernel-build.json", build)
    expected = dict(
        schema_id="hallmark.sash-response-expectations/1",
        roots=CASE["expected_roots"],
        prompt_ids=CASE["prompt_ids"],
        answer_ids=CASE["answer_ids"],
        binary_sha256=build["binaries"]["zk-prover-simd"],
    )
    write_json(ROOT / "expected.json", expected)
    write_json(ROOT / "expected-roots.json", expected["roots"])
    write_json(
        ROOT / "benchmark.json", dict(repetitions=1, worker_seconds=2550, max_rss_bytes=144 << 30)
    )
    names = (
        "zk-prover-simd",
        "zk-prover-cuda",
        "benchmark.py",
        "check_response.py",
        "relation.py",
        "expected.json",
        "expected-roots.json",
        "kernel-build.json",
        "inventory.json",
        "benchmark.json",
        "response-case.json",
        "inputs.tar.gz",
    )
    write_json(
        ROOT / "protocol.json",
        dict(
            max_single_file_bytes=2 << 30,
            threads=4,
            inputs={name: sha(ROOT / name) for name in names},
        ),
    )


if __name__ == "__main__":
    {"source": source, "model": model, "job": job}[sys.argv[1]]()
