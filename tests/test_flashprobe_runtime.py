"""Public inputs, proof transport and native return contract. No model or GPU required."""

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import run_zkprobe as driver
import zkprobe_verify as zk
from stage_flashprove_slurm import stage_zkprobe


class Encoder:
    def encode(self, text, *, add_special_tokens):
        assert not add_special_tokens
        return SimpleNamespace(ids=[ord(c) for c in text])


def test_enrollment_and_frozen_study():
    profile, head = zk.enrollment()
    assert len(head.coefficients) == 2048 and head.threshold == -117802
    assert head.layer == 12 and head.pool == "mean"
    assert profile["format"] == "HZ21" and profile["slots"] == 64
    zk.pinned(zk.ZK / "hz21.patch", profile["patch_sha256"], 65536)
    protocol = json.loads(zk.pinned(zk.ZK / "protocol.json", profile["protocol_sha256"], 16384))
    for name, hexdigest in protocol["sources"].items():
        assert zk.sha(zk.ZK.parents[3] / name) == hexdigest, name


def test_caller_owns_text_and_fresh_challenges(monkeypatch, tmp_path):
    monkeypatch.setattr(zk, "tokenizer", lambda _: Encoder())
    caller = zk.new_caller(["same", "same"])
    first, second = zk.challenges(caller, tmp_path)
    assert first.tokens == second.tokens and first.nonce != second.nonce
    assert first.prompt == hashlib.sha256(b"same").digest()
    for change in ({"profile": "0" * 64}, {"x": 1}, {"requests": []}):
        with pytest.raises(ValueError):
            zk.challenges(caller | change, tmp_path)
    for bad in (first.nonce.hex(), "0" * 64, "A" * 64, False, "ab" * 31, "ab" * 33):
        caller["requests"][1]["challenge"] = bad
        with pytest.raises(ValueError):
            zk.challenges(caller, tmp_path)
    for bad in ([], ["x"] * 17):
        with pytest.raises(ValueError):
            zk.new_caller(bad)


def test_separate_commit_and_proof_stages(monkeypatch, tmp_path):
    enrollment = tmp_path / "enroll"
    enrollment.mkdir()
    stage_zkprobe(enrollment)
    assert not (enrollment / "caller").exists()
    assert not any(enrollment.rglob("head.json"))
    monkeypatch.setattr(zk, "tokenizer", lambda _: Encoder())
    stage, pin, caller_pin = driver.prepare(tmp_path, ["example"])
    assert caller_pin == zk.sha(tmp_path / "caller.json")
    assert caller_pin == json.loads((tmp_path / "stage.json").read_bytes())["caller_sha256"]
    assert zk.sha(stage / "stage.sha256") == pin
    caller = json.loads((tmp_path / "caller.json").read_bytes())
    (public,) = json.loads((stage / "caller").read_bytes())
    assert set(public) == {"tokens", "prompt_sha256", "challenge"}
    assert public["challenge"] == caller["requests"][0]["challenge"]
    assert public["tokens"] == list(b"example")
    manifest = {}
    for line in (stage / "stage.sha256").read_text().splitlines():
        digest, name = line.split()
        assert name not in manifest and zk.sha(stage / name) == digest
        manifest[name] = digest
    assert {"stage.sha256", *manifest} == {
        str(p.relative_to(stage)) for p in stage.rglob("*") if p.is_file()
    }
    assert all(
        p == "caller"
        or p == "src/hallmark/flashprobe.py"
        or p.startswith("research/probes/flashprove/")
        for p in manifest
    )
    assert all(
        Path(p).name not in {"train.tsv", "caller.json", "demo-caller.json", "examples.json"}
        for p in manifest
    )


def package(tmp_path, n=1):
    root = tmp_path / "public"
    root.mkdir()
    for name in ("key.bin", "leaf.bin"):
        (root / name).write_bytes(b"fixture")
    for i in range(n):
        (root / f"{i:02}.claim").write_bytes(zk.CLAIM.pack(-5, 2))
        (root / f"{i:02}.proof").write_bytes(b"fixture")
    return root


@pytest.mark.parametrize("kind", ["missing", "extra", "link", "short", "long", "empty", "large"])
def test_only_regular_bounded_proof_inputs(tmp_path, kind):
    root = package(tmp_path)
    claim, proof = root / "00.claim", root / "00.proof"
    if kind == "missing":
        claim.unlink()
    elif kind == "extra":
        (root / "profile.json").write_text("{}")
    elif kind == "link":
        proof.unlink()
        proof.symlink_to(claim)
    elif kind == "short":
        claim.write_bytes(b"short")
    elif kind == "long":
        claim.write_bytes(bytes(zk.CLAIM.size + 1))
    elif kind == "empty":
        proof.write_bytes(b"")
    else:
        with proof.open("wb") as stream:
            stream.truncate(zk.MAX_PROOF + 1)
    with pytest.raises((ValueError, OSError)):
        zk.copy_public(root, tmp_path, 1)


