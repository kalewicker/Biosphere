#pragma once
#include "core/api.hpp"
#include <cstdint>
#include <vector>

namespace biosphere::sdk {
Json compile_regional(const std::string &source);
Json run_increments(const Json &program, const fs::path &world, const fs::path &previous);

struct Schedule {
    struct Override {
        unsigned first, until;
        uint8_t owner;
        std::vector<unsigned> sites;
    };
    std::vector<Override> overrides;
    unsigned size;
    uint8_t fallback;
    Schedule(const Json &program, unsigned width, unsigned height);
    std::vector<uint8_t> resolve(unsigned tick) const;
    static std::string record(const std::vector<uint8_t> &owners);
};
} // namespace biosphere::sdk
