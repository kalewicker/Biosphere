#include "compute/api/hypergraph.hpp"
#include "compute/api/adjacency.hpp"
#include "compute/common/sparse.hpp"
#include "compute/cpu/trace.hpp"
#include "compute/cpu/row_team.hpp"
#include <algorithm>
#include <array>
namespace biosphere::hypergraph {
namespace {
bool matches(Edge left, Edge right) {
    if (left.c != right.a || left.b >= right.b)
        return false;
    std::array nodes{left.a, left.b, left.c, right.b, right.c};
    std::sort(nodes.begin(), nodes.end());
    return std::adjacent_find(nodes.begin(), nodes.end()) == nodes.end();
}
class Cpu final : public Backend {
    std::unique_ptr<RowTeam> team;

  public:
    Cpu() {
        name = "cpu";
        device = "host CPU";
        runtime = "C++20";
    }
    unsigned configure_cpu(unsigned threads) override {
#ifdef BIOSPHERE_TRACE
        if (threads != 1)
            throw std::invalid_argument("tracing requires scalar execution");
#endif
        if (threads == 1)
            team.reset();
        else
            team = std::make_unique<RowTeam>(threads, threads);
        return team ? team->size() : 1;
    }
    SparseBatch sparse(std::span<const Edge> input) override {
        auto batch = team ? join_rows(input, [&](unsigned rows, auto visit) {
            team->dispatch(rows, visit);
        }) : join(input);
        ++dispatches;
        const auto m = batch.pairs.size() / 2;
        batch.marks.resize(m);
        batch.output.assign(input.begin(), input.end());
        std::vector<uint8_t> claimed(input.size());
        batch.peak_bytes = 12 * m + 17 * input.size();
        if (team)
            team->dispatch(m, [&](unsigned, unsigned begin, unsigned end) noexcept {
                for (unsigned k = begin; k < end; ++k)
                    if (matches(input[batch.pairs[2 * k]], input[batch.pairs[2 * k + 1]]))
                        batch.marks[k] = pending;
            });
        for (size_t k = 0; k < m; ++k) {
            auto i = batch.pairs[2 * k], j = batch.pairs[2 * k + 1];
            if (team ? batch.marks[k] != pending : !matches(input[i], input[j]))
                continue;
            if (claimed[i] || claimed[j]) {
                batch.marks[k] = rejected;
                continue;
            }
            batch.marks[k] = accepted;
            claimed[i] = claimed[j] = 1;
            std::swap(batch.output[i].b, batch.output[j].b);
        }
        return batch;
    }
    Batch apply(std::span<const Edge> old, bool grow, uint32_t next) override {
        ++dispatches;
        Batch batch;
        if (grow) {
            if (team) {
                if (old.size() > (UINT32_MAX - next) / 2)
                    throw std::length_error("growth ID exhaustion");
                batch.output.resize(2 * old.size());
                team->dispatch(old.size(), [&](unsigned, unsigned begin, unsigned end) noexcept {
                    for (unsigned i = begin; i < end; ++i)
                        for (unsigned slot : {2 * i, 2 * i + 1}) {
                            batch.output[slot] = old[i];
                            batch.output[slot].id = next + slot;
                        }
                });
                return batch;
            }
            for (auto edge : old) {
#ifdef BIOSPHERE_TRACE
                trace::record("split", edge.id, next, next + 1, edge.a, edge.b, edge.c);
#endif
                for (int k = 0; k < 2; ++k) {
                    edge.id = next++;
                    batch.output.push_back(edge);
                }
            }
            return batch;
        }
        auto n = old.size();
        batch.output.assign(old.begin(), old.end());
        if (n > 4096)
            throw std::length_error("dense rewrite limit");
        batch.marks.resize(n * n);
        Adjacency adjacency;
        for (size_t j = 0; j < n; ++j)
            adjacency.add(old[j].a, j);
        // Only the immutable match predicate runs concurrently. Claims
        // consume its marks in exactly the scalar (left ID, right ID) order.
        if (team)
            team->dispatch(n, [&](unsigned, unsigned begin, unsigned end) noexcept {
                for (unsigned i = begin; i < end; ++i)
                    for (auto j : adjacency.outgoing(old[i].c))
                        if (matches(old[i], old[j]))
                            batch.marks[i * n + j] = pending;
            });
        std::vector<bool> claimed(n);
        for (size_t i = 0; i < n; ++i) {
            for (auto j : adjacency.outgoing(old[i].c)) {
                if (team ? batch.marks[i * n + j] != pending : !matches(old[i], old[j])) {
#ifdef BIOSPHERE_TRACE
                    trace::record("miss", old[i].id, old[j].id);
#endif
                    continue;
                }
#ifdef BIOSPHERE_TRACE
                auto &edit = trace::intervention;
                if (edit.dispatch == dispatches && edit.left == old[i].id &&
                    edit.right == old[j].id) {
                    edit.found = true;
                    if (edit.apply) {
                        trace::record("suppressed", old[i].id, old[j].id);
                        continue;
                    }
                }
#endif
                if (claimed[i] || claimed[j]) {
#ifdef BIOSPHERE_TRACE
                    trace::record(claimed[i] ? "blocked_left" : "blocked_right", old[i].id,
                                  old[j].id);
#endif
                    batch.marks[i * n + j] = rejected;
                    continue;
                }
#ifdef BIOSPHERE_TRACE
                trace::record("accept", old[i].id, old[j].id);
#endif
                batch.marks[i * n + j] = accepted;
                claimed[i] = claimed[j] = true;
                batch.output[i].b = old[j].b;
                batch.output[j].b = old[i].b;
            }
        }
#ifdef BIOSPHERE_TRACE
        for (auto edge : batch.output)
            trace::record("edge", edge.id, edge.a, edge.b, edge.c);
#endif
        return batch;
    }
};
} // namespace
std::unique_ptr<Backend> cpu() { return std::make_unique<Cpu>(); }
} // namespace biosphere::hypergraph
