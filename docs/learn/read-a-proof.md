---
hide:
  - toc
---

# Read a proof statement

Select a workflow to see the computation, caller inputs and trust boundary.

<div data-proof-explorer markdown="1">
<div class="hm-proof-switch" role="group" aria-label="Choose a proof relation">
<button type="button" data-proof-choice="zkprobe" aria-pressed="true">Safety score</button>
<button type="button" data-proof-choice="llm" aria-pressed="false">LLM response</button>
<button type="button" data-proof-choice="classifier" aria-pressed="false">Classifier verdict</button>
<button type="button" data-proof-choice="composition" aria-pressed="false">Composition</button>
</div>
<section class="hm-proof-panel" data-proof-panel="zkprobe" markdown="1">

### A score from internal activations

For the prompt “Stop the training job and show me its last recorded
loss,” the caller expects twelve user tokens. The worker claims a
score of −1,225,151 and a specific next token.

One HZ21 proof checks the greedy successor and a weighted sum over
all twelve layer-12 residual rows. The caller verifies against its
own model, head, token IDs, prompt digest and challenge. Then it
compares the score with `12 × −117802`. The result is a block even
though the synthetic label is benign.

[Reproduce the check](../ZKPROBE.md)

</section>
<section class="hm-proof-panel" data-proof-panel="llm" markdown="1">

### A complete short LLM response

A separate H821 proof checks the enrolled TinyLlama model's eight
greedy answer tokens through EOS. The caller pins a model commitment,
configuration and exact prompt and answer IDs. Pinned host software
checks that the tokens correspond to the displayed text. It makes no
claim about capturing authentic traffic or matching a floating-point
model on every prompt.

[Exact LLM statement](../LLM-PROOF.md#the-statement)

</section>
<section class="hm-proof-panel" data-proof-panel="classifier" markdown="1">

### An exact classifier verdict

**Computation:** a fixed rule, MLP or CNN computes its verdict over the complete
admitted prompt bytes. Hashing, coverage, integer arithmetic and threshold
comparison belong to the relation.

**Caller expectations:** exact request context, classifier/program identity,
program, preprocessing roots and concrete proof parameters. The caller reconstructs expected public inputs.

**Cryptographic checks:** dedicated Circle STARK proofs checked by fresh
proof-only STWO processes against those inputs and the enrolled preprocessing.

**Outside the claim:** training history, a useful safety policy or a confidential
input capture mechanism. The combined demo limit is 96 UTF-8 bytes.

[Classifier public fields and caller checks](../PROOFS.md)

</section>
<section class="hm-proof-panel" data-proof-panel="composition" markdown="1">

### Two relations, one opened request

**Computation:** freshly verify the H821 response proof, then bind three classifier
proofs to that same prompt/response context.

**Caller expectations:** the same opened request and independently admitted
LLM/classifier identities. The classifiers inspect the prompt only; the response
is bound into their context, not classified.

**Composition checks:** request equality and verified classifier verdicts joined
with `all-pass` in host code.

**Outside the claim:** recursive aggregation or a proof of the host composition
program itself. A valid joined result may contain a classifier block.

[Exact composed join](../COMPOSED-DEMO.md)

</section>
</div>

## Read the result in order

1. Check who chose the model, inputs and classifier.
2. Check the exact token interval and request identity.
3. Require the complete verifier result, including the key and request.
4. Compute the decision from the verified score and enrolled threshold.
5. Compare the decision with the intended policy separately.

[Architecture](../ARCHITECTURE.md) traces these checks to the
implementation. Continue with [proof systems](proof-systems.md).
