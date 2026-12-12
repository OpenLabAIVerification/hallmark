"""Public-only, allocation-gated staging of the fixed SASH proof comparison."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stage_sash_slurm as stage


def test_sash_allocation_required(tmp_path):
    result = subprocess.run(
        ["bash", stage.ROOT / stage.SASH / "slurm/run.sh"],
        cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin"},
        capture_output=True,
    )
    assert result.returncode and b"Slurm allocation required" in result.stderr
    assert not list(tmp_path.iterdir())


def test_sash_public_stage_and_device_check(tmp_path, monkeypatch):
    def acquire(url, path, pin, local):
        if path.name == "reference-manifest.json":
            path.write_text(json.dumps({"assets": {"llm-proofs.tar.gz": {"members": {}}}}))
        else:
            assert path.name == "proofs.tar.gz"
            path.write_bytes(b"fixture")

    def parameters(previous, out):
        assert (previous / "proofs.tar.gz").read_bytes() == b"fixture"
        (out / "kernel-params.tar.gz").write_bytes(b"")
        (out / "kernel-params-inventory.json").write_bytes(b"{}")

    monkeypatch.setattr(stage.zk, "acquire", acquire)
    monkeypatch.setattr(stage.gpu, "kernel_parameters", parameters)
    pin = stage.prepare(tmp_path, None)
    manifest = tmp_path / "stage.sha256"
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == pin
    files = set()
    for line in manifest.read_text().splitlines():
        digest, name = line.split("  ")
        files.add(name)
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest
    assert files == {
        str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file() and p != manifest
    }
    assert not any(name.endswith(".safetensors") or "proofs.tar" in name for name in files)
    for name in ("benchmark.py", "generate.py"):
        text = (tmp_path / name).read_text()
        compile(text, name, "exec")
        if name == "benchmark.py":
            assert '"H100" in device' in text and '"H200" in device' not in text
        else:
            assert "/work/" not in text and "/persist" not in text
