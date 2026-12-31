#include "compute/api/agent.hpp"
#include "compute/common/agent.h"
#include "core/api.hpp"
#include <iostream>

namespace biosphere::agent {
static void check(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid integer agent batch");
}
static uint64_t units(const Json &value) {
    check(value.is_number_unsigned() && value.get<uint64_t>() <= uint64_t(INT64_MAX));
    return value.get<uint64_t>();
}
static Json execute(const Json &groups) {
    check(groups.is_array() && groups.size() <= 512);
    Batch batch;
    auto &data = batch.data;
    for (const auto &group : groups) {
        check(group.is_array() && group.size() == 2);
        auto available = units(group[0]);
        const auto &claims = group[1];
        uint32_t start = data.size() / 16;
        check(claims.is_array() && !claims.empty() && claims.size() <= 8192 - start);
        uint32_t end = start + claims.size();
        Units demand{};
        for (const auto &claim : claims) {
            auto amount = units(claim);
            demand = plus_units(demand, {uint32_t(amount), uint32_t(amount >> 32), 0});
        }
        for (const auto &claim : claims) {
            auto amount = units(claim);
            data.insert(data.end(), {uint32_t(available), uint32_t(available >> 32), demand.lo,
                                     demand.mid, demand.hi, uint32_t(amount), uint32_t(amount >> 32),
                                     start, end, 0, 0, 0, 0, 0, 0, 0});
        }
    }
    accelerate(batch);
    Json grants = Json::array();
    for (size_t i = 0; i < data.size(); i += 16)
        grants.push_back(data[i + 14] | (uint64_t(data[i + 15]) << 32));
    return {{"grants", grants},
            {"placement", {{"backend", batch.backend}, {"device", batch.device},
                           {"runtime", batch.runtime}, {"group_width", batch.width},
                           {"operation", "agent.integer_shares.v1"},
                           {"dispatches", data.empty() ? 0 : 2},
                           {"device_buffer_bytes", data.size() * sizeof(uint32_t)}}}};
}
} // namespace biosphere::agent

int main() {
    try {
        std::string input;
        std::getline(std::cin, input);
        biosphere::agent::check(input.size() <= 256 * 1024);
        std::cout << biosphere::agent::execute(biosphere::parse_json(input)).dump() << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
