#include "compute/api/mesh.hpp"
#include "core/api.hpp"
#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>

namespace biosphere::mesh {
static void check(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid mesh projection batch");
}
static unsigned index(const Json &x, unsigned bound) {
    check(x.is_number_unsigned() && x.get<uint64_t>() < bound);
    return x.get<unsigned>();
}
static Json project(Device &gpu, const Json &request) {
    check(request.is_array() && request.size() == 2);
    const auto &edges = request[1];
    const unsigned n = index(request[0], 4097);
    check(n >= 3 && edges.is_array() && !edges.empty() && edges.size() <= 12288);
    const unsigned m = edges.size();
    std::vector<float> data(12*m + 5*n + 1);
    std::vector<std::vector<unsigned>> incidence(n);
    unsigned skipped = 0, divisor = 1;
    for (unsigned i = 0; i < m; ++i) {
        const auto &row = edges[i];
        check(row.is_array() && row.size() == 8);
        auto a = index(row[0], n), b = index(row[1], n);
        check(a < b);
        auto edge = data.data() + 10*i;
        for (unsigned j = 0; j < 6; ++j) {
            check(row[j+2].is_number());
            double x = row[j+2].get<double>();
            check(std::abs(x) <= 4e12 && (!x || std::abs(x) >= std::numeric_limits<float>::min()));
            edge[j] = float(x);
        }
        check(edge[2] >= 1e-12f && edge[4] >= 0 && edge[5] >= 0);
        if (edge[4])
            incidence[a].push_back(10*i+6);
        if (edge[5])
            incidence[b].push_back(10*i+8);
        skipped += !edge[4] && !edge[5];
    }
    unsigned offset = 0;
    for (unsigned i = 0; i < n; ++i) {
        divisor = std::max(divisor, unsigned(incidence[i].size()));
        for (auto pos : incidence[i])
            data[10*m+n+1+offset++] = pos;
        data[10*m+i+1] = offset;
    }
    gpu.execute(data, n, m);
    Json shifts = Json::array();
    for (unsigned i = 0; i < n; ++i) {
        const auto *v = data.data() + 12*m+n+1+4*i;
        double x = double(v[0]) + v[2], y = double(v[1]) + v[3];
        check(std::isfinite(x) && std::isfinite(y));
        shifts.push_back({x/divisor, y/divisor});
    }
    return {{"shifts", shifts}, {"fixed_pairs", skipped}, {"divisor", divisor},
            {"device_buffer_bytes", data.size()*sizeof(float)}, {"dispatches", gpu.dispatches}};
}
} // namespace biosphere::mesh

int main() {
    using namespace biosphere;
    try {
        auto gpu = mesh::accelerator();
        Json info = {{"backend", gpu->backend}, {"device", gpu->device}, {"runtime", gpu->runtime},
                     {"group_width", gpu->width}, {"operation", "mesh.jacobi32.v1"}};
        std::cout << info.dump() << std::endl;
        std::string line;
        while (std::getline(std::cin, line)) {
            mesh::check(line.size() <= 4*1024*1024 && gpu->dispatches < 8192);
            std::cout << mesh::project(*gpu, parse_json(line)).dump() << std::endl;
        }
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
