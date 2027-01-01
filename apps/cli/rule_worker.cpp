#include "compute/api/life.hpp"
#include <array>
#include <charconv>
#include <iostream>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include <stdexcept>
#include <string_view>

namespace {
unsigned parse(std::string_view arg, unsigned limit) {
    unsigned value = 0;
    auto [end, ec] = std::from_chars(arg.data(), arg.data() + arg.size(), value);
    if (ec != std::errc{} || end != arg.data() + arg.size() || value > limit)
        throw std::invalid_argument("invalid rule worker argument");
    return value;
}
} // namespace

// E07 binary transport: one 16x16 byte grid in, initial and all subsequent grids out.
int main(int argc, char **argv) {
#ifdef _WIN32
    if (_setmode(_fileno(stdin), _O_BINARY) == -1 || _setmode(_fileno(stdout), _O_BINARY) == -1)
        return 1;
#endif
    using namespace biosphere::life;
    try {
        if (argc != 4)
            throw std::invalid_argument("expected birth mask, survival mask and update count");
        auto b = parse(argv[1], 511), s = parse(argv[2], 511), steps = parse(argv[3], 24);
        std::array<uint8_t, 256> cells{};
        if (!b || (b & 1) || !std::cin.read(reinterpret_cast<char *>(cells.data()), cells.size()) ||
            std::cin.peek() != std::char_traits<char>::eof())
            throw std::invalid_argument("expected nonzero even birth mask and 256 cells");
        auto backend = cpu_rule({16, 16, Boundary::periodic}, cells, b, s);
        for (unsigned t = 0; t <= steps; ++t) {
            if (t)
                backend->step();
            auto frame = backend->cells();
            std::cout.write(reinterpret_cast<const char *>(frame.data()), frame.size());
        }
        if (!std::cout.flush() || backend->receipt().steps != steps)
            return 1;
    } catch (const std::exception &err) {
        std::cerr << err.what() << '\n';
        return 2;
    }
}
