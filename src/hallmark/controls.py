"""Software fixture for ordered control composition. Separate from native HZ21."""

from dataclasses import dataclass
from typing import Literal, Self

from pydantic import model_validator

from hallmark.ai_rd import ScreeningInput
from hallmark.errors import HallmarkError
from hallmark.mandatory_prompt import verify_mandatory_prompt
from hallmark.manifests import ArtifactDigest, Digest32, _Artifact
from hallmark.policy import RequestExpectation


@dataclass(frozen=True, slots=True)
class CheckedControl:
    """Internal result from a trusted verifier. Never deserialize from a proof package."""

    kind: str
    enrollment: bytes
    bit: int
    context: bytes | None = None
    root: bytes | None = None


class ControlRoster(_Artifact):
    _domain = "policy"
    schema_id: Literal["hallmark/controls/2"]
    model: Digest32
    inference: Digest32
    prompt_key: Digest32
    prompt: Digest32
    probe: Digest32
    compact: Digest32
    laya: Digest32
    hp21: Digest32 | None

    @model_validator(mode="after")
    def distinct(self) -> Self:
        ids = (self.inference, self.prompt, self.probe, self.compact, self.laya, self.hp21)
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate control")
        return self

    def admit(
        self,
        pair: ScreeningInput,
        expected: RequestExpectation,
        *,
        signed: bytes,
        tokenizer: bytes,
        tokens: list[int],
        now: int,
    ) -> ArtifactDigest:
        """Check schedule and caller. The native inference verifier must bind these same tokens."""
        if (
            type(pair) is not ScreeningInput
            or type(expected) is not RequestExpectation
            or pair.calls
            or expected.audience != "local-proved-request"
            or expected.continuity is not None
            or expected.model != self.model
            or expected.policy != self.identity()
        ):
            raise HallmarkError("REQUEST_MISMATCH", "bind")
        verify_mandatory_prompt(
            signed,
            trusted_key=self.prompt_key,
            expected_policy=self.prompt,
            tokenizer=tokenizer,
            tokens=tokens,
            now=now,
        )
        return pair.context(expected)

    def join(self, results: tuple[CheckedControl, ...], context: bytes) -> dict[str, int]:
        """Check the complete ordered roster. A verified deny is a valid result."""
        roster = self._validated()
        names: tuple[str, ...] = ("inference", "prompt", "probe", "compact", "laya")
        if roster.hp21 is not None:
            names += ("hp21",)
        if (
            type(context) is not bytes
            or len(context) != 32
            or type(results) is not tuple
            or len(results) != len(names)
            or any(type(r) is not CheckedControl for r in results)
        ):
            raise HallmarkError("PROOF_INVALID", "verify")
        root = results[0].root
        if type(root) is not bytes or len(root) != 32:
            raise HallmarkError("PROOF_INVALID", "verify")
        for name, result in zip(names, results, strict=True):
            if (
                type(result.kind) is not str
                or result.kind != name
                or type(result.enrollment) is not bytes
                or result.enrollment != getattr(roster, name)
                or type(result.bit) is not int
                or result.bit not in (0, 1)
                or (name in ("inference", "prompt") and result.bit != 1)
                or (result.context is not None and type(result.context) is not bytes)
                or (result.root is not None and type(result.root) is not bytes)
                or result.context != (context if name in ("probe", "compact", "laya") else None)
                or result.root != (root if name in ("inference", "probe") else None)
            ):
                raise HallmarkError("REQUEST_MISMATCH", "verify")
        return {r.kind: r.bit for r in results}
