"""Workflow definitions; proof semantics remain in the existing frozen drivers."""

import platform
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from .records import read_json


@dataclass(frozen=True)
class Stage:
    id: str
    title: str
    markers: tuple[str, ...]


@dataclass(frozen=True)
class Example:
    title: str
    prompt: str
    response: str
    note: str


@dataclass(frozen=True)
class Parameter:
    name: str
    label: str
    hint: str = ""
    kind: str = "text"
    required: bool = False
    default: str = ""
    suggestions: str | None = None
    read_only: bool = False


@dataclass(frozen=True)
class Workflow:
    id: str
    title: str
    summary: str
    scheme: str
    claim: str
    duration: str
    disk_gib: int
    paid_ceiling: str | None
    fields: tuple[Parameter, ...]
    stages: tuple[Stage, ...]
    schema: str | None
    docs: str
    mac_only: bool = True
    example: Example | None = None
    local_when: str | None = None

    def public(self):
        return asdict(self)


LLM_EXAMPLE = Example(
    title="Fixed TinyLlama case",
    prompt="Name the capital of France in one short sentence.",
    response="The capital of France is Paris.",
    note="One dense TinyLlama-1.1B proof covers eight tokens through EOS.",
)
DEMO = "research/probes/flashprove/zkprobe/demo-caller.json"
DEMO_SHA256 = "0405ad36fac34589d1f96f15d415031b451d1bf368c3bf7c0685ea7e7c088728"
LLM_RUN = Parameter(
    "llm_run",
    "FlashProve public case",
    "Select the public directory containing example.proof, config and ivk under runs/.",
    kind="retained",
    required=True,
)
CLASSIFIER_RUN = Parameter(
    "classifier_run",
    "Classifier preparation",
    "Optional: reuse a completed classifier run.",
    kind="retained",
    suggestions="classifier_run",
)
CIRCLE_STAGES = (
    Stage("mlp", "Train and export MLP", ("mlp-training",)),
    Stage("cnn", "Train and export CNN", ("cnn-training",)),
    Stage(
        "compile", "Build Circle prover and verifier", ("circle-prove-build", "circle-verify-build")
    ),
    Stage("prove", "Prove and check request bindings", ("circle-proofs",)),
)

WORKFLOWS = (
    Workflow(
        id="zkprobe",
        title="Verify a safety classifier",
        summary="Check the four demo prompts or a run you created with the TinyLlama probe.",
        scheme="FlashProve / HZ21",
        claim="One proof per request binds the model and the classifier score. "
        "Proof validity and classification accuracy are separate.",
        duration="Minutes on CPU",
        disk_gib=2,
        paid_ceiling=None,
        fields=(
            Parameter(
                "proofs",
                "Demo proofs or your caller directory",
                "Use demo proofs or your runs/hz21-run-… folder. Never trust a prover’s caller.",
                kind="retained",
                required=True,
                default="runs/hz21-demo/proofs",
            ),
        ),
        stages=(
            Stage("prepare", "Check public inputs", ("Admitting public inputs",)),
            Stage("compile", "Build enrolled verifier", ("Building HZ21 verifier",)),
            Stage("verify", "Verify each proof", ("Checking request",)),
            Stage("controls", "Reject changed claims", ("Checking altered inputs",)),
        ),
        schema="hallmark.hz21-verified/1",
        docs="docs/ZKPROBE.md",
        mac_only=False,
    ),
    Workflow(
        id="classifiers-circle",
        title="Circle STARK classifiers",
        summary="Train an MLP and CNN; prove three classifiers on three requests.",
        scheme="STWO / Circle STARK",
        claim="Nine Circle proofs, freshly verified against caller-owned requests.",
        duration="Minutes + first build",
        disk_gib=12,
        paid_ceiling=None,
        fields=(CLASSIFIER_RUN,),
        stages=CIRCLE_STAGES,
        schema="hallmark.circle-e2e-result/1",
        docs="docs/DEMO.md",
    ),
    Workflow(
        id="composed-circle",
        title="Verify and classify a dialogue",
        summary="Join one TinyLlama proof and three fresh Circle classifier proofs.",
        scheme="FlashProve + STWO / Circle STARK",
        claim="The host matches requests across four independent proofs. No recursion.",
        duration="Minutes with retained response proof",
        disk_gib=12,
        paid_ceiling=None,
        fields=(LLM_RUN, CLASSIFIER_RUN),
        stages=(
            Stage("verify", "Check dense response proof", ("Composed evidence:",)),
            *CIRCLE_STAGES,
        ),
        schema="hallmark.circle-composed-flashprove-request-result/1",
        docs="docs/COMPOSED-DEMO.md",
        example=LLM_EXAMPLE,
    ),
    Workflow(
        id="verify-llm",
        title="Verify a TinyLlama response",
        summary="Rebuild the dense verifier, check the response and test eight changes.",
        scheme="FlashProve / H821",
        claim="Fresh verification of one retained public answer proof.",
        duration="Minutes on CPU",
        disk_gib=2,
        paid_ceiling=None,
        fields=(LLM_RUN,),
        stages=(Stage("verify", "Build verifier and check proof", ("Outputs:",)),),
        schema="hallmark.flashprove-tinyllama-proof/1",
        docs="docs/LLM-PROOF.md",
        example=LLM_EXAMPLE,
        mac_only=False,
    ),
    Workflow(
        id="conformance",
        title="Software conformance",
        summary="Check the frozen software contracts without generating a proof.",
        scheme="Software check",
        claim="156 software cases; no cryptographic proof or hardware attestation.",
        duration="A few seconds",
        disk_gib=1,
        paid_ceiling=None,
        fields=(),
        stages=(Stage("check", "Run software conformance cases", ()),),
        schema=None,
        docs="docs/START.md",
        mac_only=False,
    ),
)
CATALOG = {item.id: item for item in WORKFLOWS}


