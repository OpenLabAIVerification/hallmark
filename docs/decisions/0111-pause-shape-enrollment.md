# 0111. Enroll the instruction's actual SASH shapes before proving

2026-12-12 · [#198](https://github.com/ai-verification-observatory/hallmark/issues/198)
and [#205](https://github.com/ai-verification-observatory/hallmark/issues/205).
Amends the shape assumption in [0109](0109-training-pause-example.md)
and the preflight of [0110](0110-pause-controls.md).

## Failed assumption

A 25-token prompt and eight-token answer have the same sequence lengths
as the France request. Those lengths alone do not fix the SASH circuit.
The [first attempt](../../research/evidence/sash-pause-refusal-2026-12-12.json)
passed both smoke proofs but stopped at `model-roots` on layer 4. The
instruction needs 13 bits for the attention remainder there. The France
plan supplies 12. The Mac and Linux workers agreed on all 1,893 compared
files, including the layer 11 output. The [new plan](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/research/probes/sash/pause-plan.txt)
increases nine bounds relative to the [France plan](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/research/probes/sash/response-plan.txt).

| Parameter | Zero-based layers | Bits before | Bits after |
|---|---|---:|---:|
| Lookup table | 2 | 24 | 25 |
| Lookup table | 17, 19 | 21 | 22 |
| Attention remainder | 4, 6 | 12 | 13 |
| Attention remainder | 10, 11, 15, 16 | 13 | 14 |

No complete response proof was produced. The first caller, its replay
refusal and the provisional probe pins at `0c7cacf` cannot authorize a
different shape.

## New acceptance rule

Keep the exact text, prompt and answer token IDs, public checkpoint,
quantization, attention calibration, SASH revision, proof parameters and
verifier code. Leave the original case, plan and enrollments intact.
Derive **separate** shape inputs on the caller's Mac from its own complete
witness. Limit implementation changes to this fixture, enrollment and
staging, caller scripts, tests and documentation.

Use the unmodified pinned `zk-prover model-roots` with an empty shape
cache. Reproduce the original roots and the instruction's rejection
first. Allow only the minimum additional bits required at each layer for
the public integer lookup keys and attention remainders. No changes to
range checks, rounding, overflow refusal, query count, blowup or proof
verification. Require agreement on the model parameters with the
independently checked weight files. Verify the key of each shape against
its serialized parameters and calibration. Reject any discrepancy.

Freeze the caller's new roots, program parameters and training pins before
a new cluster attempt. Use new signatures and a fresh challenge. Verify
on the Mac against the new enrollment and repeat the cross-case refusal.
Require all [0110](0110-pause-controls.md) checks under this new identity.
No reuse of any prior proof verdict, policy authorization or quality
measurement. This measures opened arithmetic on one more example.

The failed job used 1,241 seconds. Allow a new experiment on one existing
H100 with 24 CPUs and 192 GiB for at most 4,200 seconds after the local
checks. Cumulative use before this experiment is 10,578 of 21,600 seconds.
The additional cost ceiling remains USD 0. No automatic retries.

## Independent enrollment on the Mac

The [numeric record](../../research/evidence/sash-pause-shapes-2026-12-13.json)
includes two failed attempts to link the CPU tool. The stock CLI references
device entry points even when only computing roots. On Apple Silicon the
[link file](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/research/probes/sash/shape_cpu_only.S) supplies 27 traps.
Every entry terminates the process. This tool runs only on the caller's
side to derive parameters. Neither proof generator nor the native verifier
uses the link file.

For reproduction, use the public source archive pinned in
[the original case](https://github.com/ai-verification-observatory/hallmark/blob/03de0ea856408f632b91e6a4f957d9879ffee157/research/probes/sash/response-case.json), checked
before extraction. Set `ROOT` to the checkout, `SRC` to the fresh SASH tree
and `NATIVE` to the independent instruction witness directory from
[0109](0109-training-pause-example.md). Use absolute paths. Start with
a fresh, empty `OUT` directory and the pinned Rust dependencies in cache.

```sh
P="$ROOT/research/probes/sash"
cc -c "$P/shape_cpu_only.S" -o "$OUT/shape_cpu_only.o"
ar rcs "$OUT/libstwo_cuda.a" "$OUT/shape_cpu_only.o"
export ZK_SOURCE_COMMIT=eb95bfa887299d1637550228d42086c27cbb2b3b
export ZK_SOURCE_DIRTY=false RAYON_NUM_THREADS=4
(cd "$SRC" && RUSTFLAGS="-L native=$OUT" cargo +nightly-2025-07-14 build \
  --offline --locked --release -j 4 -p zk-prover)
CLI="$SRC/target/release/zk-prover"
FLAGS=$(jq -r '.shared_flags | join(" ")' "$P/response-case.json")
python3 "$P/pause_shape.py" --plan "$NATIVE" > "$OUT/plan.txt"
cmp "$OUT/plan.txt" "$P/pause-plan.txt"
(cd "$NATIVE" && "$CLI" model-roots --plan "$OUT/plan.txt" --pins "$FLAGS" \
  --out "$OUT/roots.json" --shape-cache "$OUT/cache")
python3 "$P/pause_shape.py" --profile "$OUT/roots.json" "$OUT/cache" > "$OUT/shapes.json"
cmp "$OUT/shapes.json" "$P/pause-shapes.json"
mkdir "$OUT/params"
python3 - "$OUT" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
shapes = json.loads((out / "shapes.json").read_bytes())
for name in [f"B0L{i}" for i in range(22)] + ["head"]:
    params = {"params": shapes[name]["params"]}
    (out / "params" / f"{name}.fixed.json").write_text(json.dumps(params))
PY
(cd "$NATIVE" && "$CLI" model-roots --plan "$OUT/plan.txt" --pins "$FLAGS" \
  --out "$OUT/weights.json" --shape-cache "$OUT/second" \
  --weights-only --params-dir "$OUT/params")
jq -se 'all(.[1][]; .weights_only == true) and
  (map(map(del(.source, .weights_only))) | .[0] == .[1])' \
  "$OUT/roots.json" "$OUT/weights.json"
```

With the original witness, the plan generator must reproduce
`response-plan.txt` byte for byte. The original CLI must reproduce all 23
original rows. With the new witness, only the nine one-bit increases
listed above are necessary. Twelve segment records differ. Nine have
different shape keys and preprocessed roots and three differ only in
the master table width. All 23 model hashes and model roots match the
original and weights-only computations. The caller pins the whole new
case, the plan, and the public parameters for kernel generation before
signing. None comes from the new prover's output.

The three software fits reproduced the original coefficients and
thresholds 3, 70 and 378 at widths 32, 256 and 2,048 respectively.
Each training plan, result and manifest now binds the new identity.
These are preflight results only.

## Paired proving on the new enrollment

The [paired run](../../research/evidence/sash-pause-pair-2026-12-13.json)
at `5566993` used the new plan. All 23 roots agreed with the caller.
The SHA-256 digests and byte lengths of all 1,889 regenerated witness
arrays and four ID or calibration files matched the Mac and the earlier
failed preparation. The comparison excludes the changed plan and the
23 witness manifests.

Both Linux CPU checks accepted the full chain. SIMD and CUDA produced
identical inventories for the 69 files. Every one of the 23 serialized
proofs differed from its France counterpart. The CUDA build generated
77 constraint kernels and recorded no CPU fallback calls. Complete
segment commands took 679.58 s with SIMD and 136.54 s with CUDA.
The [separate caller check](0110-pause-controls.md#results) verified
the proof bytes, both signatures and the enrolled schedule.
