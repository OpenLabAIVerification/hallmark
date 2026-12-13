// Deterministic Q18 arithmetic. All table reads follow export.py in order.
#pragma once
#include "proof.h"
#include <cmath>

namespace hly {
constexpr int D = 1024, Q = 1 << 18, VOCAB = 50368;
struct Cursor {
  const Bytes &data;
  size_t pos = 0;
  const u8 *take(size_t n) {
    require(n <= data.size() - pos, "truncated input");
    pos += n;
    return data.data() + pos - n;
  }
  template <class T> T scalar() {
    T t;
    std::memcpy(&t, take(sizeof(T)), sizeof(T));
    return t;
  }
  template <class T> std::vector<T> array(size_t n) {
    const u8 *p = take(n * sizeof(T));
    std::vector<T> v(n);
    std::memcpy(v.data(), p, n * sizeof(T));
    return v;
  }
  void magic() { require(scalar<u32>() == LABEL, "version"); }
  void finish() const { require(pos == data.size(), "trailing bytes"); }
};

inline I checked(Wide n) {
  require(n >= INT32_MIN && n <= INT32_MAX, "activation overflow");
  return I(n);
}

// Remainders have the sign of the dividend. Handle both halves symmetrically.
template <class T> inline Long quotient(T n, Long d) {
  T q = n / d, r = n % d;
  auto twice = 2 * (r < 0 ? -r : r);
  if (twice > d || (twice == d && q % 2 != 0))
    q += n < 0 ? -1 : 1;
  require(q > -(1LL << 55) && q < (1LL << 55), "quotient overflow");
  return Long(q);
}

template <class T> inline I rounded(T n, Long d) { return checked(quotient(n, d)); }

inline Long scale(I shift) {
  require(0 <= shift && shift <= 28, "weight shift");
  return 1LL << shift;
}

inline Long root(Wide x) {
  require(x > 0, "nonpositive variance");
  // The floating point estimate cannot affect the final integer.
  Long r = Long(std::sqrt(double(x)));
  while (Wide(r) * r > x)
    --r;
  while (Wide(r + 1) * (r + 1) <= x)
    ++r;
  return r;
}

// Layer 19 of the pinned encoder exceeds 8192 in magnitude. Keep full precision.
using Residual = std::vector<Long>;
inline void residual(Residual &x, const Residual &delta) {
  require(x.size() == delta.size(), "residual shape");
  for (size_t i = 0; i < x.size(); ++i) {
    x[i] += delta[i];
    require(std::abs(x[i]) < (1LL << 46), "residual overflow");
  }
}

template <class T> Matrix norm(Cursor &table, const std::vector<T> &x) {
  Matrix result(x.size());
  auto gamma = table.array<I>(D);
  auto bias = table.array<I>(D);
  constexpr Long eps = ((1LL * D * Q) * (1LL * D * Q) + 50000) / 100000;
  for (size_t i = 0; i < x.size(); i += D) {
    Long s = 0;
    Wide v = 0;
    for (size_t j = i; j < i + D; ++j) {
      s += x[j];
      v += Wide(x[j]) * x[j];
    }
    Long den = root(D * v - Wide(s) * s + eps);
    for (int j = 0; j < D; ++j) {
      I y = rounded(Wide(Long(D) * x[i + j] - s) * gamma[j], den);
      result[i + j] = checked(Long(y) + bias[j]);
    }
  }
  return result;
}

struct Tables {
  Matrix trig, activation, exponential;
  explicit Tables(Cursor &c)
      : trig(c.array<I>(2 * 128 * 64)), activation(c.array<I>(16 * 4096 + 1)),
        exponential(c.array<I>(24 * 4096 + 1)) {}

  I gelu(I x) const {
    if (x > 8 * Q)
      return x;
    if (x < -8 * Q)
      return 0;
    return activation[8 * 4096 + rounded(Long(x), 64)];
  }

  void rotate(I *head, int pos, bool local) const {
    const I *coef = trig.data() + (local * 128 + pos) * 64;
    for (int j = 0; j < 32; ++j) {
      Long a = head[j], b = head[j + 32];
      head[j] = rounded(a * coef[j * 2] - b * coef[2 * j + 1], 1 << 29);
      head[j + 32] = rounded(b * coef[j * 2] + a * coef[2 * j + 1], 1 << 29);
    }
  }

  Matrix attend(Matrix qkv, int t, int layer) const {
    bool local = layer < 28 && layer % 3;
    if (layer < 28) {
      for (int i = 0; i < t; ++i)
        for (int j = 0; j < 2 * D; j += 64)
          rotate(qkv.data() + i * 3 * D + j, i, local);
    }
    for (I a : qkv)
      require(std::abs(Long(a)) < (1 << 28), "attention range");
    Matrix output(t * D);
    for (int i = 0; i < t; ++i) {
      int start = local ? std::max(0, i - 64) : 0;
      int end = local ? std::min(t, i + 65) : t;
      for (int h = 0; h < D; h += 64) {
        Long dot[128], maximum = INT64_MIN;
        auto q = qkv.data() + i * 3 * D + h;
        for (int j = start; j < end; ++j) {
          auto k = qkv.data() + j * 3 * D + D + h;
          Long s = 0;
          for (int d = 0; d < 64; ++d)
            s += Long(q[d]) * k[d];
          maximum = std::max(maximum, dot[j] = s);
        }
        Long den = 0, sums[64]{};
        for (int j = start; j < end; ++j) {
          Long z = std::min<Long>(maximum - dot[j], (24LL * 4096) << 27);
          I a = exponential[rounded(z, 1 << 27)];
          den += a;
          auto v = qkv.data() + j * 3 * D + 2 * D + h;
          for (int d = 0; d < 64; ++d)
            sums[d] += Long(a) * v[d];
        }
        require(den > 0, "attention denominator");
        for (int d = 0; d < 64; ++d)
          output[i * D + h + d] = rounded(sums[d], den);
      }
    }
    return output;
  }
};
} // namespace hly
