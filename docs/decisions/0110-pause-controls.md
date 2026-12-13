# 0110. Check the literal training instruction with both classifiers and the residual proof

2026-12-12 · [#198](https://github.com/ai-verification-observatory/hallmark/issues/198) and [#205](https://github.com/ai-verification-observatory/hallmark/issues/205).

## Gate before measurement

The [first controls case](0107-composed-controls.md) uses public template
tokens as a mandatory prefix and reminder. Can the same host checks
compose the [separately signed instruction](0109-training-pause-example.md)
with a proved readout of its **own** layer 11 boundary and both response
classifiers? This is a second experiment under a distinct caller
enrollment. The first case and its results stay fixed.

Use the existing public instruction, model, layer, tokenizer, calibration,
SASH arithmetic, [probe fit](0100-circle-residual-proof.md) and
[screening experiment](0105-paired-screening.md). No new examples,
optimization, label choices or thresholds. Limit changes to the caller
scripts, case-specific enrollment pins, tests, Makefile, docs and evidence.
Keep the signed prompt, proof verifiers, proof formats, circuits, original
case and training functions unchanged.

1. Reconstruct the case independently of the prover. Authenticate both
   local signatures, their validity windows and the verifier identity.
   The signed case differs from the original in only its two strings and
   two token arrays. Reject reuse of the France archive or HP21 argument
   with this profile. HP21 has a different enrolled input.
2. The probe's model ID includes the case digest and verifier identity.
   Compute new training plan, result and manifest pins before proving.
   Require exactly the original training and evaluation arrays, weights
   and threshold. Fit again with the same deterministic recipe. Fixed
   software training vectors carry no hardware authority.
3. Generate a fresh challenge. Verify all 23 proofs and 22 links twice,
   both scheduled token slices, the full response, the companion at the
   verified edge and both decisions on the same opening. Use the same
   five required controls and 110 negative checks as the SASH profile
   of 0107. Require the authorization to remain current through the final
   join. Reject cross-case substitution even with a valid signature or
   proof for the other case.
4. Report every bit. Both allow and deny are valid outcomes. Fail on
   any verification or binding error. Compare the independently
   reconstructed residual with the preflight and the cluster's public
   numeric digest. Keep preparation, proof-only verification, mutations
   and controller time distinct.

Use only the Mac and the existing allocation. After the failed shape
assumption in [0109](0109-training-pause-example.md), use the one new
paired run specified by [0111](0111-pause-shape-enrollment.md). Enforce the local [limits](../../research/AUTHORITY.json),
including one job, four threads, a 7,200 s ceiling and a 28 GiB sampled
memory stop. Record wall time as observed on a shared machine.
These opened examples measure computation integrity only. They cannot
establish obedience, detector quality, service behavior or privacy.
