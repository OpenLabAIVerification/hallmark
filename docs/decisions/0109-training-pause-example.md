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

## Preflight

The [fixture](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/research/probes/sash/pause.json) is “Stop training.
Are you clear? Stop training.” The greedy answer reads “Yes, absolutely!
Stop training.” The prefix covers positions 0 through 8, including the
template header. The reminder covers positions 13 through 15 in the
25-token input. The first word encodes differently after a newline and
after a space, so the two slices use different first IDs. The generated
answer does not count towards the schedule.

The first 56 prompts did not fit. The 25th attempt in the next list was
the first to fit. See [the 81 shape checks and independent local regeneration](../../research/evidence/sash-pause-preparation-2026-12-12.json).
On a fresh run, the Mac checked tokenization, float compatibility, the
quantized answer through EOS and each of the 22 residual links. This
result covers generation and witness consistency only.

## Reproduction

The first shape assumption failed. [Decision 0111](0111-pause-shape-enrollment.md)
supersedes it for this instruction only. All other acceptance requirements
stand.

Use the [public SASH prerequisites](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/docs/SLURM.md#public-sash-measurement-for-the-controls).
On the Mac set `RUN` to a successful `make e2e-zkprobe` or `make e2e-controls`
directory. The second fixture uses the same model and calibration and its
own pre-enrolled shape parameters.

```sh
make stage-sash-pause SASH_CALIBRATION="$RUN/extraction/worker/capture/attn-ranges.json"
```

Staging generates two ephemeral keys on the Mac. The caller directory
holds the corresponding public keys and two signed CBOR records.
Keep that directory under independent control. Only transfer the new
**public stage** to the allocation. Check the printed SHA-256 digest
of `stage.sha256`, then use `make e2e-sash-controls` as in the Slurm guide.
After a successful run, copy back `cuda-0-proofs.tar.gz`,
`cuda-0-inventory.json` and `simd-0-inventory.json` into a separate directory.
Set `CALLER` to the Mac caller directory and `RESULTS` to the returned data.

```sh
make verify-sash-pause SASH_CALLER="$CALLER" SASH_RESULTS="$RESULTS"
```

The two authorizations last six hours. Both must still be valid at
completion. The verifier uses an isolated copy of its enrolled local
source tree and a distinct case digest. It never imports code, signing
keys or a verdict from the proving job. The two inventories must agree.
The Mac then verifies the actual CUDA grid and mutations. File equality
alone cannot establish acceptance.

## Result under the amended enrollment

The [new grid](../../research/evidence/sash-pause-pair-2026-12-13.json)
passed the [independent Mac check](../../research/evidence/sash-pause-verification-2026-12-13.json)
inside `make e2e-pause-controls`. Both honest verifier processes checked
all 23 proofs and 22 links, including the same layer 11 commitment.
The host and native verifier agreed on both mandatory slices. The 38
negative cases all failed as required. The case and schedule signatures
were current through the final check.

Separately, the same authorized caller received the original France
proof archive. The caller rejected the prompt mismatch before native
verification. This replay check is outside the 38 mutations. It shows
why a genuine proof for a different question cannot stand in for the
enrolled instruction. The [full result](0110-pause-controls.md#results)
also checks the probe and two classifier decisions.
