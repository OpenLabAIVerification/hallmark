"""Caller signatures and scheduled prompt slices for an enrolled FlashProve case."""

import hashlib
import re
import time
from pathlib import Path

from proof_io import require

from hallmark._worker import read_regular
from hallmark.llm_enrollment import verify_llm_enrollment
from hallmark.mandatory_prompt import tokenizer_identity, verify_mandatory_prompt

PROBE = Path(__file__).resolve().parents[1] / "research/probes/flashprove/tinyllama"


def read_enrollment(enrollment, trusted_key):
    require(
        (enrollment is None) == (trusted_key is None), "Supply enrollment and trusted key together"
    )
    if enrollment is None:
        return None, None
    require(
        isinstance(trusted_key, str) and re.fullmatch(r"[0-9a-f]{64}", trusted_key),
        "Trusted Ed25519 key must be 64 lowercase hex characters",
    )
    return read_regular(enrollment, 16384), bytes.fromhex(trusted_key)


def tokenizer_pin(case):
    files = case["model"]["files"]
    names = (
        "tokenizer.json",
        "tokenizer.model",
        "special_tokens_map.json",
        "tokenizer_config.json",
    )
    return tokenizer_identity(tuple(bytes.fromhex(files[name]["sha256"]) for name in names))


def prompt_authority(raw, key, policy_id, case):
    if raw is None and key is None and policy_id is None:
        return None
    require(
        raw is not None
        and key is not None
        and isinstance(policy_id, str)
        and re.fullmatch(r"[0-9a-f]{64}", policy_id),
        "Supply signed mandatory prompt, trusted key and expected policy ID together",
    )
    policy = verify_mandatory_prompt(
        raw,
        trusted_key=key,
        expected_policy=bytes.fromhex(policy_id),
        tokenizer=tokenizer_pin(case),
        tokens=case["prompt_ids"],
        now=int(time.time()),
    )

    check_prompt_slices(case["prompt_ids"], policy.slices(len(case["prompt_ids"])))
    return policy


def check_prompt_slices(tokens, required):
    """Match the authenticated public schedule to the verified prefix without re-tokenizing."""
    require(required, "missing mandatory prefix")
    end = 0
    for i, (start, ids) in enumerate(required):
        require(type(start) is int and start >= end and (i or not start), "invalid prompt offset")
        require(ids and all(type(t) is int and 0 <= t < 2**32 for t in ids), "invalid prompt IDs")
        end = start + len(ids)
        require(tuple(tokens[start:end]) == tuple(ids), "mandatory prompt mismatch")


def parameter_authority(signed, key, *, case_sha256, verifier, stage):
    if signed is None:
        return dict(kind="checkout-case")
    checked_at = int(time.time())
    body = verify_llm_enrollment(
        signed,
        trusted_key=key,
        expected_case=case_sha256,
        expected_verifier=verifier,
        now=checked_at,
    )
    return dict(
        schema_id="hallmark.llm-parameter-authority/1",
        kind="ed25519",
        enrollment_sha256=hashlib.sha256(signed).hexdigest(),
        trusted_key_sha256=hashlib.sha256(key).hexdigest(),
        not_before=body.not_before,
        expires_at=body.expires_at,
        checked_at=checked_at,
        stage=stage,
    )
