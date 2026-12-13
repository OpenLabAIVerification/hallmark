"""Public prompt -> native FlashProve proof -> independently checked safety decision."""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from proof_io import require
from run_e2e import sha, write_json
from stage_flashprove_slurm import stage_zkprobe
from zkprobe_inputs import ZK, scratch
from zkprobe_verify import challenges, enrollment, new_caller, verify


def prepare(output, prompts):
    """The caller keeps the original text and fresh challenges outside the worker stage."""
    enrollment()
    caller = new_caller(prompts)
    jobs = challenges(caller, output)
    request = json.dumps([x.public() for x in jobs], sort_keys=True).encode()
    write_json(output / "caller.json", caller)
    caller_pin = sha(output / "caller.json")
    stage = output / ("public-" + output.name)
    stage.mkdir()
    manifest = stage_zkprobe(stage, request)
    write_json(
        output / "stage.json", dict(directory=stage.name, sha256=manifest, caller_sha256=caller_pin)
    )
    return stage, manifest, caller_pin


def job_state(status, job):
    match = re.search(r"\bJobState=(\w+)", status)
    if not match:
        match = re.search(rf"(?m)^\s*{job}\s+(\w+)", status)  # scheduler accounting fallback
    require(match, "runner returned no recognizable job state")
    return match.group(1)


def run_stage(runner, stage, manifest, output, build=None):
    """One explicit, bounded submission. No provider discovery or paid fallback."""

    reuse = build not in (None, "save")
    if reuse:
        require(re.fullmatch(r"[1-9][0-9]{0,19}:[0-9a-f]{64}", build), "invalid private build pin")

    def call(*args):
        return subprocess.check_output([runner, *args], text=True, timeout=300).strip()

    remote = "work/" + stage.name
    print(call("sync", stage), file=sys.stderr, flush=True)
    job = call(
        "submit",
        "--gpu",
        "h100",
        "--gpus",
        "1",
        "--cpus",
        "16",
        "--mem",
        "155G",
        "--time",
        "0:15:00" if reuse else "0:36:00",
        "--name",
        "hz21-prove",
        "--dir",
        remote,
        "--",
        "bash",
        "-c",
        f"set -eu; echo '{manifest}  stage.sha256' | sha256sum --strict -c -; "
        "sha256sum --strict --quiet -c stage.sha256; "
        "bash research/probes/flashprove/slurm/run.sh hz21" + (f" {build}" if build else ""),
    )
    require(re.fullmatch(r"[1-9][0-9]*", job), "invalid job ID")
    location = f"{remote}/results/{job}"
    write_json(output / "job.json", dict(job=job, results=location, build=build))
    print(f"Submitted {job}. Remote output {location}", file=sys.stderr, flush=True)
    previous = None
    while True:
        state = job_state(call("status", job), job)
        if state != previous:
            print(f"{job} {state}", file=sys.stderr, flush=True)
            previous = state
        if state not in {"PENDING", "CONFIGURING", "RUNNING", "COMPLETING", "SUSPENDED"}:
            break
        time.sleep(20)
    (output / "job.log").write_text(call("logs", job) + "\n")
    require(state == "COMPLETED", f"job {job} ended {state}")
    call("fetch", location + "/", str(output / "worker") + "/")
    if build:
        pin = (output / "worker/build-pin.txt").read_text().strip()
        if reuse:
            require(pin == build, "worker did not use the requested build")
        else:
            require(re.fullmatch(rf"{job}:[0-9a-f]{{64}}", pin), "invalid saved build pin")
        print(f"Private worker build: {pin}", file=sys.stderr, flush=True)
    return output / "worker/proofs"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "stage"):
        p = modes.add_parser(name)
        p.add_argument(
            "--prompt",
            action="append",
            help="public prompt (repeatable), default four synthetic cases",
        )
        if name == "run":
            p.add_argument(
                "--runner",
                default=os.environ.get("ZKPROBE_RUNNER"),
                help="Slurm adapter supporting sync, submit, status, logs and fetch",
            )
            p.add_argument("--controls", action="store_true")
            p.add_argument(
                "--build",
                default=os.environ.get("ZKPROBE_BUILD"),
                help="save or JOB:SHA256 from your own trusted Slurm build, default rebuild",
            )
    check = modes.add_parser("verify")
    check.add_argument("--caller", type=Path, required=True, help="caller file held before proving")
    check.add_argument(
        "--caller-sha256", help="pre-submission caller SHA-256, required except for the pinned demo"
    )
    check.add_argument("--proofs", type=Path, required=True, help="proofs directory from worker")
    check.add_argument("--controls", action="store_true", help="also run native refusal tests")
    args = parser.parse_args()
    if args.command == "run" and not args.runner:
        parser.error("set ZKPROBE_RUNNER or use stage and verify with your own Slurm commands")
    output = scratch("hz21-" + args.command)
    if args.command != "verify":
        examples = json.loads((ZK / "examples.json").read_bytes())
        stage, manifest, caller_pin = prepare(
            output, args.prompt or [x["prompt"] for x in examples]
        )
        if args.command == "stage":
            print(
                json.dumps(
                    dict(
                        stage=str(stage),
                        sha256=manifest,
                        caller=str(output / "caller.json"),
                        caller_sha256=caller_pin,
                    )
                )
            )
            return
        proofs = run_stage(args.runner, stage, manifest, output, args.build)
        caller = output / "caller.json"
        output = output / "check"
        output.mkdir()
    else:
        proofs, caller, caller_pin = args.proofs, args.caller, args.caller_sha256
    print(f"Outputs: {output}", file=sys.stderr, flush=True)
    report = verify(caller, proofs, output, controls=args.controls, caller_sha256=caller_pin)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"zkProbe verification incomplete. No decision issued. {error}", file=sys.stderr)
        sys.exit(1)
