#include <chrono>
#include <csignal>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <nlohmann/json.hpp>
#include <thread>

int main(int argc, char **argv) {
    if (argc != 3)
        return 2;
    using Json = nlohmann::json;
    auto job = Json::parse(std::ifstream(argv[1]));
    auto seed = job.at("seed").get<int64_t>();
    auto &parameters = job.at("parameters");
    auto fault = parameters.value("fault", "none");
    std::cerr << "seed " << seed << ", attempt " << job.at("ordinal") << std::endl;
    if (seed != parameters.value("fault_seed", -1))
        fault = "none";
    if (fault == "kill_first" && job.at("ordinal") == 1)
#ifdef _WIN32
        std::_Exit(-1073741819); // Simulate STATUS_ACCESS_VIOLATION without a crash dialog.
#else
        std::raise(SIGKILL);
#endif
    if (fault == "delay_first" && job.at("ordinal") == 1)
        std::this_thread::sleep_for(std::chrono::milliseconds(800));
    if (fault == "timeout")
        std::this_thread::sleep_for(std::chrono::seconds(10));
    if (fault == "missing")
        return 0;
    if (fault == "exit")
        return 7;
    std::ofstream out(std::filesystem::path(argv[2]) / "result.json");
    if (fault == "malformed") {
        out << "{";
        return 0;
    }
    Json result = {{"protocol", 1},
                   {"run_id", job.at("run_id")},
                   {"attempt_id", job.at("attempt_id")},
                   {"value", seed * seed}};
    if (fault == "mismatch")
        result["attempt_id"] = "stale";
    if (fault == "duplicate")
        out << "{\"value\":0," << result.dump().substr(1);
    else
        out << result << '\n';
    out.close();
    return out ? 0 : 1;
}
