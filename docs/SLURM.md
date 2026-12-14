# Prove a public safety decision on Slurm

The FlashProve worker runs inside a single allocation. It needs no cloud
account, system CUDA toolkit or container. Check the
[run authority](../research/AUTHORITY.json) and remaining allocation
before each submission. Keep prompts public and synthetic. The stage
contains token IDs, a prompt digest and a fresh challenge per request.
The IDs can reveal the text.

## zkProbe on one H100

Use a Linux x86-64 compute node with SHA instructions, an H100 (sm_90),
a 580 driver, C++17 compiler compatible with CUDA 13.2 Update 2, GNU
build tools, Git, Python 3.12+, pip, a private executable temporary
directory and outbound access to the pinned public sources. The worker
checks its compiler numerically and rebuilds the public model commitment
before it accepts any proof request. The caller needs Python 3.12.12,
uv 0.9.18, Make, Git and a native C++ compiler. Keep both machines
under your control during enrollment.

For a configured foreground job adapter, `make e2e-zkprobe CONTROLS=1`
runs the full round trip. Set `ZKPROBE_RUNNER` to its executable path.
[The driver](../scripts/run_zkprobe.py) uses `sync DIR` to copy only
that directory to `work/<basename>`, then `submit --gpu h100 --gpus 1
--cpus 16 --mem 155G --time 0:36:00 --name NAME --dir DIR -- COMMAND...`
to obtain a decimal job ID. It calls `status ID` (Slurm JobState or
accounting output), `logs ID` and `fetch SOURCE DEST`. This interface
has no cloud fallback, retry or automatic top-up. If monitoring is
interrupted, use `job.json` and retrieve the original results.

The worker processes one request at a time. Its verifier uses eight
threads for the request (`-j 8`), one for the key and one for the leaf
within the 16-CPU allocation. The independent caller uses two request
threads and the same two key and leaf threads. Both sides check every
proof even when a batch shares the model and public key.

### Reuse a private build

Compilation is the slowest part of a cold job. The default builds from
source in a new temporary directory. To retain the three compiled programs,
their build records and hash-locked CUDA toolkit on a trusted cluster, use
the following commands in separate runs. Use your **own** first run for
the pin, after its local verification succeeds.

```sh
ZKPROBE_BUILD=save make e2e-zkprobe CONTROLS=1
# Set RUN to the working directory printed by that invocation.
ZKPROBE_BUILD="$(cat "$RUN/worker/build-pin.txt")" make e2e-zkprobe CONTROLS=1
```

The worker stores the build in a private `.hz21-build-<job-id>` directory
next to the staged directory. Allow several GiB there. The native programs
restart with a reduced environment, so `LD_LIBRARY_PATH` alone cannot
locate the CUDA runtime. Build and reuse require a private, executable
`/tmp` whose ancestors satisfy the upstream linker checks. On reuse,
the worker recreates the original node-local path exclusively, copies
the saved build and hashes that local copy before execution.

The pin covers the absolute run path, toolchain files, programs,
permissions, GPU and driver description, libc and staged sources.
Only the request line is omitted from the source manifest. Each request
still gets a fresh challenge. A collision or mismatch stops the job.
The warm allocation limit is 15 minutes. A failed reuse never triggers
another submission.

Never take a build pin from a proof supplier. This cache is an optimization
for an owner-operated worker, with the same trust assumptions as its local
compiler and filesystem. It contains no model, prompt or provider keys.
The worker checks the source, recreates the model and commitment and
verifies each proof. The independent CPU verifier always builds from the
caller's own pinned sources.

### Plain Slurm

1. On the caller run `make stage-zkprobe` or the
   [custom prompt command](ZKPROBE.md). Retain `caller.json` and the
   printed `sha256` and `caller_sha256` separately. Copy only the generated `public-*`
   directory to a fresh directory on the cluster.
2. Inside that directory request one H100, 16 CPUs, 155 GiB of host
   memory and 36 minutes. Use your site's normal partition and account.
   Run the following in the allocation with `EXPECTED` set to the
   original stage digest from the caller.

```sh
set -eu
printf '%s  stage.sha256\n' "$EXPECTED" | sha256sum --strict -c -
sha256sum --strict --quiet -c stage.sha256
bash research/probes/flashprove/slurm/run.sh hz21
```

