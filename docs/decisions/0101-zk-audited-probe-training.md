# 0101. Audit held-out probe decisions before proving training

2026-12-12 · [#204](https://github.com/ai-verification-observatory/hallmark/issues/204) · Research prototype. Keep [0099](0099-double-blind-tee-probe-training.md) as the software training relation. Add held-out readout proofs to [0100](0100-circle-residual-proof.md). Require a complete ordered public roster, fresh proof-only verification, exact counts and rejection of substituted claims. The baseline has no proof for those decisions.

## Alternatives with the same extraction obligation

| Statement | Cost after extraction | Residual risk |
|---|---|---|
| Held-out decisions | N dot products, N range and threshold checks, O(N) public additions. Independent proofs reuse the inference AIR. | A backdoor outside the challenge set can pass. Neither fitting nor sample selection is certified. |
| Bounded training trace | For T steps of batch size b, O(Tbd) products plus optimizer state, update rounding, overflow and sampling checks. Pin initialization, schedule, order, regularizer and approximation tables. Recompute final weights and threshold. | A faithful run can use poisoned data. The current centroid fit is not SGD. Unrolling a different optimizer would change the experiment. |
| First-order certificate | For squared loss plus λ‖w‖²/2 with λ > 0 on **all** coordinates, compute residuals and gradient in O(Nd), then compare a widened integer sum of squares against ε². Convex constraints also require primal and dual feasibility and complementary slackness. | For the unconstrained real objective the distance bound is ε/λ by strong convexity. For logistic loss also account for sigmoid approximation, rounded gradients and quantization in the tolerance. A bound on distance alone leaves low-margin decisions free to change. Missing regularization on an intercept invalidates that λ argument. |

Choose the first. A linear score is sufficient to check evaluation of a particular public fitted probe. The auditor binds the model, manifest, ordered IDs, labels, position counts and activation roots to the context before proof verification. Each statement includes its record ID. A deterministic host tally recomputes TP, FP, TN, FN after checking every bit under its own statement and rejects missing, duplicate or reordered entries. It is not a private aggregate proof.

## Cost and scope

[Raw records](../../research/evidence/zkprobe-2026-12-12.json) from `make e2e-zkprobe` cover three widths and the first 1, 2, 4, 8 and 10 held-out records. Prefix costs sum sequential process times and file lengths and take maximum individual RSS. Prefixes overlap and are not independent repeats. Every width still commits 65,536 cells. Timing includes process startup and JSON. Do not extrapolate throughput from the ordering of these short samples.

| d | N | JSON bytes | Prove s | Verify s | Prove / verify peak bytes |
|---:|---:|---:|---:|---:|---:|
| 32 | 10 | 3,531,103 | 0.348 | 0.209 | 8,830,976 / 5,095,424 |
| 256 | 10 | 4,753,327 | 0.673 | 0.354 | 10,993,664 / 5,849,088 |
| 2,048 | 10 | 14,988,392 | 0.381 | 0.261 | 27,705,344 / 12,664,832 |

Each width rejected six alterations and produced 5 TP, 1 FP, 4 TN and 0 FN. The 95% Wilson FPR interval spans 3.62% to 62.45%. The observed 20% FPR misses the 1% calibration target. The test data played no role in the width or threshold.

The separate inference proof really binds h. The 40 study activations were instead computed and committed in software under the same pins, taking 15.49 s of extraction after setup. A dishonest extractor could replace them. A complete audit would authenticate the same LLM weights and tokenizer and prove at least the prefix to this edge per example, then verify every edge before tallying. As a **size illustration only**, ten full bundles the size of the inference case would add 7,378,586,410 bytes to 14,988,392 bytes and roughly 34–35 s of verification. Forty would add 29,514,345,640 bytes. No such extraction proof was generated for the audit set. Prefix-only and batched inference would need their own measurements. Even with proven extraction this public protocol does not hide prompts, labels, coefficients or scores.
