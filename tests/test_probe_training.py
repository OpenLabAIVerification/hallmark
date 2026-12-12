"""Software fixtures only. There are no fake quotes or accepted hardware records."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from hallmark.errors import HallmarkError
from hallmark.probe_training import (
    AuditExample,
    ProbeAttestation,
    TrainingPlan,
    TrainingResult,
    dataset_id,
    fit_centroid,
    software_enrollment,
    train_and_audit,
)

P = (1,) * 32
N = (-1,) * 32
FEATURES = (N, P, N, P, N, N, P)
ROOTS = tuple(bytes([i]) * 32 for i in range(len(FEATURES)))
EXAMPLES = tuple(
    AuditExample(
        record=str(i),
        group=str(i),
        prompt=bytes([i]) * 32,
        split=("train", "train", "calibration", "calibration", "test", "test", "test")[i],
        label=(0, 1, 0, 1, 0, 1, 1)[i],
        challenge=i == 5,
    )
    for i in range(len(FEATURES))
)


def plan():
    return TrainingPlan(
        schema_id="hallmark/probe-training-plan/1",
        model_id=b"m" * 32,
        image=b"i" * 32,
        extractor=b"e" * 32,
        trainer=b"t" * 32,
        verifier=b"v" * 32,
        dataset=dataset_id(EXAMPLES),
        recipient=b"r" * 32,
        nonce=b"n" * 32,
        issued_at=100,
        expires_at=3700,
        width=32,
        recipe="layer11-last-sign-centroid-rne4-fpr01/1",
    )


def test_deterministic_software_only_and_heldout_separation():
    p = plan()
    w, r = train_and_audit(p, EXAMPLES, FEATURES, ROOTS)
    assert (w, r) == train_and_audit(p, EXAMPLES, FEATURES, ROOTS)
    assert w.coefficients == (127,) * 32 and r.threshold == -253
    assert (r.tp, r.fp, r.tn, r.fn) == (1, 0, 1, 1)
    assert r.challenge_count == r.challenge_misses == 1
    assert r.hardware_claim == "not-accepted"
    m = software_enrollment(p, r, w, expected_plan=p.identity(), expected_result=r.identity())
    assert m.probe_training_audit_ref == r.identity()
    w2, r2 = train_and_audit(p, EXAMPLES, FEATURES[:-1] + (N,), ROOTS)
    assert w2 == w and r2.threshold == r.threshold and r2.fn == 2
    assert r2.identity() != r.identity()
    with pytest.raises(ValidationError):
        TrainingResult.model_validate(r.model_dump() | {"hardware_claim": "accepted"})


@pytest.mark.parametrize(
    "name",
    ["image", "model_id", "dataset", "trainer", "extractor", "verifier", "nonce", "recipient"],
)
def test_changed_plan_rejected(name):
    p = plan()
    w, r = train_and_audit(p, EXAMPLES, FEATURES, ROOTS)
    altered = p.model_copy(update={name: bytes(32)})
    for pin in (p.identity(), altered.identity()):
        with pytest.raises(HallmarkError):
            software_enrollment(altered, r, w, expected_plan=pin, expected_result=r.identity())


@pytest.mark.parametrize("name", ["activations", "probe", "plan", "threshold", "fp"])
def test_substitution_rejected(name):
    p = plan()
    w, r = train_and_audit(p, EXAMPLES, FEATURES, ROOTS)
    altered = r.model_copy(update={name: 10 if name in ("fp", "threshold") else bytes(32)})
    with pytest.raises(HallmarkError):
        software_enrollment(p, altered, w, expected_plan=p.identity(), expected_result=r.identity())
    with pytest.raises(HallmarkError):
        software_enrollment(
            p,
            r,
            w.model_copy(update={"bias": 1}),
            expected_plan=p.identity(),
            expected_result=r.identity(),
        )


def test_no_duplicate_missing_or_cross_split_records():
    p = plan()
    for field in ("prompt", "group", "record"):
        with pytest.raises(HallmarkError):
            dataset_id(
                EXAMPLES[:-1]
                + (EXAMPLES[-1].model_copy(update={field: getattr(EXAMPLES[0], field)}),)
            )
    for rows, features, roots in [
        (EXAMPLES[::-1], FEATURES, ROOTS),
        (EXAMPLES, FEATURES[:-1], ROOTS),
        (EXAMPLES, FEATURES, ROOTS[:-1]),
        (EXAMPLES, FEATURES[:-1] + ((True,) * 32,), ROOTS),
    ]:
        with pytest.raises(HallmarkError):
            train_and_audit(p, rows, features, roots)
    for train in [((0, N),), ((0, N), (1, N)), ((True, P), (0, N))]:
        with pytest.raises(HallmarkError):
            fit_centroid(train, 32)


def test_declared_schemas_and_deny_hardware_by_construction():
    for obj, name in [
        (TrainingPlan, "probe-training-plan"),
        (TrainingResult, "probe-training-result"),
        (ProbeAttestation, "probe-attestation"),
    ]:
        schema = obj.model_json_schema()
        assert schema == json.loads(
            (Path(__file__).parents[1] / f"docs/schemas/{name}-v1.json").read_text()
        )
        if obj is not TrainingPlan:
            assert schema["properties"]["hardware_claim"]["const"] == "not-accepted"
    with pytest.raises(ValidationError):
        TrainingPlan.model_validate(plan().model_dump() | dict(expires_at=3701))
    with pytest.raises(ValidationError):
        AuditExample.model_validate(EXAMPLES[1].model_dump() | dict(challenge=True))