3. Bring back `results/<job-id>/proofs/`. Keep logs and `timing.json`
   separately for measurements. A partial `pending/` directory is a
   failed job. Never export the provider key, activations or model.
4. On the Mac or CPU host run the verifier with the caller file you kept
   in step 1. Set `CALLER_PIN` to the original `caller_sha256`.
   The verifier uses the caller's pinned archive. It never loads
   a binary or configuration from the worker.

```sh
make verify-zkprobe CALLER="$RUN/caller.json" CALLER_SHA256="$CALLER_PIN" \
  PROOFS="$RESULTS/proofs" CONTROLS=1
```

A fresh installation can repeat trusted enrollment first. From the
checkout run the following. Preserve the digest and use the same
two manifest checks and resources on a trusted node, with `hz21-enroll`
instead of `hz21`. No proof request or classifier file is staged.
Compare `dense-proof/inputs.sha256` and `dense-proof/commitment-id.txt`
to the [independent enrollment](../research/evidence/flashprove-zkprobe-study-2026-12-13.json).
Stop on any difference. Never update the caller's expected ID from a
proof supplier's results.

```sh
uv run --locked --python 3.12.12 python - <<'PY'
import sys
sys.path.insert(0, "scripts")
from stage_flashprove_slurm import stage_zkprobe
from zkprobe_inputs import scratch
stage = scratch("hz21-enrollment")
print(stage, stage_zkprobe(stage))
PY
```

## FlashProve without a system CUDA toolkit

The [dense reproduction](decisions/0103-dense-slurm-reproduction.md) targets a
single H100 (sm_90), x86-64 CPU with SHA instructions, 580 driver, C++17
compiler compatible with CUDA 13.2 Update 2, GNU build tools, Python 3.12+
and pip. It runs as an ordinary user. The CUDA 12 container profiles below are separate.

Run `make stage-flashprove-slurm` on the Mac. It prints a new directory and
the digest of `stage.sha256`. Transfer only that directory to a fresh private
work directory, check the manifest digest against the Mac, and execute there.
Check [run authority](../research/AUTHORITY.json) and remaining cumulative
allocation before each submission. Use one H100 with 16 CPUs and 120 GiB
of host memory. Choose one target per job.

| Target | Time limit | Work |
| --- | --- | --- |
| `e2e-flashprove-slurm` | 40 min | H821 dense |
| `e2e-flashprove-readout` | 40 min | HP21 small, then dense |
| `e2e-flashprove-paired` | 65 min | Build H821, run small then dense, rebuild for HP21 and repeat, three proofs per case |

Within the allocation set `EXPECTED` to the Mac's printed digest and
`TARGET` to the chosen target. The Makefile checks the individual files.

```sh
printf '%s  stage.sha256\n' "$EXPECTED" | sha256sum --strict -c - &&
  make "$TARGET"
```

The paired run puts H821 in `base-small` and `base-dense`, and HP21 in
`small-proof` and `dense-proof`. The worker does not submit or retry jobs. Use a
fresh directory for every attempt. Keep the checkout and submitted files
under caller control. They are the trust anchor.

The worker downloads the pinned archive, hash-locked CUDA wheels and CPU
export environment, then the pinned public config and checkpoint on the
node. The private temporary directory must support execution and have room
for the compiler, the public weights and prover scratch. The job-local path
and its ancestors must meet the upstream permission checks. Runtime
libraries belong to the job user. Never run these binaries as another user.
Reuse only the published numeric kit for this verification. No raw calibration
corpus is fetched. Only public proof material, build files and logs go under
`results/<job-id>`. Keep these local. Never transfer `isk`.

Copy the public directories from the job result to the Mac. For the dense
base set `FLASHPROVE_TINYLLAMA_CASE` to the absolute path of
`dense-proof/public` and run `make verify-flashprove-tinyllama-proof`. For
the host join, use that variable with `make e2e-composed`
and an already prepared `CLASSIFIER_RUN` as in the
[composed guide](COMPOSED-DEMO.md). For HP21 keep
`small-proof/public` and `dense-proof/public` under one directory. Set
`FLASHPROVE_READOUT_CASES` to that parent and run
`make verify-flashprove-readout`. Both verification targets are CPU-only.

### Public Laya decision

