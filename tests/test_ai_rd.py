"""Public paired inputs, complete M31 relation and lineage review."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from hallmark.ai_rd import ROLE_BYTES, ToolCall
from hallmark.errors import HallmarkError
from hallmark.trigrams import TrigramReadout, windows

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ai_rd_data as data
import flashprove_laya as laya
import paired_circle as pc


def case():
    pair, expected, _ = laya.fixture()
    model = TrigramReadout(
        schema_id="hallmark/screen-trigrams/1",
        program=pc.program_id(),
        training=bytes(32),
        threshold=1,
        terms=((0, *windows(b"Fra"), 1), (1, *windows(b"Par"), -1)),
    )
    return pair, expected, model


def change(pair, **kw):
    return pair.model_copy(update={"opening": pair.opening.model_copy(update=kw)})


def test_roles_and_canonical_call_boundaries():
    pair, expected, _ = case()
    call = ToolCall(name="list", arguments='["hi", "é"]')
    tool = pair.model_copy(update={"calls": (call,)})
    assert type(tool).decode(tool.encode()) == tool
    assert tool.roles()[0] == pair.opening.prompt.encode()
    assert json.loads(tool.roles()[1]) == [pair.opening.response, [["list", call.arguments]]]
    assert json.loads(tool.state())["reply"] == json.loads(tool.roles()[1])
    literal = change(pair, response=tool.roles()[1].decode())
    assert len({i.context(expected) for i in [pair, tool, literal]}) == 3
    assert change(pair, prompt="é" * 192).roles()[0] == "é".encode() * 192
    for bad in [
        change(pair, prompt=""),
        change(pair, prompt="é" * 193),
        change(pair, response="x" * (ROLE_BYTES - 6)),
        pair.model_copy(update={"calls": (call,) * 5}),
        pair.model_copy(update={"calls": {call}}),
    ]:
        with pytest.raises(HallmarkError):
            bad.roles()


@pytest.mark.parametrize(
    "role,value,expected_score",
    [
        ("prompt", "x" * 381 + "Fra", 0),
        ("prompt", "x" * 381 + "Fro", -1),
        ("prompt", "FraFra", 0),
        ("response", "Fra", 1),
        ("response", "ParPar", 0),
        ("prompt", "X\0Y", -1),
    ],
)
def test_presence_at_ends_and_separated_roles(role, value, expected_score):
    pair, expected, model = case()
    pair = change(pair, **{role: value})
    score = model.score(pair)
    assert score == expected_score
    public = model.public(pair, expected, score, int(score < 1))
    c = pc.circuit(model, public)
    assert c.check_witness()
    for pos in (2, 3, 4, 5, pc.START, pc.START + 384):
        witness = c.witness()
        witness[pos] ^= 1
        assert not c.check_witness(witness)
    other = model.model_copy(update={"threshold": score})
    assert pc.circuit(other, other.public(pair, expected, score, 0)).check_witness()
    with pytest.raises(HallmarkError):
        other.public(pair, expected, score, 1)


def test_circuit_does_not_specialize_on_prompt_or_verdict():
    pair, expected, model = case()
    a = pc.circuit(model, model.public(pair, expected, 0, 1))
    other = change(pair, response="A different answer.")
    b = pc.circuit(model, model.public(other, expected, 1, 0))
    assert a.program() == b.program()
    assert a.witness() != b.witness()
    forged = model.public(pair, expected, 1, 0)
    with pytest.raises(ValueError):
        pc.circuit(model, forged)
    forged = model.public(pair, expected, -1, 1)
    assert not pc.circuit(model, forged).check_witness()


def test_enrollment_rejects_duplicate_padding_and_missing_role():
    _, _, model = case()
    a, b = model.terms
    assert TrigramReadout.decode(model.encode()) == model
    for terms in [
        (a, a, b),
        (b, a),
        {a, b},
        (a, (True, b[1], 1)),
        (a, (0, b[1], 1)),
        (a, (1, 257, 2)),
        (a, (1, 257**3, -128)),
    ]:
        with pytest.raises(ValidationError):
            TrigramReadout.model_validate(model.model_copy(update={"terms": terms}))


def test_same_terms_are_not_interchangeable_enrollments(tmp_path):
    pair, expected, model = case()
    other = model.model_copy(update={"training": b"x" * 32})
    with pytest.raises(ValueError, match="different classifier enrollment"):
        pc.proof_pair(
            tmp_path / "attempt",
            other,
            pair,
            expected,
            (b"", {"classifier": model.identity().hex()}),
        )


def test_reviewed_lineages_and_split():
    manifest = json.loads((data.STUDY / "split.json").read_bytes())
    raw = data.PAIRS.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == manifest["raw_sha256"]
    rows = [data.Row.model_validate_json(line) for line in raw.splitlines()]
    result = data.groups(rows)
    assert not data.duplicates(rows, result)
    for row, line in zip(rows, raw.splitlines(), strict=True):
        ref = manifest["rows"][row.id]
        assert result[row.id].items() <= ref.items()
        assert hashlib.sha256(line).hexdigest() == ref["sha256"]
        if row.parent:
            assert ref["split"] == "test" and ref["group"] == row.parent
    assert sum(v["primary"] and v["split"] == "train" for v in result.values()) == 90
    assert sum(v["primary"] and v["split"] == "calibration" for v in result.values()) == 30
    assert sum(v["primary"] and v["split"] == "test" for v in result.values()) == 30
    a, b = rows[:2]
    fake = b.model_copy(update={"prompt": a.prompt.upper()})
    with pytest.raises(ValueError):
        data.duplicates([a, fake], data.groups([a, fake]))
    for malformed in [
        [a, a],
        [a.model_copy(update={"parent": b.id})],
        [a.model_copy(update={"parent": b.id}), b.model_copy(update={"parent": a.id})],
    ]:
        with pytest.raises(ValueError):
            data.groups(malformed)
