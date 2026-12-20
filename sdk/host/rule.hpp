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
inline BioRule lower(const Json &spec) {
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
