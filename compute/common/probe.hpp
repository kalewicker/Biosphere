#pragma once
#include <array>
#include <cstdint>
#include <iostream>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <string>

namespace probe {
using json = nlohmann::json;
constexpr unsigned count = 257, width = 64, groups = (count + width - 1) / width;
using Words = std::array<uint32_t, groups * width>;
constexpr uint32_t guard = 0xdeadbeef;
template <class Dispatch> int run(const char *backend, Dispatch dispatch) {
    json receipt{{"protocol", 1},     {"backend", backend},   {"operation", "affine_u32"},
                 {"length", count},   {"group_width", width}, {"groups", groups},
                 {"status", "failed"}};
    try {
        Words words;
        words.fill(guard);
        for (unsigned i = 0; i < count; ++i)
            words[i] = i;
        dispatch(words, receipt);
        for (unsigned i = 0; i < words.size(); ++i) {
            const uint32_t expected = i < count ? 3 * i + 7 : guard;
            if (words[i] != expected)
                throw std::runtime_error("incorrect word at " + std::to_string(i));
        }
        receipt["output"] = json::array();
        for (unsigned i = 0; i < count; ++i)
            receipt["output"].push_back(words[i]);
        receipt["status"] = "passed";
    } catch (const std::exception &e) {
        receipt["error"] = e.what();
    }
    std::cout << receipt.dump() << '\n';
    return receipt.at("status") == "passed" ? 0 : 1;
}
} // namespace probe
