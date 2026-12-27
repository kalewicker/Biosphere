// Test executable only. The production worker has no fault-injection switch.
#include "apps/cli/probe.hpp"
#include "engines/field/field.hpp"
#include "engines/hypergraph/hypergraph.hpp"
#include "engines/lattice/life.hpp"
#include "io/storage/writer.hpp"
#include "io/catalog/catalog.hpp"
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <iostream>
#include <string_view>
#include <sys/resource.h>
#include <thread>

int main(int argc, char **argv) {
    if (argc == 5 && std::string_view(argv[1]) == "--preflight") {
        if (std::string_view(argv[2]) != "cpu")
            return 2;
        // Test double for the CPU writers linked below.
        return biosphere::Probe{}.report("cpu", "host CPU",
                                         {"readback", "lattice.life.step.v1",
                                          "lattice.life.count.v1", "field.gray_scott.step.v1",
                                          "swap_middle", "double_live"});
    }
    if (argc == 4 && std::string_view(argv[1]) == "--index" && std::getenv("E03_PHASE")) {
        auto summary = biosphere::parse_json(biosphere::read(argv[3], 64 * 1024 * 1024));
        biosphere::index(argv[2], summary, [](std::string_view stage) {
            if (stage == std::getenv("E03_PHASE"))
                std::raise(SIGKILL);
        });
        return 0;
    }
    if (argc != 3 || !std::getenv("E03_PHASE"))
        return 2;
    using namespace biosphere;
    using checkpoint::Phase;
    auto hook = [](uint32_t step, Phase phase) {
        std::string_view requested = std::getenv("E03_PHASE");
        auto target = std::getenv("E03_STEP");
        if (step != (target ? std::stoul(target) : 5))
            return;
        if (phase == Phase::committed && requested == "volume") {
            // Synchronize only in the isolated-volume qualification harness.
            auto path = std::getenv("E03_CONTROL");
            if (!path)
                std::exit(4);
            auto control = fs::path(path);
            publish(control / "ready", "ready");
            for (int i = 0; i < 1500 && !fs::exists(control / "continue"); ++i)
                std::this_thread::sleep_for(std::chrono::milliseconds(10));
            if (!fs::exists(control / "continue"))
                std::exit(4);
        }
        if (phase == Phase::data_published && requested == "pressure") {
            std::signal(SIGXFSZ, SIG_IGN);
            struct rlimit limit{32, 32};
            if (setrlimit(RLIMIT_FSIZE, &limit))
                std::exit(4);
        }
        if ((phase == Phase::data_open && requested == "data_open") ||
            (phase == Phase::data_partial && requested == "data_partial") ||
            (phase == Phase::data_written && requested == "data_written") ||
            (phase == Phase::data_renamed && requested == "data_renamed") ||
            (phase == Phase::manifest_open && requested == "manifest_open") ||
            (phase == Phase::manifest_partial && requested == "manifest_partial") ||
            (phase == Phase::manifest_written && requested == "manifest_written") ||
            (phase == Phase::manifest_renamed && requested == "manifest_renamed") ||
            (phase == Phase::data_staged && requested == "staged") ||
            (phase == Phase::data_published && requested == "data") ||
            (phase == Phase::manifest_staged && requested == "before") ||
            (phase == Phase::committed && requested == "after"))
            std::raise(SIGKILL);
    };
    try {
        auto name = fs::path(argv[0]).filename();
        if (name == "biosphere-life")
            life::worker(argv[1], argv[2], life::cpu, hook);
        else if (name == "biosphere-field")
            field::worker(argv[1], argv[2], field::cpu, hook);
        else
            hypergraph::worker(argv[1], argv[2], hypergraph::cpu, hook);
    } catch (const std::system_error &e) {
        if (std::string_view(std::getenv("E03_PHASE")) == "volume")
            return storage::failure(e);
        std::cerr << e.what() << '\n';
        return e.code().value() == EFBIG ? 73 : 74;
    }
    return std::string_view(std::getenv("E03_PHASE")) == "clean" ? 0 : 3;
}
