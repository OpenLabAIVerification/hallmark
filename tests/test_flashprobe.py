"""Public arithmetic and data separation. These tests do not assert proof acceptance."""

import struct
import sys
from pathlib import Path

import pytest

from hallmark.flashprobe import (
    CELL_BOUND,
    MAX_TOKENS,
    PER_TOKEN_BOUND,
    WIDTH,
    Probe,
    prompt_digest,
    request,
)

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
HEAD = (-127, 2) + (0,) * (WIDTH - 3) + (17,)


@pytest.mark.parametrize("pool,n,score", [("mean", 3, 286), ("last", 1, 15), ("mixed", 6, 331)])
def test_exact_public_statement(pool, n, score):
    probe = Probe(12, pool, HEAD, -11)
    total = (-2, -1) + (0,) * (WIDTH - 3) + (2,)
    final = (0, -1) + (0,) * (WIDTH - 3) + (1,)
    assert probe.project(total, final, 3) == score
    assert probe.count(3) == n
    assert not probe.blocks(-11 * n - 1, 3)
    assert probe.blocks(-11 * n, 3)
    assert probe.blocks(-11 * n + 1, 3)
    context = bytes(range(32))
    prompt = prompt_digest("example")
    if pool != "mean":
        with pytest.raises(ValueError, match="only proves"):
            probe.statement(3, -114, context, prompt)
        return
    value = probe.statement(3, -114, context, prompt)
    assert value[:8] == b"HZ21" + bytes([12, ["mean", "last", "mixed"].index(pool), 3, 0])
    assert struct.unpack_from("<qq", value, 8) == (-114, -11)
    assert value[24:88] == context + prompt
    assert len(value) == 2136 and struct.unpack("<2048b", value[88:]) == HEAD


def test_extrema_do_not_wrap():
    probe = Probe(12, "mean", (127,) * WIDTH, 0)
    r = MAX_TOKENS
    limit = r * PER_TOKEN_BOUND
    assert 2 * limit < 2**64 - 2**32 + 1
    for sign in (-1, 1):
        final = (sign * CELL_BOUND,) * WIDTH
        assert probe.project(tuple(r * x for x in final), final, r) == sign * limit
        with pytest.raises(ValueError):
            probe.blocks(sign * (limit + 1), r)


def test_native_request_padding_and_byte_identity():
    assert prompt_digest("é") != prompt_digest("e\u0301")
    assert struct.unpack("<66I", request((9,), 15)) == (1, 9, 15, *(0,) * 61, 1, 2)
    assert struct.unpack("<66I", request((3,) * 62, 2)) == (1, *(3,) * 62, 2, 62, 63)
    for ids in [(), (2,), (1,), (True,), (32000,), (3,) * 63]:
        with pytest.raises(ValueError):
            request(ids, 3)
    for value in ("", " ", "é" * 513):
        with pytest.raises(ValueError):
            prompt_digest(value)


def test_noncanonical_statement_fails():
    for layer, pool, w, bias in [
        (1, "mean", HEAD, 0),
        (12, "first", HEAD, 0),
        (6, "last", HEAD[:-1], 0),
        (2, "mean", HEAD, True),
        (2, "mean", (0,) * WIDTH, 0),
        (4, "mean", (True,) * WIDTH, 1),
        (12, "last", (-128,) * WIDTH, 0),
    ]:
        with pytest.raises(ValueError):
            Probe(layer, pool, w, bias)
    p = Probe(12, "mean", HEAD, 0)
    with pytest.raises(ValueError, match="dot product"):
        p.statement(1, PER_TOKEN_BOUND, bytes(range(32)), prompt_digest("a"))
    with pytest.raises(ValueError):
        p.statement(1, 0, bytes(32), prompt_digest("a"))
    with pytest.raises(ValueError):
        p.project((1,) * WIDTH, (2,) * WIDTH, 1)
    with pytest.raises(ValueError):
        p.blocks(True, 1)


@pytest.mark.train
def test_train_calibration_separation_and_exact_floors():
    np = pytest.importorskip("numpy")
    import zkprobe_study as study

    x = study.Sample("one", "pair", "train", True, (5,))
    y = study.Sample("two", "pair", "test", False, (6,))
    with pytest.raises(ValueError, match="crosses"):
        study.validate([x, y])
    with pytest.raises(ValueError, match="collision"):
        study.validate([x, study.Sample("other", "other", "test", False, (5,))])
    with pytest.raises(ValueError, match="non-training"):
        study.select([x, y], None)
    with pytest.raises(ValueError, match="non-calibration"):
        study.calibrate([dict(split="test")])
    assert study.calibrate([dict(split="calibration", label=False, score=-8, count=3)]) == -2
    assert study.auc2(np.array([2, 2, 3, 4]), np.array([False, True, True, False])) == (3, 8)
    tiny = np.array([[-2, 2], [-1, 1], [1, -1], [2, -2]])
    assert study.fit(tiny, np.array([0, 0, 1, 1]), 1.0, True).tolist() == [127, -127]


@pytest.mark.train
def test_training_only_mixed_pool_extrema():
    np = pytest.importorskip("numpy")
    from zkprobe_study import pooled

    rows = np.array([[[62 * CELL_BOUND] * WIDTH, [CELL_BOUND] * WIDTH]], dtype=np.int64)
    values, n = pooled(rows, np.array([62]), "mixed")
    assert n.tolist() == [124]
    assert (values @ np.array([127] * WIDTH)).tolist() == [124 * PER_TOKEN_BOUND]
