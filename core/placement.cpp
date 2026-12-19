#include "engines/field/field.hpp"
#include "engines/lattice/life.hpp"
#include <chrono>
#include <csignal>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
namespace biosphere {
fs::path select_worker(const Json &lock, const fs::path &directory) {
    bool is_field = lock.at("profile") == "field";
    if (is_field)
        field::preflight(lock);
    else
        life::preflight(lock);
    auto cpu_path = directory / (is_field ? "biosphere-field" : "biosphere-life");
    auto &exec = lock.at("recipe").at("execution");
    auto backend = exec.at("backend").get<std::string>();
    if (backend == "cpu")
        return cpu_path;
    auto &params = lock.at("recipe").at("model").at("parameters");
    auto w = params.at("width").get<uint64_t>(), h = params.at("height").get<uint64_t>();
    auto budget = exec.at("budget_per_run").at("device_mib").get<uint64_t>() << 20;
    if ((is_field ? 16 * (w * h) : 2 * (w * h) + sizeof(uint32_t)) > budget)
        throw std::runtime_error("device buffer budget exceeded");
    auto path = fs::path(cpu_path.string() + "-" + backend);
    auto message = "required " + backend +
                   (is_field ? " field.gray_scott.step.v1 " : " lattice.life.step.v1 ");
    if (!fs::is_regular_file(path) || access(path.c_str(), X_OK) != 0)
        throw std::runtime_error(message + "worker unavailable: " + path.string());
    auto width = std::to_string(w), height = std::to_string(h);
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
} // namespace biosphere
