#!/bin/bash
# Single ordinary-user job. Only public, pinned source files belong in the staging tree.
set -euo pipefail
umask 077
profile=${1:-dense}
[[ $profile == dense || $profile == hp21 || $profile == paired ]] || exit 2
here=$(cd -- "$(dirname -- "$0")" && pwd)
dense=$here/../tinyllama
out=$PWD/results/${SLURM_JOB_ID:?Slurm allocation required}
mkdir -p results
mkdir "$out"
root=$(mktemp -d /tmp/flashprove.XXXXXXXX)
cd "$root"
export HOME=$root/home TMPDIR=$root/tmp OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
mkdir "$HOME" "$TMPDIR"
finish() {
  rc=$?
  set +e
  [[ -z ${monitor:-} ]] || kill "$monitor"
  for work in small-proof dense-proof base-small base-dense; do
    if [[ -d $work ]]; then
      mkdir -p "$out/$work"
      find "$work" -maxdepth 1 -type f -exec cp {} "$out/$work/" \;
    fi
  done
  date -u
  echo "status=$rc seconds=$SECONDS" | tee "$out/run.status"
}
trap finish EXIT
date -u
nvidia-smi --query-gpu=name,driver_version,compute_cap,memory.total --format=csv | tee "$out/host"
grep -qw sha_ni /proc/cpuinfo
grep -q '9.0,' "$out/host"
g++ --version | head -1
python3 -I "$here/prepare.py" source
if [[ $profile == paired ]]; then cp -r src control; fi
if [[ $profile != dense ]]; then python3 -I "$here/prepare.py" patch; fi
cuda=$HOME/cuda-13.2.86
python3 -I -m pip --isolated install --disable-pip-version-check --no-cache-dir --quiet \
  --target "$cuda" --require-hashes --no-deps --only-binary=:all: -r "$here/cuda13-linux.lock"
lib=$cuda/nvidia/cu13/lib
for n in cublasLt cublas cudart; do ln -s "lib$n.so.13" "$lib/lib$n.so"; done
driver=$(/sbin/ldconfig -p | awk '/libcuda\.so\.1 .*x86-64/ {if (!found++) print $NF}')
test -f "$driver"
mkdir -p "$lib/stubs"
ln -s "$driver" "$lib/stubs/libcuda.so"
chmod -R go-w "$cuda"
export PATH=$cuda/nvidia/cu13/bin:$PATH
nvcc --version | tee "$out/nvcc"
grep -q V13.2.86 "$out/nvcc"
prepare_weights() {
  uv=$cuda/bin/uv
  "$uv" venv -q -p 3.13 venv
  "$uv" pip install -q -p venv/bin/python --require-hashes --no-deps --only-binary=:all: \
    -r "$dense/requirements/scales-linux-x86_64.txt" --index-url https://download.pytorch.org/whl/cpu \
    --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match
  "$uv" pip freeze -p venv/bin/python > "$out/export-versions.txt"
  python3 -I "$here/prepare.py" inputs
}
prepare_weights > "$out/export.log" 2>&1 &
weights=$!
build() {
  local tree=$1
  echo "Building $tree verifier ($SECONDS s)"
  (cd "$tree" && time verifier/build.sh) 2>&1 | tee "$out/$tree-verifier-build.log"
  echo "Building $tree prover ($SECONDS s)"
  (cd "$tree/prover" && time ./build.sh) 2>&1 | tee "$out/$tree-prover-build.log"
}
prove() {
  local kind=$1 folder=$2 work=$3 tree=$4
  cp -r "$tree/prover/build/hc" "$folder/"
  export EXPECTED_COMMITMENT_ID
  EXPECTED_COMMITMENT_ID=$(cat "$folder/caller-id")
  echo "Proving $work ($SECONDS s)"
  mkdir "$out/$work"
  nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv,noheader,nounits -lms 200 > "$out/$work/gpu.csv" &
  monitor=$!
  bash "$dense/gpu_job.sh" "$folder" "$work" "$repeat" "$kind"
  kill "$monitor"
  monitor=
  cp -r "$work/public" "$out/$work/"
  sha256sum "$work"/out.*/example.proof > "$out/$work/repeats.sha256"
  mv "$folder/hc" "$work/hc"
}
repeat=1
if [[ $profile == paired ]]; then
  repeat=3
  build control
else
  build src
fi
wait "$weights" || { tail "$out/export.log"; exit 1; }
cp caller-id stage/
if [[ $profile == paired ]]; then
  kit=control/prover/examples/target_small_f2_roomy
  mkdir -p base/config
  cp "$kit"/{policy.txt,KL.bin,layout.txt} base/config/
  cp "$kit"/own_choices.req base/example.req
  cp stage/public-seed.bin base/
  # Public-seed enrollment measured with the dense-compatible H821 build.
  echo 41ac8e7543481ddc41c8e7d151473561821c7d126aca6973ef65489bfa8d5fe3 > base/caller-id
  prove small base base-small control
  prove dense stage base-dense control
  build src
fi
if [[ $profile != dense ]]; then
  python3 -I "$here/prepare.py" hp21
  prove small small small-proof src
fi
prove dense stage dense-proof src
