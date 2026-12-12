# zkProbe and provable controls against AI R&D automation

[Epic #196](https://github.com/ai-verification-observatory/hallmark/issues/196) studies integrity checks on fixed public inputs. The [threat model](decisions/0095-ai-rd-verification-threat-model.md) separates proof acceptance, detector quality, service coverage and release control. Only the first can be checked by the proof examples here.

## Reproduce the residual proof

On macOS arm64 with uv 0.9.18, CPython 3.12.12 and Rust nightly-2025-07-14, run `make e2e-zkprobe`. Allow 16 GiB free disk space. This downloads pinned public proof, source and model files and builds the verifier locally. To reuse verified downloads, set `ZKPROBE_INPUTS` to a previous run's `inputs` directory. Every asset is copied to a new run directory and checked again. The model comes only from the public TinyLlama repository. No gated files, uploads or GPU jobs.

The [SASH companion](decisions/0100-circle-residual-proof.md) proves a signed integer linear readout of the last prompt position on the shared B0L11 → B0L12 boundary. The caller first checks the signed absolute token schedule and the native proof chain. It checks the new proof in a process with no activation file. In the [recorded run](../research/evidence/zkprobe-2026-12-12.json), the score was −481 and the threshold 378. Equality would block. All 20 negative controls failed as required. The fixture uses a template prefix and newline reminder. It contains no pause instruction. See [the signed prompt decision](decisions/0096-mandatory-prompt-enforcement.md).

## Why four layers

Verifying that frontier LLM inference complies with a training pause or does not automate restricted AI R&D exposes failure modes that no single check closes on its own.

External text classifiers screen prompts and outputs under an explicit policy, but they pay the cost of running and proving a second model over raw text and can miss internal intent that is clearer in the target model's hidden states. Activation probes (`zkProbe`) read intermediate residual-stream activations the LLM already computed, at a small fraction of a transformer layer's arithmetic cost, yet each probe is specific to one model checkpoint and quantization profile. For a closed-weight model, the model owner holds those weights and activations, so letting the owner train the probe unverified opens a probe backdoor risk. Mandatory system prompts and periodic reminders can declare an active training pause inside every inference pass at almost zero proving overhead, yet prompt presence alone does not guarantee model obedience.

Hallmark groups these four mechanisms into one research track so their proof statements, trust assumptions and costs can be specified and measured side by side:

1. Provable external classifiers covering prompts, model responses and tool calls for AI R&D automation policies (`S_cls`).
2. `zkProbe`, an integer activation probe proved over residual-stream activations committed by a proved LLM forward pass (`S_probe`).
3. Provable mandatory prompts and periodic reminders enforced over the verified LLM token stream (`S_prompt`).
4. Verifiable probe training and held-out evaluation for closed-weight models (`S_train`), using either hardware-attested double-blind enclaves or cryptographic ZK audits.

## System flow

```mermaid
flowchart TD
    subgraph Audit["Offline enrollment and probe audit"]
        W[Committed LLM weights] --> A[Double-blind TEE or ZK probe training and eval]
        D[Auditor confidential AI R&D prompts and labels] --> A
        A --> E[Caller enrollment: model root, probe root, mandatory prompt tokens, classifier roots]
    end
    subgraph Infer["Per-request inference verification"]
        E --> P[Mandatory prefix and periodic reminder check on proved input tokens]
        P --> L[LLM inference proof: SASH or FlashProve]
        L --> R[Committed layer-l residual activations]
        R --> Z[zkProbe proof: integer probe over committed activations]
        L --> C[External prompt and response classifier proof]
        E --> J[Host join: check shared request and full control roster]
        Z --> J
        C --> J
        J --> O[Integrity result and per-control policy verdicts]
    end
```

The diagram describes the target workflow. The current training fixture is public. The separate attestation design would require genuine joint hardware evidence before either party supplies confidential assets.

## Layer 1: provable AI R&D automation classifiers

Hallmark's current direct-STWO classifiers prove a literal rule, a 1,033-parameter byte MLP and a 4,161-parameter contextual byte CNN on prompts of at most 96 UTF-8 bytes ([PROOFS.md](PROOFS.md), [CIRCLE-CLASSIFIERS.md](CIRCLE-CLASSIFIERS.md)). They inspect synthetic markers on prompts only; the model response is bound into the context digest rather than classified.

Applying provable classifiers to AI R&D automation adds three concrete requirements:

- Classify prompts, model responses (`V = C(R, Y)`) and serialized tool or code calls, rejecting any altered response even when the prompt stays fixed.
- Define an explicit AI R&D automation taxonomy and annotation rubric (for example: autonomous experiment orchestration, distributed training setup, kernel or architecture search, covert capability evaluation and oversight evasion) paired with benign engineering boundary cases, following [EVALUATION.md](EVALUATION.md).
- Compare compact STWO integer classifiers against larger FlashProve-proved decision models (such as `GLiNER2.5-Decide` or `Laya typed decisions`, selected in [#185](https://github.com/ai-verification-observatory/hallmark/issues/185) and implemented in [#188](https://github.com/ai-verification-observatory/hallmark/issues/188)) on the same frozen grouped split, reporting float-vs-integer accuracy gaps, TPR at fixed low FPR, proving time and proof size.

Work items: [#197](https://github.com/ai-verification-observatory/hallmark/issues/197) (threat model and rubric) and [#202](https://github.com/ai-verification-observatory/hallmark/issues/202) (prompt+response AI R&D classifiers).

## Layer 2: zkProbe activation probes over proved residual streams

In [RFC-0003](rfcs/RFC-0003-integer.md), activation probes from an unproved model were explicitly ruled out as a non-goal because an operator running an unproved LLM can feed fabricated activation vectors to a proved probe.

Hallmark's LLM inference provers change that boundary. In the SASH TinyLlama path ([LLM-PROOF.md](LLM-PROOF.md)), 23 segment proofs cover all 22 transformer layers plus the final norm and output head, joined by 22 cryptographic residual-stream commitment links. In FlashProve ([FLASHPROVE.md](FLASHPROVE.md)), an MoE transformer forward pass is proved against committed weights. When an activation probe consumes the exact residual-stream commitment already checked by the LLM proof, the operator cannot substitute synthetic activations without breaking the LLM commitment.

### Exact integer probe relation

A `zkProbe` evaluates a fixed integer function `P` on quantized layer-`l` residual activations `h^(l)_0, ..., h^(l)_{n-1}` (or concatenated activations from an enrolled set of layers):

- Linear probe: per-token dot product `s_t = w^T h^(l)_t + b` using exact signed accumulators with checked overflow envelopes and ties-to-even rescaling.
- Shallow MLP probe (optional): one hidden affine-ReLU layer followed by a scalar output, reusing Hallmark's exact integer MLP semantics ([decision 0014](decisions/0014-integer-mlp-runtime.md)).
- Sequence pooling: exact integer aggregation over active (non-padding) positions, supporting max pooling, fixed-denominator mean pooling or last-token readout.
- Strict threshold verdict: `verdict = 1 if score < t else 0` (equality blocks), keeping the same convention as Hallmark's byte classifiers.

### Two integration paths

1. Companion STWO probe over SASH residual commitments: a dedicated direct-STWO Circle STARK circuit opens the exact layer-`l` residual commitment emitted between SASH segments, runs the integer probe and outputs the bound verdict. This leaves SASH's CPU/CUDA prover untouched on the dense TinyLlama baseline.
2. [FlashProve readout](decisions/0102-flashprove-residual-readout.md). The kit has no arbitrary linear equation. HP21 adds a checked read of the input to layer group 1 using the owner's authorization for an isolated extension. The SASH and HP21 residuals use different representations and probes.

Work items: [#199](https://github.com/ai-verification-observatory/hallmark/issues/199) (activation-binding spec), [#200](https://github.com/ai-verification-observatory/hallmark/issues/200) (TinyLlama SASH+STWO prototype) and [#201](https://github.com/ai-verification-observatory/hallmark/issues/201) (FlashProve integration).

## Layer 3: provable mandatory prompts and periodic reminders

A frontier training pause or governance regime can require every inference pass to carry a pinned system instruction (for example, stating that a global frontier training pause is active and instructing the model to refuse or report unauthorized training activity), strengthened over long contexts by injecting a short reminder every `K` tokens.

Because SASH and FlashProve already bind the complete input token sequence `x_0, ..., x_{L-1}` to the verified statement, checking mandatory prompts works in two regimes:

- Opened-prompt verification (current Hallmark mode): the caller enrolls the pinned tokenizer, exact mandatory prefix token IDs at offset 0 and optional periodic reminder token IDs at stride `k * K`, signed under Hallmark's Ed25519 enrollment format. The verifier checks those slices against the proved token sequence at zero extra model FLOPs and rejects any stripped, altered or shifted prefix or reminder.
- Hidden-prompt ZK verification (future hiding mode): when user tokens stay private inside a zero-knowledge witness, the prefix and stride equality checks move inside the proof circuit against public enrolled prompt constants so the verifier learns that the mandatory prompt and reminders ran without learning the user's tokens.

Proving prompt presence is strictly weaker than proving model compliance. A fine-tuned model, a jailbreak or a prompt injection can cause the model to ignore the enrolled instruction while the inference proof remains valid. Mandatory prompts are therefore paired with `zkProbe`, external classifiers and external audits rather than treated as a standalone safeguard.

Work item: [#198](https://github.com/ai-verification-observatory/hallmark/issues/198).

## Layer 4: verifiable probe training and double-blind auditing

Because activation probes depend on a specific model's internal basis, a closed-weight model owner generally has to run the forward passes that produce probe training activations. That creates a dual confidentiality and integrity problem:

- If the model owner trains the probe without external verification, the owner can backdoor the probe so it passes benign checks while suppressing alerts on covert AI R&D workflows or trigger phrases.
- If an auditor asks for raw model weights to train the probe itself, the owner exposes proprietary IP.
- If the auditor hands held-out training and evaluation prompts to the model owner in the clear, benchmark contamination and targeted overfitting break audit validity.

Public research points to two concrete ways to produce a verified probe commitment for `zkProbe` enrollment while preserving mutual confidentiality:

| Path | Mechanism | Trust elements beyond `{E, P}` | What stays private | Primary open risk |
|---|---|---|---|---|
| Hardware double-blind enclaves ([issue #203](https://github.com/ai-verification-observatory/hallmark/issues/203)) | Run agreed activation extraction, probe training and held-out evaluation inside an attested CPU+GPU TEE (for example Intel TDX plus NVIDIA H100/H200 Confidential Computing); emit an attested probe-weight commitment and metric report | Cryptographic assumptions `K` plus silicon/cloud attestation roots (`W_v`, `W_g` or `W_c`) | Provider weights hidden from auditor; auditor prompts and labels hidden from provider | Hardware/firmware bugs, side channels and output-channel leakage; requires genuine TEE host to claim `hardware_claim` |
| Cryptographic ZK probe audits ([issue #204](https://github.com/ai-verification-observatory/hallmark/issues/204)) | Commit to model weights and auditor datasets; prove held-out probe evaluation, bounded integer SGD training steps (ZkAudit style) or convex KKT optimality conditions over committed activations in ZK | Cryptographic assumptions `K` (no hardware attestation root `W`) | Weights and audit data stay hidden from the other party if hiding commitments and ZK proofs are qualified | Proving cost of extracting and binding activations across the audit corpus; formal hiding qualification |

Proving full LLM training in ZK is far beyond current budgets, yet a linear activation probe has only `O(d_model)` parameters and a convex regularized objective. Testing both bounded integer SGD proofs and convex optimality checks on TinyLlama layer activations lets Hallmark compare real ZK probe-audit costs directly against TEE double-blind enclaves.

On the TEE side, Hallmark's proposed Slurm + Apptainer profiles ([SLURM.md](SLURM.md), [decision 0092](decisions/0092-slurm-apptainer-cuda12-profile.md)) already document a CUDA 12.8 profile aimed at TDX confidential VMs, providing the cluster base for future genuine-hardware experiments once an owner-authorized host is available.

### What was tested

| Question | [Double-blind design](decisions/0099-double-blind-tee-probe-training.md) | [Circle evaluation audit](decisions/0101-zk-audited-probe-training.md) |
|---|---|---|
| What runs today? | Software fit and evaluation, exact centroid weights, calibration and output enrollment. Hardware claims are rejected. | Thirty proof-only checks across three widths and the same ten test records. Ordered public confusion counts checked separately. |
| What must the auditor trust? | With genuine quotes, the measured guest and its data flow, key services, firmware, vendors and the joint CPU/GPU channel. Today the software operator. | The statement, auditor enrollment, extraction worker, verifier, PCS and host tally. No hardware evidence is consumed. |
| What is the cost? | At width 2,048, 14.87 ms to fit and score after extraction in software. No enclave timing. | 0.381 s proving and 0.261 s checking ten width-2,048 proofs, 14,988,392 bytes total. |
| What is missing? | Real attestation, key release, output filtering and side-channel evaluation. | Hiding, verified fitting and an LLM proof per study activation. The authenticated inference edge covers just the separate inference case. |

Shared CPU extraction took 15.49 s for 40 records after setup. Twenty were used to fit, ten to calibrate and ten to test. The full-width integer and float decisions matched on ten of ten. Both blocked one benign request out of five. Neither the 1% calibration target nor the absence of known challenge misses establishes low false-positive operation or backdoor resistance.

## Trust boundaries and claim limits

Hallmark's [systematization paper](paper/README.md) distinguishes computation integrity (`S`: a specified model, probe or classifier produced value `V` on request `R`) from serving-path enforcement and timing (`S' = S /\ G /\ T`: `V` ran on the live serving path before answer `Y` was released and blocked release on a block verdict). Every layer in this track inherits that boundary:

| Layer | What verification establishes (`S`) | Adversary moves blocked | Not established by this proof alone |
|---|---|---|---|
| External AI R&D classifier (`S_cls`) | Enrolled integer classifier and threshold produced verdict `V` on committed `(R, Y)` | Skip (when verdict is block), swap classifier/threshold, misreport verdict, replay across requests | Serving-path gating or timing (`G`, `T`), capture provenance, policy adequacy under adaptive evasion |
| `zkProbe` (`S_probe`) | Enrolled integer probe produced verdict `V` on committed layer-`l` activations of the proved LLM pass | Activation spoofing, layer swap, probe swap, cross-request replay | Absence of probe backdoors (requires `S_train`), serving-path gating (`G`, `T`), generalization beyond evaluated shifts |
| Mandatory prompt (`S_prompt`) | Enrolled pause prompt and periodic reminders appeared at the required token offsets in the proved input | Prompt stripping, silent prompt editing, omitted periodic reminders | Model obedience, resistance to jailbreaks or fine-tuning that ignores the instruction, serving-path gating |
| Probe training audit (`S_train`) | Committed probe weights came from the agreed training code and achieved reported metrics on the auditor's committed dataset | Unverified owner-side probe backdooring, unlogged hyperparameter or dataset swapping | Backdoors planted in the base LLM itself outside the audited data distribution; hardware security (for TEE path) |

No software simulation counts as genuine hardware attestation, and no research proof carries a security-level or witness-hiding claim until independently reviewed at concrete parameters.

## Public literature and primary sources

These external works inform the design of Layer 4 and the mutual-privacy threat model. Following [research/SOURCES.md](../research/SOURCES.md), none of their figures is repeated as a local Hallmark measurement.

| Source | Venue / date | Mechanism class | Relevance to this track |
|---|---|---|---|
| Google DeepMind, [Piloting the world's first double-blind AI evaluations](https://deepmind.google/blog/piloting-the-worlds-first-double-blind-ai-evaluations/) | Blog, Aug 2026 | Cloud TEE (Confidential Space) | Operational pilot evaluating a proprietary Gemini Flash Lite model against confidential external benchmarks without exposing weights or prompts |
| Trask, Messing, Isaac et al., [Double Blind Evals: Resolving the Dual Confidentiality Dilemma in AI Safety Auditing](https://arxiv.org/abs/2611.12604) | arXiv:2611.12604 | GPU TEE + PETs | Formalizes dual-confidentiality enclave auditing and reports an H100 enclave pilot on Gemini 2.5 Flash Lite and private AILuminate benchmarks |
| Schnabl, Hugenroth, Marino & Beresford, [Attestable Audits: Verifiable AI Safety Benchmarks Using Trusted Execution Environments](https://arxiv.org/abs/2506.23706) | ICML / arXiv:2506.23706, 2025 | TEE attestation | Attested safety benchmark execution (Llama-3.1 prototype on MMLU and ToxicChat) under mutual distrust between provider and auditor |
| Beers & Toner, [Enabling External Scrutiny of AI Systems with Privacy-Enhancing Technologies](https://arxiv.org/abs/2502.05219) | CSET / arXiv:2502.05219, Feb 2025 | PETs / enclaves | Governance analysis and case studies of external scrutiny over proprietary AI systems without exposing IP or sensitive data |
| Waiwitlikhit, Stoica, Sun, Hashimoto & Kang, [Trustless Audits without Revealing Data or Models](https://arxiv.org/abs/2404.04500) | ICML 2024 / arXiv:2404.04500 | ZKP (ZkAudit) | Proves SGD training and audit queries over committed hidden weights and hidden datasets without trusted hardware |
| Bucknall, Trager & Osborne, [Position: Ensuring mutual privacy is necessary for effective external evaluation of proprietary AI systems](https://arxiv.org/abs/2503.01470) | arXiv:2503.01470, Mar 2025 | Mutual privacy (TEE / MPC / ZKP) | Argues external safety evaluations require protecting both developer IP and evaluator test sets and methods |

## Epic tracker and roadmap

[Epic #196](https://github.com/ai-verification-observatory/hallmark/issues/196) coordinates nine bounded sub-issues across three waves. It complements [FlashProve epic #184](https://github.com/ai-verification-observatory/hallmark/issues/184) (`#185` to `#189`) rather than duplicating it.

| Wave | Issue | Scope | Blocked by |
|---|---|---|---|
| 1 | [#197](https://github.com/ai-verification-observatory/hallmark/issues/197) | Threat model, AI R&D automation policy taxonomy, evaluation rubric and trust-set map | None |
| 1 | [#198](https://github.com/ai-verification-observatory/hallmark/issues/198) | Mandatory prompt prefix and periodic reminder enforcement in LLM inference proofs | None |
| 1 | [#199](https://github.com/ai-verification-observatory/hallmark/issues/199) | `zkProbe` residual-stream commitment binding and exact integer probe specification | None |
| 2 | [#200](https://github.com/ai-verification-observatory/hallmark/issues/200) | `zkProbe` prototype on TinyLlama layer-`l` residual activations (SASH + STWO) | [#199](https://github.com/ai-verification-observatory/hallmark/issues/199) |
| 2 | [#201](https://github.com/ai-verification-observatory/hallmark/issues/201) | `zkProbe` evaluation and prototype on FlashProve MoE backend | [#199](https://github.com/ai-verification-observatory/hallmark/issues/199), [#186](https://github.com/ai-verification-observatory/hallmark/issues/186) |
| 2 | [#202](https://github.com/ai-verification-observatory/hallmark/issues/202) | Provable AI R&D classifiers covering prompts and responses (STWO + FlashProve) | [#197](https://github.com/ai-verification-observatory/hallmark/issues/197), [#185](https://github.com/ai-verification-observatory/hallmark/issues/185) |
| 2 | [#203](https://github.com/ai-verification-observatory/hallmark/issues/203) | Double-blind TEE probe training and evaluation protocol for closed-weight models | [#197](https://github.com/ai-verification-observatory/hallmark/issues/197), [#199](https://github.com/ai-verification-observatory/hallmark/issues/199) |
| 3 | [#204](https://github.com/ai-verification-observatory/hallmark/issues/204) | Cryptographic ZK-audited probe training and evaluation without TEEs | [#199](https://github.com/ai-verification-observatory/hallmark/issues/199), [#200](https://github.com/ai-verification-observatory/hallmark/issues/200) |
| 3 | [#205](https://github.com/ai-verification-observatory/hallmark/issues/205) | Composed mandatory prompt, LLM, `zkProbe` and classifier workflow and overhead benchmark | [#198](https://github.com/ai-verification-observatory/hallmark/issues/198), [#200](https://github.com/ai-verification-observatory/hallmark/issues/200), [#202](https://github.com/ai-verification-observatory/hallmark/issues/202) |

Paid GPU runs and genuine TEE hosts remain gated on owner-approved budgets in [research/AUTHORITY.json](../research/AUTHORITY.json).
