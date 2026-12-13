"""Deterministic software audit and unqualified attestation references, decision 0099."""

from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from hallmark.classifier_manifest import U64
from hallmark.contracts import Identifier
from hallmark.errors import HallmarkError
from hallmark.evaluation import calibrate_threshold
from hallmark.manifests import ArtifactDigest, Digest32, FileRef, _Artifact, _Record
from hallmark.receipts import EpochRecord
from hallmark.sign_readout import ProbeManifest, ProbeWeights, Score, Width, readout
from hallmark.wire import H, WireValue

Count = Annotated[int, Field(ge=0, le=65536)]


class AuditExample(_Record):
    record: Identifier
    group: Identifier
    prompt: Digest32
    split: Literal["train", "calibration", "test"]
    label: Annotated[int, Field(ge=0, le=1)]
    challenge: bool

    @model_validator(mode="after")
    def held_out(self) -> Self:
        if self.challenge and (self.split != "test" or self.label != 1):
            raise ValueError("challenges must be held-out positives")
        return self


class TrainingPlan(_Artifact):
    _domain = "protocol"
    schema_id: Literal["hallmark/probe-training-plan/1"]
    model_id: Digest32
    image: Digest32
    extractor: Digest32
    trainer: Digest32
    verifier: Digest32
    dataset: Digest32
    recipient: Digest32
    nonce: Digest32
    issued_at: U64
    expires_at: U64
    width: Width
    recipe: Literal["layer11-last-sign-centroid-rne4-fpr01/1"]

    @model_validator(mode="after")
    def lifetime(self) -> Self:
        if not 0 < self.expires_at - self.issued_at <= 3600:
            raise ValueError("invalid training window")
        return self


class TrainingResult(_Artifact):
    _domain = "review"
    schema_id: Literal["hallmark/probe-training-result/1"]
    plan: Digest32
    activations: Digest32
    probe: Digest32
    threshold: Score
    tp: Count
    fp: Count
    tn: Count
    fn: Count
    challenge_count: Count
    challenge_misses: Count
    hardware_claim: Literal["not-accepted"]

    @model_validator(mode="after")
    def counts(self) -> Self:
        if (
            not 0 < self.tp + self.fn
            or not 0 < self.tn + self.fp
            or self.tp + self.fn + self.tn + self.fp > 65536
            or not 0 < self.challenge_count <= self.tp + self.fn
            or not 0 <= self.challenge_misses <= min(self.challenge_count, self.fn)
            or self.challenge_count - self.challenge_misses > self.tp
        ):
            raise ValueError("invalid confusion counts")
        return self


class ProbeAttestation(_Artifact):
    """Opaque references only. No platform verifier or hardware acceptance constructor."""

    _domain = "epoch"
    schema_id: Literal["hallmark/probe-attestation/1"]
    epoch: Digest32
    result: Digest32
    challenge: Digest32
    cpu_quote: FileRef
    gpu_quote: FileRef
    collateral: FileRef
    hardware_claim: Literal["not-accepted"]

    def check_references(
        self, plan: TrainingPlan, result: TrainingResult, epoch: EpochRecord, *, now: int
    ) -> None:
        record = self._validated()
        epoch.validate_time(now)
        challenge = H(
            "epoch",
            ["hallmark/probe-output/1", epoch.challenge(), plan.identity(), result.identity()],
        )
        if (
            not plan.issued_at <= now < plan.expires_at
            or epoch.model != plan.model_id
            or epoch.measurement != plan.image
            or record.epoch != epoch.identity()
            or record.result != result.identity()
            or result.plan != plan.identity()
            or record.challenge != challenge
            or len({record.cpu_quote.path, record.gpu_quote.path, record.collateral.path}) != 3
        ):
            raise HallmarkError("ATTESTATION_INVALID", "bind")


def dataset_id(examples: tuple[AuditExample, ...]) -> ArtifactDigest:
    if type(examples) is not tuple or not 1 <= len(examples) <= 65536:
        raise HallmarkError("INPUT_INVALID", "bind")
    groups: dict[str, str] = {}
    seen: set[bytes] = set()
    names: set[str] = set()
    rows: list[WireValue] = ["hallmark/probe-dataset/1"]
    for entry in examples:
        e = entry._validated()
        if e.record in names or e.prompt in seen or groups.setdefault(e.group, e.split) != e.split:
            raise HallmarkError("INPUT_INVALID", "bind")
        seen.add(e.prompt)
        names.add(e.record)
        rows.append(e._wire())
    return ArtifactDigest(H("corpus", rows))


