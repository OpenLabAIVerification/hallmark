// BLAS is linked into the prover only. The row bound makes every binary64 sum exact.
#pragma once
#include "integer.h"
#if defined(HLY_CUDA)
#include <cublas_v2.h>
#include <cuda_runtime_api.h>
#elif defined(__APPLE__)
#define ACCELERATE_NEW_LAPACK
#include <Accelerate/Accelerate.h>
#else
#include <cblas.h>
#endif

namespace hly {
#ifdef HLY_CUDA
struct Device {
  cublasHandle_t handle;
  double *a{}, *b{}, *c{};
  Device() {
    require(cublasCreate(&handle) == CUBLAS_STATUS_SUCCESS, "create cuBLAS");
    require(cudaMalloc(&a, 128 * 4096 * sizeof(double)) == cudaSuccess &&
                cudaMalloc(&b, 5248 * D * sizeof(double)) == cudaSuccess &&
                cudaMalloc(&c, 128 * 5248 * sizeof(double)) == cudaSuccess,
            "CUDA allocation");
  }
  ~Device() {
    cudaFree(a);
    cudaFree(b);
    cudaFree(c);
    cublasDestroy(handle);
  }
  void run(const double *x, const double *w, double *y, int t, int k, int n) {
    double one = 1, zero = 0;
    require(cudaMemcpy(a, x, t * k * sizeof(double), cudaMemcpyHostToDevice) == cudaSuccess &&
                cudaMemcpy(b, w, n * k * sizeof(double), cudaMemcpyHostToDevice) == cudaSuccess,
            "CUDA upload");
    require(cublasDgemm(handle, CUBLAS_OP_T, CUBLAS_OP_N, n, t, k, &one, b, k, a, k, &zero, c, n) ==
                CUBLAS_STATUS_SUCCESS,
            "cuBLAS DGEMM");
    require(cudaMemcpy(y, c, t * n * sizeof(double), cudaMemcpyDeviceToHost) == cudaSuccess,
            "CUDA result");
  }
};
#endif

inline void multiply(const Matrix &x, const std::vector<Short> &w, Long *c, int t, int k, int n) {
  std::vector<double> a(x.begin(), x.end()), b(w.begin(), w.end()), out(t * n);
#ifdef HLY_CUDA
  static Device device;
  device.run(a.data(), b.data(), out.data(), t, k, n);
#else
  cblas_dgemm(CblasRowMajor, CblasNoTrans, CblasTrans, t, n, k, 1, a.data(), k, b.data(), k, 0,
              out.data(), n);
#endif
  for (int i = 0; i < t * n; ++i) {
    require(std::abs(out[i]) < 0x1p53 && std::trunc(out[i]) == out[i], "inexact DGEMM");
    c[i] = Long(out[i]);
  }
}
} // namespace hly
