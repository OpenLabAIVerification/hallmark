# 0113. Use FlashProve for all LLM proofs

2026-12-13 · Owner-requested research change. Pending review. Applies to
the checkout after [03de0ea](https://github.com/ai-verification-observatory/hallmark/tree/03de0ea856408f632b91e6a4f957d9879ffee157).
No policy adoption, release or review of a production backend.

## Decision

[HZ21](0112-flashprove-zkprobe.md) is the default end-to-end LLM
workflow. It proves an exact trained prompt score and one greedy
successor in a single FlashProve proof. The public model, classifier
and challenge are caller inputs. Verification starts from a separate
trusted checkout. The caller derives the decision only after every
requested proof and control passes.

- `make e2e` runs `make e2e-zkprobe` on the configured Slurm runner.
  `make verify-zkprobe` checks local proofs. The workbench offers this
  CPU verification with the four fixed public challenges or a caller's
  locally retained run and pre-submission pin.
- `make verify-flashprove` still checks unmodified FlashProve. The
  separate H821 fixed answer and HP21 measurement retain their own
  policies and builds. `make e2e-composed` accepts only an H821 public
  directory. The only accepted LLM backend is `flashprove`.
- `make e2e-circle` remains the independent non-LLM classifier experiment.
  Its rule, MLP and CNN, and the paired trigram study, run separately.
  HZ21 has no Rust, Circle, companion proof or cloud runner dependency.
  The HLY1 opened encoder is a separate FlashProve study.

## Compatibility

Remove the SASH source adapters, patches, build and launch jobs, native
proof reader, reference replay, segmented input preparation and the
companion circuit. No compatibility mode loads these proof packages.
[The previous checkout](https://github.com/ai-verification-observatory/hallmark/tree/03de0ea856408f632b91e6a4f957d9879ffee157)
preserves its CLI, resources and exact protocol. The new
[model case](../../research/probes/flashprove/tinyllama/response-case.json)
pins the public checkpoint and dialogue directly. The signed enrollment
and prompt checks use the FlashProve identity. An earlier signature on a
different model or verifier cannot authorize these parameters.

The BF16 sign readout remains a [software fixture](../../src/hallmark/sign_readout.py).
The ordered software roster uses `hallmark/controls/2` and an explicit
`inference` identity. Neither constitutes an HZ21 check. Previous
decisions, charts, numeric baselines and
[archived input records](../../research/evidence/companion-archive/response-case.json)
describe earlier runs. A historic digest or result cannot establish a
current proof. Use a fresh caller for each new request.

## Separate paired comparison

Removing the shared toolchain also changed the floating-point environment
of the Laya comparison. The first attempt with the dense conversion stack
failed the frozen coefficient check. We retained that failure and isolated
the [Mac CPU reference](../../research/probes/flashprove/laya/float-macos-arm64.txt)
under a [new protocol](../../research/probes/ai-rd/flashprove-protocol.json).
Both the training and calibration output bytes and the fitted numeric
parameters must match the archived fit. These checks passed in a fresh
[fit-only run](../../research/evidence/paired-fit-flashprove-2026-12-13.json).
The [enrollment](../../research/probes/ai-rd/flashprove-enrollment.json)
changes with the training protocol. No previous test results or proofs
are assigned to the new identities.

## Checks

Run `make check`, `make check-llm`, `make check-demo` and the
[proof workflow](../ZKPROBE.md). The [measurement checks](../../tests/test_flashprobe_evidence.py)
reconstruct each public statement from the recorded token IDs, caller and
probe, and cross-check the native and independent CPU scores. These checks
on records are separate from re-verification of proof bytes.
The [package review](../../research/evidence/zkprobe-dependency-review-2026-12-13.json)
covers the tokenizer extra. Prior results, including the comparison of
unlike workloads, supply no matched performance or safety guarantee.
