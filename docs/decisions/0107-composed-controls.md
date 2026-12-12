# 0107. Verify a roster of controls over one public response

2026-12-12 · [#205](https://github.com/ai-verification-observatory/hallmark/issues/205) · Research experiment under [0095](0095-ai-rd-verification-threat-model.md). No policy adoption.

## Gate before measurement

The baseline is the public France case, previously composed with three prompt-only classifiers. Hypothesis. A caller can verify the pre-enrolled mandatory token policy, both sides of one SASH residual edge, a signed-integer readout of that edge and both response-aware decisions on one request. A second profile additionally requires the dense HP21 inference and its fixed readout on the same tokens. No change to the original proofs or their verifiers. Limit changes to the composition contract, drivers, tests, make targets and records.

Require complete fresh proof-only verification, one ordered roster, one caller challenge, exact input, output and enrollment equality and all mutation suites. Fail on any unverified or missing control, unknown extra, changed role, stale policy, changed proof input, swapped enrollment or mismatched edge. A valid block must still pass integrity. The public case has no tool calls, so reject any attached calls in this profile. Test calls separately with 0105. No recursive aggregation, hardware, secrecy, accuracy, live gating or timing claim.

## Caller and binding

Before accepting proofs the caller fixes a trusted checkout, the case and verifier identity, prompt signing key, signed policy digest, probe manifest, compact and encoder digests, and an explicit HP21 profile digest or null. Use named required fields in a versioned policy. Model identity, audience, fresh 32-byte nonce, interaction ID and that policy digest go in RequestExpectation. The signed schedule sets the lifetime for the whole run. Revalidate it at admission and immediately before the final verdict. A fresh ephemeral caller key tests the signature workflow. The policy demands the six existing template tokens and the newline at absolute position 17. It says nothing about a training pause or compliance.

Use B from 0105 over the salted opening, roles and expectation as the SASH companion's public context. Derive each classifier tag from that same B and its own enrolled identity. Take the residual root only from agreement of fresh SASH verifier results at the enrolled directed edge. Require both the probe manifest and the companion's public root. Check the prompt and complete response against the caller's text and token pins including EOS. For HP21 compare the entire enrolled token window and positions and verify the corresponding equation and reply. The small kit remains a separate control test. SASH and HP21 are different numerical models. Never substitute one root, score or model identity for the other.

Only the in-process verifier joins fresh successful native results. It never imports verdict files from supplied directories. Verify the complete ordered set and combine with logical AND. A zero is a valid verdict. Reuse of a deterministic inference proof over the exact same public input is allowed. Only the companion and classifiers prove over B. A new challenge invalidates their proofs. No proof dates the original inference, consumes a nonce across restarts or shows which requests were served.

## Measurement

Measure a cold local run and the positive path by stage. Keep preparation, fit, negative controls and redundant verification separate from the sum for one verification of each fact. Report serialized native proof bytes without witnesses or setup. Keep measured input extraction and proof generation separate. Where the source only reports a joint operation, label it. Preserve per-worker RSS, GPU samples and timer boundaries. Never sum worker peaks into an inferred service peak. Leave unavailable fields missing. Use retained inputs only under caller pins with new verification. The local targets submit no jobs.

## Optional fresh SASH measurement

Avoid combining old proving and new verification as if timed together. Reproduce the pinned 23-segment case on one existing H100 with CUDA 13.2 Update 2. Compare SIMD and generated CUDA constraint kernels on identical locally regenerated witnesses. This is a separate build identity. The 12.x container recipes and H200 worker remain unchanged. Adapt only scratch paths and device selection in the staged scripts. Fail on digest drift in the original inputs, an arithmetic or root mismatch, fallback, missing segments, unequal SIMD and CUDA proofs or a failed fresh Mac verification. Preserve both the small aligned check and the original worker gates. No model or witness upload. An optional caller cache supplies only the public reference archive. Use one allocation up to 24 CPUs, 192 GiB, 7,200 seconds, one CPU/CUDA comparison and no automatic retries under the campaign limit. No paid job or TEE.

### Cross-platform preparation amendment

The first H100 host stopped after 1,098 allocated seconds, before proving.
The x86-64 CPU's independently fitted attention ranges failed the enrolled
SHA-256 check. The failing file stayed in temporary storage. The differing
coordinates and numeric cause are unknown. This is a failed attempt at
recalibration, even if a subsequent proof with supplied ranges succeeds.

For the next job, separate fitting from quantized inference. Use only the
numeric ranges the Mac regenerated from the eight public calibration texts.
Both staging and witness generation require the original case digest
`000b9347aac7889340f952b15457f6a7357001ce432add95e0ba920f6d3e04fc`.
Keep the default Mac fitting path. Compare the node's regenerated integer
arrays with the Mac before committing to a new full build. Do not copy
witnesses or weights between hosts. Keep all proof roster, verifier and
arithmetic checks above. Charge the failed preparation and short comparison
against the same allocation limit. Report preparation with supplied
calibration separately from calibration itself.

[The short comparison](../../research/evidence/sash-preparation-2026-12-12.json)
passed. All 1,889 witness array files matched by SHA-256 across the two
machines. This checks software reproduction with enrolled numeric ranges.
Manifests were excluded from this file comparison. Full proving and fresh
caller verification are separate gates.

### Packaging correction

The [second job](../../research/evidence/sash-packaging-2026-12-12.json)
stopped after 1,217 allocated seconds. Both builds and the witness succeeded,
then exclusive creation of the final kernel report failed because the
generator had used the same filename. No response proof was produced.
Preserve the original generation report separately before binding both
executables. A regression test reproduces this handoff. The local packaging
check unpacked and rehashed all 1,917 members. All 1,889 arrays and five
other inputs matched the job. The 23 witness manifests differed. Keep the
same arithmetic, case and verifier checks on the next fresh build.

## Results

[Fresh SASH proving](../../research/evidence/sash-controls-2026-12-12.json)
reproduced every enrolled file on both backends. All three
[Mac runs](../../research/evidence/controls-2026-12-12.json) accepted the
honest roster and rejected every required change. The retained SASH run
without HP21 rejected 110. Both HP21 runs rejected 140 each, including
cross-request proofs, stripped tokens, changed residual bindings and
swapped or missing controls. The HP21 pilot initially failed because its
verifier requires subprocesses. The new verifier-specific scope permits
fork within the network-denied process group. The pilot has no bearing
on proof acceptance.

The fresh-grid result was integrity true, six allow bits and release true.
[Measured costs](../PERFORMANCE.md#verifying-all-controls-on-one-request)
include 892,353,100 proof bytes and 11.9246 s of positive
checks. The public case has no tool calls. The classifier-only sample
contains [three proved tool calls](0108-screening-results.md).
No private-input, serving-path, timing or hardware assurance follows.
