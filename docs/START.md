# Start with a safety decision

A caller sends a public prompt and a fresh challenge. One FlashProve
proof binds a TinyLlama inference to the score of a learned classifier
on that inference. The caller verifies the proof, then compares the
score with the enrolled threshold. The [zkProbe guide](ZKPROBE.md)
explains the statement, evaluation and remaining gaps.

## Get the checkout

Use Git, Make, uv 0.9.18, Python 3.12.12 and a C++17 compiler.

```sh
git clone https://github.com/ai-verification-observatory/hallmark.git
cd hallmark
uv sync --locked --python 3.12.12 --extra zkprobe
```

## The smallest software check

```sh
uv run --locked hallmark validate-data fixtures/smoke.jsonl
make check-conformance
```

This checks data and software contracts without producing a proof.

## A local proof workflow

For an existing HZ21 public proof directory, use the caller file that
you retained **before** the GPU run. Set `RUN` to your run directory and
`CALLER_PIN` to `caller_sha256` from your local `stage.json`. A verifier
needs no model weights, training environment, GPU or provider key.

```sh
make verify-zkprobe CALLER="$RUN/caller.json" CALLER_SHA256="$CALLER_PIN" \
  PROOFS="$RUN/worker/proofs" CONTROLS=1
```

The [local workbench](WORKBENCH.md) can also replay the fixed examples
and your own local runs. The proof files stay outside
the repository. Without a retained proof you can prepare fresh requests
with `make stage-zkprobe`. A stage is only an input package.

## Prove new requests

With an authorized [Slurm adapter or manual allocation](SLURM.md),
use public synthetic prompts only. The default driver prepares four
examples, submits one H100 job and verifies its results on the CPU.

```sh
export ZKPROBE_RUNNER=/path/to/your/adapter
make e2e CONTROLS=1
```

Verified scores and decisions appear in `check/result.json`. A missing
report or failed check gives no decision. The classifier makes errors.
A proof establishes the specified computation under the experimental
verifier, without establishing policy quality or confidentiality.

## A complete LLM response

For a separate eight-token fixed dialogue, see the
[FlashProve H821 guide](LLM-PROOF.md). For the independent STWO
classifier experiment on Apple Silicon use `make e2e-circle` with the
[documented Rust toolchain](DEMO.md).

## Related guides {#what-to-read-next}

- [Proof statements and limits](PROOFS.md)
- [Classifier models](MODELS.md)
- [Current experiments](../research/STATE.md)
- [Verification and recovery](OPERATIONS.md)
