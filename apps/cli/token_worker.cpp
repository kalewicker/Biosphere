#include "compute/api/token.hpp"
#include <algorithm>
#include "core/api.hpp"
#include <iostream>

namespace biosphere::token {
static void check(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid integer token batch");
}
static uint64_t units(const Json &value) {
    check(value.is_number_unsigned() && value.get<uint64_t>() <= uint64_t(INT64_MAX));
    return value.get<uint64_t>();
}
static uint32_t coefficient(const Json &v) {
    auto x = units(v);
    check(x <= INT32_MAX);
    return uint32_t(x);
}
static Json execute(const Json &input) {
    check(input.is_array() && input.size() == 2);
    const auto &stocks = input[0], &rows = input[1];
    for (auto p : {&stocks, &rows})
        check(p->is_array() && !p->empty() && p->size() <= 128);
    uint32_t n = rows.size(), m = stocks.size();
    Batch batch;
    auto &data = batch.data;
    data.resize(2 + 4 * n);
    data[0] = n;
    data[1] = m;
    for (const auto &v : stocks) {
        auto x = units(v);
        data.insert(data.end(), {uint32_t(x), uint32_t(x >> 32)});
    }
    std::vector<uint32_t> owner(m, n);
    for (uint32_t i = 0; i < n; ++i) {
        const auto &row = rows[i];
        check(row.is_array() && row.size() == 1 + 3 * m);
        data[2 + 4 * i] = i;
        data[3 + 4 * i] = coefficient(row[0]);
        for (uint32_t j = 0; j < m; ++j) {
            auto cost = coefficient(row[1 + 3 * j]);
            data.insert(data.end(), {cost, coefficient(row[2 + 3 * j]), coefficient(row[3 + 3 * j])});
            if (!cost)
                continue;
            if (owner[j] != n) {
                auto a = data[2 + 4 * owner[j]], b = data[2 + 4 * i];
                if (a != b)
                    for (uint32_t t = 0; t <= i; ++t)
                        if (data[2 + 4 * t] == std::max(a, b))
                            data[2 + 4 * t] = std::min(a, b);
            }
            owner[j] = i;
        }
    }
    accelerate(batch);
    Json decisions = Json::array();
    for (uint32_t i = 0; i < n; ++i)
        decisions.push_back({bool(data[4 + 4 * i]), data[5 + 4 * i]});
    return {{"decisions", decisions},
            {"placement", {{"backend", batch.backend}, {"device", batch.device},
                           {"runtime", batch.runtime}, {"group_width", batch.width},
                           {"operation", "token.reserve.v1"},
                           {"dispatches", 2},
                           {"device_buffer_bytes", data.size() * sizeof(uint32_t)}}}};
}
} // namespace biosphere::token

int main() {
    try {
        std::string input;
        std::getline(std::cin, input);
        biosphere::token::check(input.size() <= 1024 * 1024);
        std::cout << biosphere::token::execute(biosphere::parse_json(input)).dump() << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
