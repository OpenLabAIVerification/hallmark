// HLY1 opened matrices, decision 0104. The verifier has no BLAS dependency.
#pragma once
#include "field/field.h"
#include "hash/hash.h"
#include <algorithm>
#include <bit>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace hly {
using namespace blk;
using Wide = __int128_t;
using I = int32_t;
using Long = int64_t;
using Short = int16_t;
using Bytes = std::vector<u8>;
using Matrix = std::vector<I>;
constexpr size_t TABLE = 845789972;
constexpr u64 LABEL = 0x31594c48; // HLY1 in little-endian order
static_assert(std::endian::native == std::endian::little);

inline void require(bool ok, const char *message) {
  if (!ok)
    throw std::runtime_error(message);
}

inline Bytes read(const char *path, size_t limit) {
  std::ifstream in(path, std::ios::binary | std::ios::ate);
  auto n = in.tellg();
  require(n > 0 && size_t(n) <= limit, "file size");
  Bytes data(static_cast<size_t>(n));
  in.seekg(0);
  require(bool(in.read(reinterpret_cast<char *>(data.data()), n)) && in.peek() == EOF, "input");
  return data;
}

inline std::string hex(const Digest &digest) {
  u8 bytes[32];
  digest_to_bytes(digest, bytes);
  std::string out;
  for (u8 b : bytes) {
    const char *alphabet = "0123456789abcdef";
    out += alphabet[b / 16];
    out += alphabet[b % 16];
  }
  return out;
}

inline Digest hash(u64 index, const Bytes &data) {
  Hasher h(Domain::PARAMETERS, LABEL + (index << 32));
  h.push_u64(data.size());
  h.push(data.data(), data.size());
  return h.finish();
}

inline F field(Wide value) {
  auto x = static_cast<__uint128_t>(value < 0 ? -value : value);
  F f{BaseField::reduce128(u64(x >> 64), u64(x))};
  return value < 0 ? -f : f;
}

inline std::vector<F> draw(const Digest &seed, unsigned round, size_t n) {
  ChainAbsorb absorb(seed, round, LABEL);
  absorb.push_u64(n);
  const auto prefix = absorb.prefix();
  std::vector<F> r;
  for (size_t j = 0; r.size() < n; ++j) {
    require(j < n + 4, "challenge draw");
    for (u64 word : chain_call(prefix, 0, j).w) {
      F f;
      if (F_from_word(word, f))
        r.push_back(f);
      if (r.size() == n)
        break;
    }
  }
  return r;
}

inline void bound(const Matrix &x, int k) {
  for (size_t j = 0; j < x.size(); j += k) {
    Long total = 0;
    for (int l = 0; l < k; ++l)
      total += std::abs(Long(x[j + l]));
    require(total < (1LL << 38), "row norm");
  }
}

// r^T C = (r^T X) W^T over Goldilocks. C and X have t rows. W has n rows.
template <class T> std::vector<F> project(const std::vector<F> &r, const T *x, int width) {
  std::vector<Wide> sums(width);
  for (size_t i = 0; i < r.size(); ++i)
    for (int j = 0; j < width; ++j)
      sums[j] += Wide(r[i].v) * x[i * width + j];
  std::vector<F> out(width);
  std::transform(sums.begin(), sums.end(), out.begin(), field);
  return out;
}

inline void verify_product(const Digest &seed, unsigned index, const Matrix &x, const Short *w,
                           const Long *c, int t, int k, int n) {
  for (int i = 0; i < t * n; ++i)
    require(c[i] > -(1LL << 53) && c[i] < (1LL << 53), "product range");
  for (unsigned round = 0; round < 2; ++round) {
    auto r = draw(seed, 2 * index + round, t);
    auto u = project(r, x.data(), k);
    auto v = project(r, c, n);
    for (int i = 0; i < n; ++i) {
      Wide sum = 0;
      for (int j = 0; j < k; ++j)
        sum += Wide(u[j].v) * w[i * k + j];
      require(field(sum) == v[i], "matrix equation");
    }
  }
}

inline void fixture() {
  Matrix x = {-1, 2, 3, 5, 6, -7};
  Short w[] = {7, -2, 1, -3};
  Long c[] = {-11, -7, 11, -12, 56, 27};
  auto seed = hash(9, {1, 2, 3});
  bound(x, 2);
  verify_product(seed, 0, x, w, c, 3, 2, 2);
  require(draw(seed, 0, 3) != draw(seed, 1, 3), "repeated challenge");
  c[3]++;
  try {
    verify_product(hash(9, {1, 2, 4}), 0, x, w, c, 3, 2, 2);
  } catch (const std::runtime_error &e) {
    if (std::string(e.what()) == "matrix equation")
      return;
    throw;
  }
  throw std::runtime_error("false product accepted");
}
} // namespace hly
