"""Fresh opened proof workers for the SASH residual readout. Decision 0097."""

import json
import os
import shutil
import tarfile
from pathlib import Path

import composed_input
import verify_llm
from run_e2e import sha, write_json
from run_llm_e2e import require

from hallmark._worker import digest, invoke, read_regular, write_new
from hallmark.wire import H

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "research/probes/circle/zkprobe"
MAX_PROOF = 16 << 20


def model_id(enrollment=None):
    return H(
        "model",
        [
            "hallmark/enrolled-sash-case/1",
            bytes.fromhex(composed_input.CASE_SHA256)
            if enrollment is None
            else enrollment.case_sha256,
            verify_llm.verifier_identity(verify_llm.source_inventory())
            if enrollment is None
            else enrollment.verifier,
        ],
    )


def edge(result):
    """Use only the native result produced in this invocation, never prover metadata."""
    require(
        result["verified"]["all"] is True
        and result["verified"]["accepted"] == 23
        and result["all_chain"] is True
        and result["links_passed"] == len(result["links"]) == 22
        and result["failures"] == result["missing"] == [],
        "incomplete verified LLM",
    )
    link = result["links"][11]
    v = link["verdict"]
    require(
        link["axis"] == v["axis"] == "layer"
        and link["block"] == [0, 0]
        and link["layer"] == [11, 12]
        and link["from"] == "B0L11"
        and link["to"] == "B0L12"
        and all(
            x is True
            for x in (
                link["chains"],
                link["axis_ok"],
                v["coord_ok"],
                v["shape_ok"],
                v["roots_equal"],
                v["present"],
            )
        )
        and v["error"] is None
        and v["in_root"] == v["out_root"],
        "wrong verified edge",
    )
    root = bytes.fromhex(v["out_root"])
    require(len(root) == 32 and root.hex() == v["out_root"], "invalid residual root")
    return root


def build(archive, out):
    """Compile the companion against SASH's fork in an independent source directory."""
    case = composed_input.case()
    source = case["source"]
    require(sha(archive) == source["sha256"], "wrong pinned SASH source")
    out.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(out / "src", filter="data")
    (tree,) = (out / "src").iterdir()
    env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "HOME") if k in os.environ}
    env.update(
        GIT_CEILING_DIRECTORIES=str(tree.parent),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        ZK_SOURCE_COMMIT=source["revision"],
        ZK_SOURCE_DIRTY="true",
        CARGO_TARGET_DIR=str(out / "target"),
        CARGO_BUILD_JOBS="4",
        RAYON_NUM_THREADS="4",
    )
    verify_llm.bounded(
        ["git", "apply", verify_llm.PROBE / "native-verifier.patch"],
        out / "patch",
        env,
        30,
        cwd=tree,
    )
    write_json(tree / "prover/src/enrolled_shapes.json", verify_llm.enrolled_shapes(case))
    write_new(tree / ".source-commit", (source["revision"] + " dirty\n").encode())
    shutil.copyfile(PROBE / "zkprobe.rs", tree / "prover/src/zkprobe.rs")
    with (tree / "prover/Cargo.toml").open("a") as f:
        f.write('\n[[bin]]\nname = "zkprobe"\npath = "src/zkprobe.rs"\n')
    verify_llm.bounded(
        [
            "cargo",
            "+" + verify_llm.TOOLCHAIN,
            "build",
            "--locked",
            "--release",
            "--bin",
            "zkprobe",
            "-j",
            "4",
        ],
        out / "build",
        env,
        1800,
        cwd=tree,
    )
    binary = out / "target/release/zkprobe"
    require(0 < binary.stat().st_size < 128 << 20, "missing companion binary")
    return binary


def summary(cost):
    return {
        k: cost[k]
        for k in ("elapsed_seconds", "max_rss_bytes", "user_seconds", "system_seconds", "exit_code")
    }


