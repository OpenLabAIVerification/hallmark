import json
from pathlib import Path

import pytest

from hallmark_demo.catalog import CATALOG, DEMO_SHA256, plan, retained_path


def test_only_local_verification_of_pinned_caller(root):
    assert all(w.paid_ceiling is None for w in CATALOG.values())
    (root / "runs/hz21-demo/proofs").mkdir(parents=True)
    job = plan(root, CATALOG["zkprobe"], {}, Path("/tool/uv"))
    assert not job["paid"]
    cmd = job["command"]
    assert cmd[-1] == "--controls"
    assert cmd[cmd.index("--caller-sha256") + 1] == DEMO_SHA256
    assert cmd[cmd.index("scripts/run_zkprobe.py") + 1] == "verify"
    for field in ("caller", "runner", "max_cost"):
        with pytest.raises(ValueError):
            plan(root, CATALOG["zkprobe"], {field: "anything"}, Path("/tool/uv"))


def test_local_run_uses_the_caller_receipt_outside_the_worker(root):
    run = root / "runs/hz21-run-abc12345"
    proofs = run / "worker/proofs"
    proofs.mkdir(parents=True)
    pin = "f" * 64
    stage = dict(directory="public-" + run.name, caller_sha256=pin)
    (run / "stage.json").write_text(json.dumps(stage))
    (proofs / "stage.json").write_text(json.dumps(stage | dict(caller_sha256="b" * 64)))

    def command(path):
        return plan(root, CATALOG["zkprobe"], {"proofs": str(path)}, Path("uv"))["command"]

    assert command(run)[-6:] == [
        str(run / "caller.json"),
        "--caller-sha256",
        pin,
        "--proofs",
        str(proofs),
        "--controls",
    ]
    assert DEMO_SHA256 in command(proofs)
    for bad in (dict(directory="other"), dict(caller_sha256="bad")):
        (run / "stage.json").write_text(json.dumps(stage | bad))
        with pytest.raises(ValueError, match="caller pin"):
            command(run)
    (run / "stage.json").unlink()
    (run / "stage.json").symlink_to(proofs / "stage.json")
    with pytest.raises(ValueError, match="unsafe"):
        command(run)


def test_command_arrays_and_unknown_parameters(root):
    args = plan(root, CATALOG["classifiers-circle"], {}, Path("/tool/uv"))
    assert args["command"] == [
        "/tool/uv",
        "run",
        "--locked",
        "--python",
        "3.12.12",
        "--extra",
        "train",
        "python",
        "scripts/run_circle_e2e.py",
    ]
    assert args["paid"] is False
    with pytest.raises(ValueError):
        plan(root, CATALOG["classifiers-circle"], {"command": "sh"}, Path("/tool/uv"))
    with pytest.raises(ValueError):
        plan(root, CATALOG["zkprobe"], {"proofs": False}, Path("/tool/uv"))


def test_retained_inputs_cannot_escape_runs_or_follow_symlinks(root, tmp_path):
    with pytest.raises(ValueError):
        retained_path(root, "../other", True)
    target = root / "runs/retained"
    target.mkdir()
    link = root / "runs/link"
    link.symlink_to(target)
    with pytest.raises(ValueError):
        retained_path(root, str(link), True)
    assert retained_path(root, "runs/retained", True) == target


def test_retained_composition_has_no_paid_execution(root):
    from hallmark_demo.catalog import WORKFLOWS

    assert WORKFLOWS[0].id == "zkprobe"
    (root / "runs/llm").mkdir()
    composed = plan(root, CATALOG["composed-circle"], {"llm_run": "runs/llm"}, Path("/tool/uv"))
    assert composed["paid"] is False and composed["ceiling"] == "0"
    assert composed["command"][-2:] == ["--flashprove-case", str(root / "runs/llm")]


def test_composed_preflight_needs_only_retained_run_storage(root, monkeypatch):
    from collections import namedtuple

    from hallmark_demo import catalog

    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(catalog.shutil, "disk_usage", lambda _: usage(0, 0, 20 * 1024**3))
    checks = catalog.preflight(root, CATALOG["composed-circle"], Path("/tool/uv"))
    storage = next(c for c in checks if c["label"] == "Free storage")
    assert storage["ok"] and storage["detail"].endswith("/ 12 GiB required")
