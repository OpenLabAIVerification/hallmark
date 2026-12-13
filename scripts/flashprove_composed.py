"""Check the enrolled FlashProve token request, response and proof for composition."""

from pathlib import Path

import composed_input
import flashprove as fp
import flashprove_tinyllama as ft
import flashprove_tinyllama_proof as proof
import flashprove_tinyllama_request as request_text
from proof_io import require
from run_e2e import sha, write_json

from hallmark.wire import H

ROOT = fp.ROOT
SOURCES = (
    *(
        ROOT / "scripts" / name
        for name in (
            "flashprove.py",
            "flashprove_tinyllama.py",
            "flashprove_tinyllama_answer.py",
            "flashprove_tinyllama_proof.py",
            "flashprove_tinyllama_request.py",
            "flashprove_composed.py",
            "composed_input.py",
            "run_e2e.py",
            "proof_io.py",
            "llm_authority.py",
        )
    ),
    *sorted((ROOT / "src/hallmark").glob("*.py")),
    ROOT / "uv.lock",
    fp.PROBE / "source.json",
    *(
        ft.PROBE / name
        for name in (
            "patches.json",
            "verifier.patch",
            "prover.patch",
            "tools.patch",
            "kit.json",
            "enrollment.json",
            "request_text.py",
        )
    ),
    ROOT / "research/probes/flashprove/tinyllama/response-case.json",
)


def source_inventory():
    return {str(path.relative_to(ROOT)): sha(path) for path in SOURCES}


def verifier_identity(inventory):
    return H(
        "program", dict(schema_id="hallmark/flashprove-llm-verifier-source/1", files=inventory)
    )


def verify(case_dir, output):
    """Text, then proof, both afresh; writes result.json in `output` and returns the folder."""
    case = composed_input.case()
    enrolled = proof.ENROLLED
    require(enrolled["case_sha256"] == composed_input.CASE_SHA256, "enrolled for another case")
    require(
        enrolled["kit_json_sha256"] == sha(ft.PROBE / "kit.json")
        and (enrolled["h_par"], enrolled["configuration"])
        == (proof.KIT["h_par"], proof.KIT["configuration"])
        and enrolled["verifier_source_digest"] == ft.PINS["verifier_source_digest"],
        "the enrollment is not for the committed kit and patches",
    )
    output.mkdir()
    text = request_text.check_text(output)
    checked = proof.verify(Path(case_dir), enrolled["commitment_id"], output)
    require(
        checked["patched_verdict"] == "YES"
        and checked["unpatched_verdict"] == "NO: policy-tables"
        and checked["altered_copies_rejected"] == 8
        and checked["commitment_id"] == enrolled["commitment_id"]
        and checked["checked_tokens"] == case["answer_ids"]
        and checked["builds"]["patched"]["source_digest"] == enrolled["verifier_source_digest"],
        "incomplete FlashProve verification",
    )
    result = dict(
        schema_id="hallmark.flashprove-llm-result/1",
        passed=True,
        response=case["response"],
        proofs=1,
        fresh_verifications=1,
        altered_copies_rejected=checked["altered_copies_rejected"],
        commitment_id=checked["commitment_id"],
        commitment_id_source=checked["commitment_id_source"],
        range=checked["range"],
        checked_tokens=checked["checked_tokens"],
        request_text=text,
        files=checked["files"],
        builds=checked["builds"],
        unpatched_verdict=checked["unpatched_verdict"],
        seconds=checked["seconds"],
        cloud_cost_usd=0,
        qualified_backend=False,
        security_review=False,
        hiding_claim=False,
    )
    write_json(output / "result.json", result)
    return output
