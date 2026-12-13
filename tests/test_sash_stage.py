"""Public-only, allocation-gated staging of the fixed SASH proof comparison."""

import hashlib
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/probes/sash"))
import check_response
import sash_pause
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


def test_sash_rejects_replaced_calibration_before_staging(tmp_path):
    bad = tmp_path / "attn-ranges.json"
    bad.write_bytes(b"{}")
    with pytest.raises(ValueError, match="changed enrolled calibration"):
        stage.prepare(tmp_path / "out", None, bad)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("paused", [False, True])
def test_sash_public_stage_and_device_check(tmp_path, monkeypatch, paused):
    def acquire(url, path, pin, local):
        assert not paused
        if path.name == "reference-manifest.json":
            path.write_text(json.dumps({"assets": {"llm-proofs.tar.gz": {"members": {}}}}))
        else:
            assert path.name == "proofs.tar.gz"
            path.write_bytes(b"fixture")

    def parameters(previous, out):
        assert not paused
        assert (previous / "proofs.tar.gz").read_bytes() == b"fixture"
        (out / "kernel-parameters").mkdir()
        (out / "kernel-parameters/fixed.json").write_bytes(b"fixture")
        (out / "kernel-params.tar.gz").write_bytes(b"")
        (out / "kernel-params-inventory.json").write_bytes(b"{}")

    monkeypatch.setattr(stage.zk, "acquire", acquire)
    monkeypatch.setattr(stage.gpu, "kernel_parameters", parameters)
    calibration = tmp_path / "ranges"
    calibration.write_bytes(b"fixture")
    fixture_sha = hashlib.sha256(calibration.read_bytes()).hexdigest()
    instruction = None
    if paused:
        instruction = (sash_pause.enrollment(0)[0], *sash_pause.shape_profile())
    monkeypatch.setattr(stage.composed_input, "case", lambda: {"calibration_sha256": fixture_sha})
    tmp_path = tmp_path / "stage"
    tmp_path.mkdir()
    pin = stage.prepare(tmp_path, None, calibration, instruction=instruction)
    case = stage.SASH / "response-case.json"
    plan = stage.SASH / "response-plan.txt"
    if paused:
        raw, program, _ = instruction
        assert (tmp_path / case).read_bytes() == raw
        assert (tmp_path / plan).read_bytes() == program
        pins = json.loads((tmp_path / "kernel-params-inventory.json").read_bytes())
        with tarfile.open(tmp_path / "kernel-params.tar.gz") as tar:
            assert len(pins) == len(tar.getnames()) == 23
            for root in json.loads(raw)["expected_roots"]:
                name = f"params/{root['tag']}.fixed.json"
                data = tar.extractfile(name).read()
                assert pins[name] == dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
                params = json.loads(data)["params"]
                key = check_response.shape_key(params, root["frac_per_head"])
                assert key == root["shape_key"]
    else:
        for path in (case, plan):
            assert (tmp_path / path).read_bytes() == (stage.ROOT / path).read_bytes()
    assert (tmp_path / "attn-ranges.json").read_bytes() == calibration.read_bytes()
    assert not (tmp_path / "kernel-parameters").exists()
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


def test_packaging_preserves_generated_report_and_binds_final_binaries(tmp_path):
    probe = stage.ROOT / stage.SASH
    case = stage.composed_input.case()
    generated = b'{"kernel_count":77}\n'
    (tmp_path / "kernel-build.json").write_bytes(generated)
    binaries = ("zk-prover-cuda", "zk-prover-simd")
    for name in (
        *binaries,
        "benchmark.py",
        "check_response.py",
        "relation.py",
        "response-case.json",
    ):
        (tmp_path / name).write_bytes(name.encode())
    native = tmp_path / "native"
    native.mkdir()
    for name in ("prompt_ids", "answer_ids", "input_ids", "attn-ranges"):
        (native / f"{name}.json").write_bytes(b"[]")
    manifest = {
        "spec": case["spec"],
        "ids_from": {},
        "attn_ranges": {"sha256": case["calibration_sha256"]},
        "files": {},
    }
    for name in [f"witness_B0_L{i}" for i in range(22)] + ["head_B0"]:
        (native / name).mkdir()
        (native / name / "manifest.json").write_text(json.dumps(manifest))
    subprocess.run(
        [sys.executable, "-I", probe / "slurm/inputs.py", "job"], cwd=tmp_path, check=True
    )
    assert (tmp_path / "kernel-generation.json").read_bytes() == generated
    build = json.loads((tmp_path / "kernel-build.json").read_bytes())
    inputs = json.loads((tmp_path / "protocol.json").read_bytes())["inputs"]
    assert build == dict(kernel_count=77, binaries={k: inputs[k] for k in binaries})
    for name, digest in inputs.items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest
