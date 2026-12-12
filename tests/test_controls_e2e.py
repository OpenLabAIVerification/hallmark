"""Cross-layer fixtures only. Native acceptance requires make e2e-controls."""

import hashlib
import io
import json
import sys
import tarfile
import time
from pathlib import Path

import pytest

from hallmark.ai_rd import ScreeningInput
from hallmark.controls import ControlRoster

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_controls as runner


@pytest.mark.parametrize("both", [False, True])
def test_full_negative_roster_and_valid_block(tmp_path, both):
    case = runner.composed_input.case()
    policy = runner.zk.schedule(tmp_path, case)
    pins = json.loads(runner.screening.PINS.read_bytes())
    probe = json.loads((runner.air.PROBE / "enrollments.json").read_bytes())["2048"]
    roster = ControlRoster(
        schema_id="hallmark/controls/1",
        model=runner.composed_input.model_identity(case),
        sash=runner.air.model_id(),
        prompt_key=bytes.fromhex(policy["prompt_key"]),
        prompt=bytes.fromhex(policy["prompt_id"]),
        probe=bytes.fromhex(probe["manifest"]),
        compact=bytes.fromhex(pins["compact"]),
        laya=bytes.fromhex(pins["laya"]),
        hp21=runner.hp_identity() if both else None,
    )
    expected, opening = runner.composed_input.request(roster)
    pair = ScreeningInput(schema_id="hallmark/screening-input/1", opening=opening, calls=())
    raw = policy["prompt_policy"].read_bytes()
    b = runner.admission(roster, pair, expected, raw, case, int(time.time()))
    root = bytes(32)
    prompt = dict(present=True, policy_id=policy["prompt_id"])
    llm = dict(root=root.hex(), verification=dict(passed=True, mandatory_prompt=prompt))
    statement = dict(root=list(root), beta=list(b), manifest=list(roster.probe), allow=1)
    screen = dict(
        classifiers=[pins["compact"], pins["laya"]],
        context=b.hex(),
        compact=dict(allow=0),
        laya=dict(verification=dict(result=dict(allow=1))),
    )
    hp = dict(cases=dict(dense=dict(allow=1))) if both else None
    results = runner.control_results(llm, statement, screen, hp)
    decision = runner.verdict(roster, results, b)
    assert decision["integrity"] and not decision["release"]
    assert decision["controls"]["compact"] == 0
    assert not decision["serving_enforced"] and not decision["pre_release_timing"]
    errors = runner.join_rejections(roster, pair, expected, raw, case, results, b)
    assert len(errors) == (31 if both else 25)
    assert errors["nonce"] == "REQUEST_MISMATCH"
    assert errors["signature"] == errors["key"] == "SIGNATURE_INVALID"
    assert errors["stripped-reminder"] == errors["stripped-prefix"] == "INPUT_BINDING_FAILED"
    assert errors["expired"] == "STALE_EVIDENCE"
    prompt["present"] = False
    with pytest.raises(ValueError, match="missing mandatory"):
        runner.control_results(llm, statement, screen, hp)


def test_hp21_token_alignment_is_complete():
    case = runner.composed_input.case()
    raw = runner.hp.base.request_bytes()
    runner.hp_tokens(raw, case)
    for k in ("prompt_ids", "answer_ids"):
        changed = case[k].copy()
        changed[-1] ^= 1
        with pytest.raises(ValueError, match="window mismatch"):
            runner.hp_tokens(raw, case | {k: changed})


@pytest.mark.parametrize("alter", [False, True])
def test_fresh_grid_requires_every_enrolled_member(tmp_path, alter):
    supplied = tmp_path / "supplied.tar.gz"
    with tarfile.open(supplied, "w:gz") as archive:
        inventory = {}
        for i in range(69):
            name = f"proof/{i}.json"
            inventory[name] = dict(bytes=1, sha256=hashlib.sha256(bytes([i])).hexdigest())
            info = tarfile.TarInfo(name)
            info.size = 1
            archive.addfile(info, io.BytesIO(bytes([0 if i == 68 and alter else i])))
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "proof-inventory.json").write_text(json.dumps(inventory))
    (inputs / "proofs.tar.gz").write_bytes(b"reference")
    if alter:
        with pytest.raises(ValueError, match="member hash mismatch"):
            runner.fresh_archive(inputs, supplied)
    else:
        accepted = runner.fresh_archive(inputs, supplied)
        assert accepted["sha256"] == hashlib.sha256(supplied.read_bytes()).hexdigest()
        assert accepted["supplied"] is True
    assert (inputs / "reference.tar.gz").read_bytes() == b"reference"
