"""Optional, metered public fixture jobs. No zkProbe command imports this module."""

import ast
import gzip
import json
import math
import os
import re
import tarfile
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath

from proof_io import require
from run_e2e import ROOT, sha, write_json

TERMINAL = {"COMPLETED", "ERROR", "CANCELED", "CANCELLED", "DELETED"}
CREATION_SECONDS = 600
PHASES = {
    "build": ("cpu-upgrade", 1800, 4, 28),
    "prove": ("cpu-performance", 3600, 16, 210),
    "verify": ("cpu-upgrade", 1800, 4, 28),
}


def token():
    if os.environ.get("HF_TOKEN"):
        return os.environ["HF_TOKEN"]
    path = ROOT / ".env"
    if path.is_file():
        for line in path.read_text().splitlines():
            match = re.fullmatch(r"\s*(?:export\s+)?HF_TOKEN\s*=\s*(.*?)\s*", line)
            if match:
                try:
                    raw = match[1]
                    value = ast.literal_eval(raw) if raw[:1] in ('"', "'") else raw
                    require(isinstance(value, str) and value.startswith("hf_"), "invalid token")
                    return value
                except (ValueError, SyntaxError):
                    raise ValueError("Malformed HF_TOKEN in .env") from None
    raise ValueError("Set HF_TOKEN in the environment or ignored .env file")