def native_line():
    profile, _ = zk.enrollment()
    return (
        f"result-v1 status=0 claim=exact-match id={profile['commitment_id']} "
        f"bits=128 work=32 record=1 r=2 e=3 T=64 tokens=3..3 y=no policy=exact-match "
        "cap=0 above-clip=0 stages=key,leaf,request leaf=0 "
        f"build={profile['verifier_source_digest']}\nYES\n"
    )


def test_demand_whole_native_statement():
    profile, _ = zk.enrollment()
    text = native_line()
    assert zk.accepted(0, text, profile, 2)
    assert not zk.accepted(1, text, profile, 2)
    assert not zk.accepted(0, text, profile, 1)
    for field in text.split()[1:]:
        assert not zk.accepted(0, text.replace(field, field + "!"), profile, 2)
    for altered in (
        "YES\n",
        text + "extra",
        text.replace("id=", "id=foo id="),
        text.replace("T=", "bad T="),
    ):
        assert not zk.accepted(0, altered, profile, 2)


def test_failed_second_proof_yields_no_decisions(monkeypatch, tmp_path):
    monkeypatch.setattr(zk, "tokenizer", lambda _: Encoder())
    monkeypatch.setattr(zk, "build", lambda *_: "fixture")
    replies = iter([(0, native_line(), 0.1), (1, "NO: proof-refused", 0.1)])
    monkeypatch.setattr(zk, "native", lambda *_: next(replies))
    caller = tmp_path / "caller.json"
    caller.write_text(json.dumps(zk.new_caller(["aa", "bb"])))
    with pytest.raises(ValueError, match="request 01"):
        zk.verify(caller, package(tmp_path, 2), tmp_path, caller_sha256=zk.sha(caller))
    assert not (tmp_path / "result.json").exists()


def test_no_resubmission_on_failed_job(monkeypatch, tmp_path):
    calls = []

    def executor(argv, **kwargs):
        calls.append(argv[1])
        return {"sync": "ok", "submit": "7", "status": "JobState=FAILED", "logs": "failed"}[argv[1]]

    monkeypatch.setattr(driver.subprocess, "check_output", executor)
    with pytest.raises(ValueError, match="ended FAILED"):
        driver.run_stage("runner", tmp_path / "stage", "0" * 64, tmp_path)
    assert calls == ["sync", "submit", "status", "logs"]
    assert (tmp_path / "job.log").read_text() == "failed\n"
    assert driver.job_state("  7 COMPLETED 00:01", "7") == "COMPLETED"
    with pytest.raises(ValueError):
        driver.job_state("  17 COMPLETED 00:01", "7")


def test_wrong_refusal_or_exit_is_inconclusive():
    reason = "NO: proof-refused"
    for name, code, text in (
        ("score", 0, reason),
        ("nonce", -9, reason),
        ("corrupt-proof", 1, ""),
        ("other-model", 1, reason),
        ("old-format", 1, reason),
        ("shifted-equation", 1, reason),
        ("score", 1, "NO: unknown"),
    ):
        with pytest.raises(ValueError):
            zk.check_refusal(name, code, text)


def test_pinned_demo_rejects_substituted_caller(monkeypatch, tmp_path):
    path = tmp_path / "demo-caller.json"
    path.write_text(json.dumps(zk.new_caller(["same"])))
    monkeypatch.setattr(zk, "ZK", tmp_path)
    monkeypatch.setattr(zk, "enrollment", lambda: ({}, None))
    with pytest.raises(ValueError, match="demo caller pin"):
        zk.verify(path, tmp_path, tmp_path)
    other = path.rename(tmp_path / "other.json")
    with pytest.raises(ValueError, match="requires the pre-submission --caller-sha256"):
        zk.verify(other, tmp_path, tmp_path)
    with pytest.raises(ValueError, match="external caller pin"):
        zk.verify(other, tmp_path, tmp_path, caller_sha256=zk.DEMO_SHA256)
    with pytest.raises(ValueError, match="expected a local proof directory"):
        zk.verify(other, tmp_path / "missing", tmp_path, caller_sha256=zk.sha(other))


def test_run_keeps_the_original_caller_pin(monkeypatch, tmp_path):
    def replace_caller(runner, stage, manifest, output, build):
        (output / "caller.json").write_text(json.dumps(zk.new_caller(["other"])))
        return tmp_path

    monkeypatch.setattr(zk, "tokenizer", lambda _: Encoder())
    monkeypatch.setattr(driver, "scratch", lambda _: tmp_path)
    monkeypatch.setattr(driver, "run_stage", replace_caller)
    monkeypatch.setattr(sys, "argv", ["zkprobe", "run", "--runner", "fake", "--prompt", "test"])
    with pytest.raises(ValueError, match="external caller pin"):
        driver.main()


