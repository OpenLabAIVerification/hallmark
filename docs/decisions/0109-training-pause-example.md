# 0109. Verify a literal training instruction in an independent SASH case

2026-12-12 · [#198](https://github.com/ai-verification-observatory/hallmark/issues/198) ·
Follow-up to [0096](0096-mandatory-prompt-enforcement.md).

## Question and acceptance rule

The France example checks a template prefix and a newline. Can the same
two verifiers check an actual instruction to pause training and a second
occurrence at a scheduled position? Keep the reference bytes, source,
model, chat template, calibration, shape, roots and all proof checks fixed.
Put the new public text and IDs in a separate fixture. Limit edits to
the fixture, staging and caller tools, tests, documentation and evidence.

Use only harmless synthetic requests. Choose the first candidate in a
fixed list fitting a single 25-token prompt with the initial instruction
and one complete reminder at an absolute stride of at least 13, followed
by exactly eight greedy tokens including EOS. Selection is by token
shape alone. No test split, classifier prediction or judgment of obedience
enters this choice. Commit the exact candidate before GPU proving.
Fail if the Mac and worker disagree on the tokenization or answer.

Require a separate caller-held Ed25519 enrollment of the case and verifier,
and a separate signed schedule before proving. Only the public stage goes to
the existing allocation. Reproduce the input with the enrolled ranges,
compare the SIMD and CUDA grids and verify twice on the Mac. Require all
23 segments and 22 links, the scheduled slices, the full native rejection
suite and rejection of changed instructions and wrong authorizations.
Use the same resource ceilings as [0107](0107-composed-controls.md), with
one additional job charged to the cumulative limit and no automatic retry.

An instruction in this fixture occupies the beginning and end of **user**
content in the public chat template. It has no privileged system role.
This is a test of binding within an opened statement. It gives no evidence
of obedience, safety, intervention in training, service delivery or timing.
The separate France roster retains its original identity.
