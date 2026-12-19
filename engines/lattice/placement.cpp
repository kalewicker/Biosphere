#include "engines/lattice/life.hpp"
#include <chrono>
#include <csignal>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
namespace biosphere::life {
fs::path select_worker(const Json &lock, const fs::path &cpu_path) {
    preflight(lock);
    auto &exec = lock.at("recipe").at("execution");
    auto backend = exec.at("backend").get<std::string>();
    if (backend == "cpu")
        return cpu_path;
    auto grid = grid_of(lock.at("recipe").at("model"));
    auto budget = exec.at("budget_per_run").at("device_mib").get<uint64_t>() << 20;
    if (2 * grid.size() + sizeof(uint32_t) > budget)
        throw std::runtime_error("Life device buffer budget exceeded");
    auto path = fs::path(cpu_path.string() + "-" + backend);
    auto message = "required " + backend + " lattice.life.step.v1 ";
    if (!fs::is_regular_file(path) || access(path.c_str(), X_OK) != 0)
        throw std::runtime_error(message + "worker unavailable: " + path.string());
    auto width = std::to_string(grid.width), height = std::to_string(grid.height);
    auto pid = fork();
    if (pid < 0)
        throw std::runtime_error(message + "preflight fork failed");
    if (pid == 0) {
        execl(path.c_str(), path.c_str(), "--preflight", backend.c_str(), width.c_str(),
              height.c_str(), static_cast<char *>(nullptr));
        _exit(127);
    }
    using namespace std::chrono;
    auto deadline = steady_clock::now() + seconds(30);
    for (;;) {
        int status = 0;
        auto done = waitpid(pid, &status, WNOHANG);
        if (done == pid) {
            if (WIFEXITED(status) && WEXITSTATUS(status) == 0)
                return path;
            throw std::runtime_error(message + "device preflight failed");
        }
        if (done < 0 && errno != EINTR)
            throw std::runtime_error(message + "preflight wait failed");
        if (steady_clock::now() >= deadline) {
            kill(pid, SIGKILL);
            while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {
            }
            throw std::runtime_error(message + "preflight timeout");
        }
        std::this_thread::sleep_for(milliseconds(5));
    }
}
} // namespace biosphere::life
