// HLY1: a distinct public encoder profile. Compile with HLY_VERIFY for the verifier.
#include "integer.h"
#ifndef HLY_VERIFY
#include "products.h"
#endif
#include <chrono>
#include <cstdio>

namespace hly {
constexpr size_t HEADER = 56;
struct Request {
  Digest digest;
  Long threshold;
  std::vector<Short> weights;
  int t, a, b;
  Matrix ids;
  explicit Request(const Bytes &data) : digest(hash(2, data)) {
    Cursor c{data};
    c.magic();
    require(hex(c.scalar<Digest>()) == HLY_ID, "wrong enrollment");
    c.take(32); // context is already included in digest
    threshold = c.scalar<Long>();
    weights = c.array<Short>(D + 1);
    for (auto v : weights)
      require(std::abs(int(v)) <= 8191, "readout weight");
    t = c.scalar<I>();
    a = c.scalar<I>();
    b = c.scalar<I>();
    require(8 <= t && t <= 128 && 1 <= a && a < b && b < t - 1, "sequence shape");
    ids = c.array<I>(t);
    c.finish();
    require(ids.front() == 50281 && ids.back() == 50282 && ids[a] == 50284 && ids[b] == 50284 &&
                std::count(ids.begin(), ids.end(), 50284) == 2,
            "sequence markers");
    for (I id : ids)
      require(0 <= id && id < VOCAB, "token id");
  }

  size_t products() const {
    return t * (28 * (3 * D + D + 5248 + D) + 2 * (3 * D + D + 4096 + D)) + 2 * (D + 1);
  }
};

struct Trace {
  Cursor table;
  Tables tables;
  unsigned index = 0;
  size_t at = 0;
  std::vector<Long> products;
  Digest seed{};
  Trace(const Bytes &data, size_t count) : table{data, 4}, tables(table), products(count) {}

  template <class T = I> std::vector<T> linear(const Matrix &x, int n, int k = D) {
    int t = int(x.size()) / k;
    require(t >= 1 && t <= 128 && t * k == int(x.size()) && at + t * n <= products.size(),
            "matrix shape");
    auto shift = table.array<I>(n);
    auto bias = table.array<I>(n);
    auto w = table.array<Short>(n * k);
    auto c = products.data() + at;
    bound(x, k);
#ifdef HLY_VERIFY
    verify_product(seed, index, x, w.data(), c, t, k, n);
#else
    multiply(x, w, c, t, k, n);
#endif
    ++index;
    at += t * n;
    std::vector<T> out(t * n);
    for (int i = 0; i < t * n; ++i) {
      Long y = quotient(c[i], scale(shift[i % n])) + bias[i % n];
      if constexpr (sizeof(T) == 4)
        out[i] = checked(y);
      else
        out[i] = y;
    }
    return out;
  }

  Matrix embed(const Request &req) {
    auto shift = table.array<I>(VOCAB);
    const u8 *weights = table.take(VOCAB * D * sizeof(Short));
    Matrix x(req.t * D);
    for (int i = 0; i < req.t; ++i) {
      I id = req.ids[i];
      Short w[D];
      std::memcpy(w, weights + id * sizeof(w), sizeof(w));
      for (int j = 0; j < D; ++j)
        x[i * D + j] = rounded(Long(w[j]) * Q, scale(shift[id]));
    }
    return norm(table, x);
  }

  void block(Residual &x, int t, int layer) {
    Matrix qkv = linear(layer == 0 ? Matrix(x.begin(), x.end()) : norm(table, x), 3 * D);
    residual(x, linear<Long>(tables.attend(std::move(qkv), t, layer), D));
    if (layer >= 28) {
      Matrix mlp = linear(norm(table, x), 4096);
      for (auto &v : mlp)
        v = std::max(0, v);
      residual(x, linear<Long>(mlp, D, 4096));
    } else {
      auto gate = linear(norm(table, x), 5248);
      Matrix mlp(t * 2624);
      for (int i = 0; i < t; ++i)
        for (int j = 0; j < 2624; ++j) {
          int u = i * 5248 + j;
          mlp[i * 2624 + j] = rounded(Long(tables.gelu(gate[u])) * gate[u + 2624], Q);
        }
      residual(x, linear<Long>(mlp, D, 2624));
    }
  }