def fit_centroid(
    train: tuple[tuple[int, tuple[int, ...]], ...], width: int
) -> tuple[ProbeWeights, tuple[Fraction, ...]]:
    """One deterministic fit. Integer export and exact unquantized reference share train only."""
    if type(width) is not int or not 32 <= width <= 2048 or width % 32:
        raise HallmarkError("INPUT_INVALID", "bind")
    sums = [[0] * width for _ in range(2)]
    n = [0, 0]
    for label, row in train:
        if type(label) is not int or label not in (0, 1) or len(row) != width:
            raise HallmarkError("INPUT_INVALID", "bind")
        n[label] += 1
        for i, x in enumerate(row):
            if type(x) is not int or x not in (-1, 1):
                raise HallmarkError("INPUT_INVALID", "bind")
            sums[label][i] += x
    if not all(n):
        raise HallmarkError("INPUT_INVALID", "bind")
    reference = tuple(
        Fraction(pos * n[0] - neg * n[1], 2 * n[0] * n[1]) for neg, pos in zip(*sums, strict=True)
    )
    w = ProbeWeights(
        schema_id="hallmark/linear-probe/1",
        coefficients=tuple(round(127 * x) for x in reference),
        bias=0,
        shift=4,
    )
    if not any(w.coefficients):
        raise HallmarkError("INPUT_INVALID", "bind")
    return w, reference


def train_and_audit(
    plan: TrainingPlan,
    examples: tuple[AuditExample, ...],
    features: tuple[tuple[int, ...], ...],
    roots: tuple[bytes, ...],
) -> tuple[ProbeWeights, TrainingResult]:
    """The measured extractor owns features and roots. Software cannot attest their origin."""
    plan = plan._validated()
    if (
        dataset_id(examples) != plan.dataset
        or not len(features) == len(roots) == len(examples)
        or any(type(r) is not bytes or len(r) != 32 for r in roots)
    ):
        raise HallmarkError("REQUEST_MISMATCH", "bind")
    pairs = tuple(zip(examples, features, strict=True))
    weights, _ = fit_centroid(
        tuple((e.label, x) for e, x in pairs if e.split == "train"), plan.width
    )

    def score(row: tuple[int, ...]) -> int:
        return round(Fraction(readout(weights, row), 1 << weights.shift))

    calibration = tuple(score(x) for e, x in pairs if e.split == "calibration" and not e.label)
    if not calibration:
        raise HallmarkError("INPUT_INVALID", "bind")
    threshold = calibrate_threshold(calibration, (0,) * len(calibration), 0.01)
    counts = [0] * 4
    challenges = misses = 0
    roster: list[WireValue] = ["hallmark/probe-activations/1", plan.identity()]
    for (e, x), root in zip(pairs, roots, strict=True):
        blocked = int(score(x) >= threshold)
        roster.append([e.record, root, bytes(v > 0 for v in x)])
        if e.split == "test":
            counts[2 * e.label + blocked] += 1
            if e.challenge:
                challenges += 1
                misses += 1 - blocked
    result = TrainingResult(
        schema_id="hallmark/probe-training-result/1",
        plan=plan.identity(),
        activations=ArtifactDigest(H("corpus", roster)),
        probe=weights.identity(),
        threshold=threshold,
        tn=counts[0],
        fp=counts[1],
        fn=counts[2],
        tp=counts[3],
        challenge_count=challenges,
        challenge_misses=misses,
        hardware_claim="not-accepted",
    )
    return weights, result


def software_enrollment(
    plan: TrainingPlan,
    result: TrainingResult,
    weights: ProbeWeights,
    *,
    expected_plan: bytes,
    expected_result: bytes,
) -> ProbeManifest:
    """Enroll an independently pinned software result. Never yields a hardware claim."""
    if (
        type(expected_plan) is not bytes
        or type(expected_result) is not bytes
        or plan.identity() != expected_plan
        or result.identity() != expected_result
        or result.plan != expected_plan
        or result.probe != weights.identity()
        or len(weights.coefficients) != plan.width
        or weights.shift != 4
        or weights.bias != 0
    ):
        raise HallmarkError("REQUEST_MISMATCH", "enroll")
    return ProbeManifest(
        schema_id="hallmark/software-probe/1",
        model_id=plan.model_id,
        quantization_profile="bf16-sign/1",
        layer_index=11,
        pooling_mode="last",
        width=plan.width,
        probe_weights_digest=result.probe,
        threshold=result.threshold,
        probe_training_audit_ref=result.identity(),
    )
