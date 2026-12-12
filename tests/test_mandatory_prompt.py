"""Public signing vector and opened-token conformance, without an attestation claim."""

import importlib
import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from hallmark.errors import HallmarkError
from hallmark.mandatory_prompt import (
    LIMITS,
    MandatoryPromptPolicy,
    SignedMandatoryPrompt,
    sign_mandatory_prompt,
    tokenizer_identity,
    verify_mandatory_prompt,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "research/probes/sash")]
check_response = importlib.import_module("check_response")
verify_llm = importlib.import_module("verify_llm")

X = [7, 9, 2, 0, 3, 5, 6, 8, 3, 5, 1]


def policy(**changes):
    return MandatoryPromptPolicy.model_validate(
        dict(
            schema_id="hallmark/mandatory-prompt/1",
            tokenizer=tokenizer_identity((b"t" * 32, b"c" * 32)),
            alignment="absolute-input",
            prefix=(7, 9),
            reminder=(3, 5),
            stride=4,
            not_before=100,
            expires_at=200,
        )
        | changes
    )


def verify(body, tokens=X, **changes):
    key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    signed = sign_mandatory_prompt(body, key)
    return verify_mandatory_prompt(
        **(
            dict(
                raw=signed.encode(limits=LIMITS),
                trusted_key=key.public_key().public_bytes_raw(),
                expected_policy=body.identity(),
                tokenizer=body.tokenizer,
                tokens=tokens,
                now=100,
            )
            | changes
        )
    )


def test_public_vector_and_canonical_schema():
    for model, name in [
        (MandatoryPromptPolicy, "mandatory-prompt"),
        (SignedMandatoryPrompt, "signed-mandatory-prompt"),
    ]:
        assert model.model_json_schema() == json.loads(
            (ROOT / f"docs/schemas/{name}-v1.json").read_text()
        )
    vector = json.loads((ROOT / "fixtures/wire/mandatory-prompt-v1.json").read_text())
    body = policy()
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(vector["seed_hex"]))
    assert vector["body_cbor_hex"] == body.encode(limits=LIMITS).hex()
    assert vector["policy_id"] == body.identity().hex()
    assert vector["signed_cbor_hex"] == sign_mandatory_prompt(body, key).encode(limits=LIMITS).hex()
    assert verify(body, vector["tokens"]) == body


def test_stride_across_blocks_and_tail():
    body = policy()
    assert verify(body, X[:3] + X[3:9] + X[9:], now=199) == body
    for end in (2, 3, 4, 6, 7, 8, 10, 11):
        assert verify(body, tuple(X[:end])) == body
    for end in (0, 1, 5, 9):
        with pytest.raises(HallmarkError):
            verify(body, X[:end])
    assert verify(policy(reminder=(), stride=0), X[:5]).reminder == ()


@pytest.mark.parametrize("index", [0, 1, 4, 5, 8, 9])
def test_every_mandatory_token_binds_in_both_checks(index):
    body = policy()
    edited = X.copy()
    edited[index] += 1
    with pytest.raises(HallmarkError, match="INPUT_BINDING_FAILED"):
        verify(body, edited)
    slices = json.loads(json.dumps(body.slices(len(X))))
    check_response.check_prompt_slices(X, slices)
    with pytest.raises(ValueError, match="mandatory prompt"):
        check_response.check_prompt_slices(edited, slices)


@pytest.mark.parametrize(
    "tokens",
    [
        X[2:],
        [0] + X,
        X[:4] + X[6:],
        X[:4] + [1] + X[4:],
        X[:2] + [True],
        X + [-1],
        X + [2**32],
        X + [0] * 65536,
    ],
)
def test_missing_shifted_omitted_and_noncanonical(tokens):
    with pytest.raises(HallmarkError):
        verify(policy(), tokens)


@pytest.mark.parametrize(
    "changes",
    [
        {"now": 99},
        {"now": 200},
        {"now": True},
        {"tokenizer": bytes(32)},
        {"trusted_key": bytes(32)},
        {"expected_policy": policy(stride=6).identity()},
        {"raw": b"not cbor"},
        {"raw": b"x" * 16385},
    ],
)
def test_external_pins_time_and_wire_reject(changes):
    with pytest.raises(HallmarkError):
        verify(policy(), **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"stride": 0},
        {"stride": 1},
        {"reminder": ()},
        {"prefix": ()},
        {"prefix": (True,)},
        {"reminder": (-1,)},
        {"alignment": "window"},
        {"expires_at": 100},
        {"prefix": (1,) * 1025},
        {"extra": True},
    ],
)
def test_invalid_policy(changes):
    with pytest.raises(ValueError):
        policy(**changes)


def test_no_signed_downgrade_and_no_implicit_authority(monkeypatch):
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes_raw()
    case = json.loads((verify_llm.PROBE / "response-case.json").read_text())
    body = policy(tokenizer=verify_llm.tokenizer_pin(case))
    signed = sign_mandatory_prompt(body, key)
    changed = signed.model_copy(update={"body": policy(stride=0, reminder=())})
    with pytest.raises(HallmarkError, match="SIGNATURE_INVALID"):
        verify(body, raw=changed.encode(limits=LIMITS), trusted_key=public)
    raw, pin = signed.encode(limits=LIMITS), body.identity().hex()
    monkeypatch.setattr(verify_llm.time, "time", lambda: 101)
    case["prompt_ids"] = X
    assert verify_llm.prompt_authority(raw, public, pin, case) == body
    for args in [(None, public, pin), (raw, None, pin), (raw, public, None), (raw, public, "")]:
        with pytest.raises(ValueError):
            verify_llm.prompt_authority(*args, case)
    case["model"]["files"]["tokenizer_config.json"]["sha256"] = "0" * 64
    with pytest.raises(HallmarkError, match="REQUEST_MISMATCH"):
        verify_llm.prompt_authority(raw, public, pin, case)