def planned_cost(hardware, maximum, phases=None):
    try:
        cap = Decimal(maximum)
    except InvalidOperation:
        raise ValueError("invalid cost ceiling") from None
    require(cap.is_finite() and cap > 0, "invalid cost ceiling")
    micros = 10_000  # Reserve one cent for short-lived bucket storage.
    for flavor, seconds, _, _ in (PHASES if phases is None else phases).values():
        item = hardware[flavor]
        require(
            item.unit_label == "minute"
            and type(item.unit_cost_micro_usd) is int
            and item.unit_cost_micro_usd > 0,
            "unsupported provider pricing",
        )
        # HF bills Starting too; reserve the full extra creation/cancellation window.
        minutes = math.ceil((seconds + CREATION_SECONDS) / 60)
        micros += ((minutes * item.unit_cost_micro_usd + 9999) // 10000) * 10000
    require(Decimal(micros) / 1_000_000 <= cap, "provider timeouts exceed the cost ceiling")
    return micros


def credit_guard(balance, ceiling):
    try:
        amount = Decimal(balance)
    except (InvalidOperation, TypeError):
        raise ValueError("invalid independently checked credit balance") from None
    require(
        amount.is_finite() and amount >= Decimal(ceiling) / 1_000_000,
        "insufficient verified credits",
    )


def archive(files, destination):
    inventory = {}
    with (
        destination.open("xb") as output,
        gzip.GzipFile(fileobj=output, mode="wb", mtime=0) as zipped,
        tarfile.open(fileobj=zipped, mode="w|") as tar,
    ):
        for name, path in sorted(files.items()):
            relative = PurePosixPath(name)
            require(
                not relative.is_absolute() and ".." not in relative.parts, "unsafe archive path"
            )
            require(path.is_file() and not path.is_symlink(), "nonregular archive input")
            inventory[name] = dict(bytes=path.stat().st_size, sha256=sha(path))
            info = tar.gettarinfo(str(path), arcname=name)
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ""
            with path.open("rb") as stream:
                tar.addfile(info, stream)
    require(sum(x["bytes"] for x in inventory.values()) <= 3 * 1024**3, "archive exceeds run bound")
    return inventory


def retain(api, bucket, inputs, destination):
    files = [
        item
        for item in api.list_bucket_tree(bucket, recursive=True)
        if hasattr(item, "size") and item.path not in {*inputs, "protocol.json"}
    ]
    require(
        sum(item.size for item in files) <= 4 * 1024**3, "remote outputs exceed retention bound"
    )
    destination.mkdir()
    transfers = []
    for item in files:
        relative = PurePosixPath(item.path)
        require(
            not relative.is_absolute() and ".." not in relative.parts, "unsafe remote output path"
        )
        transfers.append((item, str(destination / relative)))
    api.download_bucket_files(bucket, transfers, raise_on_missing_files=True)
    inventory = {}
    for item in files:
        path = destination / item.path
        require(path.stat().st_size == item.size, "incomplete output download")
        inventory[item.path] = dict(bytes=item.size, sha256=sha(path))
    return inventory


def cloud_job(api, namespace, phase, inputs, case, hardware, output, env=None, *, phases=None):
    from huggingface_hub import Volume

    frozen = json.loads((output / "protocol.json").read_text())["source_files"]
    require(all(sha(ROOT / name) == pin for name, pin in frozen.items()), "workflow source changed")
    folder = output / phase
    folder.mkdir()
    flavor, seconds, threads, gib = (PHASES if phases is None else phases)[phase]
    rate = hardware[flavor].unit_cost_micro_usd
    bucket = f"{namespace}/hallmark-llm-{phase}-{time.time_ns()}"
    hashes = {name: sha(path) for name, path in inputs.items()}
    require(all(Path(name).name == name for name in inputs), "invalid cloud input name")
    protocol = dict(
        schema_id="hallmark.llm-e2e-job/1",
        phase=phase,
        source_commit=case["source"]["revision"],
        inputs=hashes,
        expected_sha256=hashes.get("expected.json"),
        max_address_space_bytes=gib * 1024**3,
        max_single_file_bytes=2 * 1024**3,
        threads=threads,
        provider_seconds=seconds,
        rate_micro_usd_minute=rate,
        automatic_retries=0,
        public_inputs_only=True,
        bucket=bucket,
    )
    write_json(folder / "protocol.json", protocol)
    api.create_bucket(bucket, private=True, exist_ok=False)
    write_json(folder / "bucket.json", dict(bucket=bucket))
    job = None
    creation_attempted = False
    status = None
    interrupted = None
    try:
        print(f"{phase}: uploading frozen public inputs", flush=True)
        api.batch_bucket_files(
            bucket,
            add=[(path, name) for name, path in inputs.items()]
            + [(folder / "protocol.json", "protocol.json")],
        )
        if phase == "build":
            argv = ["bash", "/persist/build_prover.sh"]
        else:
            script = "prove_response.py" if phase == "prove" else "verify_response.py"
            argv = [
                "bash",
                "-lc",
                "apt-get update -qq && apt-get install -y -qq python3 >/tmp/apt.log "
                f"&& python3 -B -u /persist/{script}",
            ]
        creation_attempted = True
        job = api.run_job(
            image=case["image"],
            command=argv,
            env=env,
            flavor=flavor,
            timeout=seconds,
            attempts=1,
            name=bucket.split("/")[1],
            labels={"project": "hallmark", "scope": "public-llm-reproduction"},
            namespace=namespace,
            volumes=[Volume(type="bucket", source=bucket, mount_path="/persist", read_only=False)],
        )
        write_json(
            folder / "job.json",
            dict(
                id=job.id,
                namespace=namespace,
                url=f"https://huggingface.co/jobs/{namespace}/{job.id}",
            ),
        )
        deadline = time.monotonic() + seconds + CREATION_SECONDS
        failures = 0
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"{phase} creation deadline exceeded")
            try:
                status = api.inspect_job(job_id=job.id, namespace=namespace)
            except Exception:
                failures += 1
                if failures >= 3:
                    raise
                print(f"{phase}: status unavailable; retrying the same job", flush=True)
                time.sleep(2)
                continue
            failures = 0
            print(f"{phase}: {status.status.stage} ({job.id})", flush=True)
            if status.status.stage in TERMINAL:
                break
            if time.monotonic() >= deadline:
                raise TimeoutError(f"{phase} creation deadline exceeded")
            time.sleep(20)
    except BaseException as exc:
        interrupted = exc
        if job is not None:
            api.cancel_job(job_id=job.id, namespace=namespace)
            for _ in range(30):
                status = api.inspect_job(job_id=job.id, namespace=namespace)
                if status.status.stage in TERMINAL:
                    break
                time.sleep(2)
            require(status.status.stage in TERMINAL, f"job {job.id} remains live; bucket retained")
    if job is None:
        if creation_attempted:
            raise RuntimeError(
                f"Job creation uncertain; inspect jobs for {bucket}; bucket retained"
            ) from interrupted
        api.delete_bucket(bucket)
        if interrupted is not None:
            raise interrupted
        raise RuntimeError("provider did not create a job")
    (folder / "job.log").write_text(
        "\n".join(api.fetch_job_logs(job_id=job.id, namespace=namespace, follow=False))
    )
    inventory = retain(api, bucket, inputs, folder / "retained")
    running = (
        (status.finished_at - status.started_at).total_seconds()
        if status.started_at and status.finished_at
        else 0
    )
    receipt = dict(
        job_id=job.id,
        stage=status.status.stage,
        running_seconds=running,
        compute_bound_micro_usd=((math.ceil(running / 60) * rate + 9999) // 10000) * 10000,
        invoice=False,
        outputs=inventory,
        all_outputs_retained=True,
        bucket_deleted=False,
    )
    write_json(folder / "retention.json", receipt)
    api.delete_bucket(bucket)
    receipt["bucket_deleted"] = True
    (folder / "retention.json").write_text(json.dumps(receipt, indent=2) + "\n")
    if interrupted is not None:
        raise interrupted
    require(status.status.stage == "COMPLETED", f"{phase} failed; inspect {folder}")
    return folder / "retained"