def worker(binary, folder, mode, *, statement=None, raw=None, proof=None, reject=False):
    """A proof-only process has access to a new directory containing no tensor."""
    folder.mkdir()
    args = [mode]
    if statement is not None:
        # Keep the full-width input within the worker's bounded parser.
        write_new(folder / "public.json", json.dumps(statement, separators=(",", ":")).encode())
        args.extend(["public.json", "proof.json"])
    if mode == "verify":
        require(
            raw is None and proof is not None and 0 < len(proof) <= MAX_PROOF,
            "invalid verifier input",
        )
        write_new(folder / "proof.json", proof)
    else:
        require(
            mode in ("commit", "prove") and raw is not None and proof is None, "invalid witness job"
        )
        write_new(folder / "activation.u16", raw)
        args.append("activation.u16")
    cost = invoke(binary, folder, args, seconds=30, max_file=MAX_PROOF)
    stdout = read_regular(folder / "stdout.txt", 4096)
    if reject:
        reason = read_regular(folder / "stderr.txt", 65536).splitlines()
        require(
            cost["exit_code"] == 1 and reason and reason[-1].startswith(b"Error: ") and not stdout,
            f"expected clean rejection: {folder.name}",
        )
        return {"error": reason[-1].decode(), **summary(cost)}
    require(cost["exit_code"] == 0, f"worker failed: {folder}")
    if mode == "verify":
        require(
            stdout == b"ACCEPT\n" and cost["files"]["proof.json"]["sha256"] == digest(proof),
            "wrong verification response",
        )
        return summary(cost)
    if mode == "commit":
        root = bytes(json.loads(stdout))
        require(len(root) == 32, "wrong root size")
        return root
    data = read_regular(folder / "proof.json", MAX_PROOF)
    stats = json.loads(stdout)
    require(stats["bytes"] == len(data), "proof size mismatch")
    return data, summary(cost) | stats


def proof_pair(binary, folder, statement, raw):
    folder.mkdir()
    data, proving = worker(binary, folder / "prove", "prove", statement=statement, raw=raw)
    checking = worker(binary, folder / "verify", "verify", statement=statement, proof=data)
    result = dict(
        prove=proving,
        verify=checking,
        sha256=digest(data),
        score=statement["score"],
        allow=statement["allow"],
    )
    write_json(folder / "cost.json", result)
    return data, result


def rejection_suite(binary, out, s, raw, proof):
    out.mkdir()
    results = {}

    def reject(name, public=s, data=proof):
        results[name] = worker(
            binary, out / name, "verify", statement=public, proof=data, reject=True
        )

    for name in ("beta", "manifest", "root", "weights"):
        values = s[name].copy()
        values[0] ^= 1
        reject(name, s | {name: values})
    for name, value in dict(
        version="unknown",
        layer=12,
        active=1 if s["active"] != 1 else 2,
        bias=s["bias"] + 1,
        shift=s["shift"] ^ 1,
        threshold=s["threshold"] + 1,
        score=s["score"] + 1,
        allow=1 - s["allow"],
    ).items():
        reject(name, s | {name: value})
    for name in ("proof-bit", "query-alias", "weaker-fri", "aux-root"):
        obj = json.loads(proof)
        if name == "proof-bit":
            obj["sampled_values"][2][0][0][0][0] ^= 1
        elif name == "query-alias":
            obj["queried_values"][2][0] += 2**31 - 1
        elif name == "weaker-fri":
            obj["config"]["fri_config"]["n_queries"] = 1
        else:
            obj["commitments"][3][0] ^= 1
        reject(name, data=json.dumps(obj, separators=(",", ":")).encode())
    reject("truncated", data=proof[:-1])
    wrong = s | dict(score=s["score"] + 1, allow=int(s["score"] + 1 < s["threshold"]))
    results["false-arithmetic"] = worker(
        binary, out / "false-arithmetic", "prove", statement=wrong, raw=raw, reject=True
    )
    require(
        "ConstraintsNotSatisfied" in results["false-arithmetic"]["error"],
        "false score did not reach AIR",
    )
    # Change a significand while retaining its sign. The linear score is unchanged.
    offset = next(
        i
        for i in range(0, len(raw), 2)
        if 0 < (int.from_bytes(raw[i : i + 2], "little") >> 7 & 255) < 255
    )
    altered = raw[:offset] + bytes([raw[offset] ^ 1]) + raw[offset + 1 :]
    results["wrong-activation"] = worker(
        binary, out / "wrong-activation", "prove", statement=s, raw=altered, reject=True
    )
    h = worker(binary, out / "changed-root", "commit", raw=altered)
    require(list(h) != s["root"], "changed tensor has same commitment")
    replacement, _ = proof_pair(binary, out / "changed-opening", s | dict(root=list(h)), altered)
    reject("substitute-valid-proof", data=replacement)
    write_json(out / "rejections.json", results)
    return results
