# FlashProve HZ21 changes

Hallmark's [hz21.patch](hz21.patch) modifies the
[pinned FlashProve sources](../source.json) after the
[dense patches](../tinyllama/patches.json). It is distributed under
the [Apache License 2.0](../tinyllama/LICENSE.upstream). See the
[upstream notices](../tinyllama/NOTICE.upstream).

FlashProve © 2026 Anthropic PBC.
This product includes software developed at Anthropic PBC.

Hallmark's changes on 2026-12-13 are specific to the HZ21 research
profile. The modified files and additions are listed below.

| Path in FlashProve | Hallmark modification |
| --- | --- |
| `blocks/frame/check.h` | Validate and absorb the HZ21 statement in the request transcript |
| `blocks/frame/hz21.h` | New canonical statement, field bounds and public projection parameters |
| `blocks/frame/version.h` | Assign a distinct format identifier |
| `prover/prover/layer_setup.cuh` | Allocate and register the readout columns |
| `prover/prover/layer_prove.cuh` | Materialize public coefficients on the selected rows |
| `prover/prover/layer_walk.cuh` | Prove the selected block reads in the linear check |
| `verifier/src/vf_layers_plan.inc` | Bind the supported shape and plan the extra check |
| `verifier/src/vf_layers_check.inc` | Reconstruct the coefficients and check the claimed dot product |

The [training rows](train.tsv) and [example prompts](examples.json)
are original MIT-licensed synthetic research fixtures. The 2,048
signed integers and threshold in [head.json](head.json) are the public
parameters of the probe. No checkpoint, tokenizer or calibration text
is included. [Protocol](protocol.json) and [decision 0112](../../../../docs/decisions/0112-flashprove-zkprobe.md)
record approval, input scope and limitations.
