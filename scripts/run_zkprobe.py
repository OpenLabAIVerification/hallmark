"""Reproduce the public SASH residual readout and the held-out software audit on a Mac."""

import json
import os
import platform
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

import composed_input
import probe_audit as audit
import probe_circuit as air
import reference_files
import verify_llm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from run_e2e import sha, write_json
from run_llm_e2e import fetch, patch_source, require

from hallmark._worker import RunBudget, invoke, read_regular, stream_regular, write_new
from hallmark.mandatory_prompt import MandatoryPromptPolicy, sign_mandatory_prompt
from hallmark.wire import H
from hallmark.zkprobe import evaluate_probe, probe_statement

ROOT = air.ROOT
RELEASE = "https://github.com/ai-verification-observatory/hallmark/releases/download/circle-reference-2026-10-28/"
MANIFEST = "2ea625c25d8305d6f006f6b492cffb066e93b5d7e8d92d7da6269156c5c1e6e8"


def pin_sources():
    paths = [
        Path(__file__),
        Path(air.__file__),
        Path(audit.__file__),
        Path(composed_input.__file__),
        *[ROOT / "src/hallmark" / p for p in ("zkprobe.py", "probe_training.py", "evaluation.py")],
        ROOT / "scripts/reference_files.py",
        verify_llm.PROBE / "exact-gemm.patch",
        verify_llm.PROBE / "check_exact_gemm.py",
        *[
            air.PROBE / name
            for name in ("zkprobe.rs", "examples.json", "extract.py", "enrollments.json")
        ],
    ]
    return verify_llm.source_inventory() | {str(p.relative_to(ROOT)): sha(p) for p in paths}


def acquire(url, dest, spec, local=None):
    if local is not None:
        actual = stream_regular(local, spec["bytes"], destination=dest)
        require(actual == dict(bytes=spec["bytes"], sha256=spec["sha256"]), "changed local asset")
    else:
        fetch(url, dest, spec["sha256"], spec["bytes"])


def assets(out, cache=None, *, reference=True):
    out.mkdir()

    def cached(name):
        return None if cache is None else cache / name

    size = 0
    if reference:
        path = out / "reference-manifest.json"
        acquire(RELEASE + path.name, path, dict(bytes=522298, sha256=MANIFEST), cached(path.name))
        entry = json.loads(read_regular(path, 1 << 20))["assets"]["llm-proofs.tar.gz"]
        proofs = out / "proofs.tar.gz"
        acquire(RELEASE + "llm-proofs.tar.gz", proofs, entry, cached("proofs.tar.gz"))
        require(
            reference_files.check_archive(proofs, entry["members"]) == 69, "wrong reference roster"
        )
        write_json(out / "proof-inventory.json", entry["members"])
        size = sum(
            pin["bytes"] for name, pin in entry["members"].items() if name.endswith(".proof.json")
        )
    source = composed_input.case()["source"]
    acquire(source["url"], out / "source.tar.gz", source, cached("source.tar.gz"))
    model = composed_input.case()["model"]
    folder = out / "model"
    folder.mkdir()
    for name, pin in model["files"].items():
        url = f"https://huggingface.co/{model['id']}/resolve/{model['revision']}/{name}"
        acquire(url, folder / name, pin, cached("model/" + name))
    return size


