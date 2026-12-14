# Performance

Every timing in Hallmark comes from a named run, on a named machine, with a
stated timer boundary. This page collects the measurements, shows how the
timers nest, and says what was never measured. The raw records, logs and proofs
for the original baseline are in [reference runs](REFERENCE-RUN.md).
The experiments below link their own numeric records.

## zkProbe HZ21, 2026-12-13

The [native proof record](../research/evidence/flashprove-zkprobe-proofs-2026-12-13.json)
covers four public prompts of 11, 14, 12 and 17 tokens. They share a
model setup. Each request proves one greedy successor and a layer-12
readout. The [training record](../research/evidence/flashprove-zkprobe-study-2026-12-13.json)
covers the separate CPU prediction check and independent enrollment.

| Boundary | Observation |
| --- | ---: |
| H100 allocation, cold start through four worker checks | 1,137 s |
| Native prover compilation, included above | 925.44 s |
| Public model commitment, included above | 25.92 s |
| Load CPU model once, included above | 9.19 s |
| CPU prepass per prompt, median | 1.73 s |
| H100 `cp_prove` process, median | 7.95 s |
| Prepass + proving, median of paired sums | 9.62 s |
| Worker CPU verification, median | 11.13 s |
| Independent Apple Silicon verification, median in this run | 42.75 s |
| Median proof alone | 13,245,380 bytes |
| Four proof files combined | 52,984,096 bytes |
| Shared public key and leaf | 4,329,536 bytes |
| GPU memory during request loop, sampled every 200 ms | 13,377 MiB peak |

The worker rechecked every proof. Its first build, weight export and
public commitment are separate from steady per-request work. The
independent enrollment job took 1,076 s and preceded the proving
allocation. The Mac times measure individual verifier processes during
other activity on the host. They exclude rebuilding the binaries,
input preparation and negative controls. Small sample sizes and host
load prevent a general throughput claim. The proof size excludes a
12-byte scalar and token claim per prompt, shared key, request and model.

The [second allocation](../research/evidence/flashprove-zkprobe-boundary-2026-12-13.json)
took 1,169 s for five proofs, including the two ends of the supported
window. Its medians were 7.83 s for native proving, 9.34 s with the CPU
prepass, 11.28 s for worker verification and 5.73 s for Mac verification.
These are a separate batch with a different prompt mix and host load.

The [local replay](../research/evidence/flashprove-zkprobe-replay-2026-12-13.json)
of the original four examples took 178.41 s in total, including three
compiler invocations and all twelve controls. The median time of the
four honest verifier processes was 12.07 s. The public proof directory
held 57,313,680 bytes. Extracting only the required parts of the source
archive reduced the extracted tree from 553,856 to 17,216 KiB on this
filesystem. The archive download and the pinned verifier digest stayed
the same.

### Compiling once for repeated batches

