#pragma once
#include "compute/api/life.hpp"
#include "core/api.hpp"
#include "sdk/include/biosphere.h"
#include <algorithm>
#include <iostream>

namespace biosphere::sdk {
inline void check(bool ok, const std::string &msg) {
    if (!ok)
        throw std::runtime_error(msg);
}
inline unsigned bounded(const Json &v, unsigned limit, const char *name) {
    check(v.is_number_unsigned() && v.get<uint64_t>() <= limit, std::string("invalid ") + name);
    return v.get<unsigned>();
}
// Expand the complete finite input domain before any backend is selected.
// A wildcard overlaps a more specific row only if both emit the same bit.
inline Json expand_table(const Json &spec) {
    check(spec.is_object() && spec.size() == 9 && spec.at("schema") == "static-table.v1",
          "expected static-table.v1");
    const auto &inputs = spec.at("bindings");
    const auto &entries = spec.at("entries");
    const auto &fallback = spec.at("default");
    check(inputs.is_object() && inputs.size() <= 2 && entries.is_array() && entries.size() <= 64 &&
              fallback.is_boolean(),
          "invalid table bindings, entries or default");
    std::string alive, count;
    for (const auto &[key, input] : inputs.items()) {
        check(!key.empty() && key.size() <= 64 &&
                  key.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                                        "0123456789_") == std::string::npos,
              "invalid binding name");
        check(input == "self.alive" || input == "moore8.count", "unknown table input");
        auto &binding = input == "self.alive" ? alive : count;
        check(binding.empty(), "duplicate input binding");
        binding = key;
    }
    int table[2][9] = {};
    for (const auto &entry : entries) {
        check(entry.is_object() && entry.size() == 2 && entry.at("when").is_object(),
              "invalid table entry");
        int state = -1, neighbors = -1;
        for (const auto &[key, value] : entry.at("when").items()) {
            check(inputs.contains(key), "unbound match variable: " + key);
            if (key == alive) {
                check(value.is_boolean(), "expected Boolean cell state");
                state = value.get<bool>();
            } else {
                neighbors = static_cast<int>(bounded(value, 8, "neighbor count"));
            }
        }
        const auto &emit = entry.at("emit");
        if (!emit.is_boolean()) {
            check(emit.is_object() && emit.size() == 1 && emit.contains("var") &&
                      emit.at("var").is_string() && inputs.contains(emit.at("var").get<std::string>()),
                  "unbound output variable");
            check(emit.at("var") == alive, "expected Boolean output variable");
        }
        for (int a = 0; a <= 1; ++a)
            for (int n = 0; n <= 8; ++n) {
                if ((state >= 0 && state != a) || (neighbors >= 0 && neighbors != n))
                    continue;
                // Zero represents an unmatched row. Explicit false must still conflict.
                int value = (emit.is_boolean() ? emit.get<bool>() : a != 0) ? 1 : -1;
                check(!table[a][n] || table[a][n] == value, "conflicting table entries");
                table[a][n] = value;
            }
    }
    Json result = spec;
    for (auto key : {"bindings", "entries", "default"})
        result.erase(key);
    result["schema"] = "outer-totalistic.v1";
    for (int a = 0; a <= 1; ++a) {
        auto &list = result[a ? "survival" : "birth"] = Json::array();
        for (int n = 0; n <= 8; ++n)
            if (table[a][n] ? table[a][n] > 0 : fallback.get<bool>())
                list.push_back(static_cast<unsigned>(n));
    }
    return result;
}
inline BioRule lower(const Json &spec) {
    if (spec.is_object() && spec.contains("schema") && spec.at("schema") == "static-table.v1")
        return lower(expand_table(spec));
    check(spec.is_object() && spec.size() == 8 && spec.at("schema") == "outer-totalistic.v1" &&
              spec.at("boundary") == "periodic" && bounded(spec.at("width"), 16, "width") == 16 &&
              bounded(spec.at("height"), 16, "height") == 16,
          "expected periodic outer-totalistic.v1 16x16");
    auto mask = [](const Json &list) {
        check(list.is_array() && list.size() <= 9, "invalid rule table");
        unsigned bits = 0;
        for (auto &v : list) {
            unsigned bit = 1u << bounded(v, 8, "neighbor count");
            check(!(bits & bit), "duplicate neighbor count");
            bits |= bit;
        }
        return bits;
    };
    BioRule rule{sizeof(BioRule),
                 mask(spec.at("birth")),
                 mask(spec.at("survival")),
                 bounded(spec.at("steps"), 24, "steps"),
                 {}};
    const auto &cells = spec.at("cells");
    check(rule.stop && cells.is_array() && cells.size() <= 256, "invalid step or cell budget");
    for (auto &p : cells) {
        check(p.is_array() && p.size() == 2, "invalid coordinate");
        auto i = bounded(p[1], 15, "y") * 16 + bounded(p[0], 15, "x");
        check(!rule.initial[i], "duplicate cell");
        rule.initial[i] = 1;
    }
    return rule;
}
inline Json normalized(const BioRule &rule) {
    Json result = {{"schema", "outer-totalistic.v1"}, {"boundary", "periodic"},
                   {"width", 16u}, {"height", 16u}, {"steps", rule.stop},
                   {"birth", Json::array()}, {"survival", Json::array()}, {"cells", Json::array()}};
    for (unsigned n = 0; n <= 8; ++n) {
        if (rule.birth & (1u << n))
            result["birth"].push_back(n);
        if (rule.survival & (1u << n))
            result["survival"].push_back(n);
    }
    for (unsigned i = 0; i < 256; ++i)
        if (rule.initial[i])
            result["cells"].push_back({i % 16, i / 16});
    return result;
}

inline Json frame(unsigned tick, const uint8_t *data) {
    std::string bits;
    for (unsigned i = 0; i < 256; ++i) {
        check(data[i] <= 1, "nonbinary view");
        bits += char('0' + data[i]);
    }
    return {{"tick", tick}, {"bits", bits}};
}
inline Json portable(const fs::path &path, std::string_view target, life::Factory &factory) {
    auto spec = parse_json(read(path, 16384));
    auto r = lower(spec);
    if (spec.at("schema") == "static-table.v1")
        spec = normalized(r);
    life::Grid grid{16, 16, life::Boundary::periodic, r.birth, r.survival};
    auto worker = factory(grid, std::span<const uint8_t>(r.initial, sizeof(r.initial)));
    check(worker->name() == target, "required backend mismatch");
    Json frames = Json::array();
    for (unsigned t = 0; t <= r.stop; ++t) {
        if (t)
            worker->step();
        frames.push_back(frame(t, worker->cells().data()));
    }
    auto receipt = worker->receipt();
    check(receipt.steps == r.stop, "incomplete rule execution");
    return {{"schema", "sdk-run.v1"},
            {"operation", "outer-totalistic.v1"},
            {"rule_sha256", digest(spec.dump())},
            {"backend", target},
            {"device", receipt.device},
            {"kernel", receipt.kernel},
            {"steps", receipt.steps},
            {"birth_mask", r.birth},
            {"survival_mask", r.survival},
            {"frames", frames}};
}
} // namespace biosphere::sdk
