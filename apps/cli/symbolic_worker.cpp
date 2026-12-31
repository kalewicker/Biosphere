#include "compute/api/symbolic.hpp"
#include "core/api.hpp"
#include <algorithm>
#include <iostream>

namespace biosphere::symbolic {
static void check(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid symbolic matcher batch");
}
static unsigned number(const Json &v, unsigned bound) {
    check(v.is_number_unsigned() && v.get<uint64_t>() < bound);
    return v.get<unsigned>();
}
class Matcher {
    std::vector<unsigned> data;
    unsigned nodes = 0, stride = 2, base = 0;

  public:
    explicit Matcher(const Json &patterns) {
        check(patterns.is_array() && patterns.size() <= 128);
        data.resize(5 + patterns.size());
        data[1] = patterns.size();
        unsigned r = 4, total = 0;
        for (const auto &pattern : patterns) {
            check(pattern.is_array() && !pattern.empty() && pattern.size() <= 4096 - total);
            total += pattern.size();
            stride = std::max(stride, 2 + unsigned(pattern.size()));
            data[r++] = data.size();
            unsigned i = 0;
            for (const auto &row : pattern) {
                check(row.is_array() && row.size() == 3);
                unsigned parent = number(row[0], i ? i : 1), slot = number(row[1], 8);
                unsigned test = number(row[2], 129 + i);
                check(i || (test && !slot));
                data.insert(data.end(), {parent, slot, test});
                ++i;
            }
        }
        data[r] = data.size();
        data[2] = stride;
        data[3] = base = data.size();
    }
    Json append(Device &gpu, const Json &rows) {
        check(rows.is_array() && !rows.empty() && rows.size() <= 16384 - nodes);
        unsigned first = nodes;
        for (const auto &row : rows) {
            check(row.is_array() && !row.empty() && row.size() <= 9);
            unsigned symbol = number(row[0], 129);
            check(symbol > 0);
            data.push_back(symbol);
            data.push_back(row.size() - 1);
            for (size_t i = 1; i < row.size(); ++i)
                data.push_back(number(row[i], nodes));
            data.resize(base + 10 * ++nodes);
        }
        data[0] = nodes;
        unsigned scratch = data.size();
        data.resize(scratch + stride * std::min(128u, nodes - first));
        Json matches = Json::array();
        for (unsigned start = first; start < nodes; start += 128) {
            unsigned count = std::min(128u, nodes - start);
            gpu.execute(data, start, count);
            for (unsigned i = 0; i < count; ++i)
                matches.push_back({data[scratch + i*stride], data[scratch + i*stride + 1]});
        }
        auto bytes = data.size() * sizeof(unsigned);
        data.resize(scratch);
        return {{"matches", matches}, {"dispatches", gpu.dispatches}, {"device_buffer_bytes", bytes}};
    }
};
} // namespace biosphere::symbolic

int main() {
    using namespace biosphere;
    try {
        auto gpu = symbolic::accelerator();
        Json info = {{"backend", gpu->backend}, {"device", gpu->device}, {"runtime", gpu->runtime},
                     {"group_width", gpu->width}, {"operation", "symbolic.match.v1"}};
        std::cout << info.dump() << std::endl;
        std::string line;
        symbolic::check(bool(std::getline(std::cin, line)) && line.size() <= 256*1024);
        symbolic::Matcher matcher(parse_json(line));
        while (std::getline(std::cin, line)) {
            symbolic::check(line.size() <= 2*1024*1024);
            std::cout << matcher.append(*gpu, parse_json(line)).dump() << std::endl;
        }
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
