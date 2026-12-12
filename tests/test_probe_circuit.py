"""Public inputs to the Circle proof and the proof-only held-out join."""

import json
import os
import struct
import sys
from pathlib import Path

import pytest

from hallmark.zkprobe import ProbeManifest, ProbeWeights, evaluate_probe, probe_statement

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import probe_audit as audit
import probe_circuit as air


def result():
    v = dict(
        axis="layer",
        coord_ok=True,
        shape_ok=True,
        present=True,
        roots_equal=True,
        error=None,
        in_root="12" * 32,
        out_root="12" * 32,
    )
    link = {
        "from": "B0L11",
        "to": "B0L12",
        "axis": "layer",
        "axis_ok": True,
        "layer": [11, 12],
        "block": [0, 0],
        "chains": True,
        "verdict": v,
    }
    links = [None] * 22
    links[11] = link
    return dict(
        all_chain=True,
        verified=dict(all=True, accepted=23),
        failures=[],
        missing=[],
        links_passed=22,
        links=links,
    )


@pytest.mark.parametrize(
    "patch",
    [
        dict(all_chain=False),
        dict(verified={"all": True, "accepted": 22}),
        dict(failures=[0]),
        dict(missing=[1]),
        dict(links_passed=21),
    ],
)
def test_incomplete_inference_never_supplies_a_root(patch):
    assert air.edge(result()) == b"\x12" * 32
    with pytest.raises(ValueError):
        air.edge(result() | patch)


@pytest.mark.parametrize(
    "patch",
    [
        dict(axis="block"),
        dict(present=False),
        dict(coord_ok=1),
        dict(shape_ok=False),
        dict(roots_equal=False),
        dict(in_root="34" * 32),
        dict(in_root="AA" * 32, out_root="AA" * 32),
        dict(in_root="12" * 31, out_root="12" * 31),
        dict(error="not verified"),
    ],
)
def test_wrong_boundary_is_fatal(patch):
    r = result()
    r["links"][11]["verdict"].update(patch)
    with pytest.raises(ValueError):
        air.edge(r)


def test_heldout_join_requires_every_named_record_exactly_once():
    roster = [(x, int(x in "cd")) for x in "abcd"]
    answers = [(x, int(x in "ac")) for x in "abcd"]
    tally = dict(tp=1, tn=1, fp=1, fn=1)
    assert audit.checked_counts(tally, roster, answers) == tally
    for changes in (dict(tp=True), dict(tp=-1), dict(extra=0), dict(fp=2)):
        with pytest.raises(ValueError):
            audit.checked_counts(tally | changes, roster, answers)
    for wrong in (
        answers[:-1],
        answers[::-1],
        answers[1:] + answers[:1],
        [("a", True), *answers[1:]],
    ):
        with pytest.raises(ValueError):
            audit.checked_counts(tally, roster, wrong)


def test_study_plan_matches_the_independent_pin():
    rows = audit.examples()
    pins = json.loads((air.PROBE / "enrollments.json").read_bytes())
    for d in audit.WIDTHS:
        assert audit.plan(rows, d).identity().hex() == pins[str(d)]["plan"]


@pytest.mark.skipif(
    "ZKPROBE_PARITY_BINARY" not in os.environ, reason="needs the pinned Rust worker"
)
@pytest.mark.parametrize(
    "active,weight,bias,shift,score",
    [
        (1, 3, 0, 1, -2),
        (32, 1, 0, 1, 0),
        (32, 3, 0, 1, 2),
        (1, -128, 0, 0, 128),
        (32, 1, -2049, 12, 0),
        (32, 1, 6143, 12, 2),
    ],
)
def test_real_air_matches_integer_ties_and_endpoints(tmp_path, active, weight, bias, shift, score):
    binary = Path(os.environ["ZKPROBE_PARITY_BINARY"]).resolve(strict=True)
    raw = struct.pack("<H", 0xBF80) * 2048 + struct.pack("<H", 0x3F80) * (31 * 2048)
    root = air.worker(binary, tmp_path / "commit", "commit", raw=raw)
    weights = ProbeWeights(
        schema_id="hallmark/linear-probe/1",
        coefficients=(weight,) + (0,) * 31,
        bias=bias,
        shift=shift,
    )
    m = ProbeManifest(
        schema_id="hallmark/zkprobe/1",
        model_id=b"m" * 32,
        quantization_profile="sash-bf16-sign/1",
        layer_index=11,
        pooling_mode="last",
        width=32,
        probe_weights_digest=weights.identity(),
        threshold=score,
        probe_training_audit_ref=b"a" * 32,
    )
    assert evaluate_probe(m, weights, raw, active) == (score, 0)
    s = probe_statement(
        m,
        weights,
        enrolled=m.identity(),
        model_id=m.model_id,
        beta=b"b" * 32,
        root=root,
        active=active,
        score=score,
        allow=0,
    )
    _, checked = air.proof_pair(binary, tmp_path / "pair", s, raw)
    assert checked["allow"] == 0
    reject = air.worker(
        binary, tmp_path / "lie", "prove", statement=s | dict(score=score + 1), raw=raw, reject=True
    )
    assert "ConstraintsNotSatisfied" in reject["error"]
