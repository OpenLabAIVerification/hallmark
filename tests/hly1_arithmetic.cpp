// Model-free conformance checks against the actual HLY1 verifier headers.
#include "integer.h"

namespace {
using namespace hly;

template <typename F> void refuses(const char *reason, F fn) {
  try {
    fn();
  } catch (const std::runtime_error &e) {
    if (std::string(e.what()) == reason)
      return;
    throw;
  }
  throw std::runtime_error(std::string("missing rejection: ") + reason);
}

void normalization() {
  for (Long sign : {-1, 1}) {
    for (int shift = 1; shift <= 28; ++shift) {
      Long d = scale(shift);
      require(quotient(sign * (5 * d / 2), d) == sign * 2, "even tie");
      require(quotient(sign * (5 * d / 2 + 1), d) == sign * 3, "past tie");
      require(quotient(sign * (7 * d / 2), d) == sign * 4, "odd tie");
    }
    Residual x{sign * ((1LL << 46) - 2)};
    residual(x, {sign});
    refuses("residual overflow", [&] { residual(x, {sign}); });
  }
  // Just below a large square the binary64 estimate rounds up.
  constexpr Long r = (1LL << 56) - 1;
  require(root(Wide(r) * r - 1) == r - 1 && root(Wide(r) * r) == r, "integer root");
  Matrix params(2 * D, 7);
  std::fill_n(params.begin(), D, Q);
  Bytes table(params.size() * sizeof(I));
  std::memcpy(table.data(), params.data(), table.size());
  Cursor c{table};
  // A constant row reduces to bias. A balanced row of extrema reduces
  // to ±gamma plus bias. The variance here exceeds 64-bit arithmetic.
  Residual x(2 * D, (1LL << 46) - 1);
  for (int i = D; i < 2 * D; i += 2)
    x[i] = -x[i];
  auto y = norm(c, x);
  c.finish();
  for (int i = 0; i < 2 * D; ++i)
    require(y[i] == 7 + (i < D ? 0 : (i % 2 ? Q : -Q)), "layer norm");
  refuses("truncated input", [&] { c.scalar<I>(); });
}

void attention() {
  Bytes raw((2 * 128 * 64 + 40 * 4096 + 2) * sizeof(I));
  Cursor c{raw};
  Tables tables(c);
  c.finish();
  tables.exponential[0] = 1 << 24;
  // Zero queries and keys give equal attention. With V[j] = 2j the
  // exact output is the sum of the inclusive endpoints of the window.
  for (int t : {1, 65, 66, 128}) {
    Matrix input(t * 3 * D);
    for (int j = 0; j < t; ++j)
      std::fill_n(input.begin() + (j * 3 + 2) * D, D, 2 * j);
    for (int layer : {0, 1, 2, 3, 26, 27, 28, 29}) {
      auto out = tables.attend(input, t, layer);
      bool local = layer == 1 || layer == 2 || layer == 26;
      for (int i = 0; i < t; ++i) {
        int mean = local ? std::max(i - 64, 0) + std::min(i + 64, t - 1) : t - 1;
        for (int d = 0; d < D; ++d)
          require(out[i * D + d] == mean, "attention window");
      }
    }
  }
}

void products() {
  constexpr int t = 128, k = 128;
  Matrix x(t * k, INT32_MAX);
  std::vector<Short> w(k, INT16_MIN);
  const Long exact = Long(k) * INT32_MAX * INT16_MIN;
  std::vector<Long> y(t, exact);
  for (int i = 1; i < t; i += 2) {
    std::fill_n(x.begin() + i * k, k, -INT32_MAX);
    y[i] = -exact;
  }
  auto seed = hash(9, {1, 2, 3});
  auto check = [&] { verify_product(seed, 7, x, w.data(), y.data(), t, k, 1); };
  bound(x, k);
  check();
  // Equal and opposite changes preserve a plain sum of output rows.
  ++y.front();
  --y.back();
  refuses("matrix equation", check);
  y.back() = 1LL << 53;
  refuses("product range", check);
  std::fill_n(x.begin(), k, INT32_MIN);
  refuses("row norm", [&] { bound(x, k); });
}
} // namespace

int main() {
  normalization();
  attention();
  products();
}
