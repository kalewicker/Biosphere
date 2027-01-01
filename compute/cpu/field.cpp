#include <stdexcept>
#include "compute/api/field.hpp"
#include "compute/cpu/trace.hpp"
#include "compute/cpu/row_team.hpp"
#include <vector>
namespace biosphere::field {
namespace {
#include "compute/common/gray_scott.h"
class Cpu final : public Backend {
    Grid grid;
    std::unique_ptr<RowTeam> team;
    std::vector<Cell> current, next;

  public:
    Cpu(Grid g, std::span<const Cell> initial)
        : grid(g), current(initial.begin(), initial.end()), next(initial.size()) {
#ifdef BIOSPHERE_TRACE
        for (auto cell : current)
            trace::record("init", trace::bits(cell.u), trace::bits(cell.v));
#endif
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
            team = std::make_unique<RowTeam>(grid.height, threads);
        return team ? team->size() : 1;
    }
    void replace(std::span<const Cell> cells) override {
        if (cells.size() != grid.size())
            throw std::invalid_argument("field exchange shape mismatch");
        current.assign(cells.begin(), cells.end());
    }
    std::span<const Cell> step() override {
        auto update = [&](unsigned, unsigned first, unsigned end) noexcept {
            for (uint32_t i = first * grid.width; i < end * grid.width; ++i) {
                next[i] = update_field(current.data(), i, grid.width, grid.height, grid.rates);
#ifdef BIOSPHERE_TRACE
                trace::record("field", i, trace::bits(next[i].u), trace::bits(next[i].v));
#endif
            }
        };
        if (team)
            team->dispatch(update);
        else
            update(0, 0, grid.height);
        current.swap(next);
        ++completed;
        return current;
    }
};
} // namespace
std::unique_ptr<Backend> cpu(Grid g, std::span<const Cell> cells) {
    return std::make_unique<Cpu>(g, cells);
}
} // namespace biosphere::field
