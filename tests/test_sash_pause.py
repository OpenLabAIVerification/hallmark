"""Public literal-instruction example. Native proof acceptance has a separate gate."""

import json
import sys
import time
from pathlib import Path

import pytest

from hallmark._worker import digest
from hallmark.errors import HallmarkError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sash_pause as pause


def test_separate_prompt_and_both_signatures_bind(tmp_path):
    raw = pause.authorize(tmp_path)
    caller = json.loads((tmp_path / "caller.json").read_bytes())
    original = pause.composed_input.case()
    case = json.loads(raw)
    assert len(case["prompt_ids"]) == 25
    assert len(case["answer_ids"]) == 8 and case["answer_ids"][-1] == 2
    assert case["prompt"] != original["prompt"]
    for name in set(case) - {"prompt", "prompt_ids", "response", "answer_ids"}:
        assert case[name] == original[name]
    _, pins, parameters, policy = pause.enrollment(caller["start"])
    assert pins[pause.CASE] == digest(raw) != pause.composed_input.CASE_SHA256
    assert caller["prompt_key"] != caller["case_key"]
    enrollment = (tmp_path / "case.cbor").read_bytes()
    signed = (tmp_path / "policy.cbor").read_bytes()
    key, pkey = (bytes.fromhex(caller[k]) for k in ("case_key", "prompt_key"))
    kwargs = dict(
        case_sha256=parameters.case_sha256, verifier=parameters.verifier, stage="preflight"
    )
    result = pause.verify_llm.parameter_authority(enrollment, key, **kwargs)
    assert result["kind"] == "ed25519"
    with pytest.raises(HallmarkError, match="SIGNATURE_INVALID"):
        pause.verify_llm.parameter_authority(enrollment, pkey, **kwargs)
    with pytest.raises(HallmarkError):
        pause.verify_llm.parameter_authority(
            enrollment,
            key,
            **(kwargs | {"case_sha256": bytes.fromhex(pause.composed_input.CASE_SHA256)}),
        )
    pid = policy.identity().hex()
    check = pause.verify_llm.prompt_authority
    assert check(signed, pkey, pid, case) == policy
    assert len(policy.slices(25)) == 2
    for start, required in policy.slices(25):
        for j in range(len(required)):
            ids = case["prompt_ids"].copy()
            ids[start + j] ^= 1
            with pytest.raises(HallmarkError, match="INPUT_BINDING_FAILED"):
                check(signed, pkey, pid, case | {"prompt_ids": ids})
    for other in (key, bytes(32)):
        with pytest.raises(HallmarkError, match="SIGNATURE_INVALID"):
            check(signed, other, pid, case)
    with pytest.raises(HallmarkError):
        check(signed, pkey, pid, original)


def test_expired_or_changed_caller_and_mismatched_grids_fail_before_build(tmp_path, monkeypatch):
    folder, job = tmp_path / "caller", tmp_path / "results"
    folder.mkdir()
    job.mkdir()
    pause.authorize(folder)
    monkeypatch.setattr(pause.subprocess, "run", lambda *a, **kw: pytest.fail("launched verifier"))
    with pytest.raises(ValueError, match="independent caller"):
        pause.verify(tmp_path, folder, folder)
    (job / "cuda-0-inventory.json").write_bytes(b"{}")
    (job / "simd-0-inventory.json").write_bytes(b'{"different":0}')
    with pytest.raises(ValueError, match="grid mismatch"):
        pause.verify(tmp_path, folder, job)
    monkeypatch.setattr(time, "time", lambda: 2**40)
    with pytest.raises(HallmarkError, match="STALE_EVIDENCE"):
        pause.verify(tmp_path, folder, job)
