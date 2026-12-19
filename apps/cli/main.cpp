#include "core/api.hpp"
#include "engines/lattice/life.hpp"
#include <iostream>
#include <string_view>

#include <charconv>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif
static biosphere::fs::path worker_path() {
    namespace fs = std::filesystem;
#ifdef __APPLE__
    uint32_t size = 0;
    _NSGetExecutablePath(nullptr, &size);
    std::string path(size, '\0');
    if (_NSGetExecutablePath(path.data(), &size))
        throw std::runtime_error("cannot locate worker");
    return fs::canonical(path.c_str()).parent_path() / "biosphere-life";
#else
    return fs::canonical("/proc/self/exe").parent_path() / "biosphere-life";
#endif
}
int main(int argc, char **argv) {
    using namespace biosphere;
    const std::string_view command = argc > 1 ? argv[1] : "";
    try {
        if (command == "version" && argc == 2)
            std::cout << "Biosphere " << BIOSPHERE_VERSION << '\n';
        else if (command == "validate" && argc == 3) {
            auto lock = compile(read(argv[2]));
            std::cout << "valid: " << lock.at("jobs").size() << " jobs\n";
        } else if (command == "plan" &&
                   (argc == 3 || (argc == 4 && std::string_view(argv[3]) == "--dry-run"))) {
            auto plan = compile(read(argv[2]));
            if (plan.at("profile") == "life")
                life::select_worker(plan, worker_path());
            std::cout << plan.dump() << '\n';
        } else if (command == "run" && argc == 4) {
            return run_life(argv[2], argv[3], worker_path()) ? 0 : 1;
        } else if (command == "restore" && argc == 5) {
            int tick = 0;
            std::string_view arg = argv[3];
            auto [end, error] = std::from_chars(arg.begin(), arg.end(), tick);
            if (error != std::errc{} || end != arg.end() || tick < 0)
                throw std::runtime_error("invalid restore tick");
            return run_life(fs::path(argv[2]) / "study.yaml", argv[4], worker_path(), argv[2], tick)
                       ? 0
                       : 1;
        } else if (command == "run" && argc == 6 && std::string_view(argv[4]) == "--engine") {
            return run(argv[2], argv[3], argv[5]) ? 0 : 1;
        } else if (command == "resume" && argc == 5 && std::string_view(argv[3]) == "--engine") {
            return resume(argv[2], argv[4]) ? 0 : 1;
        } else if ((command == "report" || command == "reindex") && argc == 3) {
            return report(argv[2]) ? 0 : 1;
        } else {
            std::cerr << "Usage: biosphere version | validate RECIPE | plan RECIPE [--dry-run]\n"
                      << "       biosphere run RECIPE NEW_CAMPAIGN [--engine EXECUTABLE]\n"
                      << "       biosphere restore LIFE_CAMPAIGN TICK NEW_CAMPAIGN\n"
                      << "       biosphere resume CAMPAIGN --engine EXECUTABLE\n"
                      << "       biosphere report CAMPAIGN | reindex CAMPAIGN\n";
            return command == "--help" ? 0 : 2;
        }
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