Use `make stage-flashprove-laya` on the Mac and transfer only its new stage
directory. The stage includes a caller-built public request, the trusted model
pins, sources and locks. It excludes the checkpoint. As for the other workers,
check the stage manifest against the Mac digest before running code. Use
`make e2e-flashprove-laya` inside one existing H100 allocation with eight
CPUs, 32 GiB host RAM and a 15 minute bound. Fetch `results/<job-id>/proof`
and check with `make verify-flashprove-laya LAYA_PROOF=<file>` on the Mac.

## Separate classifier containers

The older `submit-classifier` Apptainer command invokes a paid HF Jobs
launcher. It is outside the allocation-only zkProbe workflow. The
container instructions below concern that comparison and the CPU smoke
test only.

## Requirements

### Cluster Environment

- Slurm workload manager
- Apptainer (formerly Singularity) on compute nodes
- NVIDIA GPUs with CUDA support on GPU nodes
- No sudo/root access required
- Per-user storage (e.g., `/data/$USER`)

### Target Hardware

- **CPU nodes**: For smoke tests, validation, and kernel builds
- **GPU nodes**: For CUDA proving workloads
  - H100 NVL or H100 SXM recommended (sm_90)
  - NVIDIA driver 570.x or later (supports CUDA 12.8+)
  - Driver 580.x or later

### Target Configurations

This implementation supports:
- H100 NVL with Intel TDX confidential VM
  - NVIDIA driver 570.x (CUDA 12.8 native or 12.9 via forward compatibility)
  - Recommended: CUDA 12.8.1 profile (native, new build identity)
  - Alternative: CUDA 12.9.1 profile (via cuda-compat, preserves HF build identity)
- H100 SXM (sm_90)
  - NVIDIA driver 535+, 550+, 560+, 565+, 570+ (datacenter GPUs)
  - CUDA 12.9.1 container profile (existing HF path)

## Container Profiles

Two Apptainer definition files are provided:

### CUDA 12.9.1 Profile (cuda12.9)

- Based on `nvidia/cuda@sha256:e542739fcaa4f45da5add8c4cf5769783a61628b2518304a5bbe4ace468b8c8f`
- CUDA version: 12.9.1 (per image config: `CUDA_VERSION=12.9.1`, `NV_CUDA_CUDART_VERSION=12.9.79-1`)
- Driver requirement: `NVIDIA_REQUIRE_CUDA=cuda>=12.9` with datacenter branches 535, 550, 560, 565, 570
- Validated with driver 580.178.04 on HF Jobs
- Compatible with existing HF Jobs workflow and evidence
- Located at: `slurm/apptainer-cuda12.9.def`
- **On driver 570.x**: Runs via CUDA forward compatibility (cuda-compat libraries on LD_LIBRARY_PATH), not natively
- **Note**: Forward compatibility unverified inside TDX confidential VMs

### CUDA 12.8.1 Profile (cuda12.8) — Recommended for 570.x Drivers

- Based on `nvidia/cuda@sha256:24c8e3581ea6330038b0d374920721983312627f8adbfcf390bdb4b399d280ed`
- CUDA version: 12.8.1
- Driver requirement: 570.x or later (native support)
- **Recommended for clusters with driver 570.x**, including TDX nodes
- New build identity (does not match existing HF evidence)
- Located at: `slurm/apptainer-cuda12.8.def`

Both profiles include:
- Rust nightly-2025-07-14 with rustup 1.29.1
- uv 0.9.18
- CPython 3.12
- CUDA toolkit and development libraries
- Build tools (gcc, cmake, git, etc.)

### Driver 570.x Choice

On clusters with driver 570.x:

1. **CUDA 12.8.1 (cuda12.8)** — Recommended:
   - Native CUDA 12.8 support
   - New build identity
   - Simpler deployment (no cuda-compat setup)
   - Verified for TDX confidential VMs

2. **CUDA 12.9.1 (cuda12.9)** — Alternative:
   - Requires CUDA forward compatibility
   - Must ensure cuda-compat libraries on LD_LIBRARY_PATH inside container
   - Preserves HF build identity
   - Forward compatibility unverified inside TDX confidential VMs

Unless preserving exact HF build identity is required, use cuda12.8 on driver 570.x.

## Building Container Images

### Build Command

