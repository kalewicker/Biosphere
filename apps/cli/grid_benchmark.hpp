#pragma once
#include "compute/api/field.hpp"
#include "compute/api/life.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <vector>

namespace biosphere::grids {
using Clock = std::chrono::steady_clock;
using Json = nlohmann::json;
constexpr unsigned steps = 8;
inline auto elapsed(Clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
}
inline void require(bool ok) {
    if (!ok)
        throw std::runtime_error("grid benchmark contract failed");
}

// All square workloads repeat a periodic 32x32 tile. The odd Life fixture
// instead uses its entire torus. Evolve the oracle independently of the worker.
template <class T, class Update>
auto evolve(std::vector<T> tile, unsigned w, unsigned h, Update update) {
    std::vector<std::vector<T>> frames{tile};
    for (unsigned t = 0; t < steps; ++t) {
        for (unsigned y = 0; y < h; ++y)
            for (unsigned x = 0; x < w; ++x)
                tile[y * w + x] = update([&](int dx, int dy) {
                    return frames.back()[((y + h + dy) % h) * w + (x + w + dx) % w];
                });
        frames.push_back(tile);
    }
    return frames;
}

template <class Trial> Json measure(Json result, bool paired, Trial trial) {
    result["steps"] = steps;
    result["cold"] = trial(false, 1);
    result["warmup"].push_back(trial(false, steps));
    if (paired)
        result["warmup"].push_back(trial(true, steps));
    for (unsigned i = 0; i < 6; ++i) {
        for (unsigned j = 0; j < (paired ? 2u : 1u); ++j) {
            auto row = trial(paired && (i + j) % 2, steps);
            row["pair"] = i;
            result["trials"].push_back(row);
        }
    }
    return result;
}

inline Json benchmark(life::Factory &factory, std::string_view backend, std::string_view size) {
    require(size == "127" || size == "1024" || size == "4096");
    unsigned w = size == "127" ? 127 : size == "1024" ? 1024 : 4096;
    life::Grid grid{w, w == 127 ? 131u : w, life::Boundary::periodic};
    unsigned a = w == 127 ? w : 32, b = w == 127 ? grid.height : 32;
    std::vector<uint8_t> tile(a * b);
    uint32_t seed = 42;
    for (auto &v : tile) {
        seed = 1664525u * seed + 1013904223u;
        v = seed >> 31;
    }
    auto frames = evolve(tile, a, b, [](auto at) {
        int n = 0;
        for (int y = -1; y <= 1; ++y)
            for (int x = -1; x <= 1; ++x)
                if (x || y)
                    n += at(x, y);
        return n == 3 || (n == 2 && at(0, 0));
    });
    auto index = [&](size_t i) { return (i / w % b) * a + i % w % a; };
    std::vector<uint8_t> initial(grid.size());
    for (size_t i = 0; i < initial.size(); ++i)
        initial[i] = tile[index(i)];
    return measure({{"id", "B01"},
                    {"width", w},
                    {"height", grid.height},
                    {"backend", backend},
                    {"precision", "uint8"}},
                   true, [&](bool preview, unsigned count) {
                       std::vector<uint8_t> pages[2];
                       if (preview)
                           for (auto &page : pages)
                               page.resize(grid.size());
                       auto start = Clock::now();
                       auto engine = factory(grid, initial);
                       auto setup = elapsed(start);
                       require(engine->name() == backend);
                       std::vector<int64_t> dispatch(count);
                       start = Clock::now();
                       for (unsigned t = 0; t < count; ++t) {
                           auto launch = Clock::now();
                           engine->step();
                           dispatch[t] = elapsed(launch);
                           if (preview) {
                               auto cells = engine->cells();
                               require(cells.size() == grid.size());
                               std::copy(cells.begin(), cells.end(), pages[t % 2].begin());
                           }
                       }
                       auto duration = elapsed(start);
                       auto info = engine->receipt();
                       require(info.steps == count);
                       auto check = [&](std::span<const uint8_t> cells, unsigned t) {
                           require(cells.size() == grid.size());
                           unsigned live = 0;
                           for (size_t i = 0; i < cells.size(); ++i) {
                               require(cells[i] == frames[t][index(i)]);
                               live += cells[i];
                           }
                           return live;
                       };
                       auto live = check(engine->cells(), count);
                       require(engine->count() == live);
                       if (preview) {
                           check(pages[0], count - 1);
                           check(pages[1], count);
                       }
                       return Json{{"preview_bytes", preview ? grid.size() * count : 0},
                                   {"setup_ns", setup},
                                   {"elapsed_ns", duration},
                                   {"dispatch_ns", dispatch},
                                   {"live", live},
                                   {"device", info.device},
                                   {"runtime", info.runtime},
                                   {"group_width", info.group_width},
                                   {"buffer_bytes", info.buffer_bytes}};
                   });
}

inline Json benchmark(field::Factory &factory, std::string_view backend, std::string_view size) {
    require(size == "512" || size == "2048" || size == "4096");
    unsigned w = size == "512" ? 512 : size == "2048" ? 2048 : 4096;
    field::Grid grid{w, w};
    struct Pair {
        double u = 1, v = 0;
    };
    std::vector<Pair> tile(32 * 32);
    for (unsigned y = 9; y < 23; ++y)
        for (unsigned x = 11; x < 21; ++x)
            tile[y * 32 + x] = {0.5, 0.25};
    auto frames = evolve(tile, 32, 32, [](auto at) {
        auto c = at(0, 0);
        double du = -4 * c.u, dv = -4 * c.v;
        for (auto n : {at(-1, 0), at(0, -1), at(1, 0), at(0, 1)}) {
            du += n.u;
            dv += n.v;
        }
        double reaction = c.u * c.v * c.v;
        return Pair{c.u + 0.16 * du - reaction + 0.035 * (1 - c.u),
                    c.v + 0.08 * dv + reaction - 0.10 * c.v};
    });
    auto index = [&](size_t i) { return (i / w % 32) * 32 + i % 32; };
    std::vector<field::Cell> initial(grid.size());
    for (size_t i = 0; i < initial.size(); ++i) {
        auto p = tile[index(i)];
        initial[i] = {float(p.u), float(p.v)};
    }
    auto bytes = grid.size() * sizeof(field::Cell);
    auto staging = backend == "cuda" || backend == "rocm" ? bytes : 0;
    return measure({{"id", "B02"},
                    {"width", w},
                    {"height", w},
                    {"backend", backend},
                    {"precision", "float32x2"},
                    {"staging_bytes", staging},
                    {"grid_buffer_bytes", 2 * bytes}},
                   false, [&](bool, unsigned count) {
                       auto start = Clock::now();
                       auto engine = factory(grid, initial);
                       auto setup = elapsed(start);
                       require(engine->name == backend);
                       std::span<const field::Cell> result;
                       start = Clock::now();
                       for (unsigned t = 0; t < count; ++t)
                           result = engine->step();
                       auto duration = elapsed(start);
                       require(engine->completed == count && result.size() == grid.size());
                       double peak = 0, ratio = 0, sum = 0;
                       auto compare = [&](float value, double ref) {
                           double error = std::abs(value - ref);
                           double fraction = error / (2e-6 + 2e-5 * std::abs(ref));
                           require(fraction <= 1);
                           peak = std::max(peak, error);
                           ratio = std::max(ratio, fraction);
                           sum += error * error;
                       };
                       for (size_t i = 0; i < result.size(); ++i) {
                           auto p = frames[count][index(i)];
                           compare(result[i].u, p.u);
                           compare(result[i].v, p.v);
                       }
                       return Json{{"setup_ns", setup},
                                   {"elapsed_ns", duration},
                                   {"device", engine->device},
                                   {"runtime", engine->runtime},
                                   {"group_width", engine->group_width},
                                   {"max_abs", peak},
                                   {"max_fraction", ratio},
                                   {"rms", std::sqrt(sum / (2 * grid.size()))}};
                   });
}
} // namespace biosphere::grids
