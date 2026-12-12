#!/bin/bash
# Fixed public decision only. No cluster login, scheduling or payment in this script.
set -euo pipefail
umask 077
here=$(cd -- "$(dirname -- "$0")" && pwd)
slurm=$here/../slurm
caller=$PWD/caller
out=$PWD/results/${SLURM_JOB_ID:?Slurm allocation required}
mkdir -p results
mkdir "$out"
root=$(mktemp -d /tmp/hly1.XXXXXXXX)
cd "$root"
export HOME=$root/home TMPDIR=$root/tmp OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
mkdir "$HOME" "$TMPDIR"
finish() {
  rc=$?
  set +e
  [[ -z ${monitor:-} ]] || kill "$monitor"
  echo "status=$rc seconds=$SECONDS" | tee "$out/run.status"
}
trap finish EXIT
nvidia-smi --query-gpu=name,driver_version,compute_cap,memory.total --format=csv | tee "$out/host"
grep -q '9.0,' "$out/host"
g++ --version | head -1
python3 -I "$slurm/prepare.py" laya
cuda=$HOME/cuda-13.2.86
python3 -I -m pip --isolated install --disable-pip-version-check --no-cache-dir --quiet \
  --target "$cuda" --require-hashes --no-deps --only-binary=:all: -r "$slurm/cuda13-linux.lock"
lib=$cuda/nvidia/cu13/lib
for n in cublasLt cublas cudart; do ln -s "lib$n.so.13" "$lib/lib$n.so"; done
chmod -R go-w "$cuda"
"$cuda/nvidia/cu13/bin/nvcc" --version | tee "$out/nvcc"
grep -q V13.2.86 "$out/nvcc"
# Provide the C++ CUDA runtime overloads to the host compiler only for the GPU target.
# Keep the CPU build and the frozen program sources identical on both machines.
export HOST_CXX
HOST_CXX=$(command -v g++)
mkdir compiler
cat > compiler/g++ <<'CXX'
#!/bin/bash
for arg in "$@"; do
  if [[ $arg == -DHLY_CUDA ]]; then exec "$HOST_CXX" -include cuda_runtime.h "$@"; fi
done
exec "$HOST_CXX" "$@"
CXX
chmod 700 compiler/g++
PATH=$PWD/compiler:$PATH python3 -I "$here/build.py" "$PWD/src" "$cuda/nvidia/cu13" "$cuda/bin/uv"
"$cuda/bin/uv" pip freeze -p venv/bin/python > "$out/export-versions.txt"
venv/bin/python -I "$here/export.py" model.safetensors table.bin | tee "$out/export.json"
sha256sum --strict -c table.sha256
sha256sum commit prove verify > "$out/binaries.sha256"
/usr/bin/time -v -o "$out/commit.time" ./commit table.bin | tee "$out/index"
cmp enrolled "$out/index"
nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv,noheader,nounits -lms 100 > "$out/gpu.csv" &
monitor=$!
ulimit -f 524288
/usr/bin/time -v -o "$out/prove.time" timeout 120 ./prove prove table.bin "$caller" proof | tee "$out/prove.json"
kill "$monitor"
monitor=
/usr/bin/time -v -o "$out/verify.time" timeout 120 ./verify verify table.bin "$caller" proof | tee "$out/verify.json"
sha256sum proof > "$out/proof.sha256"
cp proof "$out/"
