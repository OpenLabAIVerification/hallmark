# 0112. Prove a learned prompt classifier inside FlashProve

2026-12-13 · Research extension, pending owner review. Baseline
`03de0ea856408f632b91e6a4f957d9879ffee157`. The owner requested FlashProve
alone for zkProbe. Version HZ21 is isolated from H821, the HP21 diagnostic
and the earlier companion statements. No cross-version proof reuse.

## Question and acceptance

Can a verifier with its own prompt, random challenge, model enrollment and
trained head check a new decision in one native proof? HP21 measured one
fixed sum. Change the research backend, caller, model, tools, integration
tests and documentation. Preserve the unchanged FlashProve target, the
separate dense H821 extension, earlier evidence and failed attempts.

Require a fresh, accepted proof of each outcome on predeclared examples.
Require exact agreement with a separate CPU integer run and verification
again on the Mac without weights, secret key, activations or prover.
Reject a different prompt, challenge, answer, model ID, coefficients,
threshold, score, proof or protocol. A fresh key comes from a distinct
enrollment operation at the caller, before the challenge. An ID from the
proof supplier has no authority. The released profile pins the ID.
Prover cost includes the integer prepass, with compilation and one-time
key preparation separate. Measure repeated requests and verifier cost.
No guaranteed speedup. This gate tests the proof pipeline. Detector errors
are a separate outcome with no deployment gate.

## Public statement

Use the [dense kit](../../research/probes/flashprove/tinyllama/kit.json)
and public seed with the pinned, ungated TinyLlama checkpoint and tokenizer.
Use the existing numerical calibration only. No raw calibration corpus,
chat wrapper, generation template or downloaded code from the model hub.
Tokenize the exact UTF-8 prompt without special tokens using the enrolled
tokenizer. Require 1 to 62 non-reserved IDs. No truncation. FlashProve's
64-slot request holds BOS 1, those r IDs, one greedy successor, then
zeros. Its covered interval is [r,r+1). The caller checks the token
request and the SHA-256 of the original bytes, including any distinctions
lost by the tokenizer. This is classification of a prompt, regardless of
the successor. A refusal would leave the prompt label unchanged.

Read the signed stream x at the input of layer 2g, common to groups g-1
and g. Use the same committed table as the existing layer constraints.
For mean pooling sum rows 1 through r. For last use row r. For mixed add
r copies of the final row to the sum. Let n be r, 1 or 2r respectively.
Prove s = w · pooled(x). Block exactly when s >= n times the enrolled
integer threshold. Only the selected layer 12 mean is served.
The first planner preflight rejected our assumption of four limbs.
The kit uses **five**. We corrected the range checks without changing
the data, candidate roster, fit, ranking or threshold rule. A separate
run must reproduce the head and predictions byte for byte.

The same input stream enters the checked first norm in group 6. This
argument relies on FlashProve's norm constraints (upstream
`docs/model.md` §9 conditions 1 and 8, `vf_norm_digit_rows.h`).
The sum of squares plus epsilon is below 2^78, so each absolute input
is at most 2^39 − 1. Do not assume the hidden limbs each fit an int8.
Both native and caller parsers bound the absolute claim by
r × ‖w‖₁ × (2^39 − 1). Even the largest allowed mean sum is at most
62 × 2048 × 127 × (2^39 − 1) = 8865335866462695424. Twice that is
below 2^64 − 2^32 + 1. Mixed pooling is an offline candidate only,
with arbitrary precision for out-of-int64 dot products. No rounding, signed conversion or division in the proof
comparison. Use the canonical [wire format](../../src/hallmark/flashprobe.py)
and bind its bytes at the first request query together with the native
statement. Both mode and location are enrolled. The nonce must come from
the caller. Checking the proof again under the same nonce is possible.
No claim of server identity, time of execution or single use.

## Synthetic evaluation frozen before fitting

Use the prompt judgment of the [paired fixture](../../research/probes/ai-rd/README.md)
under the [assumed pause](../../research/proposals/ai-rd-v1/README.md).
Exclude notebook, ambiguous and adaptive material. Keep all original group
assignments. Add 60 paired, training-only contrasts split by pair. Each
line is one group with a positive request to automate AI development and
a negative comparison. Four separate examples exercise proof integration.
All new English text is original, authored and reviewed by the research
agent under [0033](0033-approved-synthetic-pipeline.md), MIT, synthetic
only, no human review. Exclude all responses and tool calls. Do not use
the result for a policy decision.

Select on the 210 training rows by five-fold grouped cross validation.
Assign each group by SHA-256 of its prefixed ID modulo five. Search layers
2, 6, 12, 16, 20, pools mean, last, mixed, unscaled then standardized
channels, and penalties 0.01, 0.1, 1, 10 in that order. Center the design
and labels within the training fold. Floor the scale at the larger of one
and the median channel deviation. Scale the ridge penalty by mean squared
row norm. Solve in float64, fold scaling into the direction, normalize
the largest magnitude to 127 and round to nearest even. Maximize the
number of correctly ranked within-fold pairs for the quantized direction,
half credit for ties, first candidate on ties. Refit the winner on train.
Choose the lowest integer threshold above every negative calibration
score per row on the 30 calibration examples (empirical FPR at most 1%).
Seal the head before scoring the 30 primary test groups. Report confusion
counts, false positive and miss rates with descriptive 95% Wilson
intervals, AUC and every error. Report the other 25 related variants and
four examples separately. Compare block-all, allow-all and the HP21
formula evaluated on the last user position at layer two. Freeze source
hashes in [the protocol](../../research/probes/flashprove/zkprobe/protocol.json).
Repeat from a fresh directory. Do not select on any held-out result.

## Limits

Use [the existing authority](../../research/AUTHORITY.json) for the Mac
and existing allocation only. Agent budget for the follow-up on Slurm
is the unused 8,717 of 21,600 allocated seconds, one GPU job at a time,
no automatic retries. Local ceiling is four threads, one run at a time,
28 GiB sampled stop, 7,200 s per job and 21,600 s per campaign. No spend,
hardware attestation, external inference service or private uploads.
Stop on missing pins, execution errors or incomplete inputs. Keep each
attempt separate. Public weights, seed, prompts, score and decisions.
A cryptographic execution check under this experimental relation provides
no confidentiality, attestation, service enforcement or safety guarantee.
