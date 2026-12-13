# Running Hallmark on Slurm with Apptainer

The [public SASH worker](#public-sash-measurement-for-the-controls) and
the FlashProve workers below use one existing Slurm allocation. They
require no cloud account or Apptainer container.

**Cost warning.** The older Apptainer commands `submit-llm` and
`submit-classifier` invoke paid HF Jobs launchers. Do not use either
command for allocation-only work or the #196 experiments.

## FlashProve without a system CUDA toolkit

The [dense reproduction](decisions/0103-dense-slurm-reproduction.md) targets a
single H100 (sm_90), x86-64 CPU with SHA instructions, 580 driver, C++17
compiler compatible with CUDA 13.2 Update 2, GNU build tools, Python 3.12+
and pip. It runs as an ordinary user. It does not use either CUDA 12 profile
below. No external paid service is part of this recipe.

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
the host join, use that variable with `make e2e-composed LLM_BACKEND=flashprove`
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

### Public SASH measurement for the controls

This separate native worker uses the pinned CUDA 13.2 Update 2 wheels on
Linux x86-64, a 580 driver, C++ compiler, pip, git, curl, make and GNU time.
The 12.x Apptainer recipes below have a different build identity.
First run [the Mac residual example](ZKPROBE.md) with `make e2e-zkprobe`
or run `make e2e-controls`. Set `RUN` to that successful Mac run directory.

```sh
make stage-sash-controls ZKPROBE_INPUTS="$RUN/inputs" \
  SASH_CALIBRATION="$RUN/extraction/worker/capture/attn-ranges.json"
```

Staging checks the public proof digest, extracts fixed kernel parameters
and requires the original case digest for the Mac-fitted numeric attention
ranges. An initial x86-64 refit failed that check. See
[the preparation amendment](decisions/0107-composed-controls.md#cross-platform-preparation-amendment).
The stage contains no model, witness or secret key. Transfer it separately.
The node builds in a fresh private directory and fetches the pinned public
TinyLlama files directly. The node checks the ranges again before inference.
It runs an aligned synthetic example before the 23 production-sized
segments and requires matching SIMD and CUDA proof inventories.

Within one authorized H100 allocation with 24 CPUs, 192 GiB host memory,
a 70 minute upper bound and sufficient executable temporary space, set
`EXPECTED` to the Mac's printed digest and run

```sh
printf '%s  stage.sha256\n' "$EXPECTED" | sha256sum --strict -c - &&
  make e2e-sash-controls
```

Check the job exit status and the full result inventory. Use only the
`cuda-0-proofs.tar.gz` file from `results/<job-id>` as `SASH_GRID` for
`make e2e-controls` on the Mac. It must reproduce all 69 enrolled member
hashes, then pass the native verifier again. Neither timing logs nor job
exit status can replace these checks. Keep raw logs, proof files and build
products out of git. No job launcher or retry is part of these targets.

### Proving the training pause example

[Decision 0109](decisions/0109-training-pause-example.md#reproduction)
gives the commands for the separate “Stop training.” case. Use the same
allocation limits and enrolled ranges. Keep the new caller on the Mac
and transfer only its public stage. The six-hour validity window starts
at staging and must cover verification. The composed France example
still requires its own 69 pinned files.

The [first attempt](../research/evidence/sash-pause-refusal-2026-12-12.json)
failed at layer 4. Equal token counts do not guarantee equal lookup
bounds. The [new shape enrollment](decisions/0111-pause-shape-enrollment.md)
keeps every model root and binds the plan before proving. With the new
plan, the [paired run](../research/evidence/sash-pause-pair-2026-12-13.json)
used 2,305 seconds on one H100. Both inventories matched.

For the whole #196 campaign the [allocation record](../research/evidence/controls-allocation-2026-12-13.json)
counts 12,883 of 21,600 seconds across 14 non-overlapping jobs. This
includes 3,685 seconds across five failures, CPU work during reservations
and compilation. Queue time and Mac work are excluded. Incremental spend
and the cap were both USD 0. No commercial job or confidential VM ran.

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
- Runs `make validate-data`
- Runs `make check-conformance`
- Runs `make circle-build` (CPU prover)
- Copies built binaries to output directory
- Generates: `cpu-smoke.log`, `job-info.txt`, target directory

Expected runtime: ~30-60 minutes
Expected memory: ~32 GB

### 2. Classifier GPU Job

The historical [classifier wrapper](https://github.com/ai-verification-observatory/hallmark/blob/461f605e5f7ef6aefd309052df67aa17373348cf/slurm/sbatch-classifier-gpu.sh)
invokes [the HF Jobs driver](../scripts/run_classifier_gpu.py) and hardcodes
a USD 10 balance. This is not a live credit check. Do not use this wrapper
for a measurement. See the [classifier results](PERFORMANCE.md) for the
separately recorded CPU and GPU campaigns.

### 3. LLM GPU Job

The historical [LLM wrapper](https://github.com/ai-verification-observatory/hallmark/blob/461f605e5f7ef6aefd309052df67aa17373348cf/slurm/sbatch-llm-gpu.sh) passes
`--credit-balance` and `--max-cost` to
[the HF Jobs driver](../scripts/run_llm_gpu.py). Paid runs require separate
authority and a checked live prepaid balance in USD. Use the
[public SASH worker](#public-sash-measurement-for-the-controls) to build
and execute the SIMD and CUDA provers on the allocated node.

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

# LLM proofs (grid verification)
<output-dir>/build/retained/zk-prover-simd boundary-grid \
  --dir <proofs-dir> \
  --tags <comma-separated-tags> \
  --verify \
  --prompt <prompt_ids.json> \
  --verify-calibration <roots.json> \
  --expect-model-roots <roots.json> \
  --expect-pre-roots <roots.json> \
  --expect-layer-links 22 \
  --expect-token-links 0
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
