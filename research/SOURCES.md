# Sources and evidence status

Primary pages read during initialization on 2026-10-20. These support interface/tooling choices, not Hallmark performance. The imported packet has its own historical source dates; its verification labels are not new checks in this repository.

| Source | Checked scope | What remains unverified |
|---|---|---|
| [EZKL upstream](https://github.com/zkonduit/ezkl) | README describes ONNX computational graphs and Halo2-based proof tooling | Exact model/operator support, setup assumptions, licence at chosen revision, performance and integration |
| [Laya upstream](https://github.com/NandhaKishorM/laya) | Public decision-model research/tooling description | Selected checkpoint/config/licence, every comparative quality/latency claim and suitability for these policies |
| [Prompt Guard 2 22M model card](https://huggingface.co/meta-llama/Llama-Prompt-Guard-2-22M) | Candidate task-specific prompt-injection guard and access/usage context | Local behavior, use approval and numerical/prover compatibility; not a general response-policy classifier |
| [scikit-learn LogisticRegression](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.LogisticRegression.html) | Public estimator API used by the optional floor baseline | No inference about safety quality; installed version is recorded per run |
| [uv project guide](https://docs.astral.sh/uv/guides/projects/) | Locked project/environment workflow | Lockfiles alone do not establish platform determinism or supply-chain safety |

Independent derivations in this repo: strict integer threshold rule; signed accumulator bound; zero-false-positive upper bound `1 - alpha^(1/n)`; minimum zero-event sample counts. Unit tests cover these calculations. General machine-learning plans are proposals, not reproduced research.

Do not repeat inherited proving times, vendor valuations, closed-system comparisons, model-card metric tables or dataset sizes as current facts. Re-read the exact primary source and conditions, record a pinned source, then reproduce where possible. Source links are not dataset admission or software-installation approval.

## 2026-12-11: double-blind auditing and ZK probe verification literature

Public references reviewed for the proposed [zkProbe and AI R&D automation controls track](../docs/ZKPROBE.md) ([epic #196](https://github.com/OpenLabAIVerification/hallmark/issues/196)). None of these results has been reproduced locally in Hallmark.

| Source | Checked scope | What remains unverified |
|---|---|---|
| Google DeepMind, [Piloting the world's first double-blind AI evaluations](https://deepmind.google/blog/piloting-the-worlds-first-double-blind-ai-evaluations/) (Aug 2026) | Public announcement describing a Confidential Space enclave pilot on Gemini Flash Lite with external safety evaluators | Exact enclave code, attestation verification path, overhead and side-channel bounds for probe training |
| Trask, Messing, Isaac et al., [Double Blind Evals: Resolving the Dual Confidentiality Dilemma in AI Safety Auditing](https://arxiv.org/abs/2611.12604) | Public abstract/metadata describing H100 enclave double-blind evaluations on Gemini 2.5 Flash Lite and AILuminate | Full protocol reproduction, probe-training adaptation and local TEE attestation verification |
| Schnabl, Hugenroth, Marino & Beresford, [Attestable Audits: Verifiable AI Safety Benchmarks Using Trusted Execution Environments](https://arxiv.org/abs/2506.23706) (2025) | Public abstract/metadata describing TEE-executed safety benchmarks on Llama-3.1 | Local execution, overhead for activation extraction and probe fitting, and hardware threat coverage |
| Beers & Toner, [Enabling External Scrutiny of AI Systems with Privacy-Enhancing Technologies](https://arxiv.org/abs/2502.05219) (Feb 2025) | Public abstract/metadata describing OpenMined PET deployments for external AI scrutiny | Concrete cryptographic parameters and suitability for inference-time probe enrollment |
| Waiwitlikhit, Stoica, Sun, Hashimoto & Kang, [Trustless Audits without Revealing Data or Models](https://arxiv.org/abs/2404.04500) (ICML 2024) | Public abstract/metadata describing ZkAudit commitments and ZKPs over SGD training and audit functions | Proving cost on transformer activations and STWO Circle STARK circuit feasibility |
| Bucknall, Trager & Osborne, [Position: Ensuring mutual privacy is necessary for effective external evaluation of proprietary AI systems](https://arxiv.org/abs/2503.01470) (Mar 2025) | Public abstract/metadata formalizing mutual privacy requirements for external evaluations | Specific protocol costs and operational governance adoption |