  Matrix features(const Request &req) {
    auto z0 = embed(req);
    Residual x(z0.begin(), z0.end());
    for (int i = 0; i < 28; ++i)
      block(x, req.t, i);
    auto encoded = norm(table, x);
    Matrix type = table.array<I>(D);
    for (size_t j = 0; j < x.size(); ++j)
      x[j] = Long(encoded[j]) + type[j % D];
    for (int i = 28; i < 30; ++i)
      block(x, req.t, i);
    Residual pair(2 * D);
    std::copy_n(x.begin() + req.a * D, D, pair.begin());
    std::copy_n(x.begin() + req.b * D, D, pair.begin() + D);
    auto z = linear(norm(table, pair), D);
    for (auto &v : z)
      v = tables.gelu(v);
    auto logits = linear(z, 1);
    table.finish();
    require(index == 122 && at == products.size(), "incomplete trace");
    for (int j = 0; j < D; ++j)
      logits.push_back(checked(Long(z[j + D]) - z[j]));
    logits.push_back(checked(Long(logits[1]) - logits[0]));
    return logits;
  }
};

template <class T> void append(Bytes &b, T v) {
  auto p = reinterpret_cast<const u8 *>(&v);
  b.insert(b.end(), p, p + sizeof v);
}

void execute(const Bytes &data, const char *request, const char *proof) {
  auto start = std::chrono::steady_clock::now();
  Request req(read(request, 4096));
  Trace run(data, req.products());
  size_t size = run.products.size() * sizeof(Long);
#ifdef HLY_VERIFY
  auto held = read(proof, HEADER + size);
  require(held.size() == HEADER + size, "proof length");
  Cursor c{held};
  c.magic();
  require(c.scalar<Digest>() == req.digest, "different request");
  run.seed = hash(3, held);
  std::memcpy(run.products.data(), held.data() + HEADER, size);
#endif
  Matrix result = run.features(req);
  Long score = 0;
  for (int j = 0; j <= D; ++j)
    score += Long(req.weights[j]) * result[j + 2];
  I allow = score < req.threshold;
  Bytes header;
  header.reserve(HEADER);
  append(header, u32(LABEL));
  append(header, req.digest);
  append(header, result[0]);
  append(header, result[1]);
  append(header, score);
  append(header, allow);
  require(header.size() == HEADER, "output shape");
#ifdef HLY_VERIFY
  require(std::equal(header.begin(), header.end(), held.begin()), "different decision");
#else
  if (proof) {
    FILE *file = std::fopen(proof, "wbx");
    require(file && std::fwrite(header.data(), 1, HEADER, file) == HEADER &&
                std::fwrite(run.products.data(), 1, size, file) == size && std::fclose(file) == 0,
            "proof output");
  }
#endif
  double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
  std::cout << "{\"tokens\":" << req.t << ",\"logits\":[" << result[0] << ',' << result[1]
            << "],\"score\":" << score << ",\"allow\":" << allow << ",\"seconds\":" << seconds
            << ",\"request\":\"" << hex(req.digest) << '"';
#ifndef HLY_VERIFY
  if (!proof) {
    std::cout << ",\"features\":[";
    for (size_t j = 2; j < result.size(); ++j)
      std::cout << (j > 2 ? "," : "") << result[j];
    std::cout << ']';
  }
#endif
  std::cout << '}' << std::endl;
}
} // namespace hly

int main(int argc, char **argv) try {
  using namespace hly;
#if defined(__APPLE__) && !defined(HLY_VERIFY)
  require(BLASSetThreading(BLAS_THREADING_SINGLE_THREADED) == 0, "BLAS threading");
#endif
  require(argc >= 4, "usage: MODE TABLE REQUEST [PROOF]");
  auto data = read(argv[2], TABLE);
  require(data.size() == TABLE && hex(hash(0, data)) == HLY_CONFIG, "unrecognized table");
#ifdef HLY_VERIFY
  require(argc == 5 && std::string(argv[1]) == "verify", "verify only");
  execute(data, argv[3], argv[4]);
#else
  if (std::string(argv[1]) == "score") {
    for (int i = 3; i < argc; ++i)
      execute(data, argv[i], nullptr);
  } else {
    require(argc == 5 && std::string(argv[1]) == "prove", "prover only");
    execute(data, argv[3], argv[4]);
  }
#endif
} catch (const std::exception &e) {
  std::cerr << "HLY1 refused: " << e.what() << '\n';
  return 1;
}
