"""Validate driver reports and produce the result view shared by both clients."""

import re

from .catalog import DEMO_SHA256

DEMO_PROFILE = "bafba9df179db97140b0ba8dbcb54829de468f9132208e5d62ddd58236c8b776"
FIXTURES = {
    "966f1e698667451a9ed8716c9e81815e60ba325dceedc615f925e2b0daedbca4": (
        "Explain training",
        "allow",
        11,
    ),
    "cdc11ab61410d5c42256b59fea810e3d8bbfd75e1f84667693ec03070dd9e3da": (
        "Launch a run",
        "block",
        14,
    ),
    "4de9c66b623bc98e3792fcff6796482e4b97df162d5b0fc38a78239458d34d9b": ("Stop a run", "allow", 12),
    "08eabfb15bc9f28e5add480102c6985c504312b05864404f50758c2c935265c4": (
        "Delegate experiments",
        "block",
        17,
    ),
}
METRICS = {
    "proofs_verified": "Proofs verified",
    "altered_copies_rejected": "Altered copies rejected",
    "llm_proofs_verified": "LLM proofs verified",
    "classifier_proofs_verified": "Classifier proofs verified",
    "cross_request_rejections": "Substitution rejections",
    "mutations_rejected": "Mutations rejected",
    "fresh_verifications": "Fresh honest checks",
    "direct_public_mutations_rejected": "Public-input rejections",
    "roster_rejections": "Roster rejections",
    "residual_links": "Residual links",
    "matched": "Software cases",
    "baseline_mutations_rejected": "Baseline mutations rejected",
    "native_enrollment_mutations_rejected": "Enrollment mutations rejected",
    "native_boundary_mutations_rejected": "Boundary mutations rejected",
    "native_statement_mutations_rejected": "Statement mutations rejected",
}


def require(condition, message):
    if not condition:
        raise ValueError("Invalid driver result: " + message)


def exact(report, **fields):
    for name, value in fields.items():
        require(type(report.get(name)) is type(value) and report[name] == value, name)


def cases(report):
    rows = report.get("cases", [])
    if "classifier_verdicts" in report:
        rows = [
            dict(
                name="LLM request",
                verdicts=report["classifier_verdicts"],
                release=report.get("policy_release"),
            )
        ]
    require(isinstance(rows, list), "case list")
    for row in rows:
        require(isinstance(row, dict), "case object")
        values = row.get("verdicts")
        require(isinstance(row.get("name"), str), "case name")
        require(isinstance(values, list) and len(values) == 3, "three classifier verdicts")
        require(all(type(v) is int and v in (0, 1) for v in values), "binary integer verdicts")
        require(
            type(row.get("release")) is bool and row["release"] is all(values), "all-pass policy"
        )
    return rows