```bash
cd slurm

# Build CUDA 12.9.1 image (default, existing HF baseline)
./hallmark-slurm.sh build-image --profile cuda12.9 --output hallmark-cuda12.9.sif

# Build CUDA 12.8.1 image (recommended for driver 570.x)
./hallmark-slurm.sh build-image --profile cuda12.8 --output hallmark-cuda12.8.sif
```

The build process:
1. Downloads the base CUDA image from Docker Hub
2. Installs Rust toolchain and uv
3. Creates an Apptainer SIF image
4. Outputs the image digest (SHA-256)

### Build Location

Build the image on a node with:
- Internet access (to download base image and tools)
- Sufficient disk space (~10 GB)
- Apptainer build permissions

Note: Some clusters require building images on login nodes or dedicated build nodes, not compute nodes.

## Job Workflows

### 1. CPU Smoke Test

Validates data, checks conformance, and builds the Circle prover (CPU only). This must complete successfully before running GPU jobs.

```bash
./hallmark-slurm.sh submit-cpu \
  --partition cpu \
  --container hallmark-cuda12.9.sif \
  --work-dir /data/$USER/hallmark \
  --source /path/to/hallmark/repo
```

Optional parameters:
- `--reservation NAME`: Use a specific Slurm reservation
- `--constraint VALUE`: Add node constraint (e.g., `--constraint tdx`)

This job:
- Runs `make smoke`
- Runs `make check-conformance`
- Runs `make circle-build` (CPU prover)
- Writes built binaries to the output target directory
- Generates: `cpu-smoke.log`, `job-info.txt`, target directory

Expected runtime: ~30-60 minutes
Expected memory: ~32 GB

### 2. Classifier GPU Job

