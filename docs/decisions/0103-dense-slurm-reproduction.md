# 0103. Retain the dense FlashProve backend as a separate research choice

2026-12-12 · [#186](https://github.com/ai-verification-observatory/hallmark/issues/186) · Reproduction of [contribution #190](https://github.com/ai-verification-observatory/hallmark/pull/190). The owner authorized isolated research extensions and checking the existing numeric scales and proof on 2026-12-12. For this epic only the Mac and the existing Slurm allocation are authorized. The additional monetary cap is USD 0. No paid jobs or retries.

## Choice

Use option 3 of [0094](0094-flashprove-tinyllama.md). A small MoE would change the model and the available upstream shape requires gated input. Dense-as-padded-MoE both changes the numeric function and incurs unnecessary activation and commitment work. Keep [0093](0093-flashprove-backend.md) unmodified and use the exact three patches of 0094 for this case. Model checkpoint, prompt, answer and EOS are identical to the SASH fixture. The integer functions differ, so SASH stays the default. `LLM_BACKEND=flashprove` opts into the dense relation. No verifier automatically falls back to another.

Use the existing model-file pins from the ungated public TinyLlama repository, the published seed, exact BF16 GGUF export and the PR's numeric scales. The independent Mac export and worker export both matched the GGUF pin. This run did not retrieve WikiText or reproduce the calibration fit. It gives no new finding on the conflicting licence metadata. Upstream code and the submitted changes retain their original notices.

## Acceptance

The [reproduction record](../../research/evidence/flashprove-tinyllama-reproduction-2026-12-12.json) captures both the earlier public artifact check and the independent execution. A fresh public-weight commitment had to equal the pre-enrolled ID **before** proving. Model files stayed off the transfer path. On a single H100, job wall time was 1,070 s including the build, public commitment 30.44 s, proving 7.86 s, node CPU verification 11.17 s. The peak device sample was 74,797 MiB across the three commands at 200 ms intervals. One sample can miss spikes. The 13,242,116-byte proof covers eight tokens through EOS. The Mac checker took 6.58 s and rejected eight altered copies. The original upstream verifier rejected the dense configuration. The [Slurm instructions](../SLURM.md#flashprove-without-a-system-cuda-toolkit) reproduce the worker.

The independent host join verified that proof again with three fresh classifier proofs. The verdicts were 1, 1, 0, so release was false. This checks an opened public statement. No hiding, hardware, serving or calibrated safety claim follows. Public weight binding depends on the enrollment procedure, the verifier and the upstream assumptions identified in 0094.

### Original upstream regression

After integrating the research profiles, `make verify-flashprove` rebuilt
the unmodified 9e2bdd8 verifier from the pinned local archive on Apple
Silicon. It accepted the two stored synthetic cases and rejected all 99
alterations. The [separate numeric record](../../research/evidence/flashprove-original-2026-12-12.json)
includes its source and binary digests. This regression does not exercise
any dense or encoder extension.
