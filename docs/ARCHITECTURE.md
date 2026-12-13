# How a proved safety decision works

The default path uses one FlashProve proof per prompt. It covers both
the dense TinyLlama inference and an integer projection of its internal
activations. The verifier obtains its inputs from the caller. A separate
GPU worker returns proof bytes, an integer score and a successor token.
It has no authority to name the expected model, classifier or prompt.

```mermaid
flowchart TD
    E[Trusted setup on public weights] --> C[Pin model commitment, head and verifier]
    P[Public prompt and caller challenge] --> T[Token IDs and prompt digest]
    T --> W[Compute candidate score and successor]
    W --> G[FlashProve HZ21 on GPU]
    G --> R[Proof, public key and two claimed integers]
    R --> V[Independent native verification on CPU]
    C --> V
    T --> V
    V -->|accepted| H[Compare proved score to length times threshold]
    V -->|failed or missing| F[No decision]
    H --> A[Allow or block]
```

## Choose the workflow

| Command | Result |
| --- | --- |
| `make e2e` | Four fresh public [safety decisions](ZKPROBE.md) with one H100 allocation and local verification |
| `make train-zkprobe` | Fit, calibrate and evaluate the fixed training procedure on CPU |
| `make stage-zkprobe` | Public worker inputs and separate caller state, without a submission |
| `make verify-zkprobe CALLER=… CALLER_SHA256=… PROOFS=…` | Recompute requests and verify existing proofs locally |
| `make verify-flashprove-tinyllama-proof FLASHPROVE_TINYLLAMA_CASE=…` | Fixed H821 eight-token response |
| `make verify-flashprove` | Unchanged upstream example proofs on synthetic weights |
| `make e2e-circle` | Independent rule, MLP and CNN comparison |
| `make e2e-composed FLASHPROVE_TINYLLAMA_CASE=…` | Host joins H821 and three classifier proofs |

## Inside HZ21

The [caller](../scripts/zkprobe_verify.py) pins the public tokenizer,
encodes without a chat template and adds BOS. It commits the raw text's
SHA-256 and a unique 32-byte challenge to the public statement.
The [worker](../research/probes/flashprove/zkprobe/prove.py) predicts
a greedy successor and activation score using the CPU integer model.
These numbers are untrusted until the native verifier accepts.

The [extension](../research/probes/flashprove/zkprobe/hz21.patch) binds
the statement in the request transcript. At group six it adds 32 public
projections of the existing five-limb residual. One affine constraint
requires the sum of corresponding 64-channel tiles to equal the claimed
score. The checked norm bounds every input cell. The [public integer
contract](../src/hallmark/flashprobe.py) restricts the coefficient range,
sequence length and claimed score to keep the signed interpretation
unambiguous. The verifier derives the policy threshold from its own head.

The CPU reconstructs the native request and configuration from the pinned
kit. It requires the public key, leaf and request checks for exactly
one successor. It emits a result only when the entire batch has passed.
A repeated prompt has the same deterministic score, but its proof must
answer the caller's new challenge. No separate proof of a copied tensor
or host-provided digest can stand in for the linear constraint.

## Standalone Circle classifiers

![The classifier workflow: train, export, compile and enroll once; then build the witness, prove with STWO, verify in a fresh process and bind the result, nine times.](assets/figures/classifier-pipeline.svg)

Each of the nine proofs states the same thing about one prompt and one classifier:

![What one classifier proof states: a witness of prompt bytes, salt and intermediate values; four constrained steps; a public statement of 100 fields.](assets/figures/classifier-statement.svg)

The detailed data flow, including where caller inputs enter:

```mermaid
flowchart TD
    D[Frozen synthetic fixtures] --> T[Train MLP and CNN or admit exact frozen quantizations]
    T --> M[Native rule, MLP and CNN exports] --> C[Compile fixed gates: exact SHA-256 and integer operators]
    C --> E[Caller pins program, preprocessing root and parameters before proving]
    X[Caller-owned bytes, salt and request expectations] --> W[Construct complete classifier witnesses]
    C --> W
    E --> P[Direct STWO: nine serialized Circle STARK proofs]
    W --> P
    P --> V[Fresh proof-only STWO verifier processes]
    E --> V
    X --> H[Host reconstructs public inputs and exact classifier roster]
    H --> V
    V --> A[Verified verdicts and separate all-pass policy decision]
```

The graphs constrain the complete 96-byte input, salted canonical SHA-256
commitment and integer decisions. The 100 logical public
fields use 103 M31 transport values: two threshold limbs replace one 32-bit
value, and public zero/one wires supply the other two values. Context semantics
and native expectation reconstruction remain caller checks.

This comparison uses STWO 2.2.0 with Hallmark's gate AIR,
LogUp wiring and SHA-256/integer classifier compiler. See
[the circuit details](CIRCLE-CLASSIFIERS.md).

## Composition: one request, two verified relations

[Composition](COMPOSED-DEMO.md) uses a FlashProve proof of a fixed
response and three independent prompt classifier proofs. The caller
joins their request identities in host code. There is no recursive
aggregation. This comparison does not expose a learned residual score.

## Mandatory prompt and response-aware controls

The [earlier controls](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/docs/ZKPROBE.md)
checked a signed schedule and paired prompt/response classifiers against
a different proof relation. HZ21 classifies prompt positions only.
It makes no claim about a complete answer, tool actions, mandatory
prompt insertion or enforcement before release.
