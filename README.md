# Hallmark

Cryptographic verification for LLM inference controls: proving that an enrolled model ran, that safety classifiers or internal activation probes (`zkProbe`) ran on that pass, and that mandatory oversight prompts stayed in the input.

[![Documentation](https://img.shields.io/badge/Docs-GitHub%20Pages-203c35?style=for-the-badge&logo=readthedocs&logoColor=white)](https://ai-verification-observatory.github.io/hallmark/)
[![Research checks](https://img.shields.io/github/actions/workflow/status/ai-verification-observatory/hallmark/check.yml?branch=main&style=for-the-badge&label=checks&logo=githubactions&logoColor=white)](https://github.com/ai-verification-observatory/hallmark/actions/workflows/check.yml)
[![Default prover: Circle STARK](https://img.shields.io/badge/Default_Prover-Circle_STARK-203c35?style=for-the-badge)](docs/CIRCLE-CLASSIFIERS.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-566b55?style=for-the-badge&logo=opensourceinitiative&logoColor=white)](LICENSE.md)

[![Hugging Face: Byte MLP](https://img.shields.io/badge/Hugging%20Face-Byte%20MLP-ffd21e?style=for-the-badge&logo=huggingface&logoColor=203c35)](https://huggingface.co/abdelstark/hallmark-byte-mlp)
[![Hugging Face: Contextual CNN](https://img.shields.io/badge/Hugging%20Face-Contextual%20CNN-ffd21e?style=for-the-badge&logo=huggingface&logoColor=203c35)](https://huggingface.co/abdelstark/hallmark-contextual-byte-cnn)

[What works today](#what-works-today) · [What we are building next](#what-we-are-building-next) · [Performance](#performance) · [Quickstart](#quickstart) · [Limits](#limits) · [Proof downloads](docs/REFERENCE-RUN.md#download-and-verify) · [Documentation site](https://ai-verification-observatory.github.io/hallmark/)

When a model operator says a safety classifier, an activation probe, or a training-pause prompt ran on an inference pass, an external auditor currently has to take their word for it. Hallmark is a research codebase under [AI Verification Observatory](https://github.com/ai-verification-observatory) testing how much of that claim can be replaced with verifiable proofs.

Hallmark tests controls for a frontier training pause and for unauthorized AI R&D automation. A [public TinyLlama example](docs/ZKPROBE.md) binds an integer activation probe to a verified residual, checks signed token positions and screens the prompt and answer. These experiments show which checks an auditor can reproduce. They do not establish detector quality, private inference or enforcement before release.

![How Hallmark works: the caller pins roots, programs and the request; SASH proves the TinyLlama answer as 23 linked segments and STWO proves three classifier verdicts; the verifier checks every proof and that both name the same request.](docs/assets/figures/overview.svg)

## What works today

The three original reference paths use identities the caller enrolled before proving. For the new controls and their evidence, see [zkProbe](docs/ZKPROBE.md).

| | Dense LLM (SASH, run L1) | MoE LLM (FlashProve, small kit) | Classifiers (direct STWO, run C1) |
|---|---|---|---|
| Prover | SASH Circle STARK | FlashProve v0.16.0 zkSNARK | Direct STWO Circle STARK |
| What is proved | Quantized TinyLlama-1.1B, 8 tokens through EOS, 22 layers + head | Synthetic 8-layer MoE, 48 checked tokens + next token | 3 synthetic requests × 3 classifiers (rule, MLP, CNN) |
| Proofs | 23 linked segments (22 residual links) | 1 proof | 9 independent proofs |
| Proving | **53.94 s** GPU session on one H200 (547.75 s CPU) | **22.28 s** commit, prove and Linux verify on one H200 | **24.06 s** final STWO calls on an M4 Max |
| Mac verification | **3.40 to 3.53 s** per check, shape roots compiled in | **0.63 s** median (7.88 s on stored 1,000-token proof) | **0.807 s** for all nine |
| Proof size | 737.86 MB of JSON | 4.15 MB binary (18.78 MB stored 1,000-token proof) | 18.06 MB of JSON |

None of those numbers is an end-to-end serving latency, and SASH and FlashProve prove different models under different boundaries. Read [Performance](#performance) and [SASH and FlashProve compared](docs/PROVER-COMPARISON.md) before quoting a figure. The Circle reference proofs, logs and machine records are public: [download and verify them](docs/REFERENCE-RUN.md) · [release artifacts](https://github.com/ai-verification-observatory/hallmark/releases/tag/circle-reference-2026-10-28) · [reference Discussion](https://github.com/ai-verification-observatory/hallmark/discussions/133).

### Dense LLM inference (SASH)

```text
Prompt:   Name the capital of France in one short sentence.
Response: The capital of France is Paris.
```

![What the TinyLlama proof covers: a 32-position input block, 23 segment proofs stacked as layers, the output head's argmax at positions 24 to 31, and seven links feeding each output back as the next input.](docs/assets/figures/llm-statement.svg)

The pinned chat template turns the prompt into 25 tokens. One 32-position causal block holds those 25 tokens plus the first seven answer tokens. SASH proves the embedding, all 22 transformer layers and the final norm plus output head as **23 segment proofs** joined by **22 residual-stream commitments**. The head's argmax at positions 24 to 31 produces the eight answer tokens; seven equalities close the autoregressive loop, and the caller checks that the eighth token is EOS. Those inter-layer residual commitments are also the hook planned for `zkProbe`.

The proof covers the disclosed `y-attnout-w12` quantization profile, not floating-point Transformers output. The 23 segments are verified together as a linked bundle rather than collapsed recursively. [Exact LLM statement](docs/LLM-PROOF.md#the-statement).

### MoE LLM inference (FlashProve)

Hallmark integrates Anthropic's [FlashProve](https://github.com/anthropics/FlashProve) (pinned commit `9e2bdd8`, v0.16.0, Apache-2.0, unchanged) through CLI adapters ([decision 0093](docs/decisions/0093-flashprove-backend.md)). FlashProve commits to a Mixture-of-Experts model once and proves in one hash-based zkSNARK that every checked token up to 1,024 tokens was the committed integer model's greedy choice.

`make verify-flashprove` runs locally on Mac or Linux with no GPU, accepts both stored upstream proofs against caller-held values and rejects all 99 upstream altered sets. `make e2e-flashprove` commits to and proves upstream's synthetic small kit on one HF H200 and re-verifies locally. The pinned upstream backend supports MoE models. The [dense research extension](docs/decisions/0103-dense-slurm-reproduction.md) has separate verifier and commitment identities. [FlashProve guide](docs/FLASHPROVE.md).

### Dedicated classifiers (direct STWO)

![What one classifier proof states: a witness of prompt bytes, salt and intermediate values; four constrained steps (complete input, SHA-256 commitment, integer classifier, threshold decision); a public statement of 100 fields.](docs/assets/figures/classifier-statement.svg)

For a fixed integer classifier `F`, threshold `t` and complete prompt `x` (at most 96 UTF-8 bytes), a direct-STWO Circle STARK proves that `verdict = 1` exactly when `F(x) < t` (equality blocks) and that `x` matches a salted SHA-256 commitment. Weights are circuit constants; training is outside the proof. Each proof carries 100 logical public fields (103 M31 transport values).

![Nine proofs, nine verdicts: the allow request passes all three classifiers; the CNN blocks the contextual case; the rule blocks the BAD-prefixed case. Every proof verifies.](docs/assets/figures/verdict-matrix.svg)

Proof validity and policy approval are separate. A valid proof can certify a "block" verdict, and the frozen MLP always allows every input in this 96-byte domain (its [exact integer bound](research/evidence/mlp-domain-bound-2026-10-27.json) is [−5600, −2338] against threshold 0), so the rule and contextual CNN supply the demo's actual blocks. [Classifier statement](docs/PROOFS.md) · [model limits](docs/MODELS.md).

### Where the proof ends

![Three columns: what is proved by the STARK, what the caller checks, and what is not claimed.](docs/assets/figures/trust-boundary.svg)

| Path | Checked by the proof | Checked by the caller |
|---|---|---|
| Dense LLM (SASH) | Enrolled quantized TinyLlama computes the 8-token greedy answer through EOS across all 23 segments and 22 residual links | Enroll model, shape and calibration roots and exact token case before proving; check tokenization and detokenization outside the circuit |
| MoE LLM (FlashProve) | Every checked token is the committed integer MoE model's greedy choice | Hold the commitment ID, checked range, config and request independently; reject any mismatch |
| Classifiers (STWO) | Complete 96-byte input, salted SHA-256 commitment, exact integer arithmetic and threshold verdict | Enroll circuit, preprocessing and backend identities before proving; rebuild public inputs and exact roster ([details](docs/CIRCLE-CLASSIFIERS.md)) |
| Composition (host join) | LLM bundle and three classifier proofs both verify against the same opened request | Check shared prompt and response context; combine verified verdicts with `all-pass` |

The classifier caller currently reruns native inference to derive expected verdicts, so this demo does not show verification beating a local rerun. As analyzed in [Hallmark's systematization paper](docs/paper/README.md), a computation proof establishes statement `S` (what value a model or classifier computed on an input). It does not establish serving-path gating or timing (`S' = S /\ G /\ T`): an operator that ignores a block verdict, or generates proofs after serving an unscreened answer, leaves every proof valid. [Composed demo](docs/COMPOSED-DEMO.md).

## What we are building next

### zkProbe and AI R&D automation controls ([epic #196](https://github.com/ai-verification-observatory/hallmark/issues/196))

On an Apple Silicon Mac, start with [the setup and run instructions](docs/ZKPROBE.md). These research targets download pinned public inputs. They require no paid jobs.

| Target | What you can check |
|---|---|
| `make e2e-zkprobe` | [A linear readout](docs/decisions/0100-circle-residual-proof.md) of 2,048 coordinates on the verified SASH layer 11 → 12 boundary, plus [held-out readouts](docs/decisions/0101-zk-audited-probe-training.md) on software-extracted activations |
| `make benchmark-ai-rd` | [Training and calibration](docs/decisions/0105-paired-screening.md) on a synthetic corpus with separate test groups |
| `make prove-ai-rd` | [Proofs for two classifiers](docs/decisions/0108-screening-results.md) on the same seven prompt and response pairs, including three with tool calls |
| `make e2e-controls` | [A caller-enrolled roster](docs/decisions/0107-composed-controls.md) with a signed token schedule, LLM proof, activation probe and both classifier verdicts |
| `make e2e-pause-controls` | [A separate signed instruction and reminder](docs/ZKPROBE.md#checking-the-stop-training-instruction) with a fresh proof grid from an existing GPU allocation |

Both public requests passed verification. The controls gave different release recommendations.

| Request | Controls | Recommendation | Mac checks | Proof bytes | Alterations rejected |
|---|---:|---|---:|---:|---:|
| [Capital of France](docs/ZKPROBE.md#what-passed-on-the-public-question) | 6 including HP21 | Allow | 11.9246 s | 892,353,100 | 140 |
| [Stop training](docs/ZKPROBE.md#what-passed-and-what-blocked) | 5 | Deny | 6.1670 s | 882,816,081 | 110 |

The second prompt **prohibits** training. The system verified both occurrences, yet the probe and adapted Laya flagged the exchange. The compact classifier allowed it. [Timings and memory](docs/PERFORMANCE.md#verifying-all-controls-on-one-request) separate the positive checks from setup, proving and rejection tests. The proofs expose public inputs and intermediate data. They establish neither obedience nor service enforcement.

**Both classifiers missed the 1% false-positive target.** Each blocked 2 of 12 benign test groups. The compact classifier detected 17 of 18 positives and adapted Laya detected 9. This small, synthetic evaluation cannot support a deployment decision. The [enclave design](docs/decisions/0099-double-blind-tee-probe-training.md) still needs genuine hardware evidence.

### FlashProve track ([epic #184](https://github.com/ai-verification-observatory/hallmark/issues/184))

The [dense extension](docs/decisions/0103-dense-slurm-reproduction.md) verified TinyLlama on the same public request as SASH. [HP21](docs/decisions/0102-flashprove-residual-readout.md) adds a fixed in-circuit sum. A separate [opened encoder proof](docs/decisions/0104-opened-laya.md) uses public Laya weights and reveals all matrix products. Each has its own verifier and enrollment. SASH remains the default. See [the comparison](docs/PROVER-COMPARISON.md) for differences in arithmetic, inputs, proof sizes and timer boundaries.

Read [docs/ZKPROBE.md](docs/ZKPROBE.md) and [CONTRIBUTING.md](CONTRIBUTING.md) before picking up an issue.

## How it runs

### Dense LLM: `make e2e-llm`

![The TinyLlama workflow: prepare on a Mac, then three Hugging Face CPU jobs build the prover, prove 23 segments and verify them; an optional native verifier rechecks on the Mac.](docs/assets/figures/llm-pipeline.svg)

Your Mac downloads the pinned checkpoint, quantizes it, decodes greedily and extracts the witness. Three sequential HF CPU jobs build unchanged upstream SASH, derive and check model roots against the caller's enrollment before proving, and verify all 23 segments in fresh processes without weights or witnesses. [Source ownership and patches](docs/ARCHITECTURE.md#how-sash-is-integrated).

### Classifiers: `make e2e`

![The classifier workflow: train, export, compile and enroll once; then build the witness, prove with STWO, verify in a fresh process and bind the result, nine times. All 84 rejection checks pass.](docs/assets/figures/classifier-pipeline.svg)

### Both, one request: `make e2e-composed`

![Composition: the opened request feeds a freshly verified 23-segment LLM bundle and three new classifier proofs; a host join checks they share the request and rejects 16 changed bindings. Integrity passes; the CNN blocks, so release is false.](docs/assets/figures/composition.svg)

Composition is host code verifying both relations against one opened request, not recursive aggregation. Classifiers currently read the prompt; the response is bound into context, not classified. [Architecture and every command](docs/ARCHITECTURE.md).

## Performance

Three named runs, three machines, three timing boundaries. **L1** is one H200 CPU-then-GPU pair for TinyLlama (SASH); **C1** is one fresh classifier run on an Apple M4 Max; **J1** is retained-input composition. They are component measurements, not one uninterrupted end-to-end latency, and a single run is not a distribution. MB and GB are decimal; GiB is binary. [Every stage and raw file](docs/REFERENCE-RUN.md) · [how to read these numbers](docs/PERFORMANCE.md).

FlashProve's separate H200 small-kit run (22.28 s commit, prove and Linux verify; 4,145,980 proof bytes; 0.63 s Mac verify) and stored 1,000-token Maverick-shaped verification (18,779,540 bytes; 7.88 s median at 4.23 GB peak on M4 Max) are recorded beside L1 in [SASH and FlashProve compared](docs/PROVER-COMPARISON.md); neither table makes a like-for-like prover speed claim.

### L1: TinyLlama answer on one NVIDIA H200

![TinyLlama proving on one H200: CUDA cuts the proving session from 547.75 s to 53.94 s (10.15×); complete segment commands go from 679.49 s to 155.89 s (4.36×); trace generation is unchanged.](docs/assets/figures/perf-llm-gpu.svg)

Same host, inputs and parameters, CPU then GPU, 2026-10-26: HF Jobs H200 profile with 23 provider vCPUs, 256 GB RAM and four Rayon threads. All 23 proofs and 22 links verify, and all 69 proof, statement and claim files match byte for byte across backends. Preparation and the generated-kernel build are reused.

| All 23 proof segments | CPU / SIMD | GPU / CUDA |
|---|---:|---:|
| Trace-generation timers | 31.84 s | **32.14 s** |
| **Proving-session timers** | 547.75 s | **53.94 s** |
| ↳ Interaction work, **inside** session timer | 60.72 s | 36.95 s |
| Inline verification timers | 77.62 s | 34.40 s |
| **Complete prover segment commands** | 679.49 s | **155.89 s** |
| Separate full-grid **CPU** verifier on H200 host | 85.35 s | **84.32 s** |
| **Actual proof JSON, all 23 files** | 737,858,641 bytes | **737,858,641 bytes** |
| Sampled peak host RSS | 103.75 GB | 8.07 GB |
| Sampled peak GPU memory | n/a | 67.67 GiB |

The session timer starts after trace generation and includes commitments and interaction work, so do not add the nested interaction row. Complete commands also include loading, inline checks and serialization ([timer breakdown](docs/PERFORMANCE.md#what-a-segment-command-contains)). Constraints run on CUDA with zero CPU fallback; witness and interaction generation stay on CPU.

| Verification and enclosing stages | L1 | Boundary |
|---|---:|---|
| Native Mac full-bundle check | **3.40 / 3.53 s** | Per honest check on an M4 Max **after compilation**, shape roots compiled in |
| Fresh Linux full-bundle check | **77.40 / 77.61 s** | Per honest check on a separate 8-vCPU / 32-GB worker, roots derived at runtime |
| Generated-kernel build job | **1,815.94 s** | Earlier CPU job's running time; 77 kernel shapes |
| Model-root command | **113.86 s** | Separate command before the segment runs |
| Complete cached-build benchmark | **2,086.78 s** | Both backends, fixtures, transfers, checks and Mac suites |

The Mac and Linux verifiers share SASH's cryptography but preprocess shape roots differently, so their times are not a matched speedup. Linux rejects all 14 mutations; the Mac verifier rejects all 36 (38 after the audit additions). [Download the LLM proofs](https://github.com/ai-verification-observatory/hallmark/releases/download/circle-reference-2026-10-28/llm-proofs.tar.gz) (355 MB gzip of the 737.86 MB payload) · [GPU method](docs/GPU-BENCHMARK.md).

### C1: classifier workflow on an Apple M4 Max

![One fresh classifier run, zoomed in: of the 302.96 s run, CNN training takes 172.94 s and the proof campaign 93.50 s; inside it, nine prover commands take 50.03 s, of which final STWO proving is 24.06 s.](docs/assets/figures/perf-classifier-c1.svg)

One fresh default run on 2026-10-28: 16 logical CPUs, 48 GiB RAM, four prover threads, populated dependency caches and an empty Rust target directory. It trains the MLP and CNN and proves all three classifiers on all three requests.

| Stage | C1 measurement | Boundary |
|---|---:|---|
| MLP training/export | **1.95 s** | Complete child command |
| CNN training/export/screen | **172.94 s** | Complete child command |
| Rust prover / proof-only verifier builds | **24.82 / 9.57 s** | Two locked Cargo commands |
| Host witness construction | **15.613 s** | Nine witnesses, outside the prover processes |
| Preprocessing and model commitment | **7.882 s** | Inside prover commands; repeated per proof |
| **Final STWO proving calls** | **24.061 s** | Nine final calls; excludes trace and commitment work before them |
| **Complete prover commands** | **50.028 s** | Parsing, every engine stage and serialization |
| **Fresh proof-only verifier commands** | **0.807 s** | Nine fresh processes; excludes the caller's native rerun |
| **Actual serialized proofs** | **18,063,779 bytes** | Nine canonical JSON proof files |
| Proof campaign | **93.50 s** | Enrollment, witnesses, proving, checks and host work |
| **Complete observed controller** | **302.96 s** | Training, builds, proofs and checks; excludes uv bootstrap |
| Maximum sampled worker-tree RSS | **23.45 GB** | Maximum across workers, not a sum |

Preprocessing and final proving sit inside the prover commands; do not add those rows twice. All 63 changed public inputs, 18 cross-request substitutions and three invalid rosters reject. [Every C1 stage and per-proof record](docs/REFERENCE-RUN.md#c1-default-classifier-workflow) · [download proofs and logs](https://github.com/ai-verification-observatory/hallmark/releases/download/circle-reference-2026-10-28/reference-records.tar.gz).

### Classifiers on one A100

![Circle classifier proving on one A100: CUDA runs the nine prover commands 4.16× faster, 92.41 s to 22.22 s; per classifier, rule 7.659 to 2.049 s, MLP 7.660 to 2.109 s, CNN 15.567 to 3.205 s.](docs/assets/figures/perf-classifier-gpu.svg)

Three CPU/CUDA pairs of the unchanged C1 circuits on one A100-SXM4-80GB; all 54 proofs pass the stock verifier and match the C1 proof bytes. Training, witness preparation and verification are excluded. [Method, all 54 checks and resource records](docs/CLASSIFIER-GPU-BENCHMARK.md).

### J1: both proofs, one request

The retained-input composed command takes **266.29 s**: native LLM workflow 216.87 s (fresh build, two honest checks, 36 mutations) and classifier controller 44.12 s (three new proofs, 6,020,695 bytes). The join re-verifies the classifier proofs and rejects **16 changed bindings and rosters**. Integrity passes; verdicts `[1, 1, 0]` make release false. It reuses the L1 LLM proof bytes and is not fresh GPU proving. [Exact join and timings](docs/REFERENCE-RUN.md#j1-same-request-composition).

## Quickstart

```sh
git clone https://github.com/ai-verification-observatory/hallmark.git
cd hallmark
```

Python packages are not published; work from the checkout. Proof workflows need Git, Make, **uv 0.9.18** and Rust **nightly-2025-07-14** (`rustup toolchain install nightly-2025-07-14 --profile minimal`). Each run writes to a fresh `runs/` directory and keeps failure logs.

| Goal | Command | Requirements | Cost |
|---|---|---|---|
| Check software contracts only | `make check-conformance` | Linux or macOS | Local, no proof |
| Verify stored FlashProve proofs | `make verify-flashprove` | Mac or Linux, C++17 compiler, 5 GB RAM | Local, no GPU |
| Train, prove and verify classifiers | `make e2e` | Apple Silicon Mac, 12 GiB free | Local only |
| Prove the TinyLlama answer | `make e2e-llm` | Mac with 32 GB RAM, 16 GiB free, `HF_TOKEN` | ≤ $2.50 HF CPU jobs |
| Verify retained LLM proofs | `make verify-llm LLM_RUN=…` | Mac, Rust toolchain, 8 GiB free | Local, offline |
| Reproduce the H200 SASH measurement | `make benchmark-llm-gpu …` | Completed LLM run, HF credits | ≤ $5 HF CPU/H200 jobs |
| Prove FlashProve's synthetic small kit | `make e2e-flashprove …` | `HF_TOKEN` and HF credits | ≤ $3.50 HF CPU/H200 jobs |
| Bind both proofs to one request | `make e2e-composed` | Both sets of prerequisites, 32 GiB free | Paid LLM unless reused |

### Software check, no proofs

```sh
uv sync --locked --python 3.12
uv run --locked hallmark validate-data fixtures/smoke.jsonl
make check-conformance
```

Expect a dataset summary, then **156 matched software cases** and **32 unavailable full-evidence obligations**.

### Classifiers locally

```sh
make e2e
```

Trains the MLP and byte CNN, builds the locked STWO prover and proof-only verifier, generates nine Circle STARK proofs and checks 84 negative rejections (63 public-input mutations, 18 cross-request substitutions, 3 invalid rosters). No GPU, token or pretrained weights needed; allow room for the 30-GiB sampled worker cap. [Outputs and troubleshooting](docs/DEMO.md).

### FlashProve locally or on H200

```sh
make verify-flashprove
# Or commit and prove upstream's small synthetic kit on HF H200:
make e2e-flashprove GPU_CREDIT_BALANCE_USD=YOUR_CHECKED_BALANCE
```

`make verify-flashprove` downloads the pinned 158 MB archive, compiles `cp_verify`, checks both stored upstream proofs and rejects all 99 altered sets. [FlashProve guide](docs/FLASHPROVE.md).

### TinyLlama answer and GPU benchmark

Set `HF_TOKEN` in the environment or an ignored `.env`, check your prepaid credits, then:

```sh
make e2e-llm
# Re-verify retained proofs offline on your Mac:
make verify-llm LLM_RUN=runs/llm-e2e-...
# Or reproduce the H200 SIMD vs CUDA comparison:
make benchmark-llm-gpu \
  LLM_RUN=/path/to/completed/llm-e2e-run \
  GPU_CREDIT_BALANCE_USD=YOUR_CHECKED_BALANCE
```

`make e2e-llm` starts three sequential paid HF CPU jobs under a **$2.50 startup-inclusive ceiling**. `make benchmark-llm-gpu` runs under a **$5 ceiling**; pass `GPU_BUILD_RUN=…` to reuse a matching build. [LLM run guide](docs/LLM-PROOF.md#run-it) · [GPU run plan](docs/GPU-BENCHMARK.md).

### Both proofs on one request

```sh
make e2e-composed
# Or reuse caller-owned runs with no cloud jobs:
make e2e-composed LLM_RUN=/path/to/llm-e2e-run CLASSIFIER_RUN=/path/to/classifier-e2e-run
```

LLM proofs are always re-verified freshly and the three classifier proofs are always generated anew. [Composed walkthrough and signed enrollment](docs/COMPOSED-DEMO.md).

### Slurm + Apptainer clusters and local workbench

Generic Slurm clusters with Apptainer can use the maintained CUDA 12.9.1 (driver 535+) and CUDA 12.8.1 (driver 570.x, suited for TDX confidential VMs) profiles in [docs/SLURM.md](docs/SLURM.md) (proposed, no recorded cluster run yet):

```sh
cd slurm
./hallmark-slurm.sh build-image --profile cuda12.8 --output hallmark-cuda12.8.sif
./hallmark-slurm.sh submit-llm --partition gpu --container hallmark-cuda12.8.sif \
  --llm-run /data/$USER/llm-e2e-xyz --credit-balance 10.00
```

For an interactive terminal or browser view over the same local drivers, run `make demo-tui` or `make demo-web` ([workbench guide](docs/WORKBENCH.md)).

## Published models

The seed-17 classifiers used by the Circle proofs are published on Hugging Face with model cards, JSON checkpoints, quantizations, native CBOR exports, evaluation records and hash manifests:

| Model | Architecture | Card and weights |
|---|---|---|
| Byte MLP | 1,033 parameters; byte counts, 4 ReLU units, scalar score | [abdelstark/hallmark-byte-mlp](https://huggingface.co/abdelstark/hallmark-byte-mlp) |
| Contextual byte CNN | 4,161 parameters; byte embeddings, causal convolution, masked max, scalar score | [abdelstark/hallmark-contextual-byte-cnn](https://huggingface.co/abdelstark/hallmark-contextual-byte-cnn) |

Both are MIT-licensed synthetic research models exported in Hallmark's own integer format rather than Transformers weights. Running them natively does not produce a proof. TinyLlama is an upstream pretrained model, not a Hallmark release. [Download and run](docs/MODELS.md#download-and-run) · [immutable revisions](docs/MODELS.md#immutable-identities).

## Limits

- **Fixed cases.** The two TinyLlama proofs use one public request and different quantizations. Another prompt, length or model needs its own preparation and enrollment.
- **Serving.** A verified block gives no assurance that an operator withheld the answer, proved every call or completed the checks before serving.
- **Privacy.** Inputs and weights in these experiments are public. HLY1 discloses intermediate products. Caller enrollment is the trust anchor.
- **Synthetic evaluation.** The original three STWO classifiers read at most 96 prompt bytes. The paired classifiers read up to 384 bytes per role. The encoder also has a 128-token cap. Neither evaluation establishes real-world safety.
- **Prompt presence.** An instruction in verified input tokens gives no assurance that the model followed it.
- **Review.** These are experimental protocols without independent security qualification or hardware provenance.
- **Timing.** The measurements cover individual cases or small samples. Proof sizes exclude enrollment and keys. Failures and raw hashes remain in the research record.

The [MVP acceptance matrix](docs/MVP.md) separates completed integrity work from the deferred private/hardware v1 roadmap.

## Documentation

| Topic | Document |
|---|---|
| zkProbe and AI R&D automation controls | [docs/ZKPROBE.md](docs/ZKPROBE.md) · [epic #196](https://github.com/ai-verification-observatory/hallmark/issues/196) |
| FlashProve backend and SASH comparison | [FlashProve](docs/FLASHPROVE.md) · [Prover comparison](docs/PROVER-COMPARISON.md) · [epic #184](https://github.com/ai-verification-observatory/hallmark/issues/184) |
| Systematization paper (`S` vs `S'` trust sets) | [Proofs, Attestation and Logs](docs/paper/README.md) |
| Learning path from scratch | [Learning path](docs/learn/index.md) |
| Architecture, commands and source ownership | [Architecture](docs/ARCHITECTURE.md) |
| Exact LLM and classifier proof statements | [LLM proof](docs/LLM-PROOF.md) · [Classifier proofs](docs/PROOFS.md) · [Circle details](docs/CIRCLE-CLASSIFIERS.md) |
| Performance boundaries and downloadable proofs | [Performance](docs/PERFORMANCE.md) · [Reference runs](docs/REFERENCE-RUN.md) |
| GPU benchmarks and Slurm clusters | [LLM on H200](docs/GPU-BENCHMARK.md) · [Classifiers on A100](docs/CLASSIFIER-GPU-BENCHMARK.md) · [Slurm guide](docs/SLURM.md) |
| Composed workflow and model quality limits | [Composed demo](docs/COMPOSED-DEMO.md) · [Results and limitations](docs/RESULTS.md) |
| Complete index and live research state | [Documentation index](docs/README.md) · [Current state](research/STATE.md) |

## Development

Build the [documentation site](https://ai-verification-observatory.github.io/hallmark/) with `make docs` or preview it locally with `make docs-serve` ([site maintenance](docs/DOCUMENTATION.md)). Rebuild the SVG figures from the frozen evidence records with `python scripts/render_figures.py`.

```sh
uv sync --locked --python 3.12
make check
make package-check
# For training changes:
make check-train
make package-check-train
```

`make check` covers lockfile verification, Ruff lint and formatting, strict mypy, pytest, spec/link checks, software conformance and data-admission checks. Package checks build and install fresh wheel and sdist artifacts.

| Path | Responsibility |
|---|---|
| `src/hallmark/` | Contracts, native integer runtimes, training and binding |
| `scripts/` | Experiment controllers, reproducible workflows, validation and figures |
| `research/probes/sash/` | Pinned SASH adapters, patches and the fixed TinyLlama case |
| `research/probes/flashprove/` | Pinned FlashProve source manifest and GPU job launcher |
| `research/probes/circle/` | STWO gate AIR, prover and proof-only verifier |
| `fixtures/` · `tests/` | Synthetic data, frozen protocols, arithmetic and rejection checks |
| `docs/` · `research/` | Guides, decisions, numeric evidence, paper draft and research ledger |

Start with [CONTRIBUTING.md](CONTRIBUTING.md). Arithmetic or binding changes need rejection tests; data or evaluation changes need a new experiment identity. Check the [supported API](docs/spec/02-public-api.md) before relying on an interface from the deferred v1 spec. Keep raw evidence and failures; never commit credentials, private transcripts, checkpoints or local runs.

## Security and licence

Read [SECURITY.md](SECURITY.md) for trust assumptions and private vulnerability reporting. [Open an issue](https://github.com/ai-verification-observatory/hallmark/issues) for reproducibility bugs or scoped work, with the command, commit SHA and a sanitized failure log.

Hallmark is [MIT licensed](LICENSE.md). Third-party software, data and model weights keep their own terms ([dependency notices](docs/DEPENDENCIES.md)). Historical evidence keeps its original licence labels and hashes ([decision 0063](docs/decisions/0063-mit-license.md)).