def test_control_builds_are_isolated_and_must_all_succeed(monkeypatch, tmp_path):
    tree = tmp_path / "main"
    layer = Path("verifier/src/vf_layers_check.inc")
    (tree / layer).parent.mkdir(parents=True)
    (tree / layer).write_text("original")
    expected = "affC(eI(-blk::hz21().score))"
    profile, _ = zk.enrollment()

    def patch(src, output, patches):
        if patches:
            (src / layer).write_text(expected)

    def compile_one(src, output, digest, name):
        if name == "shift":
            raise ValueError("control compiler failed")
        return output / name, {"source_digest": digest}

    monkeypatch.setattr(zk.fp, "source_tree", lambda *a, **k: tree)
    monkeypatch.setattr(zk.fp, "source_digest", lambda src: zk.sha(src / layer))
    monkeypatch.setitem(zk.dense.PINS, "verifier_source_digest", zk.sha(tree / layer))
    monkeypatch.setattr(zk.dense, "checked_patches", lambda output: [])
    monkeypatch.setattr(zk.dense, "apply_patches", patch)
    monkeypatch.setattr(zk.fp, "build_verifier", compile_one)
    with pytest.raises(ValueError, match="control compiler failed"):
        zk.build(tmp_path, profile, controls=True)
    assert (tmp_path / "h821-src" / layer).read_text() == "original"
    assert (tree / layer).read_text() == expected
    assert (tmp_path / "shift-src" / layer).read_text() == "affC(eI(-blk::hz21().score + 1))"
    assert not (tmp_path / "build.json").exists()


def test_private_build_pin_excludes_only_fresh_caller(tmp_path):
    import runpy
    import shutil

    module = runpy.run_path(str(zk.ZK.parent / "slurm/prepare.py"))
    root = tmp_path / "build"
    root.mkdir(mode=0o700)
    (root / "cuda").mkdir(mode=0o700)
    hc = root / "hc"
    hc.mkdir(mode=0o700)
    for name in ("cp_verify", "cp_commit", "cp_prove", "cp_prove.build"):
        program = hc / name
        program.write_bytes(b"fixture")
        program.chmod(0o600)
    gpu = tmp_path / "host"
    gpu.write_text("test device and driver")
    manifest = tmp_path / "stage.sha256"

    def pin():
        return module["build_pin"](root, manifest, gpu)

    manifest.write_text("aaa  source\nbbb  caller\n")
    expected = pin()
    # Stash on a shared filesystem, then restore to the original private run path.
    saved = shutil.copytree(root, tmp_path / "cache")
    assert module["build_pin"](saved, manifest, gpu) != expected
    shutil.rmtree(root)
    shutil.copytree(saved, root)
    assert pin() == expected
    manifest.write_text("aaa  source\nccc  caller\n")
    assert pin() == expected
    for target in [manifest, gpu, hc / "cp_prove", hc / "cp_verify", hc / "cp_commit"]:
        raw = target.read_bytes()
        target.write_bytes(b"changed")
        assert pin() != expected
        target.write_bytes(raw)
    (root / "cuda/lib.so").symlink_to(gpu)
    with pytest.raises(ValueError, match="external"):
        pin()
    (root / "cuda/lib.so").unlink()
    root.chmod(0o755)
    with pytest.raises(ValueError, match="private"):
        pin()


def test_reuse_requires_caller_pin_and_worker_confirmation(tmp_path, monkeypatch):
    stage = tmp_path / "stage"
    expected = "9:" + "a" * 64
    calls = []

    def executor(argv, **kwargs):
        calls.append(argv)
        if argv[1] == "fetch":
            (tmp_path / "worker").mkdir()
            (tmp_path / "worker/build-pin.txt").write_text("9:" + "b" * 64)
        return {
            "sync": "ok",
            "submit": "10",
            "status": "JobState=COMPLETED",
            "logs": "",
            "fetch": "",
        }[argv[1]]

    monkeypatch.setattr(driver.subprocess, "check_output", executor)
    for build in ("0:" + "a" * 64, "save extra", "dir/file", expected + " ", expected[:-1]):
        with pytest.raises(ValueError, match="invalid private build pin"):
            driver.run_stage("runner", stage, "f" * 64, tmp_path, build)
    assert not calls
    with pytest.raises(ValueError, match="did not use"):
        driver.run_stage("runner", stage, "f" * 64, tmp_path, expected)
    assert calls[1][-1].endswith("hz21 " + expected)
    assert "0:15:00" in calls[1]
