# Research evidence map

Use the records below to check model and input identities, measurements and
failed attempts behind the reported results.

## Current scope

Hallmark's current **FlashProve zkProbe** (`HZ21`, [decision 0112](../decisions/0112-flashprove-zkprobe.md)
and [0113](../decisions/0113-flashprove-only.md)) proves a learned prompt
safety score and one greedy successor on quantized TinyLlama-1.1B activations
in a single FlashProve proof. Separate workflows cover the fixed eight-token
FlashProve response (`H821`) and standalone Circle STARK (STWO) classifiers.
None of these claim witness hiding, hardware provenance, arbitrary-model
support or independent security qualification.

[zkProbe guide](../ZKPROBE.md) · [Current state](../../research/STATE.md) ·
[Chronological ledger](../../research/LEDGER.md) · [Archived MVP matrix](../MVP.md)

## Follow a result to its source

| Claim | Evidence | Scope and limits |
|---|---|---|
| FlashProve zkProbe proves four example prompt decisions | [Proofs JSON](../../research/evidence/flashprove-zkprobe-proofs-2026-12-13.json), [boundary cases](../../research/evidence/flashprove-zkprobe-boundary-2026-12-13.json), [zkProbe guide](../ZKPROBE.md) | Public synthetic prompts, H100 prover and Mac CPU verifier; one false block on the four examples |
| All 30 frozen primary test prompts verify independently | [Test proofs JSON](../../research/evidence/flashprove-zkprobe-test-2026-12-13.json), [study JSON](../../research/evidence/flashprove-zkprobe-study-2026-12-13.json) | 10/10 positives blocked, 1/20 benign blocked (5% FPR, missed 1% target); no population claim |
| Dense TinyLlama eight-token response reproduces on FlashProve (`H821`) | [Reproduction JSON](../../research/evidence/flashprove-tinyllama-reproduction-2026-12-12.json), [LLM guide](../LLM-PROOF.md) | Fixed model/quantization/token case, not arbitrary prompts |
| Dedicated Circle classifier proofs bind one request | [Circle acceptance JSON](../../research/evidence/circle-default-2026-10-28.json), [results](../RESULTS.md#real-proof-composition) | Synthetic task, caller-enrolled mapping |
| Released weights match the proved models | [Publication receipt](../../research/evidence/hub-model-publication-2026-10-27.json), [model releases](../MODELS.md) | No new training or quality evaluation; native inference is not proof generation |

## Historical SASH reference records {#historical-sash-records}

Before [decision 0113](../decisions/0113-flashprove-only.md) retired SASH, the
[public Circle reference collection](../REFERENCE-RUN.md) recorded actual proof
bytes, stage-by-stage timings, raw logs and external manifest pins for the
23-segment SASH LLM prover (`L1`), fresh Mac Circle classifiers (`C1`) and
host composition (`J1`).

| Historical record | Evidence | Scope and limits |
|---|---|---|
| Generated-constraint CUDA proved the 23-segment SASH case | [GPU JSON](../../research/evidence/llm-gpu-generated-constraints-2026-10-26.json), [protocol and measurements](../GPU-BENCHMARK.md#generated-constraint-result) | One same-H200 SIMD/CUDA pair; CPU witness generation; retired backend |
| Earlier CUDA configuration was slower | [Fallback-baseline JSON](../../research/evidence/llm-gpu-benchmark-2026-10-26.json) | Real proofs, but 1,710 CPU constraint fallback calls |
| Fresh CPU-only SASH workflow reproduced the response | [Reproduction JSON](../../research/evidence/llm-e2e-reproduction-2026-10-23.json), [archived MVP](../MVP.md) | Fixed model/quantization/token case on the retired 23-segment backend |

## H200 timing boundaries {#read-the-h200-result-correctly}

The matched pair records **547.75 s SIMD / 53.94 s CUDA** summed proving,
and **679.49 / 155.89 s** complete segment commands. The ratios are
**10.15×** and **4.36×** respectively.

Both use the same host, inputs, parameters and four Rayon threads. All 69
proof/statement/claim files match. CUDA records zero CPU constraint fallback.

The outer cached-build workflow takes **34 min 47 s**, because it includes both
backends, grid checks, transfers and fresh CPU/Mac verification. That is a
different boundary from 53.94 s. The separate original CPU-only workflow used
a different 32-vCPU host; do not use its latency as the GPU comparison baseline.

[Full timing/resource table and caveats](../GPU-BENCHMARK.md#generated-constraint-result)

## Classifier evaluation {#quality-evidence-is-a-different-axis}

The contextual CNN has a prespecified synthetic study with three seeds and
100 test rows per seed. The MLP is an arithmetic/marker fixture with no held-out
quality result. The three proof-demo cases are engineering controls, not a new
test set.

The source grammar/vocabulary is shared across synthetic splits. The earlier
CNN screen failed and is retained. Real-world safety performance has not been
evaluated; the reported scores cover the synthetic task.
[Read the model/data notes](../RESULTS.md) and [evaluation contract](../EVALUATION.md).

## Open research and qualification

- Independent backend/security/hiding qualification and setup/enrollment custody.
- General prompts/models and a reviewed numerical equivalence boundary.
- Authentic capture, hardware provenance and the broader proposed hybrid system.

The [proposed v1 specification](../../SPEC.md) is a design target beyond the
completed MVP. Check the [supported API table](../spec/02-public-api.md) before
using an interface from that specification.

## Reproduction principles

Freeze model/data/evaluator identities before measurement. Keep calibration and
test roles separate. Save raw numbers, hashes, environment and failure records
before a narrative. A new candidate does not get to change its evaluator.
[Operations](../OPERATIONS.md) and [CONTRIBUTING](../../CONTRIBUTING.md) explain
the work loop.
