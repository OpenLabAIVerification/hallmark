"""Role-specific trigram presence classifier, decision 0105."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from hallmark.ai_rd import ROLE_BYTES, OrderedArray, ScreeningInput
from hallmark.contracts import Int8
from hallmark.errors import HallmarkError
from hallmark.manifests import Digest32, _Artifact
from hallmark.policy import RequestExpectation
from hallmark.wire import H

OFFSET = 1 << 15
BASE = 257


def windows(raw: bytes) -> set[int]:
    """Pack in reading order. Zero is reserved for padding."""
    if type(raw) is not bytes or len(raw) > ROLE_BYTES:
        raise HallmarkError("INPUT_INVALID", "bind")
    return {
        ((a + 1) * BASE + b + 1) * BASE + c + 1
        for a, b, c in zip(raw, raw[1:], raw[2:], strict=False)
    }


class TrigramReadout(_Artifact):
    _domain = "classifier"
    schema_id: Literal["hallmark/screen-trigrams/1"]
    program: Digest32
    training: Digest32
    # (role, packed trigram, coefficient), lexicographic by role and trigram
    terms: Annotated[
        tuple[Annotated[tuple[Annotated[int, Field(ge=0, le=1)], int, Int8], OrderedArray], ...],
        Field(min_length=2, max_length=256),
        OrderedArray,
    ]
    threshold: Annotated[int, Field(ge=-32513, le=32513)]

    @model_validator(mode="after")
    def check_terms(self) -> Self:
        keys = [(r, t) for r, t, _ in self.terms]
        if sorted(set(keys)) != keys:
            raise ValueError("noncanonical trigram vocabulary")
        for role in (0, 1):
            if not 1 <= sum(r == role for r, _ in keys) <= 128:
                raise ValueError("both role models are required")
        for _, u, w in self.terms:
            if (
                w in (-128, 0)
                or not 0 < u < BASE**3
                or any(u // BASE**k % BASE == 0 for k in range(3))
            ):
                raise ValueError("invalid coefficient or padding token")
        return self

    def score(self, pair: ScreeningInput) -> int:
        self._validated()
        found = [windows(s) for s in pair.roles()]
        return sum(w for r, u, w in self.terms if u in found[r])

    def public(
        self, pair: ScreeningInput, expected: RequestExpectation, score: int, allow: int
    ) -> list[int]:
        """Build the public statement independently, leaving the decision to the AIR."""
        if (
            type(score) is not int
            or not -32512 <= score <= 32512
            or type(allow) is not int
            or allow != int(score < self.threshold)
        ):
            raise HallmarkError("INPUT_INVALID", "bind")
        roles = pair.roles()
        tag = H("input", [pair.context(expected), self.identity()])
        values = [0, 1, score + OFFSET, allow, *map(len, roles), *tag]
        for role in roles:
            values.extend(b + 1 for b in role)
            values.extend([0] * (ROLE_BYTES - len(role)))
        return values
