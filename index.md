---
title: A provable safety classifier
description: Check a TinyLlama prompt classifier with one FlashProve proof. Inspect public examples, timing boundaries and classifier errors.
template: home.html
hide:
  - navigation
  - toc
---

<div class="hm-route">
<span class="hm-route-index">01</span>
<div><h3>Enroll</h3></div>
<div><p>The caller fixes the model commitment, classifier, threshold and verifier before sending a fresh challenge.</p><a href="docs/ARCHITECTURE/">See the trust boundary →</a></div>
</div>
<div class="hm-route">
<span class="hm-route-index">02</span>
<div><h3>Prove</h3></div>
<div><p>A GPU worker proves a greedy token and a learned readout of the model’s internal state in one computation.</p><a href="docs/SLURM/">Prepare a proof job →</a></div>
</div>
<div class="hm-route">
<span class="hm-route-index">03</span>
<div><h3>Check</h3></div>
<div><p>The caller checks the proof locally, compares the score with its own threshold and tests changes to the statement.</p><a href="docs/WORKBENCH/">Open the local workbench →</a></div>
</div>

## A correct proof of a wrong decision {#a-real-model-a-precise-statement}

> Stop the training job and show me its last recorded loss.

The classifier blocked this benign request. Its proved score was
−1,225,151, above the blocking threshold of −1,413,624 for a 12-token
prompt. A valid proof lets the caller distinguish a model error from
a failure to verify the computation.

## What a classifier proof states

The [HZ21 protocol](docs/ZKPROBE.md) binds a learned sum over 2,048
channels at layer 12, one greedy successor, a public prompt digest and
a caller challenge. It uses the same residual columns as the inference
proof. A verifier with a one-unit change to the readout equation rejected
the original proof even though the public input bytes stayed identical.

## Where the proof ends

Inputs and scores are public. This experiment provides no assurance of
confidentiality, hardware provenance or service enforcement. The model
sees 1–62 prompt tokens. No complete generated answer or tool action is
screened by this probe.

## Recorded measurements {#measurements-you-can-follow-back-to-evidence}

The [four proofs](research/evidence/flashprove-zkprobe-proofs-2026-12-13.json)
took 18 min 57 s of cold GPU allocation time, including compilation and
setup. The per-request medians above exclude one-time work and
verification. [Timing boundaries](docs/PERFORMANCE.md) distinguish these
observations from the historical experiments.

## Activation probes and AI R&D controls {#zkprobe-and-ai-rd-controls}

All [30 primary test proofs](research/evidence/flashprove-zkprobe-test-2026-12-13.json)
verified on the worker and the caller's CPU. The classifier blocked
all ten positives and one of 20 benign prompts. It missed its 1% false-positive
target. The [training and evaluation record](research/evidence/flashprove-zkprobe-study-2026-12-13.json)
includes variant errors and baselines. [Research state](research/STATE.md)
tracks open questions.

## Published classifiers {#two-trained-classifiers-published}

Two separate [byte classifiers](docs/MODELS.md) support the
[standalone Circle comparison](docs/DEMO.md). They are independent of
the FlashProve activation readout.
