// Test-only worker. Exercise the production device and publication code at H2 batch five.
#include "apps/cli/hypergraph_probe.hpp"
#include "io/storage/writer.hpp"
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <sys/resource.h>
#include <thread>

namespace {
void interrupt(uint32_t batch, biosphere::checkpoint::Phase point) {
    using namespace biosphere;
    using checkpoint::Phase;
    if (batch != 5)
        return;
    std::string_view mode = std::getenv("SYS15_FAULT");
    if (point == Phase::manifest_staged && mode == "kill")
        std::raise(SIGKILL);
    if (point != Phase::data_published)
        return;
    if (mode == "file_limit") {
        std::signal(SIGXFSZ, SIG_IGN);
        struct rlimit limit{32, 32};
        if (setrlimit(RLIMIT_FSIZE, &limit))
            throw std::runtime_error("cannot set file limit");
    } else if (mode == "volume") {
        auto folder = fs::path(std::getenv("SYS15_CONTROL"));
        publish(folder / "ready", "5.hg");
        for (int i = 0; i < 2000; ++i) {
            if (fs::exists(folder / "continue"))
                return;
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        }
        throw std::runtime_error("volume synchronization timeout");
    }
}
} // namespace

int main(int argc, char **argv) {
    using namespace biosphere::hypergraph;
#ifdef BIOSPHERE_ACCELERATOR
    auto &factory = accelerator;
#else
    auto &factory = cpu;
#endif
    try {
        if (argc == 5 && std::string_view(argv[1]) == "--preflight")
            return preflight(factory, argv[2]);
        if (argc != 3 || !std::getenv("SYS15_FAULT") || !std::getenv("SYS15_CONTROL"))
            return 2;
        worker(argv[1], argv[2], factory, interrupt);
        return 3;
    } catch (const std::exception &e) {
        return biosphere::storage::failure(e);
    }
}
