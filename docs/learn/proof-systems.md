# A proof inside inference and a standalone classifier

## The current division

| | Activation classifier | Standalone classifier |
| --- | --- | --- |
| Program | FlashProve HZ21 | STWO 2.2.0 Circle STARK |
| Inputs to the head | 2,048 internal coordinates per prompt position | Prompt bytes |
| Computation | TinyLlama and an integer dot product | A rule, byte MLP or contextual byte CNN |
| What the caller checks | Model ID, layer, head, prompt, challenge and exact score | Program, preprocessing root, input commitment, context and verdict |
| How many proofs | One per prompt including the inference | One per classifier and request |

## Why the internal connection matters

Suppose a provider proves a linear classifier on a vector it chose. The
calculation can be perfectly correct even if the vector came from
another model. HZ21 reads the residual already used at the next
transformer group. The public coefficients select prompt positions and
channels in those reads. A checked affine constraint ties the sum to
the claimed score. A standalone transcript classifier needs a different
connection, between its public input commitment and the caller's bytes.

The [upstream program](../FLASHPROVE.md), [dense response](../LLM-PROOF.md)
and [learned probe](../ZKPROBE.md) have distinct formats and pins.
Do not substitute one verifier for another.

## A fair comparison needs the same claim

Separate weight commitment, model loading, request scoring, proof
generation, verification, transfer and total job time. A GPU proof
of a single predicted token and an activation score is a different
workload from proving a full eight-token response. Compare the
[property and timing boundary](../PERFORMANCE.md) before comparing
two numbers.

## The same-host GPU comparison {#what-the-gpu-result-does-show}

The [archived H200 experiment](../GPU-BENCHMARK.md#generated-constraint-result)
measured acceleration of one earlier implementation on fixed inputs.
It gives no ratio for HZ21. Continue with [one request](one-request.md).
