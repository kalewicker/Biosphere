// B05 Level 1 executable. Share the native CPU kernel, return the scalar endpoint
// and all counts, and leave checkpointing to the native campaign treatment.
#include "compute/api/life.hpp"
#include "core/api.hpp"
#include <iostream>
#include <vector>

int main(int argc, char **argv) {
    using namespace biosphere;
    if (argc != 3)
        return 2;
    try {
        const auto job = parse_json(read(argv[1]));
        const auto &p = job.at("parameters");
        auto boundary = p.at("boundary").get<std::string>();
        if (boundary != "periodic" && boundary != "fixed_zero")
            return 2;
        life::Grid grid{
            11, 9, boundary == "periodic" ? life::Boundary::periodic : life::Boundary::fixed_zero};
        std::vector<uint8_t> cells(grid.size());
        for (auto &cell : p.at("cells")) {
            auto x = cell.at(0).get<unsigned>(), y = cell.at(1).get<unsigned>();
            if (x >= grid.width || y >= grid.height)
                return 2;
            cells[y * grid.width + x] = 1;
        }
        auto backend = life::cpu(grid, cells);
        Json counts = Json::array({backend->count()});
        for (unsigned i = 0; i < 12; ++i) {
            backend->step();
            counts.push_back(backend->count());
        }
        Json result = {{"protocol", 1},
                       {"run_id", job.at("run_id")},
                       {"attempt_id", job.at("attempt_id")},
                       {"value", counts.back()}};
        publish(fs::path(argv[2]) / "evidence.json", Json{{"counts", counts}}.dump() + "\n");
        publish(fs::path(argv[2]) / "result.json", result.dump() + "\n");
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
