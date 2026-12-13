# Join a proved response and three classifiers

This separate research comparison uses a fixed public dialogue. For a
learned classifier inside a single FlashProve proof, use
[zkProbe](ZKPROBE.md).

## Run the workflow

On Apple Silicon, prepare the [classifier toolchain](DEMO.md) and
the H821 [dense public directory](LLM-PROOF.md) first. Leave 12 GiB free.
The following command verifies the answer and runs the rule, MLP and
CNN proofs for the same request. It submits no GPU or paid job.

```sh
make e2e-composed FLASHPROVE_TINYLLAMA_CASE="$PUBLIC"
```

Pass `CLASSIFIER_RUN=/absolute/path/to/classifier-run` to reuse an
admitted classifier preparation. New proofs and verification checks
are still required. The driver accepts only the FlashProve backend.
An HZ21 proof directory cannot serve as an H821 dialogue proof.

## Signed LLM parameters

The fixed case and verifier can also be authorized by an independently
trusted signer. Set both variables or leave both unset for the local
research pins.

```sh
LLM_ENROLLMENT=/path/to/enrollment.cbor \
LLM_TRUST_KEY="$SIGNER_PUBLIC_KEY_HEX" \
make e2e-composed FLASHPROVE_TINYLLAMA_CASE="$PUBLIC"
```

Use a 64-character lowercase hex public key from an authenticated channel.
See the [enrollment guide](LLM-PROOF.md#verify-a-signed-parameter-enrollment).
An authorization for a different verifier or case is invalid here.

## With a FlashProve proof of the LLM answer

The [response adapter](../scripts/flashprove_composed.py) checks the
tokenizer, template, decoded text and proof. It binds the source inventory
and exact enrolled model, including the kit and commitment. The
[composition driver](../scripts/run_circle_composed.py) independently
prepares the three STWO classifier programs and checks their proofs.
The caller requires one response proof, three classifier proofs, eight
altered response artifacts refused and sixteen distinct binding refusals.

## Read the outcome

Inspect `result.json` in the printed `runs/composed-circle-*` directory.
Expect `hallmark.circle-composed-flashprove-request-result/1`,
`llm_backend=flashprove`, `llm_proofs_verified=1` and
`classifier_proofs_verified=3`. Each classifier emits an integer bit.
The example release rule requires all three bits to be one. A blocked
decision can accompany complete verification success. Failed runs
retain separate records.

## What connects the proofs?

The caller checks the model identity, prompt, response and classifier
context, including the salt and policy, before accepting the joined
result. This is a host check across four proofs. It supplies neither
recursive aggregation nor a proof that a service enforced the result.
Classifiers in this comparison score the prompt. They do not consume
TinyLlama activations. The [HZ21 readout](ZKPROBE.md) does.

## Recorded Circle acceptance

The [old composition](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/docs/COMPOSED-DEMO.md)
used a different LLM verifier by default. Keep its benchmark and proof
identities separate.