def retained_path(root, value, required=False):
    if not value and not required:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError("Select a retained run")
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    resolved = path.resolve()
    if (
        not resolved.is_relative_to((root / "runs").resolve())
        or path.is_symlink()
        or not resolved.is_dir()
    ):
        raise ValueError("Retained inputs must be existing directories under this checkout’s runs/")
    return resolved


def plan(root, workflow, parameters, uv):
    if not isinstance(parameters, dict) or set(parameters) - {
        field.name for field in workflow.fields
    }:
        raise ValueError("Unknown workflow parameter")
    if any(not isinstance(value, str) for value in parameters.values()):
        raise ValueError("Workflow parameters must be strings")
    parameters = {
        field.name: parameters.get(field.name, field.default)
        for field in workflow.fields
        if parameters.get(field.name, field.default)
    }
    for field in workflow.fields:
        if field.required and not parameters.get(field.name):
            raise ValueError("Required: " + field.label)
    args = [str(uv), "run", "--locked", "--python", "3.12.12"]
    llm = retained_path(root, parameters.get("llm_run"))
    classifier = retained_path(root, parameters.get("classifier_run"))
    if workflow.id == "zkprobe":
        proofs = retained_path(root, parameters["proofs"], required=True)
        caller, pin = DEMO, DEMO_SHA256
        if proofs.parent == (root / "runs").resolve() and re.fullmatch(
            r"hz21-run-[a-z0-9_]{8}", proofs.name
        ):
            receipt = read_json(proofs / "stage.json", 4096)
            pin = receipt.get("caller_sha256")
            if (
                receipt.get("directory") != "public-" + proofs.name
                or not isinstance(pin, str)
                or not re.fullmatch("[0-9a-f]{64}", pin)
            ):
                raise ValueError("Missing or invalid pre-submission caller pin")
            caller = str(proofs / "caller.json")
            proofs = retained_path(root, str(proofs / "worker/proofs"), required=True)
        args += [
            "--extra",
            "zkprobe",
            "python",
            "scripts/run_zkprobe.py",
            "verify",
            "--caller",
            caller,
            "--caller-sha256",
            pin,
            "--proofs",
            str(proofs),
            "--controls",
        ]
    elif workflow.id in {"classifiers-circle", "composed-circle"}:
        args += ["--extra", "train", "python"]
        if workflow.id == "composed-circle":
            args += ["scripts/run_circle_composed.py", "--flashprove-case", str(llm)]
        else:
            args += ["scripts/run_circle_e2e.py"]
        if classifier:
            args += ["--classifier-run", str(classifier)]
    elif workflow.id == "verify-llm":
        args += ["python", "scripts/flashprove_tinyllama_proof.py", "--case", str(llm)]
    elif workflow.id == "conformance":
        args += [
            "python",
            "scripts/check_conformance.py",
            "--corpus",
            "tests/vectors/v1/corpus.json",
            "--expected-corpus",
            (root / "tests/vectors/v1/corpus.id").read_text().strip(),
            "--software-only",
            "--self-test",
        ]
    else:
        raise ValueError("Workflow has no command adapter")
    return dict(command=args, paid=False, ceiling="0", parameters=parameters)


def preflight(root, workflow, uv):
    checks = []

    def add(label, ok, detail):
        checks.append(dict(label=label, ok=bool(ok), detail=detail))

    add("Checkout", (root / "research/probes/flashprove/zkprobe/profile.json").is_file(), str(root))
    add(
        "Platform",
        not workflow.mac_only or (platform.system(), platform.machine()) == ("Darwin", "arm64"),
        "Apple Silicon Mac" if workflow.mac_only else "macOS / Linux",
    )
    free = shutil.disk_usage(root).free / 1024**3
    add(
        "Free storage",
        free >= workflow.disk_gib,
        f"{free:.1f} GiB available / {workflow.disk_gib} GiB required",
    )
    try:
        version = subprocess.check_output([str(uv), "--version"], text=True, timeout=5).split()[:2]
    except (OSError, subprocess.SubprocessError):
        version = []
    add("Frozen tool", version == ["uv", "0.9.18"], "uv 0.9.18 supplied by the app environment")
    if workflow.id in {"verify-llm", "zkprobe", "composed-circle"}:
        add("Native compiler", shutil.which("c++"), "C++ compiler for FlashProve")
        add("Git", shutil.which("git"), "Apply pinned FlashProve source patches")
    if workflow.id in {"classifiers-circle", "composed-circle"}:
        add("Rust", shutil.which("cargo"), "Native verifier needs the documented Rust toolchain")
    return checks