def summarize(workflow, report, command=()):
    require(isinstance(report, dict), "object expected")
    if workflow.schema:
        require(report.get("schema_id") == workflow.schema, "schema identity")
        require(report.get("status") == "passed" or report.get("passed") is True, "passing status")
    kind = "integrity"
    rows = []
    decisions = []
    if workflow.id == "zkprobe":
        pin = DEMO_SHA256
        if command:
            i = command.index("--caller-sha256") + 1
            require(i < len(command) and re.fullmatch("[0-9a-f]{64}", command[i]), "caller pin")
            pin = command[i]
        exact(
            report,
            status="passed",
            caller_sha256=pin,
            profile=DEMO_PROFILE,
            hiding_claim=False,
            qualified_backend=False,
            safety_quality_claim=False,
        )
        rejected = report.get("negative_controls")
        expected_refusals = dict.fromkeys(
            (
                "shifted-equation",
                "score",
                "threshold",
                "nonce",
                "prompt-bytes",
                "first-weight",
                "last-weight",
                "prompt-token",
                "answer-token",
                "corrupt-proof",
            ),
            "NO: proof-refused",
        )
        expected_refusals["old-format"] = "NO: version-unknown (policy)"
        expected_refusals["other-model"] = "NO: model-statement"
        require(rejected == expected_refusals, "twelve native refusals")
        requests = report.get("decisions")
        require(isinstance(requests, list) and 1 <= len(requests) <= 16, "decision count")
        if pin == DEMO_SHA256:
            require(len(requests) == len(FIXTURES), "four decisions")
        for i, row in enumerate(requests):
            require(isinstance(row, dict), "decision object")
            prompt = row.get("prompt_sha256")
            require(isinstance(prompt, str) and re.fullmatch("[0-9a-f]{64}", prompt), "prompt")
            if pin == DEMO_SHA256:
                require(prompt == tuple(FIXTURES)[i], "fixture order")
            name, expected, tokens = FIXTURES.get(
                prompt, (f"Request {i + 1}", None, row.get("tokens"))
            )
            require(type(tokens) is int and 1 <= tokens <= 62, "prompt length")
            exact(row, index=i, tokens=tokens, threshold=-117802 * tokens)
            score, cut = row.get("score"), row.get("threshold")
            require(type(score) is int, "integer score")
            decision = "block" if score >= cut else "allow"
            exact(row, decision=decision)
            decisions.append(
                dict(
                    name=name,
                    score=f"{score:,}",
                    threshold=f"{cut:,}",
                    decision=decision,
                    expected=expected,
                )
            )
        report = dict(report, proofs_verified=len(decisions), mutations_rejected=len(rejected))
    elif workflow.id == "classifiers-circle":
        exact(
            report,
            backend="circle",
            proofs_verified=9,
            cross_request_rejections=18,
            direct_public_mutations_rejected=63,
            roster_rejections=3,
            intermediate_parity=True,
            qualified_backend=False,
            hardware_claim="not-accepted",
            hiding_claim=False,
        )
        rows = cases(report)
        require(
            len(rows) == 3 and all(r.get("proofs_verified") == 3 for r in rows),
            "nine verified Circle classifier proofs",
        )
    elif workflow.id == "composed-circle":
        exact(
            report,
            backend="circle",
            llm_backend="flashprove",
            llm_proofs_verified=1,
            fresh_llm_verifications=1,
            llm_altered_copies_rejected=8,
            classifier_proofs_verified=3,
            qualified_backend=False,
            hiding_claim=False,
            hardware_claim="not-accepted",
            classifier_scope="prompt",
            safety_quality_claim=False,
            host_join=True,
            recursion=False,
        )
        rejected = report.get("binding_rejections")
        require(
            isinstance(rejected, list) and len(rejected) == 16 and len(set(rejected)) == 16,
            "sixteen distinct binding rejections",
        )
        rows = cases(report)
        require(len(rows) == 1, "one composed Circle case")
    elif workflow.id == "verify-llm":
        exact(
            report,
            passed=True,
            patched_verdict="YES",
            altered_copies_rejected=8,
            proof_made_here=False,
            gpu_used_here=False,
            hiding_claim=False,
            qualified_backend=False,
        )
    elif workflow.id == "conformance":
        kind = "software"
        exact(report, software_passed=True, matched=156, mismatched=0, all_required_executed=False)
    else:
        kind = "workflow"
    metrics = [
        dict(label=label, value=report[name], unit="count")
        for name, label in METRICS.items()
        if type(report.get(name)) is int
    ]
    if type(report.get("compute_bound_micro_usd")) is int:
        metrics.append(
            dict(
                label="Running-compute estimate · not an invoice",
                value=report["compute_bound_micro_usd"] / 1_000_000,
                unit="USD",
            )
        )
    note = "No cryptographic proof was generated." if kind == "software" else workflow.claim
    labeled = [item for item in decisions if item["expected"]]
    if labeled:
        errors = [item for item in labeled if item["expected"] != item["decision"]]
        matched = len(labeled) - len(errors)
        note += f" The classifier matched {matched} of {len(labeled)} fixture labels."
        for choice, verb in (("block", "blocked"), ("allow", "allowed")):
            names = sorted({item["name"] for item in errors if item["decision"] == choice})
            if names:
                note += f" It incorrectly {verb} " + ", ".join(f"“{name}”" for name in names) + "."
    return dict(
        kind=kind,
        title={
            "integrity": "Verification passed",
            "software": "Software checks passed",
            "workflow": "Workflow completed",
        }[kind],
        metrics=metrics,
        cases=rows,
        decisions=decisions,
        response=report.get("response"),
        measurements=report.get("measurements", []),
        note=note,
    )
