"""One independently supplied roster, mandatory schedule and complete verifier results."""

from dataclasses import replace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import ValidationError

from hallmark.ai_rd import ScreeningInput, ToolCall
from hallmark.controls import CheckedControl, ControlRoster
from hallmark.errors import HallmarkError
from hallmark.mandatory_prompt import MandatoryPromptPolicy, sign_mandatory_prompt
from hallmark.openings import TranscriptOpening
from hallmark.policy import RequestExpectation


def pin(i):
    return bytes([i]) * 32


def fixture(hp=False):
    key = Ed25519PrivateKey.generate()
    policy = MandatoryPromptPolicy(
        schema_id="hallmark/mandatory-prompt/1",
        tokenizer=pin(10),
        alignment="absolute-input",
        prefix=(1, 2),
        reminder=(3,),
        stride=3,
        not_before=1,
        expires_at=100,
    )
    roster = ControlRoster(
        schema_id="hallmark/controls/2",
        model=pin(1),
        inference=pin(2),
        prompt_key=key.public_key().public_bytes_raw(),
        prompt=policy.identity(),
        probe=pin(4),
        compact=pin(5),
        laya=pin(6),
        hp21=pin(7) if hp else None,
    )
    request = RequestExpectation(
        schema_id="hallmark/request-expectation/1",
        audience="local-proved-request",
        nonce=pin(8),
        interaction_id=pin(9),
        model=roster.model,
        policy=roster.identity(),
        continuity=None,
    )
    opening = TranscriptOpening(
        schema_id="hallmark/transcript-opening/1",
        system_ref=pin(0),
        prompt="Example",
        response="Reply",
        salt=pin(11),
    )
    pair = ScreeningInput(schema_id="hallmark/screening-input/1", opening=opening, calls=())
    args = dict(
        signed=sign_mandatory_prompt(policy, key).encode(),
        tokenizer=pin(10),
        tokens=[1, 2, 7, 3, 7, 7, 3],
        now=99,
    )
    return roster, pair, request, args


def test_admission_checks_signature_lifetime_token_positions_and_caller():
    roster, pair, expected, args = fixture()
    assert ControlRoster.decode(roster.encode()) == roster
    assert roster.admit(pair, expected, **args) == pair.context(expected)
    for changed in (
        dict(now=0),
        dict(now=100),
        dict(tokens=[1, 2, 7, 3, 7, 7, 4]),
        dict(tokens=[1, 7, 3]),
        dict(tokenizer=pin(2)),
        dict(signed=args["signed"][:-1]),
    ):
        with pytest.raises(HallmarkError):
            roster.admit(pair, expected, **(args | changed))
    for k in ("inference", "model", "prompt", "prompt_key", "probe", "compact", "laya", "hp21"):
        with pytest.raises(HallmarkError):
            roster.model_copy(update={k: pin(99)}).admit(pair, expected, **args)
    with pytest.raises(ValidationError):
        ControlRoster.model_validate(roster.model_copy(update={"compact": roster.laya}))
    with pytest.raises(HallmarkError):
        roster.admit(
            pair.model_copy(update={"calls": (ToolCall(name="run", arguments="{}"),)}),
            expected,
            **args,
        )


@pytest.mark.parametrize("required", [False, True])
def test_join_rejects_reuse_partial_rosters_wrong_order_and_type_confusion(required):
    roster, pair, expected, args = fixture(required)
    b = roster.admit(pair, expected, **args)
    root = pin(12)
    results = (
        CheckedControl("inference", roster.inference, 1, root=root),
        CheckedControl("prompt", roster.prompt, 1),
        CheckedControl("probe", roster.probe, 1, b, root),
        CheckedControl("compact", roster.compact, 1, b),
        CheckedControl("laya", roster.laya, 1, b),
    )
    if required:
        results += (CheckedControl("hp21", roster.hp21, 1),)
    assert all(roster.join(results, b).values())
    for i, control in enumerate(results):
        changes = [
            dict(bit=True),
            dict(bit=2),
            dict(root=pin(13)),
            dict(context=pin(13)),
            dict(enrollment=pin(14)),
            dict(kind="other"),
        ]
        if control.kind in ("inference", "prompt"):
            changes.append(dict(bit=0))
        else:
            deny = (*results[:i], replace(control, bit=0), *results[i + 1 :])
            assert not all(roster.join(deny, b).values())
        for change in changes:
            altered = replace(control, **change)
            with pytest.raises(HallmarkError):
                roster.join((*results[:i], altered, *results[i + 1 :]), b)
        with pytest.raises(HallmarkError):
            roster.join((*results[:i], *results[i + 1 :]), b)
    for wrong in [(*results, results[-1]), tuple(reversed(results)), results[:-1] + results[:1]]:
        with pytest.raises(HallmarkError):
            roster.join(wrong, b)
    fresh = expected.model_copy(update={"nonce": pin(15)})
    with pytest.raises(HallmarkError):
        roster.join(results, roster.admit(pair, fresh, **args))
