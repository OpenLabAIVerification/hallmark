"""Public staging, fixed HP21 caller and absence of an implicit provider."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import flashprove_readout as readout
import stage_flashprove_slurm as slurm


def test_stage_is_explicit_and_never_takes_checkpoints_or_credentials(tmp_path):
    sha = slurm.stage(tmp_path)
    data = (tmp_path / "stage.sha256").read_bytes()
    assert hashlib.sha256(data).hexdigest() == sha
    paths = {f.relative_to(tmp_path) for f in tmp_path.rglob("*") if f.is_file()}
    assert paths == set(slurm.FILES) | {Path("stage.sha256")}
    for line in data.decode().splitlines():
        h, name = line.split()
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == h
        assert Path(name) == Path("Makefile") or (
            name.startswith("research/probes/")
            and Path(name).suffix in {".lock", ".py", ".sh", ".json", ".txt", ".patch", ".bin"}
        )
    with pytest.raises(FileExistsError):
        slurm.stage(tmp_path)
    job = tmp_path / slurm.FLASH / "slurm/run.sh"
    stopped = subprocess.run(
        ["bash", job], cwd=tmp_path, env={"PATH": "/usr/bin:/bin"}, capture_output=True
    )
    assert stopped.returncode and b"Slurm allocation required" in stopped.stderr
    assert not (tmp_path / "results").exists()


def test_version_and_patch_are_independent_of_the_dense_base():
    p = readout.PROFILE
    assert (
        hashlib.sha256((readout.PROBE / "hp21.patch").read_bytes()).hexdigest() == p["patch_sha256"]
    )
    assert p["version"] == "HP21"
    assert p["verifier_source_digest"] != readout.dense.PINS["verifier_source_digest"]
    assert p["dense"]["request_sha256"] == hashlib.sha256(readout.base.request_bytes()).hexdigest()
    assert p["threshold"] == 0
    assert p["small"]["score"] == -627140546 and p["dense"]["score"] == -1349
    for name in readout.CASES:
        case = p[name]
        assert case["allow"] == int(case["score"] < 0)
        assert case["configuration"]["layout.txt"] != readout.base.KIT["files"]["layout.txt"]


def test_allocated_compute_only():
    authority = json.loads((slurm.ROOT / "research/AUTHORITY.json").read_bytes())
    scope = authority["autonomous_execution"]["zkprobe_196"]
    assert scope["paid_jobs"] is False and scope["max_cost_minor"] == 0
    assert scope["cluster"]["automatic_retries"] == 0


@pytest.mark.parametrize("name", readout.CASES)
def test_independently_pinned_claim_and_native_reply(name):
    profile = readout.PROFILE
    assert (
        hashlib.sha256((readout.PROBE / "profile.json").read_bytes()).hexdigest()
        == readout.PROFILE_SHA256
    )
    pins = profile[name]
    identity = pins["commitment_id"]
    score = pins["score"]
    readout.validate_claim(name, score, 1, identity)
    for args in [
        (score + 1, 1, identity),
        (score, True, identity),
        (float(score), 1, identity),
        (score, 1, "0" * 64),
        (score, 0, identity),
    ]:
        with pytest.raises(ValueError):
            readout.validate_claim(name, *args)
    small = name == "small"
    honest = (
        f"result-v1 status=0 claim=exact-match id={identity} bits=128 work=32 record=1 "
        f"r={pins['token']} e={pins['end']} T=64 tokens={'16..63' if small else '25..32'} "
        f"y={'yes' if small else 'no'} policy=exact-match stages=key,leaf,request "
        f"build={profile['verifier_source_digest']}\nYES\n"
    )
    assert readout.accepted(name, 0, honest)
    assert not readout.accepted(name, 1, honest)
    for original, altered in (
        ("YES", "NO"),
        ("YES", "YES\njunk"),
        ("id=", "id=other id="),
        (identity, "0" * 64),
        ("bits=128", "bits=16"),
        ("T=64", "T=32"),
        ("tokens=", "tokens=0"),
        ("status=0", "status=1"),
        ("key,leaf,request", "request"),
        ("y=", "y=bad"),
        ("build=", "build=changed"),
        ("claim=", "x claim="),
    ):
        assert not readout.accepted(name, 0, honest.replace(original, altered))
