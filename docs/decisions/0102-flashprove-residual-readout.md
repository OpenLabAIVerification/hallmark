# 0102. A fixed linear readout in the FlashProve layer proof

2026-12-12 · [#201](https://github.com/ai-verification-observatory/hallmark/issues/201) · Research only. The owner authorized separate, versioned extensions and verification on 2026-12-12. Preserve both unchanged 0093 and dense 0094. No paid compute.

## Decision before proving

The kit cannot add a linear claim. [0097](0097-zkprobe-activation-binding.md) identifies the first border owned by G0 and read by G1. Extend the planned reads on G1's input, keeping the existing range and chain checks. Use both the unmodified synthetic weights of `target_small_f2_roomy` and the public dense weights and numeric configuration of [0094](0094-flashprove-tinyllama.md). Run the smaller proof first. The same proof must also establish all the existing assertions about the answer.

Version HP21 chooses one public diagnostic projection. Sum every signed residual coordinate at the last prompt position on entry to the second group. Width 512 uses zero-based token 15 after four layers. Width 2,048 uses token 24 after two layers. Use a bias of zero, no rounding and allow only a strictly negative sum. The two expected scores are fixed independently by the CPU integer model before the proof run. Freeze them, the coefficient rule and threshold in the new verifier and bind them into the first Fiat–Shamir query. Check the caller's exact request, ID, configuration, score and bit. This profile answers just two fixed statements. It measures the extra cost of a readout, with **no** claim of a trained R&D detector, score secrecy, weight hiding, or compatibility with SASH activations.

Use one additional long table, with coefficients 1 at that token and 0 elsewhere. Give every limb of every feature the same selector. The final linear equation weights limb j by 256^j, sums over features and subtracts the enrolled scalar. Include the table in the same range-check read equations and the claim in the subproof's random batching. With five signed byte limbs the honest sum's magnitude is at most 2048 × 128 × (256^5 − 1) / 255, below 2^51 and half the Goldilocks prime. The bound assumes the upstream representation and its range guarantees. No independent audit of that argument or its error bounds is implied.

Change only the opt-in proof sources, caller, conformance tests, research harness and evidence. Pass if both new proofs verify freshly on the Mac, another score, verdict, input, ID or proof fails, and new and base relations reject cross-use. Compare same-host timings, sizes and costs with the two base cases and the SASH companion. Fail closed on missing source, budget, identity or checks.

## Results on 2026-12-12

The [numeric record](../../research/evidence/flashprove-readout-2026-12-12.json)
includes small-first proving, the CPU integer rows, build and input hashes,
measurements and refusal reasons. The public sum was −627,140,546 for the
small kit and −1,349 for dense TinyLlama. Both gave allow = 1. The Mac verifier
accepted both and each case rejected 12 changes. The wrong-equation verifier
failed on the original proof. The previous verifier refused HP21, and HP21
refused the upstream H821 fixture. Altered output claims fail caller checks.

A second H100 run used the same two binary builds on the same host with
one commitment then three proofs per cell. Each column gives the observed
median for the base and HP21 respectively. Linux proving includes the full
process. Mac verification used three direct invocations per retained first
proof, alternating base and HP21.

| Case | Prove s | Linux CPU verify s | Mac verify s | Proof bytes | Peak sampled GPU MiB |
|---|---:|---:|---:|---:|---:|
| Small | 2.18 → 2.09 | 1.01 → 1.01 | 0.645 → 0.622 | 4,155,172 → 4,155,212 | 74,121 → 74,121 |
| Dense | 7.68 → 7.93 | 11.05 → 11.10 | 4.980 → 4.976 | 13,245,004 → 13,248,172 | 74,797 → 74,797 |

Proof sizes vary. For dense HP21 the three sizes spanned 13,223,820 to
13,265,388 bytes. A +3,168 byte difference of medians is smaller than that
range. The timing deltas have similar limits. There is no demonstrated
speedup or fixed increase. The [SASH companion](0100-circle-residual-proof.md)
adds a distinct 1,466,462 byte proof, with 0.038 s proving and 0.027 s checking
on the Mac. It computes a learned sign projection after a different layer.
There is no head-to-head inference comparison across those two statements.

The existing allocation used 1,097 s for first proving, 86 s on a failed
runtime-library lookup and 2,222 s for the paired comparison. The incremental
charge was USD 0 against the [zero-cost limit](../../research/AUTHORITY.json).
Reproduce with the [Slurm instructions](../SLURM.md) and
`make verify-flashprove-readout FLASHPROVE_READOUT_CASES=<cases>`.
No private probe weights, hardware claim or policy usefulness inference.
