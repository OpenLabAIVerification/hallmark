# Hallmark documentation

**[Read the documentation site](https://ai-verification-observatory.github.io/hallmark/)** ·
[Learn verifiable inference](learn/index.md) · [Choose a workflow](START.md) ·
[Inspect the evidence](research/index.md)

Start with [zkProbe](ZKPROBE.md) to prove a prompt safety score.
[Architecture](ARCHITECTURE.md) distinguishes the native proof from
the caller's checks. [The workbench](WORKBENCH.md) replays retained
examples. [Results](RESULTS.md) preserves earlier measurements.

## Use and reproduce

| Document | Purpose |
|---|---|
| [zkProbe safety classifier](ZKPROBE.md) | `make e2e`, a learned FlashProve readout, CPU verification, errors and replay |
| [Performance](PERFORMANCE.md) | Every measurement with its run, machine and timer boundary; how the timers nest; what was never measured |
| [Architecture and proof flows](ARCHITECTURE.md) | Make target matrix, classifier/LLM/composition diagrams, exact proof boundaries, FlashProve extensions and backend trade-offs |
| [Previous MVP](MVP.md) | Archived fixed-case integrity scope and evidence matrix |
| [Composed LLM/classifier demo](COMPOSED-DEMO.md) | `make e2e-composed`; fresh verification and classifier proofs over one exact request |
| [What is proved](PROOFS.md) | Classifier claim, public inputs, caller checks and exclusions |
| [TinyLlama response proof](LLM-PROOF.md) | `make verify-flashprove-tinyllama-proof`, local verification, signed parameter enrollment and exact inference relation |
| [GPU prover measurements](GPU-BENCHMARK.md#generated-constraint-result) | H200 matched pair: 53.94 s CUDA proving, 10.15× over SIMD; generated constraints, zero CPU fallback, cost/timing boundaries and reproduction |
| [FlashProve proofs](FLASHPROVE.md) | Pinned upstream FlashProve: `make verify-flashprove` on the Mac, H200 proving of the synthetic small kit (4.1 MB proof, 48 tokens) |
| [Historical prover comparison](PROVER-COMPARISON.md) | What each prover proves, and proof size, verify time, prover cost on Hallmark's runs; `make compare-provers` |
| [Slurm and GPU requirements](SLURM.md) | FlashProve HZ21 on H100 with CUDA 13.2, plus separate classifier containers |
| [End-to-end demo](DEMO.md) | Train, export, prove and separately verify three classifiers on one Mac |
| [Classifier models](MODELS.md) | [zkProbe model card](model-cards/zkprobe.md), public byte classifiers, immutable revisions and hash-checked inference |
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

For the default demo, follow the [dense enrollment](decisions/0103-dense-slurm-reproduction.md),
[first internal readout](decisions/0102-flashprove-residual-readout.md),
[trained safety probe](decisions/0112-flashprove-zkprobe.md) and
[FlashProve migration](decisions/0113-flashprove-only.md).

For the standalone Circle classifiers, see the earlier decisions.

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