The [build experiment](../research/evidence/flashprove-zkprobe-build-2026-12-13.json)
at [b83e299](https://github.com/ai-verification-observatory/hallmark/tree/b83e299971871cfd409c750146e5385a6ace427d)
ran the same four synthetic prompts twice on one H100. Both runs
recreated the public weights and commitment. Each had fresh challenges,
four fresh proofs, four native worker checks and independent Mac checks
including the twelve rejection controls. The Mac always compiled from
source. Only the worker reused its private build.

| Work on the cluster | Compile and retain | Reuse |
| --- | ---: | ---: |
| Allocated time, whole batch | 1,235 s | 208 s |
| Compile native prover | 1,013.39 s | Skipped |
| Median per proof, including prepass | 9.65 s | 9.39 s |
| Median worker verification | 11.39 s | 11.26 s |

This one pair saved **1,027 allocated seconds** (83%). The gain came
from avoiding a rebuild. Allocation excludes queueing, transfer and
the independent Mac checks. The first retention attempt used shared
storage as its link path and failed before commitment. The native
process restarted without the CUDA library path. Its 1,058 seconds
are counted in the budget. The [corrected workflow](SLURM.md#reuse-a-private-build)
uses a private node-local run path.

### Rechecking on Apple Silicon

The [offline Mac trials](../research/evidence/flashprove-zkprobe-mac-2026-12-13.json)
time `make verify-zkprobe CONTROLS=1` from process start through
observed exit. Each trial used the same four proofs, pinned local
archive, tokenizer and a prepared Python environment. Each rebuilt
three native programs. The earlier driver built them in sequence and
used one request thread. The new driver builds in three separate
trees concurrently and uses two request threads. The verifier still
checks one proof at a time.

| Complete replay | Serial, s | Concurrent builds, s |
| --- | ---: | ---: |
| First series, serial first and last | 416.83, 101.91 | 71.97, 59.10 |
| Reverse series, concurrent first and last | 103.79, 211.90 | 82.43, 68.12 |
| Median over four trials each | 157.85 | 70.04 |
| Median individual proof check, excluding build | 5.39 | 4.98 |

The first serial trial coincided with unusually high host load. The
reverse series was added after the first two trials. Both series favored
concurrent builds and all timings are included. The maximum sampled
process-tree RSS rose from 2.91 to 3.63 GiB, counting shared pages
in each process. All three native binaries matched byte for byte
across the eight trials. Every decision and all twelve refusal outcomes
were identical. Total replay time includes controls and setup, so its
ratio does not measure native proof verification alone.

### Verifying on the worker

The [two configurations](../research/evidence/flashprove-zkprobe-threads-2026-12-13.json)
used the same Linux verifier binary, the same four prompts twice and
fresh challenges throughout. Each configuration ran one compile-and-save
job and one reuse job on the same H100 host. The request thread count
changed from one to eight. The key and leaf still have one thread each.

| Per request, median over eight proofs | 1 thread | 8 threads |
| --- | ---: | ---: |
| Score prepass + prove | 9.46 s | 9.54 s |
| Worker verification | 11.31 s | 9.13 s |
| Prepass + prove + worker verification | 20.77 s | 18.65 s |

Each total is the median of the individual sums. The measured reduction
was 19% for worker verification and 10% for the combined steps. The
eight-thread jobs took 1,235 and 219 allocated seconds respectively.
Both peaked at 13,377 MiB of sampled GPU memory in the request loop.
Setup costs vary. The two reuse allocations alone cannot isolate the
threading effect. Neither the independent Mac checks nor the scheduler
and transfer delays are included in per-request time.

### Proving the entire primary test set

The [test-set run](../research/evidence/flashprove-zkprobe-test-2026-12-13.json)
covered all 30 primary prompts, in order, after the model and threshold
had been fixed. The same H100 ran a batch of 14 in 394 seconds and a
batch of 16 in 431 seconds. Each batch reused the checked build,
regenerated the commitment and checked every request on the worker.
The Mac rebuilt the verifier and checked each proof against the original
caller, with the twelve refusal controls on the first proof in each batch.

| Median over 30 proofs | Observed |
| --- | ---: |
| H100 native prover | 7.93 s |
| CPU prepass + native prover | 9.59 s |
| Worker verification | 9.13 s |
| CPU prepass + native prover + worker verification | 18.73 s |
| Independent Mac verification | 19.77 s |
| Proof size | 13,241,724 bytes |

The proof files totalled 397,291,264 bytes, excluding the
public key and claims. Per-request medians exclude setup, transfer,
compilation and controls. The Mac had variable load. These measurements
use a different prompt mix from the four-example thread comparison.
The 825 allocated seconds include the two model setups and all worker
checks. See [the reproduction steps](ZKPROBE.md#reproduce-the-primary-test-prompts).

## Earlier experiments

The measurements below are earlier experiments. Their commands and
proof identities belong to the [archived checkout](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/docs/PERFORMANCE.md).
The earlier segmented answer proof covers different token positions,
arithmetic and hardware. Dividing its timers by HZ21's gives no matched
speedup.


## Verifying all controls on one request

[Decision 0107](decisions/0107-composed-controls.md) fixes the caller rule
for a public France question and the eight-token answer including EOS.
The [Mac measurements](../research/evidence/controls-2026-12-12.json)
and [new SASH measurements](../research/evidence/sash-controls-2026-12-12.json)
use three different caller challenges. Each Mac run proved the residual
readout and two classifier decisions again. An HP21 row requires a second
LLM proof with its own in-circuit readout.

| Mac run, Apple M4 Max | One check per proof set, s | Host checks, ms | Proof bytes | Rejections | Full controller, s |
|---|---:|---:|---:|---:|---:|
| Retained SASH, refit both heads | 5.4398 | 1.326 | 879,112,934 | 110 | 1004.63 |
| Retained SASH + HP21, pinned heads | 12.0741 | 1.310 | 892,392,661 | 140 | 610.84 |
| Fresh SASH + HP21, pinned heads | 11.9231 | 1.492 | 892,353,100 | 140 | 1040.98 |

The host checks cover schedule authentication, admission and final join.
The SASH verifier also checks the token slices. The positive sums count
one honest check per fact, including subprocess overhead. They exclude
builds, setup, fitting, negative cases and redundant checks. Full controller
time includes those operations and local proving, excluding the separate
cluster runs. Setup and load varied, so the differences between rows
cannot isolate the cost of a single control.
The fresh-grid Mac command peaked at 11,772,690,432 bytes of summed
process-tree RSS sampled once a second. These samples can miss brief
peaks, including the higher high-water mark of the extraction child
below. Shared pages can be counted twice.
The Mac was shared. Spot samples of the one-minute system load average
ranged from 27.7 to 50.5. The companion and SASH verifier builds took
363.15 s and 242.41 s in this run. Neither is included in the verification sum.

### Breakdown of the fresh-grid run

| Fact | Witness s | Prover s | Mac verify s | Proof bytes | Prove RSS bytes | Verify RSS bytes | Device MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| SASH + signed schedule | 54.78 | 134.0228 | 3.9704 | 737,858,641 | 8,107,372,544 | 289,390,592 | 69,297 |
| Layer 11 residual | 0.0023 inside | 0.0328 | 0.0325 | 1,482,706 | 27,262,976 | 12,500,992 | — |
| Compact STWO | 0.1664 | 0.5219 | 0.3007 | 1,416,181 | 1,484,488,704 | 6,389,760 | — |
| Adapted Laya HLY1 | Inside | 1.5598 | 1.7122 | 138,330,184 | 1,094,336,512 | 1,147,879,424 | — |
| Dense HP21 | Inside | 7.7700 | 5.9073 | 13,265,388 | 3,632,115,712 | 2,962,489,344 | 74,797 |

- SASH uses 23 complete CUDA segment commands, including host traces and
  inline verification. The separate Linux witness worker used the enrolled
  Mac calibration and peaked at 12,465,725,440 RSS bytes. The table counts only
  serialized proofs. The transferred gzip with statements and claims
  occupied 355,322,135 bytes. The signed schedule adds no separate proof.
- On the Mac the readout, compact and encoder prover processes sum to
  2.1144 s. Additional work includes 0.1664 s constructing
  the compact witness and 0.8918 s reconstructing the residual
  after setup. That reconstruction is inside a 98.51 s extraction worker,
  which also processed the audit fixture and peaked at 13,800,980,480 bytes.
  HLY1 opens the matrix products. Witness construction is included.
- For [HP21](../research/evidence/flashprove-readout-2026-12-12.json)
  the Mac used the first dense proof of the paired run. Its Linux prove
  process includes witness work. One model commitment took
  29.67 s separately. Device memory is the sampled maximum
  for the whole case. The small kit is a negative-control prerequisite and
  contributes no bytes to this request.
- Host peaks are per worker. SASH Linux samples VmHWM every 250 ms and
  device memory every 500 ms. HP21 samples the GPU every 200 ms and the
  Mac verifier process group every 250 ms. Other Mac rows report the
  individual child's high-water mark. No summation of worker peaks.
  Dashes denote CPU-only operations.

Relative to checking SASH in that **same** run, the two classifiers,
residual proof and HP21 add 154,494,459 bytes and
7.9528 s of positive verification. Laya alone accounts for
89.5% of the extra proof bytes. The combined
positive sum including admission and join is 11.9246 s.
This aggregate is neither request latency nor a measured release deadline.

### Reproducing the SASH inputs on an H100

Each run used an x86-64 host, four Rayon threads, one 80 GB H100,
driver 580.196.07 and CUDA 13.2 Update 2. CPU ran first. The two
backends used the same witnesses within each run. All 69 files for the
[France question](../research/evidence/sash-controls-2026-12-12.json)
matched the caller's reference inventory. For the [training instruction](../research/evidence/sash-pause-pair-2026-12-13.json)
the inventories agreed with each other. The instruction has a separate
[shape enrollment](decisions/0111-pause-shape-enrollment.md). Each CUDA
run recorded zero CPU fallback calls for constraint evaluation.

| Seconds across 23 segments | France SIMD | France CUDA | Instruction SIMD | Instruction CUDA |
|---|---:|---:|---:|---:|
| Host trace | 27.80 | 28.07 | 28.73 | 28.85 |
| Proving sessions | 506.58 | 50.88 | 553.41 | 51.92 |
| Of which interaction, already included | 57.60 | 34.26 | 58.41 | 34.96 |
| Inline verification | 71.03 | 31.00 | 76.94 | 31.79 |
| Other command time by subtraction | 18.60 | 24.07 | 20.50 | 23.97 |
| **Complete commands** | **624.01** | **134.02** | **679.58** | **136.54** |
| Separate Linux CPU grid check | 73.08 | 72.58 | 79.09 | 77.60 |
| Separate build | 263.48 | 728.46 | 257.93 | 731.92 |

Dividing SIMD by CUDA times gives **4.66×** and **4.98×** for complete
commands, compared with 9.96× and 10.66× for the proving sessions alone.
Both are single pairs. Including one build per backend reduces the
490 s saving for France to 25 s and the 543 s saving for the instruction
to 69 s. Neither comparison includes the separate
grid check, independent caller verification or queue time.

Upstream Rust emitted warnings including passing arrays by
value through foreign function interfaces. Matching bytes give a check
on this case only. The [failed refit](../research/evidence/sash-preparation-2026-12-12.json)
and [failed packaging attempt](../research/evidence/sash-packaging-2026-12-12.json)
remain in the record. See [the reproduction procedure](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/docs/SLURM.md#public-sash-measurement-for-the-controls).

### Cost of the signed training instruction

The [second case](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/docs/ZKPROBE.md#checking-the-stop-training-instruction)
has a different proof grid and five controls. It uses the two previously
fitted classifier heads and a newly enrolled probe with the original
coefficients. The [Mac run](../research/evidence/controls-pause-2026-12-13.json)
and [Linux run](../research/evidence/sash-pause-pair-2026-12-13.json)
use the same timer boundaries as the France breakdown above. HP21 does
not cover the new prompt. Subtracting these totals across requests
would give a misleading estimate of HP21 overhead.

| Fact | Witness s | Prover s | Mac verify s | Proof bytes | Prove RSS bytes | Verify RSS bytes | Device MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| SASH + signed schedule | 55.31 | 136.5438 | 3.4941 | 741,555,182 | 8,083,705,856 | 287,211,520 | 69,297 |
| Layer 11 residual | 0.0023 inside | 0.0412 | 0.0274 | 1,528,300 | 27,590,656 | 12,664,832 | — |
| Compact STWO | 0.1876 | 0.7340 | 0.4509 | 1,402,415 | 1,484,816,384 | 6,324,224 | — |
| Adapted Laya HLY1 | Inside | 2.3520 | 2.1937 | 138,330,184 | 1,097,056,256 | 1,151,352,832 | — |

Compared with SASH in this run, the three companion proofs add
**141,260,899 bytes and 2.6720 s** of verification. In total the Mac
checked 882,816,081 proof bytes, taking 6.1661 s plus 0.938 ms of host
checks. The positive sum was **6.1670 s**. The second honest SASH
check took 3.3815 s and is excluded from that sum. Only the SASH
bundle crossed hosts. Its archive including claims was 356,988,912 bytes.

The three Mac prover processes summed to 3.1271 s. The separate
44.23 s extraction worker included 1.9738 s reconstructing the
inference residual and peaked at 11,890,196,480 RSS bytes. The Linux
witness worker peaked at 12,273,979,392 bytes. The Mac built the
companion in 108.57 s and the SASH verifier in 101.07 s.

The full controller took 425.55 s, including 110 rejection checks.
The enclosing command took 426.62 s and peaked at 11,441,586,176
bytes of summed process-tree RSS sampled every 500 ms. As above, the
samples can miss a child's high-water mark or count shared pages twice.
The controller accepted the evidence and recommended denying release.
No release timing was measured.

## Residual and prompt checks on the Mac

A single public case on an Apple M4 Max, macOS 26.6.2 arm64. Times are fresh child process wall times with separate verification. Peak RSS is in bytes per process. Engine-only timing is shorter. The [SASH and companion records](../research/evidence/zkprobe-2026-12-12.json) and [standalone classifier samples](../research/evidence/flashprove-tinyllama-reproduction-2026-12-12.json) were collected separately. They test different statements.

| Statement | Prove s | Verify s | Proof JSON bytes | Prove peak RSS | Verify peak RSS |
|---|---:|---:|---:|---:|---:|
| Existing SASH proof chain plus signed schedule | Reused proof bytes | 3.528, 3.350 | 737,858,641 | Unmeasured here | 302,858,240 |
| Full-width Circle probe on the verified edge | 0.0382 | 0.0270 | 1,466,462 | 27,295,744 | 12,173,312 |
| Standalone rule | 3.981 | 0.291 | 1,954,423 | 11,846,074,368 | 8,699,904 |
| Standalone byte MLP | 3.979 | 0.031 | 1,899,772 | 11,841,028,096 | 8,454,144 |
| Standalone contextual CNN | 9.465 | 0.025 | 2,129,472 | 23,725,834,240 | 10,010,624 |

The probe adds about 0.20% to serialized SASH bytes. Reconstructing the boundary locally is separate, 0.413 s for this window after setup. The audit fixture, builds and malformed proof checks brought the archived `make e2e-zkprobe` run (at `03de0ea`) to 350.8 s. The [audit scaling table](decisions/0101-zk-audited-probe-training.md) reports N and width effects. No tail latency or throughput inference follows from these individual runs.

## Read a number in three questions

1. **Which run?** Each run has its own machine and date. Numbers from different
   runs never add up to an end-to-end latency.
2. **What does the timer enclose?** A "proving" time can mean the final STWO
   call, a SASH proving session or a whole process; these differ by a factor
   of two or three.
3. **Is it nested?** Several rows sit inside others. Add only rows that are
   siblings.

| Run | Workload | Machine | Date | It is | It is not |
|---|---|---|---|---|---|
| **L1** | TinyLlama answer, 23 segments, CPU then GPU | HF Jobs, one NVIDIA H200, 23 vCPUs, 4 Rayon threads | 2026-10-26 | One matched SIMD/CUDA pair with shared inputs | A latency distribution, or a fresh preparation |
| **C1** | Classifier workflow: train, build, nine proofs | Apple M4 Max, 16 CPUs, 48 GiB, 4 prover threads | 2026-10-28 | One fresh instrumented run | A latency distribution |
| **J1** | L1 proofs re-verified + three new classifier proofs | Same Mac | 2026-10-28 | Host composition of retained LLM proofs | Fresh GPU proving |
| **A100** | The nine C1 classifier proofs, CPU and CUDA | HF Jobs, one A100-SXM4-80GB, 12-vCPU quota | 2026-10-28 | Three matched pairs | A full workflow; training and witnesses are reused |

## The headline numbers

| Number | Run | What the timer encloses | Do not confuse with |
|---|---|---|---|
| **53.94 s** | L1 | SASH proving sessions on CUDA, summed over 23 segments: commitments, interaction, FRI | 155.89 s of complete GPU segment commands |
| **547.75 s** | L1 | The same sessions on CPU SIMD | 679.49 s of complete CPU commands |
| **3.40–3.53 s** | L1 postflight | One full-bundle check by the native Mac verifier, after compilation, roots compiled in | 77.4 s on Linux, which derives the roots at runtime |
| **24.06 s** | C1 | Nine final STWO proving calls | 50.03 s of complete prover commands |
| **0.807 s** | C1 | Nine fresh proof-only verifier processes | The caller's native rerun, not timed separately |
| **302.96 s** | C1 | The whole classifier controller, training included | uv bootstrap, outside the timer |
| **92.41 → 22.22 s** | A100 | Nine complete prover commands, CPU → CUDA, median of three pairs | The C1 Mac timings |

## TinyLlama on one H200 (L1)

![TinyLlama proving on one H200: CUDA cuts the proving session from 547.75 s to 53.94 s (10.15×); complete segment commands go from 679.49 s to 155.89 s (4.36×); trace generation is unchanged.](assets/figures/perf-llm-gpu.svg)

CUDA accelerates constraint evaluation, commitments and FRI. It does not touch
trace generation, which builds the witness on the host before the session
starts; that is why the first row barely moves. Constraint evaluation recorded
zero CPU fallback calls. Interaction generation also stays on the CPU, inside
the session.

### What a segment command contains

![Stacked bars for the CPU and GPU complete segment commands: trace generation, proving session, inline verification and a remainder by subtraction.](assets/figures/perf-llm-timers.svg)

Each segment command reports three timed stages; the rest is a remainder.
Summed over all 23 segments:

| Stage, summed over 23 segments | CPU / SIMD | GPU / CUDA |
|---|---:|---:|
| Trace generation | 31.84 s | 32.14 s |
| Proving session | 547.75 s | 53.94 s |
| ↳ of which interaction work | 60.72 s | 36.95 s |
| Inline verification | 77.62 s | 34.40 s |
| Remainder, by subtraction | 22.28 s | 35.41 s |
| **Complete segment commands** | **679.49 s** | **155.89 s** |

The remainder is the complete command minus the three timed stages: loading,
serialization and anything else not separately timed. It is computed, not
measured. Lower-level FRI, Merkle and constraint timers are kept in each
segment's record; they overlap and do not add up to wall time.

### Per segment

![Dumbbell chart, log scale: proving-session seconds per segment on CPU and GPU. Ratios range from 3.2× to 28.7×; segments L0 to L2 are much slower on CPU.](assets/figures/perf-llm-segments.svg)

The summed 10.15× hides a lot of spread. The first three SIMD segments take
278.78 s, about half the CPU total; the record does not isolate why. Leaving them out
gives 6.39×. That is a sensitivity check on one pair, not a replacement headline.

### Verifying the LLM bundle

| Verifier | Time per full-bundle check | Preprocessing |
|---|---:|---|
| Native Mac verifier (L1 postflight) | **3.40 / 3.53 s** | Caller's 23 shape roots compiled into the binary |
| Fresh Linux verifier, 8 vCPU / 32 GB | **77.40 / 77.61 s** | Shape trees derived at runtime |
| Full-grid CPU verifier on the H200 host | **85.35 / 84.32 s** | Runtime, run once on each backend's proofs |

All three run the same SASH cryptographic checks. The Mac verifier skips
rebuilding the shape trees because the caller enrolled them in advance, which
is a trust decision, not a faster algorithm. None of them runs on a GPU.

### The fresh CPU workflow

`make e2e-llm` was reproduced end to end on 2026-10-23, on CPU only:

![The TinyLlama workflow: prepare on a Mac, then three Hugging Face CPU jobs build the prover, prove 23 segments and verify them; an optional native verifier rechecks on the Mac.](assets/figures/llm-pipeline.svg)

| Stage | Recorded |
|---|---:|
| Native preparation, excluding downloads and packing | 32.22 s |
| Build job, including six upstream tests | 560.40 s |
| Proving job, including root derivation and serialization | 533.64 s |
| Summed proving time inside that job, 23 segments | 328.46 s |
| Fresh proof-only verification, two processes | 80.11 / 78.45 s |
| **Whole command** | **31 min 15 s** |
| Compute cost bound, not an invoice | $0.31 |

Proving ran on a 32-vCPU / 256-GB CPU worker, a different machine from L1, so
its 328.46 s does not compare with L1's 547.75 s.
[Evidence](../research/evidence/llm-e2e-reproduction-2026-10-23.json).

## Classifiers on an M4 Max (C1)

![One fresh classifier run, zoomed in: of the 302.96 s run, CNN training takes 172.94 s and the proof campaign 93.50 s; inside it, nine prover commands take 50.03 s, of which final STWO proving is 24.06 s.](assets/figures/perf-classifier-c1.svg)

Read the figure top down. Training the CNN is most of the run. The proof
campaign wraps enrollment, witness construction, proving, verification,
rejection checks and host work. Inside the nine prover commands, the final STWO
call is under half; preprocessing is redone for every proof, because the CLI is
stateless.

| Inside nine prover commands | Seconds |
|---|---:|
| Input parsing | 2.216 |
| Preprocessing and model commitment | 7.882 |
| Admission, twiddles and transcript | 0.172 |
| Base trace generation and commitment | 0.035 + 6.109 |
| Interaction generation and commitment | 0.392 + 7.782 |
| **Final STWO proving** | **24.061** |
| Serialization | 0.033 |
| Unattributed, by subtraction | 1.346 |
| **Complete prover commands** | **50.028** |

The CNN proofs cost more than twice the rule and MLP proofs: 8.4–9.8 s per
prover command against about 3.9 s. Proof files are 1.93–2.15 MB each.
[Each proof's time and size](REFERENCE-RUN.md#each-c1-proof).

## Classifiers on an A100

![Circle classifier proving on one A100: CUDA runs the nine prover commands 4.16× faster, 92.41 s to 22.22 s.](assets/figures/perf-classifier-gpu.svg)

The same nine circuits, inputs and enrollment as C1, proved three times on CPU
and three times on CUDA on one host. Proof bytes match C1 exactly. The suite
ratio (4.16×) is lower than the final-call ratio (5.87×) because the commands
also contain host work, such as base and interaction trace generation.
[Full report](CLASSIFIER-GPU-BENCHMARK.md).

## Composition (J1)

| Stage | Seconds |
|---|---:|
| Native LLM workflow: build, two honest checks, 36 mutations | 216.87 |
| ↳ of which verifier build | 115.53 |
| Classifier controller: three new proofs and binding checks | 44.12 |
| ↳ three complete prover commands | 18.854 |
| Outer-join proof checks | 0.167 |
| **Whole composed command** | **266.29** |

[Exact join](REFERENCE-RUN.md#j1-same-request-composition).

## FlashProve beside SASH

In the earlier comparison beside SASH, FlashProve's unmodified upstream MoE
example proved a different statement about a different model, so its timings are
not another row of L1. Its H200 run proved
48 tokens of a synthetic MoE in a 22.28 s example, which also commits and
verifies; the proof is 4,145,980 bytes. On the M4 Max, `cp_verify` takes 0.63 s
on it and 7.88 s on upstream's stored 1,000-token Maverick-shaped proof.
[SASH and FlashProve compared](PROVER-COMPARISON.md) has the full table and its
limits.

## Sizes and memory

| Artifact | Size |
|---|---:|
| LLM proof, one layer segment | 28.96–33.82 MB |
| LLM proof, output head | 84.61 MB |
| LLM proof bundle, 23 files | 737,858,641 bytes |
| Classifier proof, one Circle JSON file | 1.93–2.15 MB |
| Classifier proofs, nine files | 18,063,779 bytes |

| Peak sampled memory | Value |
|---|---:|
| L1 host RSS, CPU / GPU run | 103.75 / 8.07 GB |
| L1 GPU device memory | 67.67 GiB |
| C1 worker-tree RSS | 23.45 GB |
| A100 prover RSS, CPU / CUDA | 19.46 / 0.62 GB, plus 18.25 GiB on device |

Proof sizes exclude enrollment, keys and statements. RSS values are sampled
high-water marks, not hard limits.

## Not measured

- **Fresh LLM preparation in L1.** The checkpoint download, quantization and
  witness extraction were reused; the 2026-10-23 workflow times them on CPU.
- **Isolated serialization and transfers.** They are charged to their enclosing
  commands, never assumed to be free.
- **GPU verification.** Every verifier above runs on a CPU.
- **Latency distributions.** L1 and C1 are single observations. The A100 study
  has three pairs.
- **A saving over native rerun.** The classifier caller reruns native inference
  to rebuild expected verdicts; no timing shows verification beating a rerun.

## Recompute everything

The figures on this page are generated from the evidence records:

```sh
python scripts/render_figures.py          # rewrite docs/assets/figures/
python scripts/render_figures.py --check  # fail if any figure is stale
```

To recompute the reference metrics from downloaded raw records, follow
[download and verify](REFERENCE-RUN.md#download-and-verify).
