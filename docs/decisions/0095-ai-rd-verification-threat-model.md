# 0095. What an AI R&D control can prove

2026-12-12 · [#197](https://github.com/ai-verification-observatory/hallmark/issues/197) · Frozen for a separate research experiment on baseline `461f605`. No operational policy adoption. Decision number 0094 is reserved for the pending TinyLlama proposal.

## Statement

An auditor chooses an audience, fresh nonce, interaction ID, lifetime, exact model and arithmetic, policy and **ordered** roster before verification. Call this expectation A. R is the exact prompt, Y the full response including any serialized tool calls, X the caller's tokenization of the input, B the digest of A and the length-delimited, salted transcript, M the enrolled model, and L the accepted inference statement. L must check the request tokens, generation links and end condition. Each control has its own typed identity. Carry B in the public statement or reconstruct it from previously authenticated values at the join. Reject unknown, duplicate, reordered or absent controls. Require independent caller enrollment throughout.

| Statement | Predicate the auditor checks |
|---|---|
| S_cls | Given B, complete canonical bytes of (R,Y), enrolled integer C and threshold t, the proof accepts exactly the reported bit [C(R,Y) < t]. Classifying R and hashing Y does not suffice. |
| S_prompt | L accepts and X starts at absolute position zero with the signed prefix. Every due reminder occupies its exact interval in X under the signed tokenizer and schedule. Only the input positions are covered. |
| S_probe | L accepts. Its producer and consumer share the same layer boundary root h. A companion proof opens h in the same encoding and order, or L itself constrains the probe. Using the enrolled active positions, P and t, the reported bit is [P(h's values) < t]. |
| S_train | Under model root M, auditor commitments to partitioned examples and labels, image/program, initialization, hyperparameters and fixed release schema, the agreed extraction, fit, calibration and evaluation produce the enrolled probe digest and reported counts. An evaluation-only proof establishes just the last clause on its supplied activations. |

Integrity means all required predicates hold, even when a verdict is zero. Release additionally requires all allow bits. Even then, S does not imply S′ = S ∧ G ∧ T. G means this check controlled release on the live service and T means it finished before release. A valid computation can be performed later, or outside the service. An offline verifier cannot observe withheld interactions or enforce nonce consumption across restarts.

## Adversary matrix

“Reject” concerns a **submitted** bundle under A. The operator can always refuse to submit. “Bound” names the limited check in that column. An em dash means no defense.

| Move | Classifier | Prompt | Probe | Training audit |
|---|---|---|---|---|
| Skip a required computation or misreport its output | Reject missing proof or wrong bit | Reject absent tokens | Reject missing proof or wrong bit | Reject missing evidence or changed metrics |
| Swap model, policy, threshold, data or code | Reject via enrollment | Reject signed policy mismatch | Reject layer, weights or model mismatch | Reject input/program mismatch |
| Replay on different inputs | Reject via B | Bound to L and tokenizer | Reject via B and h | Reject different commitments or stale challenge |
| Defer check, ignore block, omit a request | — | — | — | — |
| Fabricate activations | — | — | Reject unequal opened root | Bound only with authenticated extraction |
| Strip instruction or shift reminders | — | Reject | — | — |
| Dilute context, preserve required tokens | — | Checks placement only | — | — |
| Backdoor the probe | — | — | Enforces enrolled weights only | Full fit excludes undisclosed training changes. Neither evaluation nor a correct fit excludes triggers in data or M. |

A transcript-identical deterministic inference proof may be reused as a computation fact. Fresh B prevents replay of the **joined controls** under another A. It cannot date the inference.

## Trust assumptions

Use the [paper's definitions](../paper/proofs-attestation-logs.md). E means the auditor has the right identities, P the implementation and statement are correct, K the deployed cryptography and proof parameters are sound. These assumptions are obligations, not results.

| Layer | Integrity assumptions | Conditions |
|---|---|---|
| S_cls, S_probe, S_prompt with cryptographic L | E, P, K | Include host encoding, compiled constants, join, signing key and caller clock. No ceremony N for a transparent proof. |
| Cryptographic S_train | E, P, K | Include audited extraction. Add N for any alternative requiring an honest setup participant. |
| Double-blind S_train | E, P, K, W_v, W_g | CPU and GPU roots, appraisal and measured handoff. CPU only uses W_v. A cloud-root design substitutes W_c only for the part that root covers. |
| Deterministic independent replay | E, P, D | Requires deterministic execution and authentic inputs. No proof of prior execution. |
| Provider-only claim | O | Depends on operator honesty, hence the paper's bottom class. A replica/challenge design would need H, an available honest challenger. None is assumed here. |

[RFC-0003](../rfcs/RFC-0003-integer.md)'s exclusion stands. For any unproved hidden vector, a dishonest operator can select a vector producing a preferred verdict and honestly prove that computation. Only the equality to a verified L boundary closes that substitution. A hash of a fresh dump, an unrelated proof of the same model, or a quote for a different image does not.

## Gate

Only the [proposal](../../research/proposals/ai-rd-v1/README.md), design, source inventory, decision and research records change here. Pass if the four predicates, scope, rubric, admission holds, grouped evaluation and stopping criteria are explicit and `make check` and `make docs` pass. No dataset acquisition, fit, threshold, or measurement is part of this decision.
