# A proved TinyLlama response

FlashProve is the LLM prover. Hallmark uses two distinct dense
TinyLlama statements. Choose [HZ21 zkProbe](ZKPROBE.md) to prove a
safety score on a caller's prompt. Choose **H821** to check the fixed
response below. The response experiment has no learned safety head.

| Field | Fixed H821 request |
| --- | --- |
| Prompt | Name the capital of France in one short sentence. |
| Response | The capital of France is Paris. |
| Model | TinyLlama-1.1B-Chat-v1.0, pinned checkpoint and tokenizer |
| Window | 25 prompt IDs, eight greedy answer IDs through EOS, filler to 64 |
| Relation | One exact-match dense FlashProve proof under the H821 integer configuration |

## Run it

Use the [native Slurm workflow](SLURM.md#flashprove-without-a-system-cuda-toolkit)
to prepare `dense-proof/public` on an authorized GPU allocation. Alternatively,
use a retained public directory from that exact experiment. Get the
commitment from [the caller's enrollment](../research/probes/flashprove/tinyllama/enrollment.json)
or perform your own trusted setup. Do not copy a commitment from the party
supplying the proof.

## Verify retained proofs on your Mac

```sh
make verify-flashprove-tinyllama-proof FLASHPROVE_TINYLLAMA_CASE="$PUBLIC"
make verify-flashprove-tinyllama-request
```

The first command checks the proof about the **token IDs**. The second
checks the prompt text, chat template and decoded response with pinned
public tokenizer files. It does not evaluate the model. The commands
need Git, a C++17 compiler and uv 0.9.18. Neither runs a paid job.
`FLASHPROVE_SOURCE_ARCHIVE` can point to an existing, independently
pinned source tarball.

## The statement

The caller checks the public configuration, request and model ID,
rebuilds the enrolled verifier and checks the public key, its leaf and
the request proof. Each answer position must satisfy the integer
model's greedy choice. The [case](../research/probes/flashprove/tinyllama/response-case.json)
and [kit](../research/probes/flashprove/tinyllama/kit.json) identify the
checkpoint, tokenizer, quantization and configuration. The GPU setup
verifies the GGUF digest and checks the model commitment before proving.

The exact claim concerns a quantized program. Matching a floating-point
answer once cannot establish general agreement. Public weights and a
published masking seed preclude a hiding claim. The proof does not show
that a service ran these programs in production, ran on particular
hardware, or showed a user this answer.

## What the caller checks

The [proof driver](../scripts/flashprove_tinyllama_proof.py) requires a
successful result from the patched native verifier and upstream's
checking wrapper. It tests eight alterations of the proof, token file,
request, key, leaf and commitment ID. The unchanged backend must refuse
the dense statement. See [the implementation notes](../research/probes/flashprove/tinyllama/README.md)
and [decision 0094](decisions/0094-flashprove-tinyllama.md).

## Verify a signed parameter enrollment

For [composition](COMPOSED-DEMO.md) the caller may require an Ed25519
authorization of the **current** case and verifier inventory. The
[signing API](../src/hallmark/llm_enrollment.py) binds the case SHA-256,
verifier identity, validity window and signer. Derive the identity
with `flashprove_composed.verifier_identity(flashprove_composed.source_inventory())`.
Supply the public key independently. The [authority checks](../scripts/llm_authority.py)
reject a substituted or expired record. A signature is separate from
the proof. A change to the authorized source inventory requires a new
authorization.

## Measured results

The [dense reproduction](../research/evidence/flashprove-tinyllama-reproduction-2026-12-12.json)
and [historical comparison](PROVER-COMPARISON.md) retain their original
inputs and software identities. For a learned score see the
[separate classifier experiment](ZKPROBE.md). The previous segmented
LLM backend and its signed position checks remain available at the
[archived revision](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/docs/LLM-PROOF.md).
Its proofs and keys are incompatible with FlashProve.
