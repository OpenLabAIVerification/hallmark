#!/bin/bash
# Existing Slurm allocation. Do not copy model, witness or executable files back.
set -euo pipefail
umask 077
stage=$PWD
out=$stage/results/${SLURM_JOB_ID:?Slurm allocation required}
mkdir -p results
mkdir "$out"
p=$stage/research/probes/sash
job=$(mktemp -d /tmp/sash.XXXXXXXX)
cd "$job"
export HOME=$job/home TMPDIR=$job/tmp RAYON_NUM_THREADS=4 CARGO_BUILD_JOBS=4
mkdir "$HOME" "$TMPDIR"
finish() {
  rc=$?
  set +e
  for f in kernel-generation.json kernel-build.json protocol.json inventory.json native/generation.json; do
    if [[ -f $f ]]; then cp "$f" "$out/${f##*/}"; fi
  done
  if [[ -f native/commands.json ]]; then cp native/commands.json "$out/witness-commands.json"; fi
  if [[ -d output ]]; then
    find output -maxdepth 1 -type f ! -name 'simd-0-proofs.tar.gz' -exec cp {} "$out/" \;
  fi
  echo "status=$rc seconds=$SECONDS" | tee "$out/run.status"
}
trap finish EXIT
nvidia-smi --query-gpu=name,driver_version,compute_cap,memory.total --format=csv | tee "$out/host"
grep -q 'H100.*9.0,' "$out/host"
cp "$stage"/{benchmark.py,generate.py,kernel-params.tar.gz,kernel-params-inventory.json} .
cp "$p"/{check_response.py,response-case.json,kernel-guard.patch} .
cp "$p/prove_response.py" relation.py
python3 -I "$p/slurm/inputs.py" source | tee "$out/source-revision"
SOURCE_COMMIT=$(cat "$out/source-revision")
export SOURCE_COMMIT

# Use a private, hash-locked user toolkit. No system package changes.
python3 -I -m pip --isolated install --disable-pip-version-check --no-cache-dir --quiet \
  --target "$job/tools" --require-hashes --no-deps --only-binary=:all: \
  -r "$p/../flashprove/slurm/cuda13-linux.lock" -r "$p/slurm/tools.lock"
export CUDA_PATH=$job/tools/nvidia/cu13
export PATH="$CUDA_PATH/bin:$job/tools/cmake/data/bin:$job/tools/bin:$HOME/.cargo/bin:$PATH"
lib=$CUDA_PATH/lib
ln -s lib "$CUDA_PATH/lib64"
ln -s libcudart.so.13 "$lib/libcudart.so"
ln -s libcurand.so.10 "$lib/libcurand.so"
export LIBRARY_PATH=$lib LD_LIBRARY_PATH=$lib CUDACXX=$CUDA_PATH/bin/nvcc CUDAHOSTCXX=/usr/bin/g++
curl -qfsSL --proto '=https' --max-time 120 \
  https://static.rust-lang.org/rustup/archive/1.29.1/x86_64-unknown-linux-gnu/rustup-init -o rustup-init
echo 'dda7234360b7f578ca8b0ddcb80145646fa61a67c1720a5abc7051b35c9fcb71  rustup-init' | sha256sum -c -
chmod 700 rustup-init
./rustup-init -y --profile minimal --default-toolchain nightly-2025-07-14 --no-modify-path
{ nvcc --version; cmake --version; rustc --version; cargo --version; g++ --version; uv --version; } | tee "$out/versions"
grep -q 'V13.2.86' "$out/versions"
echo 'set(CMAKE_CUDA_ARCHITECTURES "90")' > "$job/arch.cmake"
export CMAKE_TOOLCHAIN_FILE=$job/arch.cmake
(
  cd source
  /usr/bin/time -v -o "$out/simd-build.time" cargo build --release --locked -j 4
  cp target/release/zk-prover "$job/zk-prover-simd"
)
./zk-prover-simd compose --round away --variants intsplit6 --table-bits 16 --s 32 --ctx 128 \
  --hd 32 --head-groups 2,2 --nin 128 --nout 128 --residual-stream-a 32 --kmax 16 \
  --synth-residual-stream --diagonal-block --ser-dir aligned-proof --ser-tag B4L0 > aligned.json
python3 -B -c 'import json,benchmark; benchmark.smoke_checked(json.load(open("aligned.json")),json.load(open("response-case.json")),"simd")'
python3 -I generate.py
(
  cd source
  /usr/bin/time -v -o "$out/cuda-build.time" cargo build --release --locked -j 4 -p zk-prover \
    --features cuda --target-dir "$job/cuda-target"
  cp "$job/cuda-target/release/zk-prover" "$job/zk-prover-cuda"
)
git -C source apply "$p/exact-gemm.patch"
echo '6394a60edc84ad2d3c82e4c10da517dbf411a911a564ab6f0beb66b3b0576afc  source/harness/uv.lock' | sha256sum -c -
UV_PROJECT_ENVIRONMENT=$job/venv uv sync --locked --no-install-project --project source/harness --python 3.12.12
python3 -I "$p/slurm/inputs.py" model
(
  export PYTHONPATH=$job/source HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
  export ZK_THREADS=4 ZK_DEVICE=cpu ZK_MODEL=$job/model OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
  venv/bin/python "$p/check_exact_gemm.py"
  /usr/bin/time -v -o "$out/witness.time" venv/bin/python "$p/prepare_native.py" model native \
    response-case.json "$stage/attn-ranges.json"
)
python3 -I "$p/slurm/inputs.py" job
python3 -B benchmark.py --root "$job" --work "$job/compare"
