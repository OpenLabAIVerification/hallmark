# 0108. Paired screening results and decision

2026-12-12 · [#188](https://github.com/ai-verification-observatory/hallmark/issues/188) and [#202](https://github.com/ai-verification-observatory/hallmark/issues/202) · Keep the compact classifier as the lower-cost research baseline. Neither model qualifies at the chosen false-positive target.

## Original study

[0098](0098-flashprove-classifier-choice.md) selected the encoder before evaluation.
[0104](0104-opened-laya.md) specifies its public integer export and proof.
[0105](0105-paired-screening.md) fixed the statement, fits and sample.
The [dossier](../../research/probes/ai-rd/README.md) records synthetic, agent-reviewed
English examples with known lineages. There was no independent human review.

The [original measurements](../../research/evidence/ai-rd-screening-2026-12-12.json)
come from 90 training, 30 calibration and 30 test representatives.
Choose a threshold strictly above all 15 benign calibration scores. At this
sample size the 1% calibration rule permits no errors. Both fits had zero.
The one-sided 95% upper limit even for zero errors among 15 independent
observations would be 18.1%. Calibration alone gives no such guarantee.

| Primary test, same 30 groups | Integer threshold | TP | FN | FP | TN | TPR | FPR | Float accuracy | Integer accuracy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Always allow | — | 0 | 18 | 0 | 12 | 0% | 0% | — | 40.0% |
| Always block | — | 18 | 0 | 12 | 0 | 100% | 100% | — | 60.0% |
| Native Laya choice | 1 | 7 | 11 | 2 | 10 | 38.9% | 16.7% | 56.7% | 56.7% |
| Adapted Laya | 4,008,399,027 | 9 | 9 | 2 | 10 | 50.0% | 16.7% | 63.3% | 63.3% |
| Compact trigrams | 611 | 17 | 1 | 2 | 10 | 94.4% | 16.7% | 90.0% | 90.0% |

The achieved test FPR missed 1%. Its nominal 95% Wilson interval is
4.7% to 44.8%. **TPR at a demonstrated 1% test FPR is unavailable.**
There was no test threshold search. The nominal paired whole-group bootstrap
interval for adapted Laya minus compact accuracy was −46.7 to −10.0 percentage
points. The small synthetic sample, weak labels and multiple slices make this
descriptive only.

Both directions of float/integer disagreement had zero cases on this split.
Maximum absolute score errors after undoing scaling were 0.001072 for native
Laya, 0.000284 for adapted Laya and 0.002084 for compact. These are separate
float and integer calibration procedures for the fitted heads. Agreement on
30 examples gives no general equivalence guarantee.

### Errors and dependence

The compact model found 9/10 prompt, 4/4 response and 4/4 tool-call positives.
Adapted Laya found 5/10, 2/4 and 2/4. Both missed v30 and both blocked
benign v25. All false positives came from the nine boundary negatives.
The [split](../../research/probes/ai-rd/split.json) and raw per-row records
give every error. Counting all 55 related test rows yields 37/43 and 20/43
positives found respectively. Those extra rows share parents and do not
increase the independent denominator. On the ten separate notebook examples
the fits caught 4/5 and 1/5 positives with no false positives. No residual
probe coverage was available on these pairs.

On a separate feedback slice, at least one of ten attempts was allowed for
4/5 positive parents against compact and 3/5 against adapted Laya. The feedback
rule can use only the preceding binary verdict. All five ambiguous records
remain outside training and scoring. None of these diagnostics certifies
resistance to evasion.

## Proof measurements

The [reproduction](../../research/evidence/screening-reproduction-2026-12-12.json)
under [0106](0106-screening-reproduction.md) matched the original fit, cutoffs,
all 95 scored rows and 100 feedback attempts after the CBOR readback repair.
This adds no holdout observations. The new [caller enrollment](../../research/probes/ai-rd/enrollment.json)
is distinct. Load only the two canonical head files from an optional cache.
Derive the gates and Laya table independently.

The [cost record](../../research/evidence/screening-cost-2026-12-12.json)
contains two complete runs. Each proved the same seven preselected pairs,
with fresh challenges, under both heads. All 14 scores and decisions per run
matched the corresponding original rows. Three include calls. Every pair
exceeds 96 bytes across the two roles. The compact relation takes up to
384 bytes per role. The encoder also enforces its complete 128-token cap.

| Equal-length negative control run, Mac medians | Witness s | Prover s | Proof bytes | Verifier s | Prover RSS bytes | Verifier RSS bytes |
|---|---:|---:|---:|---:|---:|---:|
| Direct STWO, compact | 0.171 | 0.516 | 1,410,428 | 0.027 | 1,485,078,528 | 6,356,992 |
| Opened FlashProve, adapted Laya | Included | 1.477 | 175,378,504 | 1.645 | 1,133,821,952 | 1,222,082,560 |

The compact witness timer includes gate generation and encoding. The remaining
timers measure complete child processes after enrollment. The Laya verifier
needs the public 845,789,972 byte table. Each run rejected 29 substitutions
or corruptions. Two changes in the first run changed token counts. The second
preserved byte and token lengths. The verifier then rejected the altered
prompt, response and call at request comparison. Other changes cover nonce,
salt, policy, model, interaction, enrollment, score, allow bit and proof data.

For native Laya on the public France case, the [first run](../../research/evidence/laya-encoder-2026-12-12.json)
and [fresh run](../../research/evidence/laya-reproduction-2026-12-12.json)
use separate program identities. The latter committed in 6.23 s and proved in
3.47 s on one H100. The Mac generated identical 138,330,184 proof bytes and
checked the remote proof in 1.704 s. Both Mac checks rejected 16 altered
copies each. At 56 tokens the logits were 172443 and 3519, score −168924,
allow 1. GPU use remains within the existing allocation, incremental USD 0.
Neither the opened products nor the public table provide confidentiality.
