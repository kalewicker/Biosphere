#pragma once
#include "compute/api/hypergraph.hpp"
#include "core/cpu_threads.hpp"
#include <chrono>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <string_view>

namespace biosphere::hypergraph {
inline nlohmann::json benchmark(Factory &factory, std::string_view backend, std::string_view size,
                                std::string_view shape, const char *threads = nullptr) {
    using Clock = std::chrono::steady_clock;
    auto elapsed = [](auto start) {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
    };
    auto check = [](bool ok) {
        if (!ok)
            throw std::runtime_error("B03 validation failed");
    };
    check(size == "10000" || size == "100000" || size == "1000000");
    check(shape == "regular" || shape == "skewed");
    unsigned n = size == "10000" ? 10000 : size == "100000" ? 100000 : 1000000;
    Edges input;
    input.reserve(n);
    // Disjoint complete bipartite joins. Increasing middle labels ensure
    // every join matches. The diagonal wins in each component.
    auto components = [&](auto visit) {
        for (unsigned i = 0; i < n;) {
            bool hub = shape == "skewed" && i % 100 == 0;
            unsigned left = hub ? 1 : 2, right = hub ? 63 : 2;
            visit(i, left, right);
            i += left + right;
        }
    };
    components([&](unsigned first, unsigned left, unsigned right) {
        for (unsigned i = first; i < first + left + right; ++i) {
            bool source = i < first + left;
            input.push_back({i + 1, source ? n + i : first, 2 * n + i, source ? first : n + i});
        }
    });
    const auto requested = threads ? parse_json(threads) : Json(nullptr);
    auto trial = [&]() {
        auto start = Clock::now();
        auto engine = factory();
        unsigned actual = threads ? configure_cpu_threads(*engine, requested) : 0;
        auto setup = elapsed(start);
        check(engine->name == backend);
        start = Clock::now();
        auto batch = engine->sparse(input);
        auto duration = elapsed(start);
        check(batch.output.size() == n);
        unsigned k = 0, accepted_count = 0;
        components([&](unsigned first, unsigned left, unsigned right) {
            for (unsigned i = 0; i < left; ++i)
                for (unsigned j = 0; j < right; ++j) {
                    check(batch.pairs.at(2 * k) == first + i &&
                          batch.pairs.at(2 * k + 1) == first + left + j);
                    check(batch.marks.at(k++) == (i == j ? accepted : rejected));
                    accepted_count += i == j;
                }
            for (unsigned i = 0; i < left + right; ++i) {
                auto row = first + i;
                auto partner = i < left ? row + left : i < 2 * left ? row - left : row;
                auto e = batch.output[row];
                check(e.id == input[row].id && e.a == input[row].a && e.b == input[partner].b &&
                      e.c == input[row].c);
            }
        });
        check(batch.pairs.size() == 2 * k && batch.marks.size() == k && engine->dispatches > 0);
        Json row = {{"device", engine->device},
                              {"runtime", engine->runtime},
                              {"group_width", engine->group_width},
                              {"dispatches", engine->dispatches},
                              {"rounds", batch.rounds},
                              {"setup_ns", setup},
                              {"elapsed_ns", duration},
                              {"peak_payload_bytes", batch.peak_bytes},
                              {"candidates", k},
                              {"committed", accepted_count}};
        if (threads)
            row["cpu_threads"] = actual;
        return row;
    };
    nlohmann::json result = {{"id", "B03"},
                             {"edges", n},
                             {"backend", backend},
                             {"shape", shape},
                             {"precision", "uint32"}};
    if (threads)
        result["cpu_threads"] = requested;
    result["cold"] = trial();
    result["warmup"] = trial();
    for (unsigned i = 0; i < 6; ++i)
        result["trials"].push_back(trial());
    return result;
}
} // namespace biosphere::hypergraph
