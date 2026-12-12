// Build the FlashProve stored index once, independently of any proof.
#include "integer.h"
#include "iop/foldeq.h"
#include <thread>
#include <memory>

namespace hly {
template <class Fn> void parallel(size_t count, Fn fn) {
  std::vector<std::jthread> pool;
  for (unsigned i = 0; i < 4; ++i)
    pool.emplace_back([=] {
      for (size_t j = i; j < count; j += 4)
        fn(j);
    });
}

Digest commit(const Bytes &data, unsigned v, unsigned log_n) {
  IndexShape s{};
  s.v = v;
  s.code = Code{log_n, size_t(1) << (log_n - 1), 0};
  const auto config = hash(0, data);
  const auto tree = index_tree(s, config);
  const auto rows = s.rows(), n = s.code.n();
  require(data.size() <= rows * s.code.ell * 7, "index capacity");
  Encoder encoder(s.code);
  std::unique_ptr<F[]> columns(new F[rows * n]);
  // Transpose tiles while hot. The column order and leaf index are those of FlashProve.
  constexpr int tile = 32;
  parallel(rows / tile, [&](size_t block) {
    std::vector<F> word(tile * n), message(s.code.ell);
    for (int i = 0; i < tile; ++i) {
      for (size_t j = 0; j < message.size(); ++j) {
        size_t offset = ((block * tile + i) * s.code.ell + j) * 7;
        u64 value = 0;
        if (offset < data.size())
          std::memcpy(&value, data.data() + offset, std::min<size_t>(7, data.size() - offset));
        message[j] = F{value};
      }
      encoder.encode(message.data(), static_cast<const F *>(nullptr), word.data() + n * i);
    }
    for (size_t j = 0; j < n; ++j)
      for (int i = 0; i < tile; ++i)
        columns[j * rows + block * tile + i] = word[n * i + j];
  });
  std::vector<Digest> leaves(n);
  parallel(n, [&](size_t j) {
    Bytes salt(s.salt_bytes);
    std::memcpy(salt.data(), &j, sizeof j);
    leaves[j] = oracle_leaf(tree, j, columns.get() + j * rows, rows, salt.data());
  });
  Tree result(tree.tree(), std::move(leaves));
  return hash(1, index_name(result.root(), s, config));
}
} // namespace hly

int main(int argc, char **argv) try {
  using namespace hly;
  fixture();
  require(rounded(3LL, 2) == 2 && rounded(-3LL, 2) == -2 && rounded(-5LL, 2) == -2 &&
              rounded(7LL, 2) == 4 && rounded(1LL, 2) == 0,
          "rounding self-test");
  Wide big = (Wide(1) << 92);
  require(root(big - 1) == (1LL << 46) - 1 && root(big) == (1LL << 46) &&
              root(big + 1) == (1LL << 46),
          "root self-test");
  require(commit({1, 2, 3}, 5, 4) != commit({1, 2, 4}, 5, 4), "index self-test");
  if (argc == 1)
    return 0;
  require(argc == 2, "commit TABLE");
  auto data = read(argv[1], TABLE);
  require(data.size() == TABLE, "truncated table");
  std::cout << hex(hash(0, data)) << ' ' << hex(commit(data, 17, 11)) << '\n';
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}
