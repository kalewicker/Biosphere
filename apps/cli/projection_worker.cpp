// MET12. Time complete synchronous batches, retaining the first over-budget tick.
#include "compute/api/field.hpp"
#include "compute/api/life.hpp"
#include <array>
#include <charconv>
#include <chrono>
#include <cmath>
#include <cstring>
#include <iostream>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {
using namespace biosphere;
constexpr unsigned side = 32, sites = side * side, limit = 2048;
constexpr int64_t deadline = 12000000;
using Seed = std::array<uint8_t, sites>;
using Mask = std::array<uint8_t, sites / 8>;
using Clock = std::chrono::steady_clock;

struct Frame {
    std::array<Mask, 8> masks{};
    std::array<uint8_t, 2> equal{};
    int64_t elapsed = 0;
};

struct Life {
    std::unique_ptr<life::Backend> backend;
    std::span<const uint8_t> cells;
    explicit Life(const Seed &seed)
        : backend(life::cpu({side, side, life::Boundary::periodic}, seed)), cells(backend->cells()) {}
    void step() {
        backend->step();
        cells = backend->cells();
    }
    unsigned project(unsigned i) const { return cells[i] ? 3 : 0; }
};

struct Field {
    std::array<field::Cell, sites> initial{};
    std::unique_ptr<field::Backend> backend;
    std::span<const field::Cell> cells;
    explicit Field(const Seed &seed) : cells(initial) {
        for (unsigned i = 0; i < sites; ++i)
            if (seed[i])
                initial[i] = {0.5f, 0.25f};
        backend = field::cpu({side, side}, initial);
    }
    void step() { cells = backend->step(); }
    unsigned project(unsigned i) const {
        auto [u, v] = cells[i];
        if (!std::isfinite(u) || !std::isfinite(v))
            throw std::runtime_error("nonfinite field");
        return unsigned(v >= 0.125f) + 2 * unsigned(v >= 0.0625f);
    }
};

template <class Model> void run(unsigned steps) {
    std::array<Seed, 4> input;
    for (auto &seed : input) {
        if (!std::cin.read(reinterpret_cast<char *>(seed.data()), sites))
            throw std::runtime_error("missing seed");
        for (auto value : seed)
            if (value > 1)
                throw std::runtime_error("invalid seed");
    }
    if (std::cin.peek() != std::char_traits<char>::eof())
        throw std::runtime_error("unexpected seed data");
    // Construct in place. Field spans initially reference their own seed storage.
    Model models[]{Model(input[0]), Model(input[1]), Model(input[2]), Model(input[3])};
    std::vector<Frame> frames(limit + 1);
    auto start = Clock::now();
    unsigned last = 0;
    for (unsigned tick = 0; tick <= limit; ++tick) {
        auto &frame = frames[tick];
        for (unsigned arm = 0; arm < 4; ++arm) {
            auto &model = models[arm];
            if (tick)
                model.step();
            for (unsigned i = 0; i < sites; ++i) {
                auto bits = model.project(i);
                for (unsigned p = 0; p < 2; ++p)
                    if (bits & (1u << p))
                        frame.masks[2 * arm + p][i / 8] |= 1u << (i % 8);
            }
            if (arm % 2)
                frame.equal[arm / 2] = std::memcmp(model.cells.data(), models[arm - 1].cells.data(),
                                                  model.cells.size_bytes()) == 0;
        }
        if (!tick)
            start = Clock::now();
        else
            frame.elapsed =
                std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
        last = tick;
        if (steps ? tick == steps : tick >= 32 && frame.elapsed > deadline)
            break;
    }
    for (unsigned tick = 0; tick <= last; ++tick) {
        const auto &frame = frames[tick];
        std::cout.write(reinterpret_cast<const char *>(&frame.elapsed), sizeof(frame.elapsed));
        std::cout.write(reinterpret_cast<const char *>(frame.equal.data()), 2);
        for (auto &mask : frame.masks)
            std::cout.write(reinterpret_cast<const char *>(mask.data()), mask.size());
    }
    if (!std::cout.flush())
        throw std::runtime_error("projection write failed");
}
} // namespace

int main(int argc, char **argv) {
#ifdef _WIN32
    if (_setmode(_fileno(stdin), _O_BINARY) == -1 || _setmode(_fileno(stdout), _O_BINARY) == -1)
        return 1;
#endif
    try {
        if (argc != 3)
            return 2;
        unsigned steps;
        std::string_view count(argv[2]), kind(argv[1]);
        auto end = count.data() + count.size();
        auto result = std::from_chars(count.data(), end, steps);
        if (result.ec != std::errc{} || result.ptr != end || steps > limit)
            return 2;
        if (kind == "life")
            run<Life>(steps);
        else if (kind == "field")
            run<Field>(steps);
        else
            return 2;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
