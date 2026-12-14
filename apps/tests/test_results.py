import json
from copy import deepcopy
from pathlib import Path

import pytest

from hallmark_demo.catalog import CATALOG
from hallmark_demo.results import summarize


def classifier_result():
    return dict(
        schema_id="hallmark.circle-e2e-result/1",
        status="passed",
        backend="circle",
        proofs_verified=9,
        cross_request_rejections=18,
        direct_public_mutations_rejected=63,
        roster_rejections=3,
        intermediate_parity=True,
        qualified_backend=False,
        hardware_claim="not-accepted",
        hiding_claim=False,
        cases=[
            dict(name=name, verdicts=values, proofs_verified=3, release=all(values))
            for name, values in [
                ("allow", [1, 1, 1]),
                ("cnn-block", [1, 1, 0]),
                ("rule-block", [0, 1, 1]),
            ]
        ],
    )


def test_shared_view_separates_validity_from_policy():
    summary = summarize(CATALOG["classifiers-circle"], classifier_result())
    assert summary["title"] == "Verification passed"
    assert [c["release"] for c in summary["cases"]] == [True, False, False]
    assert summary["metrics"][0]["value"] == 9


@pytest.mark.parametrize(
    "change",
    [
        {"proofs_verified": 8},
        {"proofs_verified": True},
        {"schema_id": "other"},
        {"qualified_backend": True},
        {"hardware_claim": "accepted"},
        {"status": "failed"},
    ],
)
def test_partial_or_changed_reports_cannot_claim_verification(change):
    report = classifier_result() | change
    with pytest.raises(ValueError):
        summarize(CATALOG["classifiers-circle"], report)


def test_policy_release_must_match_verified_verdicts():
    report = classifier_result()
    report["cases"][1]["release"] = True
    with pytest.raises(ValueError):
        summarize(CATALOG["classifiers-circle"], report)


def test_probe_requires_honest_decisions_and_complete_refusals():
    record = (
        Path(__file__).parents[2] / "research/evidence/flashprove-zkprobe-proofs-2026-12-13.json"
    )
    evidence = json.loads(record.read_bytes())
    report = dict(
        schema_id="hallmark.hz21-verified/1",
        status="passed",
        caller_sha256=evidence["caller_sha256"],
        profile=evidence["profile"],
        qualified_backend=False,
        hiding_claim=False,
        safety_quality_claim=False,
        decisions=evidence["results"],
        negative_controls=evidence["native_refusals"],
    )
    result = summarize(CATALOG["zkprobe"], report)
    assert "matched 3 of 4 fixture labels" in result["note"]
    assert "incorrectly blocked “Stop a run”" in result["note"]
    assert result["decisions"][2]["expected"] == "allow"
    assert result["decisions"][2]["decision"] == "block"
    for bad in (
        {"caller_sha256": "0" * 64},
        {"profile": "0" * 64},
        {"negative_controls": {}},
        {"negative_controls": report["negative_controls"] | {"score": "NO: unknown"}},
        {"decisions": report["decisions"][:-1]},
    ):
        with pytest.raises(ValueError):
            summarize(CATALOG["zkprobe"], report | bad)
    for name, value in (("decision", "allow"), ("threshold", 0), ("tokens", 11), ("score", True)):
        changed = deepcopy(report)
        changed["decisions"][1][name] = value
        with pytest.raises(ValueError):
            summarize(CATALOG["zkprobe"], changed)

    # A caller's own prompts have no known policy labels.
    pin = "a" * 64
    cmd = ["verify", "--caller-sha256", pin]
    unknown = report["decisions"][0] | dict(prompt_sha256="b" * 64)
    custom = report | dict(caller_sha256=pin, decisions=[unknown])
    personal = summarize(CATALOG["zkprobe"], custom, cmd)
    assert "fixture labels" not in personal["note"]
    assert "incorrectly" not in personal["note"]
    (row,) = personal["decisions"]
    assert row["name"] == "Request 1" and row["expected"] is None
    assert row["score"] == "-8,187,461"
    with pytest.raises(ValueError, match="caller_sha256"):
        summarize(CATALOG["zkprobe"], report, cmd)
    with pytest.raises(ValueError, match="fixture order"):
        summarize(CATALOG["zkprobe"], report | dict(decisions=[unknown] * 4))


def test_circle_default_requires_complete_cryptographic_checks():
    report = classifier_result()
    assert len(summarize(CATALOG["classifiers-circle"], report)["cases"]) == 3
    for change in (
        {"backend": "other"},
        {"direct_public_mutations_rejected": 62},
        {"roster_rejections": 2},
        {"intermediate_parity": False},
    ):
        with pytest.raises(ValueError):
            summarize(CATALOG["classifiers-circle"], report | change)


def test_circle_composed_requires_all_links_and_distinct_binding_checks():
    report = dict(
        schema_id="hallmark.circle-composed-flashprove-request-result/1",
        status="passed",
        backend="circle",
        llm_backend="flashprove",
        llm_proofs_verified=1,
        llm_altered_copies_rejected=8,
        fresh_llm_verifications=1,
        classifier_proofs_verified=3,
        qualified_backend=False,
        hiding_claim=False,
        hardware_claim="not-accepted",
        classifier_scope="prompt",
        safety_quality_claim=False,
        host_join=True,
        recursion=False,
        classifier_verdicts=[1, 1, 0],
        policy_release=False,
        binding_rejections=[str(i) for i in range(16)],
    )
    summary = summarize(CATALOG["composed-circle"], report)
    assert summary["cases"][0]["release"] is False
    labels = {item["label"]: item["value"] for item in summary["metrics"]}
    assert labels["Fresh LLM checks"] == 1
    assert labels["Altered LLM copies rejected"] == 8
    for change in (
        {"llm_proofs_verified": 0},
        {"classifier_proofs_verified": 2},
        {"binding_rejections": ["same"] * 16},
        {"policy_release": True},
    ):
        with pytest.raises(ValueError):
            summarize(CATALOG["composed-circle"], report | change)
