#include "compute/api/hypergraph.hpp"
#include <algorithm>
#include <cstring>
#include <random>
#include <stdexcept>
using namespace biosphere::hypergraph;

void check(bool ok) {
    if (!ok)
        throw std::runtime_error("sparse mismatch");
}

int main([[maybe_unused]] int argc, char **) {
#ifdef BIOSPHERE_ACCELERATOR
    auto engine = accelerator();
#else
    auto engine = cpu();
    if (argc == 2)
        check(engine->configure_cpu(7) == 7);
#endif
    auto reference = cpu();
    auto compare = [&](Edges input) {
        auto expected = reference->apply(input, false, 0);
        auto actual = engine->sparse(input);
        auto n = input.size();
        check(actual.output.size() == n &&
              !std::memcmp(actual.output.data(), expected.output.data(), n * sizeof(Edge)));
        size_t k = 0;
        for (size_t i = 0; i < n; ++i)
            for (size_t j = 0; j < n; ++j) {
                if (input[i].c != input[j].a) {
                    check(expected.marks[i * n + j] == absent);
                    continue;
                }
                check(actual.pairs.at(2 * k) == i && actual.pairs.at(2 * k + 1) == j);
                check(actual.marks.at(k++) == expected.marks[i * n + j]);
            }
        check(actual.pairs.size() == 2 * k && actual.marks.size() == k);
    };
    compare({{1, 0, 1, 2}});
    compare({{1, 0, 1, 0}, {2, 0, 1, 2}, {7, 2, 3, 0}});
    Edges h1 = {{10, 0, 1, 2}, {20, 2, 3, 4}, {30, 2, 5, 6}, {40, 7, 8, 9}, {50, 9, 10, 11}};
    compare(h1);
    auto fixture = engine->sparse(h1);
    check(fixture.pairs == std::vector<uint32_t>{0, 1, 0, 2, 3, 4});
    check(fixture.marks == std::vector<uint32_t>{accepted, rejected, accepted});
    // Keep edge count fixed while concentrating the same number of pins.
    // One shared join node yields a quadratic number of matches.
    for (unsigned degree : {1, 8, 64, 128}) {
        Edges fan;
        for (unsigned i = 0; i < 128; ++i)
            fan.push_back({i, i, 256 + i, 512 + i / degree});
        for (unsigned i = 0; i < 128; ++i)
            fan.push_back({128 + i, 512 + i / degree, 768 + i, 1024 + i});
        compare(fan);
        auto batch = engine->sparse(fan);
        check(batch.marks.size() == 128 * degree);
        check(std::count(batch.marks.begin(), batch.marks.end(), accepted) == 128);
    }
    Edges chain;
    for (unsigned i = 0; i < 63; ++i)
        chain.push_back({i * 3, i, 100 + i, i + 1});
    compare(chain);
    std::mt19937 rng(438);
    for (unsigned count = 1; count <= 64; ++count) {
        Edges input;
        auto node = [&]() { return uint32_t(rng() % 13); };
        for (unsigned i = 0; i < count; ++i)
            input.push_back({i * 7, node(), node(), node()});
        compare(input);
    }
    Edges hub(4097);
    for (unsigned i = 0; i < hub.size(); ++i)
        hub[i].id = i;
    try {
        engine->sparse(hub);
        return 1;
    } catch (const std::length_error &) {
    }
    try {
        engine->apply(hub, false, 0);
        return 1;
    } catch (const std::length_error &) {
    }
    try {
        engine->sparse(Edges{{1, 0, 1, 2}, {1, 2, 3, 4}});
        return 1;
    } catch (const std::invalid_argument &) {
    }
}
