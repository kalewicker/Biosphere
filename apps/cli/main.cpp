#include "core/api.hpp"
#include <iostream>
#include <string_view>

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
            std::cout << compile(read(argv[2])).dump() << '\n';
        } else if (command == "run" && argc == 6 && std::string_view(argv[4]) == "--engine") {
            return run(argv[2], argv[3], argv[5]) ? 0 : 1;
        } else if (command == "resume" && argc == 5 && std::string_view(argv[3]) == "--engine") {
            return resume(argv[2], argv[4]) ? 0 : 1;
        } else if ((command == "report" || command == "reindex") && argc == 3) {
            return report(argv[2]) ? 0 : 1;
        } else {
            std::cerr << "Usage: biosphere version | validate RECIPE | plan RECIPE [--dry-run]\n"
                      << "       biosphere run RECIPE NEW_CAMPAIGN --engine EXECUTABLE\n"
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
