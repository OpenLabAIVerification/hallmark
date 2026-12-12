# Hallmark documentation

**[Read the documentation site](https://ai-verification-observatory.github.io/hallmark/)** ·
[Learn verifiable inference](learn/index.md) · [Choose a workflow](START.md) ·
[Inspect the evidence](research/index.md)

Start with the [architecture, commands and proof flows](ARCHITECTURE.md) and the
[LLM integrity MVP and acceptance record](MVP.md), then run the
[TinyLlama workflow](LLM-PROOF.md). Read the exact proof statement before relying
on a result. The [composed demo](COMPOSED-DEMO.md) adds classifier proofs over the
same opened request; [results](RESULTS.md) preserve measurements and limitations.

## Use and reproduce

| Document | Purpose |
|---|---|
| [Performance](PERFORMANCE.md) | Every measurement with its run, machine and timer boundary; how the timers nest; what was never measured |
| [Architecture and proof flows](ARCHITECTURE.md) | Make target matrix, classifier/LLM/composition diagrams, exact proof boundaries, SASH source/patch ownership and backend trade-offs |
| [MVP scope and acceptance](MVP.md) | Completed fixed-case integrity scope, evidence matrix and deferred v1 roadmap |
| [Composed LLM/classifier demo](COMPOSED-DEMO.md) | `make e2e-composed`; fresh verification and classifier proofs over one exact request |
| [What is proved](PROOFS.md) | Classifier claim, public inputs, caller checks and exclusions |
| [TinyLlama response proof](LLM-PROOF.md) | `make e2e-llm`, local verification, signed parameter enrollment and exact inference relation |
| [GPU prover measurements](GPU-BENCHMARK.md#generated-constraint-result) | H200 matched pair: 53.94 s CUDA proving, 10.15× over SIMD; generated constraints, zero CPU fallback, cost/timing boundaries and reproduction |
| [FlashProve proofs](FLASHPROVE.md) | Pinned upstream FlashProve: `make verify-flashprove` on the Mac, H200 proving of the synthetic small kit (4.1 MB proof, 48 tokens) |
| [SASH and FlashProve compared](PROVER-COMPARISON.md) | What each prover proves, and proof size, verify time, prover cost on Hallmark's runs; `make compare-provers` |
| [Slurm + Apptainer](SLURM.md) | CUDA 12.8.1 and 12.9.1 container profiles, sbatch templates and launcher for generic GPU clusters ([decision 0092](decisions/0092-slurm-apptainer-cuda12-profile.md), proposed) |
| [End-to-end demo](DEMO.md) | Train, export, prove and separately verify three classifiers on one Mac |
| [Published classifier models](MODELS.md) | Hugging Face cards/weights, immutable revisions, hash-checked inference and publication receipt |
| [Results and limitations](RESULTS.md) | Model/data notes, measured results, failed experiments and evidence links |
| [Operations](OPERATIONS.md) | Focused experiment recipes, enrollment, retained artifacts and recovery |
| [Packaging](PACKAGING.md) | Pinned build environment, reproducible archives and installed-package checks |
| [Contributing](../CONTRIBUTING.md) | Development setup, test selection and change review |
| [Security](../SECURITY.md) | Trust assumptions, qualification gaps and private reporting |

## Understand the design

The [canonical specification](../SPEC.md) is the entry point to the future private
v1 system, beyond the owner-selected integrity MVP. A specified interface is not necessarily an implemented one. Check the
[supported API table](spec/02-public-api.md) and [current state](../research/STATE.md)
before using a command or relying on a capability.

| Document | Purpose |
|---|---|
| [Baseline contract](SPEC.md) | Original software arithmetic and commitment contract; dated scope |
| [ML plan](ML-PLAN.md) | Classifier candidates, training and export strategy |
| [Evaluation](EVALUATION.md) | Data lineage, split isolation, calibration, metrics and claim boundaries |
| [Implementation tracker](roadmap/IMPLEMENTATION.md) | Work-item dependencies and links to live issues |
| [Reference proofs and timings](REFERENCE-RUN.md) | Download actual LLM/classifier proofs, verify them and audit every stage, machine and job |
| [zkProbe and AI R&D controls](ZKPROBE.md) | [Epic #196](https://github.com/ai-verification-observatory/hallmark/issues/196) experiments with signed token positions, a residual probe, two prompt and response classifiers, held-out readouts and a separate hardware proposal |
| [Circle STARK classifiers](CIRCLE-CLASSIFIERS.md) | Rule/MLP/CNN proofs, circuit/caller boundary and STWO source ownership |
| [Specification checks](SPEC-CHECK.md) | Local links, requirement coverage and explicit live tracker audit |
| [Dependency notices](DEPENDENCIES.md) | Reviewed software versions, licences and redistribution limits |

For the current demo, the shortest design trail is:

1. [0058: specialized trained classifier path](decisions/0058-specialized-trained-classifier-path.md)
2. [0059: contextual byte CNN](decisions/0059-contextual-byte-cnn-screen.md)
3. [0060: revised synthetic screen](decisions/0060-contextual-screen-followup.md)
4. [0085: Circle STARK default](decisions/0085-circle-default.md)
5. [0090: Circle STARK is the only classifier backend](decisions/0090-remove-pairing-backend.md)

## Inspect the research record

- [Real LLM proof plan](../research/real-llm-proof-plan.md): pretrained response
  target, SASH source review, measured preparation and remaining proof gates.
- [STATE](../research/STATE.md): completed MVP and future qualification gates.
  Older entries below the opening summary are historical.
- [Ledger](../research/LEDGER.md): chronological commands, failures and results.
- [Program](../research/PROGRAM.md): hypotheses, controls and stopping rules.
- [Sources](../research/SOURCES.md): primary sources and inherited research limits.
- [Source packet](../research/source/README.md): dated design material, preserved
  separately from later normative decisions.

Raw run directories, proofs and unreviewed checkpoints stay local.
The explicitly approved [model releases](MODELS.md) publish an enumerated set of
original synthetic checkpoints/exports on Hugging Face. Public evidence files
contain numeric summaries and hashes. A recorded hash is an identity check;
it does not make an untrusted source an authenticated enrollment authority.
