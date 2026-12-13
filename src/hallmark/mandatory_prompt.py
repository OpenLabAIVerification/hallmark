"""Authenticated absolute token schedules for opened, independently proved inputs."""

from typing import Annotated, Literal, Self

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import Field, WithJsonSchema, model_validator

from hallmark.classifier_manifest import U64
from hallmark.errors import HallmarkError
from hallmark.manifests import Digest32, _Artifact, _Record
from hallmark.wire import H, WireLimits

LIMITS = WireLimits(max_bytes=16384, nesting=8)
Token = Annotated[int, Field(ge=0, lt=2**32)]


class MandatoryPromptPolicy(_Artifact):
    _domain = "policy"
    schema_id: Literal["hallmark/mandatory-prompt/1"]
    tokenizer: Digest32
    alignment: Literal["absolute-input"]
    prefix: Annotated[tuple[Token, ...], Field(strict=False, min_length=1, max_length=1024)]
    reminder: Annotated[tuple[Token, ...], Field(strict=False, max_length=1024)]
    stride: U64
    not_before: U64
    expires_at: U64

    @model_validator(mode="after")
    def schedule(self) -> Self:
        if self.not_before >= self.expires_at:
            raise ValueError("empty policy interval")
        if (self.stride == 0) != (not self.reminder) or (
            self.reminder and self.stride < max(len(self.prefix), len(self.reminder))
        ):
            raise ValueError("invalid or overlapping reminder schedule")
        return self

    def signing_bytes(self) -> bytes:
        tag = b"hallmark/research/sign/mandatory-prompt/1"
        return len(tag).to_bytes(4, "big") + tag + self.encode(limits=LIMITS)

    def slices(self, length: int) -> list[tuple[int, tuple[int, ...]]]:
        """Absolute offsets in the complete unpadded input, including a partial final demand."""
        if type(length) is not int or not 1 <= length <= 65536:
            raise HallmarkError("INPUT_INVALID", "bind")
        required = [(0, self.prefix)]
        if self.stride:
            required.extend((i, self.reminder) for i in range(self.stride, length, self.stride))
        return required


class SignedMandatoryPrompt(_Record):
    schema_id: Literal["hallmark/signed-mandatory-prompt/1"]
    body: MandatoryPromptPolicy
    signature: Annotated[
        bytes,
        Field(min_length=64, max_length=64, repr=False),
        WithJsonSchema({"type": "string", "pattern": "^[0-9a-fA-F]{128}$"}),
    ]


def tokenizer_identity(digests: tuple[bytes, ...]) -> bytes:
    """Ordered caller-held tokenizer and template file digests, including special tokens."""
    if (
        type(digests) is not tuple
        or not 1 <= len(digests) <= 64
        or any(type(d) is not bytes or len(d) != 32 for d in digests)
    ):
        raise HallmarkError("INPUT_INVALID", "enroll")
    return H("input-profile", ["hallmark/mandatory-tokenizer/1", *digests])


def sign_mandatory_prompt(
    body: MandatoryPromptPolicy, key: Ed25519PrivateKey
) -> SignedMandatoryPrompt:
    if type(body) is not MandatoryPromptPolicy or not isinstance(key, Ed25519PrivateKey):
        raise HallmarkError("INPUT_INVALID", "enroll")
    body = body._validated()
    return SignedMandatoryPrompt(
        schema_id="hallmark/signed-mandatory-prompt/1",
        body=body,
        signature=key.sign(body.signing_bytes()),
    )


def verify_mandatory_prompt(
    raw: bytes,
    *,
    trusted_key: bytes,
    expected_policy: bytes,
    tokenizer: bytes,
    tokens: list[int] | tuple[int, ...],
    now: int,
) -> MandatoryPromptPolicy:
    """Check policy and slices. The backend must separately verify this exact token stream."""
    if (
        any(type(x) is not bytes or len(x) != 32 for x in (trusted_key, expected_policy, tokenizer))
        or type(now) is not int
        or not 0 <= now < 2**64
        or type(tokens) not in (list, tuple)
        or not 1 <= len(tokens) <= 65536
        or any(type(t) is not int or not 0 <= t < 2**32 for t in tokens)
    ):
        raise HallmarkError("INPUT_INVALID", "bind")
    signed = SignedMandatoryPrompt.decode(raw, limits=LIMITS)
    body = signed.body
    try:
        Ed25519PublicKey.from_public_bytes(trusted_key).verify(
            signed.signature, body.signing_bytes()
        )
    except InvalidSignature:
        raise HallmarkError("SIGNATURE_INVALID", "enroll") from None
    if body.identity() != expected_policy or body.tokenizer != tokenizer:
        raise HallmarkError("REQUEST_MISMATCH", "bind")
    if not body.not_before <= now < body.expires_at:
        raise HallmarkError("STALE_EVIDENCE", "enroll")
    for start, required in body.slices(len(tokens)):
        if tuple(tokens[start : start + len(required)]) != required:
            raise HallmarkError("INPUT_BINDING_FAILED", "bind")
    return body