The historical [classifier wrapper](https://github.com/ai-verification-observatory/hallmark/blob/461f605e5f7ef6aefd309052df67aa17373348cf/slurm/sbatch-classifier-gpu.sh)
invokes [the HF Jobs driver](../scripts/run_classifier_gpu.py) and hardcodes
a USD 10 balance. This is not a live credit check. Do not use this wrapper
for a measurement. See the [classifier results](PERFORMANCE.md) for the
separately recorded CPU and GPU campaigns.

## Reading Results

### Job Output Files

Each job produces:
- `<jobname>_<jobid>.out`: Stdout log
- `<jobname>_<jobid>.err`: Stderr log
- `<workdir>/<jobtype>-<jobid>/`: Output directory with:
  - `*.log`: Main job log with timestamps
  - `run-record.json`: Job metadata and results
  - `job-info.txt`: Slurm job details (`scontrol show job`)
  - `nvidia-smi*.txt`: GPU state snapshots
  - Proof files, verification logs, and binary hashes

### Run Record Schema

The `run-record.json` file contains:

```json
{
  "schema_id": "hallmark.slurm-*-result/1",
  "job_id": "<slurm-job-id>",
  "exit_code": 0,
  "elapsed_seconds": 7200,
  "cuda_version": "<cuda-version>",
  "driver_version": "<driver-version>",
  "gpu_name": "<gpu-model>",
  "completed_at": "<iso8601-timestamp>"
}
```

### Verification Commands

After a successful GPU job, verify proofs independently:

```bash
# Classifier proofs (example for one case)
research/probes/circle/target/release/circle-verify \
  <enrollment.json> <enrollment-sha256> \
  <public.json> <proof.json>
```

### Monitoring Jobs

```bash
# Check job status
squeue -u $USER

# View job details
scontrol show job <jobid>

# View job output in real-time
tail -f <jobname>_<jobid>.out

# Cancel a job
scancel <jobid>
```

## Confidential Computing Support

For confidential computing nodes (e.g., Intel TDX), an optional attestation hook script is provided.

### Attestation Hook Script

`slurm/attest-hook.sh` computes a manifest hash but **does NOT execute attestation tools automatically**.

Usage:
```bash
./slurm/attest-hook.sh <output-dir> \
  <input-hashes-file> \
  <binary-hashes-file> \
  <proof-hashes-file> \
  <verifier-nonce>
```

Outputs:
- `manifest-hash.txt`: 64-character hex hash for attestation
- `attest-commands.sh`: Example attestation commands (not executed)

### Attestation Commands

The hook generates example commands for:

1. **TDX Quote Generation** (requires sudo, CPU-only job step):
   ```bash
   sudo -n tdx-quote <64-hex-manifest-hash> > tdx-quote.bin
   
   # Optional: Event log
   sudo -n tdx-quote --event-log <64-hex-manifest-hash> > tdx-quote-events.bin
   ```

2. **NVIDIA GPU Attestation**:
   ```bash
   nvattest attest --device gpu --verifier local > gpu-attest-local.json
   # Or: --verifier remote
   ```
   
   **Note**: The nonce option syntax depends on the installed nvattest version. Consult NVIDIA nvattest documentation for your specific driver version.

### Enabling Attestation (Optional)

Attestation is **off by default** and requires:
1. Access to privileged attestation tools (`tdx-quote`, `nvattest`)
2. Appropriate node permissions and security review
3. Manual integration into job scripts

To enable:
1. Run `attest-hook.sh` after proof generation
2. Review generated `attest-commands.sh`
3. Manually execute attestation commands with proper authorization
4. Append attestation results to `run-record.json`

**Important**: Do not call privileged tools without explicit authorization and proper security review. TDX quote generation requires sudo access and should run as a separate CPU-only job step.

## Troubleshooting

### Container Build Fails

- Check internet connectivity
- Verify Apptainer version supports Docker bootstrap
- Ensure sufficient disk space for build cache

### Job Fails with "CUDA driver version"

- Check `nvidia-smi` output on target nodes
- Use `cuda12.8` profile for driver 570.x (native support)
- Use `cuda12.9` profile for driver 535+ (datacenter GPUs)
- Note: cuda12.9 on driver 570.x requires CUDA forward compatibility

### Job Fails with "CPU constraint fallback"

- GPU is not being used properly
- Check `--nv` flag is in `apptainer exec` command
- Verify `nvidia-smi` works inside container
- Check CUDA architecture matches GPU (sm_90 for H100)

### Memory Errors

- Increase `--mem` in sbatch script
- Check actual memory usage in `job-info.txt`
- Verify no memory leaks in profiler output

### Proof Verification Fails

- Compare binary hashes with published proofs
- Check for bit flips or memory corruption
- Verify input archive hash matches enrolled case
- Ensure no modifications to witness or enrollment

### Job Timeout

- Increase `--time` in sbatch script
- Check if build is included (use `--build-dir` to skip)
- Monitor actual runtime in previous jobs

## Differences from HF Jobs Path

| Aspect | HF Jobs | Slurm + Apptainer |
|--------|---------|-------------------|
| Scheduler | Hugging Face managed | Slurm |
| Container | Docker (nvidia/cuda) | Apptainer SIF |
| CUDA version | 12.9.1 | 12.9.1 (cuda12.9) or 12.8.1 (cuda12.8) |
| GPU allocation | HF flavor (h200, a100-large) | `--gres=gpu:1` |
| Storage | Temporary HF bucket | User-owned persistent storage |
| Networking | Outbound allowed | Cluster policy dependent |
| Attestation | Not supported | Optional TDX/GPU hooks |
| Cost tracking | HF billing | Cluster accounting |

These are platform differences. The historical GPU wrappers still depend on HF Jobs. The allocation-only workers above use their own build and execution paths.

## Version Information

- Rust toolchain: nightly-2025-07-14
- rustup: 1.29.1
- uv: 0.9.18
- Python: 3.12
- CUDA 12.9.1 profile (cuda12.9): `nvidia/cuda@sha256:e542739fcaa4f45da5add8c4cf5769783a61628b2518304a5bbe4ace468b8c8f`
  - Image config: `CUDA_VERSION=12.9.1`, `NV_CUDA_CUDART_VERSION=12.9.79-1`
- CUDA 12.8.1 profile (cuda12.8): `nvidia/cuda@sha256:24c8e3581ea6330038b0d374920721983312627f8adbfcf390bdb4b399d280ed`

## Security Notes

- Container runs as user (no root required)
- Source mounted read-only
- Work directory is user-owned persistent storage
- No secrets or credentials stored in container
- Attestation hooks require explicit opt-in
- No automatic external network calls

## See Also

- [GPU Benchmark Guide](GPU-BENCHMARK.md)
- [Reference Run Details](REFERENCE-RUN.md)
- [Classifier GPU Benchmark](CLASSIFIER-GPU-BENCHMARK.md)
- [Research State](../research/STATE.md)
