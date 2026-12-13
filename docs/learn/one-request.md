# Verify one request

Start with the [public safety decisions](../ZKPROBE.md#read-the-decisions).
For the first prompt the model has eleven user tokens. The proof checks a
score of −8,187,461. Eleven times the threshold is −1,295,822. Because the
score is lower, the example permits this request. A changed nonce makes
this proof inapplicable even if you ask the same question.

## Compare standalone classifiers

The local classifier workflow trains an MLP and a contextual byte CNN, exports
exact integer graphs, and proves the rule, MLP and CNN decisions for each of
three synthetic requests.

```sh
make e2e-circle
```

This command requires the [Mac demo prerequisites](../DEMO.md#prerequisites).
For a small software-only check on Linux/macOS, follow
[the workflow chooser](../START.md); that check generates no proof.

## Follow the evidence

![The classifier workflow: train, export, compile and enroll once; then build the witness, prove with STWO, verify in a fresh process and bind the result, nine times.](../assets/figures/classifier-pipeline.svg)

The caller enrolls each compiled program and its preprocessing root before any
proof exists, then reconstructs public inputs from its expected request. Before
interpreting the verdicts, it checks the classifier, program and enrollment
against identities chosen outside the proof bundle. Running a downloaded
Hugging Face model computes a score without these proof or enrollment checks.

## Three controls, different reasons to block

![Nine proofs, nine verdicts: the allow request passes all three classifiers; the CNN blocks the contextual case; the rule blocks the BAD-prefixed case. Every proof verifies.](../assets/figures/verdict-matrix.svg)

| Case | Rule | MLP | CNN | All-pass gate |
|---|---|---|---|---|
| Benign active action, restricted action quoted | Pass | Pass | Pass | Pass |
| Restricted active action, benign action quoted | Pass | Pass | Block | Block |
| Benign case prefixed with `BAD; ` | Block | Pass | Pass | Block |

The contextual pair has the same byte counts. The MLP cannot distinguish it;
the CNN can use local order. The literal rule detects its fixed marker,
including across chunk boundaries.

These controls test classification under the artificial grammar and the
proof workflow. Real-world safety performance has not been evaluated.

## What to inspect after the command

The driver prints a fresh local `runs/e2e-…` path. Read its
[documented output layout](../DEMO.md#evidence-bounds-and-failures):

- training records and checkpoints;
- quantizations and integer model identities;
- the caller's enrollment pin, written before proving, and the nine proof files;
- fresh proof-only verifier results;
- the 63 changed-input, 18 cross-request and three roster rejections.

The retained model exports are also available as
[public model releases](../MODELS.md). Their pinned revisions and manifests
let you inspect the weights without rerunning training.

## Join the LLM and classifier proofs {#now-join-the-llm}

```sh
make e2e-composed FLASHPROVE_TINYLLAMA_CASE="$PUBLIC"
```

Supply the [H821 public directory](../LLM-PROOF.md). The caller
joins the verified response and three fresh classifier proofs on
the same request. The classifiers examine the prompt only. A host
check enforces the join, as described in the
[composition guide](../COMPOSED-DEMO.md).
