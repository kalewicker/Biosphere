#include "compute/api/life.hpp"
#include "compute/cpu/trace.hpp"
#include "compute/cpu/row_team.hpp"
#include <algorithm>
#include <array>
#include <numeric>
#include <stdexcept>
#include <vector>

namespace biosphere::life {
namespace {
class Cpu final : public Backend {
    Grid grid;
    std::unique_ptr<RowTeam> team;
    uint16_t birth, survival;
    uint32_t steps = 0;
    const char *kernel = "cpu_life";
    std::vector<uint8_t> current, next;
    unsigned sample(int64_t x, int64_t y) const {
        if (x < 0 || y < 0 || x >= grid.width || y >= grid.height) {
            if (grid.boundary == Boundary::fixed_zero) {
#ifdef BIOSPHERE_TRACE
                std::cout << "-1 ";
#endif
                return 0;
            }
            x = (x + grid.width) % grid.width;
            y = (y + grid.height) % grid.height;
        }
#ifdef BIOSPHERE_TRACE
        return trace::Reads<uint8_t>{current.data()}[y * grid.width + x];
#else
        return current[y * grid.width + x];
#endif
    }

  public:
    Cpu(Grid g, std::span<const uint8_t> initial, uint16_t b, uint16_t s)
        : grid(g), birth(b), survival(s) {
        if (b > 511 || s > 511)
            throw std::invalid_argument("invalid outer-totalistic masks");
        if (g.width < 3 || g.height < 3 || g.size() != initial.size() ||
            std::any_of(initial.begin(), initial.end(), [](auto b) { return b > 1; }))
            throw std::invalid_argument("invalid Life grid");
        current.assign(initial.begin(), initial.end());
        next.resize(initial.size());
#ifdef BIOSPHERE_TRACE
        for (auto cell : current)
            trace::record("init", unsigned(cell));
#endif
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
    std::string_view name() const override { return "cpu"; }
    std::span<const uint8_t> cells() const override { return current; }
    Dispatch receipt() const override {
        return {"host CPU", team ? "threaded" : "scalar", "C++20", kernel, 1, static_cast<uint32_t>(grid.size()),
                steps,      2 * grid.size()};
    }
    uint32_t count() const override {
        if (!team)
            return std::accumulate(current.begin(), current.end(), uint32_t{0});
        std::array<uint32_t, 32> counts{};
        team->dispatch([&](unsigned lane, unsigned first, unsigned end) noexcept {
            counts[lane] = std::accumulate(current.begin() + first * grid.width,
                                           current.begin() + end * grid.width, uint32_t{0});
        });
        return std::accumulate(counts.begin(), counts.begin() + team->size(), uint32_t{0});
    }
    void expression(const Program &program) override {
        kernel = "local_step";
        for (unsigned i = 0; i < current.size(); ++i) {
            unsigned bits = local_bits(current.data(), grid.width, grid.height,
                                       grid.boundary == Boundary::periodic, i);
            next[i] = local_eval(program, bits);
        }
        current.swap(next);
        ++steps;
    }
    void regional(std::span<const uint8_t> plan) override {
        kernel = "regional_step";
        for (unsigned i = 0; i < current.size(); ++i) {
            auto bits = local_bits(current.data(), grid.width, grid.height,
                                   grid.boundary == Boundary::periodic, i);
            next[i] = plan[current.size() + 512 * plan[i] + bits];
        }
        current.swap(next);
        ++steps;
    }
    void step() override {
        kernel = "cpu_life";
        auto update = [&](unsigned, unsigned first, unsigned end) noexcept {
            for (int64_t y = first; y < end; ++y) {
                for (int64_t x = 0; x < grid.width; ++x) {
                    unsigned neighbors = 0;
                    for (int dy = -1; dy <= 1; ++dy)
                        for (int dx = -1; dx <= 1; ++dx)
                            if (dx || dy)
                                neighbors += sample(x + dx, y + dy);
                    auto i = y * grid.width + x;
                    next[i] = ((current[i] ? survival : birth) >> neighbors) & 1u;
#ifdef BIOSPHERE_TRACE
                    trace::record("life", i, unsigned(next[i]));
#endif
                }
            }
        };
        if (team)
            team->dispatch(update);
        else
            update(0, 0, grid.height);
        current.swap(next);
        ++steps;
    }
};
} // namespace
std::unique_ptr<Backend> cpu(Grid grid, std::span<const uint8_t> initial) {
    return cpu_rule(grid, initial, grid.birth, grid.survival);
}
std::unique_ptr<Backend> cpu_rule(Grid grid, std::span<const uint8_t> initial, uint16_t birth,
                                  uint16_t survival) {
    return std::make_unique<Cpu>(grid, initial, birth, survival);
}
} // namespace biosphere::life