def capture(out, inputs, *, caller_case=None):
    out.mkdir()
    with tarfile.open(inputs / "source.tar.gz") as tar:
        tar.extractall(out / "src", filter="data")
    (tree,) = (out / "src").iterdir()
    require(sha(tree / "harness/uv.lock") == audit.HARNESS_LOCK, "unknown harness lock")
    patch = verify_llm.PROBE / "exact-gemm.patch"
    require(sha(patch) == composed_input.case()["witness_patch_sha256"], "wrong extraction patch")
    env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "HOME") if k in os.environ}
    patch_source(tree, out, env, time.monotonic() + 60)
    venv = out / "venv"
    verify_llm.bounded(
        ["uv", "sync", "--project", tree / "harness", "--locked", "--python", "3.12.12"],
        out / "sync",
        env | {"UV_PROJECT_ENVIRONMENT": str(venv)},
        900,
    )
    python = venv / "bin/python"
    work = out / "worker"
    work.mkdir()
    case_path = verify_llm.PROBE / "response-case.json"
    if caller_case is not None:
        case_path = work / "case.json"
        write_new(case_path, caller_case)
    # Disallow networking and limit the process to these public inputs and its private output.
    bootstrap = """
import os,runpy,sys
os.environ.update(HOME=os.getcwd(),ZK_OUT=os.getcwd(),ZK_THREADS='4',ZK_DEVICE='cpu',
                  HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',OMP_NUM_THREADS='4',
                  RAYON_NUM_THREADS='4',TOKENIZERS_PARALLELISM='false',ZK_MODEL=sys.argv[4])
sys.path.insert(0,sys.argv[1])
runpy.run_path(sys.argv[2],run_name='__main__')
sys.argv=sys.argv[3:]
runpy.run_path(sys.argv[0],run_name='__main__')
"""
    args = [
        "-I",
        "-B",
        "-c",
        bootstrap,
        str(tree),
        str(verify_llm.PROBE / "check_exact_gemm.py"),
        str(air.PROBE / "extract.py"),
        str(inputs / "model"),
        str(case_path),
        str(air.PROBE / "examples.json"),
        "capture",
    ]
    budget = RunBudget(work, time.monotonic() + 1200, 1200, 1200, 4800, 32 << 30, 512 << 20)
    cost = invoke(
        python,
        work,
        args,
        seconds=1200,
        cpu_seconds=4800,
        budget=budget,
        read_paths=(
            venv,
            python.resolve().parents[1],
            tree,
            verify_llm.PROBE,
            air.PROBE,
            inputs / "model",
            Path("/usr/share"),
        ),
    )
    require(cost["exit_code"] == 0, "capture failed. See extraction/worker/stderr.txt")
    return work / "capture", air.summary(cost)


def schedule(out, case):
    # Fresh caller, absolute template/newline fixture. This is not a pause instruction.
    key = Ed25519PrivateKey.generate()
    now = int(time.time())
    body = MandatoryPromptPolicy(
        schema_id="hallmark/mandatory-prompt/1",
        tokenizer=verify_llm.tokenizer_pin(case),
        alignment="absolute-input",
        prefix=tuple(case["prompt_ids"][:6]),
        reminder=(13,),
        stride=17,
        not_before=now - 1,
        expires_at=now + 3600,
    )
    path = out / "policy.cbor"
    write_new(path, sign_mandatory_prompt(body, key).encode())
    pin = dict(
        prompt_key=key.public_key().public_bytes_raw().hex(), prompt_id=body.identity().hex()
    )
    write_json(out / "policy-authority.json", pin)
    return dict(prompt_policy=path, **pin)


def verify_inference(inputs, policy):
    verified = verify_llm.run(inputs, **policy)
    return inference_facts(verified, policy["prompt_id"])


def inference_facts(verified, prompt_id):
    """Only for the fresh, private output of the verifier just invoked by this controller."""
    result = json.loads(read_regular(verified / "result.json", 65536))
    require(
        result["passed"] is True
        and result["mandatory_prompt"]["policy_id"] == prompt_id
        and result["mandatory_prompt"]["present"] is True,
        "signed policy missing",
    )
    folder = verified / "verification/output"
    roots = [
        air.edge(json.loads(read_regular(folder / f"honest-{i}.stdout", 1 << 20))["result"])
        for i in range(2)
    ]
    require(roots[0] == roots[1], "honest proofs disagree")
    commands = json.loads(read_regular(folder / "commands.json", 1 << 20))
    timings = [
        {k: c[k] for k in ("name", "seconds", "peak_child_rss_bytes")}
        for c in commands
        if c["name"] in ("honest-0", "honest-1")
    ]
    require(len(timings) == 2, "missing honest timings")
    return roots[0], dict(
        run=verified.name, root=roots[0].hex(), timings=timings, verification=result
    )


