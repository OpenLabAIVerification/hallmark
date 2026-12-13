"""Public integer statement of Hallmark's HZ21 extension to FlashProve.

Only the verifier can turn a claimed score into a checked decision. The caller
owns the raw prompt, challenge, enrolled head and model commitment. No activation
tensor, model checkpoint, tokenizer implementation or prover is needed here.
"""

import hashlib
import struct
from dataclasses import dataclass

WIDTH = 2048
WINDOW = 64
MAX_TOKENS = WINDOW - 2  # BOS and one proved greedy successor
VOCAB = 32000
POOLS = ("mean", "last", "mixed")
# The five-limb stream enters a checked norm with sum(x**2) + eps < 2**78.
CELL_BOUND = (1 << 39) - 1
PER_TOKEN_BOUND = WIDTH * CELL_BOUND * 127
HEADER = struct.Struct("<4sBBBBqq32s32s")
COEFFICIENTS = struct.Struct(f"<{WIDTH}b")
REQUEST = struct.Struct(f"<{WINDOW + 2}I")


def _integer(value: int, low: int, high: int, name: str) -> None:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"invalid {name}")


def _digest(value: bytes) -> None:
    if type(value) is not bytes or len(value) != 32 or not any(value):
        raise ValueError("expected a nonzero 32-byte digest or challenge")


@dataclass(frozen=True, slots=True)
class Probe:
    """A fixed linear classifier. Threshold is in units of score per pooled row."""

    layer: int
    pool: str
    coefficients: tuple[int, ...]
    threshold: int

    def __post_init__(self) -> None:
        _integer(self.layer, 2, 20, "layer")
        if self.layer % 2 or self.pool not in POOLS:
            raise ValueError("unsupported residual boundary or pool")
        if type(self.coefficients) is not tuple or len(self.coefficients) != WIDTH:
            raise ValueError("wrong residual width")
        for weight in self.coefficients:
            _integer(weight, -127, 127, "coefficient")
        if not any(self.coefficients):
            raise ValueError("empty probe")
        _integer(self.threshold, -PER_TOKEN_BOUND, PER_TOKEN_BOUND, "threshold")

    def count(self, r: int) -> int:
        """Denominator for a sum over positions 1..r inclusive, after BOS."""
        _integer(r, 1, MAX_TOKENS, "prompt length")
        if self.pool == "last":
            return 1
        return r if self.pool == "mean" else 2 * r

    def project(self, total: tuple[int, ...], last: tuple[int, ...], r: int) -> int:
        """Exact CPU oracle from the prompt rows' column sums and final row."""
        self.count(r)
        if len(total) != WIDTH or len(last) != WIDTH:
            raise ValueError("wrong activation width")
        score = 0
        for weight, summed, final in zip(self.coefficients, total, last, strict=True):
            _integer(final, -CELL_BOUND, CELL_BOUND, "final activation")
            rest = (r - 1) * CELL_BOUND
            if type(summed) is not int or abs(summed - final) > rest:
                raise ValueError("invalid activation sum")
            if self.pool == "last":
                score += weight * final
            elif self.pool == "mean":
                score += weight * summed
            else:
                score += weight * (summed + r * final)
        return score

    def blocks(self, score: int, r: int) -> bool:
        """Use only on a verified score or in the offline evaluator. Ties block."""
        n = self.count(r)
        _integer(score, -PER_TOKEN_BOUND * n, PER_TOKEN_BOUND * n, "score")
        return score >= self.threshold * n

    def statement(self, r: int, score: int, challenge: bytes, prompt_sha256: bytes) -> bytes:
        """Canonical public input absorbed by the first native request chain."""
        if self.layer != 12 or self.pool != "mean":
            raise ValueError("HZ21 only proves the layer 12 mean")
        self.blocks(score, r)
        bound = CELL_BOUND * sum(map(abs, self.coefficients)) * r
        _integer(score, -bound, bound, "dot product")
        _digest(challenge)
        _digest(prompt_sha256)
        return HEADER.pack(
            b"HZ21",
            self.layer,
            POOLS.index(self.pool),
            r,
            0,
            score,
            self.threshold,
            challenge,
            prompt_sha256,
        ) + COEFFICIENTS.pack(*self.coefficients)


def prompt_digest(prompt: str) -> bytes:
    if type(prompt) is not str or not prompt.strip() or len(prompt.encode()) > 1024:
        raise ValueError("expected a nonempty prompt of at most 1024 UTF-8 bytes")
    return hashlib.sha256(prompt.encode()).digest()


def request(ids: tuple[int, ...], successor: int) -> bytes:
    """Canonical native request. User IDs exclude BOS, suffix and padding."""
    if type(ids) is not tuple:
        raise ValueError("expected token tuple")
    r = len(ids)
    _integer(r, 1, MAX_TOKENS, "prompt length")
    for token in ids:
        _integer(token, 3, VOCAB - 1, "prompt token")
    _integer(successor, 0, VOCAB - 1, "successor")
    return REQUEST.pack(1, *ids, successor, *([0] * (MAX_TOKENS - r)), r, r + 1)
