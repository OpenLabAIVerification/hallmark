#!/bin/bash
# Single ordinary-user job. Only public, pinned source files belong in the staging tree.
set -euo pipefail
umask 077
profile=${1:-dense}
build_request=${2:-}
if [[ -n $build_request ]]; then
  [[ $profile == hz21 ]] || exit 2
  [[ $build_request == save || $build_request =~ ^[1-9][0-9]{0,19}:[0-9a-f]{64}$ ]] || exit 2
fi
case $profile in
  dense|hp21|paired|hz21-enroll|hz21) ;;
  *) exit 2 ;;
esac
stage_root=$PWD
here=$(cd -- "$(dirname -- "$0")" && pwd)
dense=$here/../tinyllama
out=$PWD/results/${SLURM_JOB_ID:?Slurm allocation required}
mkdir -p results
mkdir "$out"
root=$(mktemp -d /tmp/flashprove.XXXXXXXX)
cd "$root"
export HOME=$root/home TMPDIR=$root/tmp OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
mkdir "$HOME" "$TMPDIR"
private_build=
finish() {
  rc=$?
  set +e
  [[ -z ${monitor:-} ]] || kill "$monitor"
  if [[ -n $private_build ]]; then rm -rf -- "$private_build"; fi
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
case $profile in
  hz21*) python3 -I "$here/prepare.py" patch-hz21 ;;
  hp21|paired) python3 -I "$here/prepare.py" patch ;;
esac
cuda=$HOME/cuda-13.2.86
reuse=0
build_pin() {
  python3 -I "$here/prepare.py" build-pin "$private_build" "$stage_root/stage.sha256" "$out/host"
}
if [[ -n $build_request ]]; then
  id=${build_request%%:*}
  if [[ $id == save ]]; then id=$SLURM_JOB_ID; else reuse=1; fi
  [[ $id =~ ^[1-9][0-9]{0,19}$ ]] || exit 2
  cache="$(dirname "$stage_root")/.hz21-build-$id"
  # The serving programs restart without LD_LIBRARY_PATH. Restore the exact
  # node-local run path chosen at link time, and hash the copy we execute.
  mkdir -m 700 "/tmp/hz21-$UID-$id"
  private_build="/tmp/hz21-$UID-$id"
  cuda=$private_build/cuda
  if (( reuse )); then
    [[ -d $cache && ! -L $cache && -O $cache && $(stat -c %a "$cache") == 700 ]] || exit 2
    cp -a -- "$cache/." "$private_build/"
    [[ "$id:$(build_pin)" == "$build_request" ]] || { echo "Private build mismatch" >&2; exit 2; }
    echo "Reusing checked HZ21 build ($SECONDS s)"
  else
    mkdir -m 700 "$cache"
  fi
fi
lib=$cuda/nvidia/cu13/lib
if (( !reuse )); then
  python3 -I -m pip --isolated install --disable-pip-version-check --no-cache-dir --quiet \
    --target "$cuda" --require-hashes --no-deps --only-binary=:all: -r "$here/cuda13-linux.lock"
  for n in cublasLt cublas cudart; do ln -s "lib$n.so.13" "$lib/lib$n.so"; done
  driver=$(/sbin/ldconfig -p | awk '/libcuda\.so\.1 .*x86-64/ {if (!found++) print $NF}')
  test -f "$driver"
  mkdir -p "$lib/stubs"
  ln -s "$driver" "$lib/stubs/libcuda.so"
  chmod -R go-w "$cuda"
fi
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
  if [[ $profile == hz21 ]]; then
    "$uv" venv -q -p 3.13 integer
    "$uv" pip install -q -p integer/bin/python --require-hashes --no-deps --only-binary=:all: \
      -r "$dense/requirements/integer_model-linux-x86_64.txt" --index-url https://download.pytorch.org/whl/cpu \
      --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match
    "$uv" pip freeze -p integer/bin/python > "$out/integer-versions.txt"
  fi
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
elif (( reuse )); then
  mkdir -p src/bin src/prover/build
  cp "$private_build/hc/cp_verify" src/bin/
  cp -r "$private_build/hc" src/prover/build/
else
  build src
fi
wait "$weights" || { tail "$out/export.log"; exit 1; }
if [[ $profile == hz21* ]]; then
  if [[ $build_request == save ]]; then
    grep -Fq "cp_prove and cp_commit carry a run path to $lib:" "$out/src-prover-build.log"
    # The driver stub is used only for linking. No external symlinks in a saved build.
    unlink "$lib/stubs/libcuda.so"
    cp -r src/prover/build/hc "$private_build/"
    chmod -R go-w "$private_build/hc"
    pin=$(build_pin)
    build_request="$id:$pin"
  fi
  python3 -I "$here/prepare.py" hz21
  cp -r src/prover/build/hc stage/
  unset EXPECTED_COMMITMENT_ID
  if [[ $profile == hz21 ]]; then
    export EXPECTED_COMMITMENT_ID
    EXPECTED_COMMITMENT_ID=$(cat stage/caller-id)
    [[ $EXPECTED_COMMITMENT_ID =~ ^[0-9a-f]{64}$ ]] || exit 2
  fi
  # The enrollment job produces no request proof. It commits the checked public weights.
  bash "$dense/gpu_job.sh" stage dense-proof 0 dense
  if [[ $profile == hz21 ]]; then
    mkdir cpu
    nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv,noheader,nounits -lms 200 > "$out/gpu.csv" &
    monitor=$!
    integer/bin/python -IB "$here/../zkprobe/prove.py" "$stage_root/caller" "$out"
    if [[ -n $build_request ]] && (( !reuse )); then
      cp -a -- "$private_build/." "$cache/"
    fi
    if [[ -n $build_request ]]; then printf '%s\n' "$build_request" > "$out/build-pin.txt"; fi
  fi
  exit 0
fi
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