def run(out, cache=None):
    start = time.monotonic()
    require((platform.system(), platform.machine()) == ("Darwin", "arm64"), "requires macOS arm64")
    require(
        sys.version_info[:3] == (3, 12, 12)
        and subprocess.check_output(["uv", "--version"], text=True, timeout=10).split()[:2]
        == ["uv", "0.9.18"],
        "requires Python 3.12.12 and uv 0.9.18",
    )
    require(shutil.disk_usage(out).free >= 16 * 1024**3, "requires 16 GiB free")
    sources = pin_sources()
    write_json(
        out / "protocol.json",
        dict(
            schema_id="hallmark/zkprobe-protocol/1",
            sources=sources,
            release=MANIFEST,
            hardware_claim="not-accepted",
            cloud_cost_usd=0,
            local_threads=4,
            authority_sha256=sha(ROOT / "research/AUTHORITY.json"),
            host=platform.platform(),
            python=platform.python_version(),
            toolchain=verify_llm.TOOLCHAIN,
        ),
    )
    inputs = out / "inputs"
    size = assets(inputs, cache)
    pins = json.loads(read_regular(air.PROBE / "enrollments.json", 8192))
    case = composed_input.case()
    print("Checking exact integer extraction", flush=True)
    records, extraction = capture(out / "extraction", inputs)
    print("Building the pinned Circle companion", flush=True)
    binary = air.build(inputs / "source.tar.gz", out / "engine")
    exe_sha = sha(binary)
    fits, rows, roots, active = audit.fit_all(binary, out, records, pins=pins)
    manifest, weights, _ = fits[2048]
    policy = schedule(out, case)
    # Choose the request, program, model and probe enrollment before verifying.
    beta = H(
        "context",
        [
            "hallmark/sash-probe-request/1",
            secrets.token_bytes(32),
            bytes.fromhex(policy["prompt_id"]),
            air.model_id(),
            manifest.identity(),
            case["prompt"].encode(),
            case["response"].encode(),
        ],
    )
    write_json(
        out / "caller.json",
        dict(beta=beta.hex(), model=air.model_id().hex(), enrolled=pins["2048"]["manifest"]),
    )
    root, llm = verify_inference(inputs, policy)
    llm["proof_json_bytes"] = size
    raw = read_regular(records / "inference.u16", 131072)
    n = len(case["prompt_ids"])
    score, allow = evaluate_probe(manifest, weights, raw, n)
    statement = probe_statement(
        manifest,
        weights,
        enrolled=bytes.fromhex(pins["2048"]["manifest"]),
        model_id=air.model_id(),
        beta=beta,
        root=root,
        active=n,
        score=score,
        allow=allow,
    )
    data, proof = air.proof_pair(binary, out / "inference", statement, raw)
    rejected = air.rejection_suite(binary, out / "negative", statement, raw, data)
    require(len(rejected) == 20, "incomplete rejection suite")
    heldout = {}
    for width, (m, w, r) in fits.items():
        heldout[str(width)] = audit.audit(
            binary, out / f"audit-{width}", records, rows, roots, active, m, w, r
        )
    verify_llm.prompt_authority(
        read_regular(policy["prompt_policy"], 16384),
        bytes.fromhex(policy["prompt_key"]),
        policy["prompt_id"],
        case,
    )
    require(pin_sources() == sources and sha(binary) == exe_sha, "program changed during run")
    report = dict(
        schema_id="hallmark/zkprobe-result/1",
        passed=True,
        qualified_backend=False,
        hardware_claim="not-accepted",
        hiding=False,
        cloud_cost_usd=0,
        seconds=time.monotonic() - start,
        binary_sha256=exe_sha,
        model=air.model_id().hex(),
        beta=beta.hex(),
        inference=proof,
        llm=llm,
        extraction=extraction,
        rejections=rejected,
        training={str(k): v[2] for k, v in fits.items()},
        audit=heldout,
    )
    write_json(out / "result.json", report)
    return report


def main():
    (ROOT / "runs").mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(dir=ROOT / "runs", prefix="zkprobe-"))
    print(f"Outputs: {out}", flush=True)
    cache = os.environ.get("ZKPROBE_INPUTS")
    try:
        result = run(out, Path(cache).resolve() if cache else None)
        print(
            f"Verified SASH, signed template, probe, {len(result['rejections'])} probe rejections "
            "and 30 held-out evaluations."
        )
    except BaseException as exc:
        write_json(out / "failure.json", dict(type=type(exc).__name__))
        raise


if __name__ == "__main__":
    main()
