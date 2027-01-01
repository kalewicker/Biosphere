#ifdef _WIN32
#include "core/windows_process.hpp"
#else
#include "core/child_wait.hpp"
#endif
#include "engines/field/field.hpp"
#include "engines/lattice/life.hpp"
#include "operations.hpp"
#include <chrono>
#ifndef _WIN32
#include <csignal>
#include <fcntl.h>
#include <sys/wait.h>
#include <unistd.h>
#endif
namespace biosphere {
const Json &operation_catalog() {
    static const auto catalog = parse_json(operation_catalog_json);
    return catalog;
}

namespace {
Json probe(const fs::path &path, const std::string &backend, const std::string &width,
           const std::string &height, const std::string &threads) {
    std::string message = "required " + backend + " ";
#ifdef _WIN32
    if (!fs::is_regular_file(path))
        throw std::runtime_error(message + "worker unavailable: " + path.filename().string());
    auto result = parse_json(windows::probe(path, backend, width, height, threads));
#else
    if (!fs::is_regular_file(path) || access(path.c_str(), X_OK) != 0)
        throw std::runtime_error(message + "worker unavailable: " + path.filename().string());
    // A file-size limit on campaign publications must not truncate the probe.
    int channel[2];
    if (pipe(channel) != 0)
        throw std::runtime_error("cannot capture preflight");
    struct Reader {
        int fd;
        ~Reader() { close(fd); }
    } reader{channel[0]};
    auto pid = fork();
    if (pid == 0) {
        close(reader.fd);
        if (dup2(channel[1], STDOUT_FILENO) < 0)
            _exit(126);
        if (channel[1] != STDOUT_FILENO)
            close(channel[1]);
        execl(path.c_str(), path.c_str(), "--preflight", backend.c_str(), width.c_str(),
              height.c_str(), threads.empty() ? nullptr : threads.c_str(), static_cast<char *>(nullptr));
        _exit(127);
    }
    close(channel[1]);
    if (pid < 0)
        throw std::runtime_error(message + "preflight fork failed");
    using namespace std::chrono;
    auto deadline = steady_clock::now() + seconds(30);
    ChildWait wake(pid);
    for (;;) {
        int status = 0;
        auto done = waitpid(pid, &status, WNOHANG);
        if (done == pid) {
            if (WIFEXITED(status) && WEXITSTATUS(status) == 0)
                break;
            throw std::runtime_error(message + "worker preflight failed");
        }
        if (done < 0 && errno != EINTR)
            throw std::runtime_error(message + "preflight wait failed");
        if (steady_clock::now() >= deadline) {
            kill(pid, SIGKILL);
            while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {
            }
            throw std::runtime_error(message + "preflight timeout");
        }
        wake.pause();
    }
    // Native probes emit a single small record. Never wait for inherited writers.
    if (fcntl(reader.fd, F_SETFL, O_NONBLOCK) < 0)
        throw std::runtime_error(message + "preflight pipe failed");
    char buffer[4096];
    size_t size = 0;
    while (size < sizeof buffer) {
        auto n = ::read(reader.fd, buffer + size, sizeof buffer - size);
        if (n == 0)
            break;
        if (n < 0) {
            if (errno == EINTR)
                continue;
            throw std::runtime_error(message + "preflight read failed");
        }
        size += static_cast<size_t>(n);
    }
    if (!size || size == sizeof buffer)
        throw std::runtime_error(message + "invalid preflight output");
    auto result = parse_json(std::string(buffer, size));
#endif
    if (result.at("backend") != backend)
        throw std::runtime_error(message + "preflight failed");
    return result;
}

Json operations(const Json &lock) {
    auto profile = lock.at("profile").get<std::string>();
    if (profile == "hypergraph")
        profile = lock.at("recipe").at("model").at("parameters").at("rule").get<std::string>();
    auto ops = operation_catalog().at("profiles").at(profile);
    for (auto &op : lock.at("recipe").at("execution").value("required_operations", Json::array()))
        if (std::find(ops.begin(), ops.end(), op) == ops.end())
            ops.push_back(op);
    return ops;
}

void check_operations(const Json &result, const Json &required) {
    const auto &available = result.at("operations");
    if (!available.is_array() || result.at("device").get<std::string>().empty())
        throw std::runtime_error("invalid provider evidence");
    for (auto &op : required)
        if (std::find(available.begin(), available.end(), op) == available.end())
            throw std::runtime_error("missing operation " + op.get<std::string>());
}

Json providers(const Json &exec) {
    Json pool = Json::array({exec.at("backend")});
    for (auto &entry : exec.value("alternatives", Json::array()))
        pool.push_back(entry);
    return pool;
}

// Replay the decision from recorded probes without requiring the original hardware.
Json decide(const Json &lock, const Json &results) {
    const auto &exec = lock.at("recipe").at("execution");
    auto policy = exec.at("placement");
    auto pool = providers(exec);
    auto required = operations(lock);
    const Json *best = nullptr;
    if (!results.is_array() || results.size() > pool.size() ||
        (policy == "auto" && results.size() != pool.size()))
        throw std::runtime_error("invalid placement pool");
    std::string failures;
    for (size_t i = 0; i < results.size(); ++i) {
        const auto &r = results[i];
        if (r.at("backend") != pool[i] || (best && policy != "auto"))
            throw std::runtime_error("invalid placement order");
        if (r.contains("rejection")) {
            failures += " " + pool[i].get<std::string>() + ": " + r.at("rejection").get<std::string>();
            continue;
        }
        if (r.value("cpu_threads", Json(nullptr)) != exec.value("cpu_threads", Json(nullptr)))
            throw std::runtime_error("CPU thread preflight mismatch");
        check_operations(r, required);
        if (policy == "auto" && (!r.at("probe_ns").is_number_unsigned() || r.at("probe_ns") == 0))
            throw std::runtime_error("invalid placement calibration");
        if (!best || r.at("probe_ns") < best->at("probe_ns"))
            best = &r;
    }
    if (!best)
        throw std::runtime_error("no qualified placement:" + failures);
    const auto &params = lock.at("recipe").at("model").at("parameters");
    Json workload = lock.at("profile") == "hypergraph"
                        ? Json{{"fixture_edges", 3}, {"rule", params.at("rule")}}
                        : Json{{"width", params.at("width")}, {"height", params.at("height")}};
    Json receipt = {{"policy", policy}, {"backend", best->at("backend")},
                    {"device", best->at("device")}, {"binary_sha256", best->at("binary_sha256")},
                    {"probe_workload", workload}, {"required_operations", required}, {"candidates", results},
                    {"host", {"scheduling", "control", "file_io", "offline_analysis"}},
                    {"reason", policy == "auto" ? "lowest measured probe time including readback"
                             : policy == "prefer" ? "first qualified declared provider"
                                                  : "required provider qualified"}};
    if (exec.contains("cpu_threads"))
        receipt["cpu_threads"] = exec.at("cpu_threads");
    receipt["sha256"] = digest(receipt.dump());
    return receipt;
}

void check_budget(const Json &lock, const std::string &backend) {
    const auto &exec = lock.at("recipe").at("execution");
    bool graph = lock.at("profile") == "hypergraph";
    bool is_field = lock.at("profile") == "field";
    const auto &params = lock.at("recipe").at("model").at("parameters");
    auto w = params.value("width", uint64_t{0}), h = params.value("height", uint64_t{0});
    auto budget = exec.at("budget_per_run").at("device_mib").get<uint64_t>() << 20;
    uint64_t bytes = is_field ? 16 * w * h : 2 * w * h + sizeof(uint32_t);
    if (graph) {
        auto n = lock.at("recipe").at("model").at("initial").at("edges").size();
        bool grow = params.at("rule") == "double_live";
        auto cap = params.at("edge_cap").get<size_t>();
        bytes = sizeof(uint32_t) * (grow ? 12 * (cap / 2) : 12 * n + 2 * n * n);
    }
    if (backend != "cpu" && bytes > budget)
        throw std::runtime_error("device buffer budget exceeded");
}
} // namespace

void verify_placement(const Json &lock) {
    const auto &receipt = lock.at("placement");
    if (receipt != decide(lock, receipt.at("candidates")) ||
        (lock.contains("binary_sha256") && lock.at("binary_sha256") != receipt.at("binary_sha256")))
        throw std::runtime_error("invalid placement receipt");
    check_budget(lock, receipt.at("backend").get<std::string>());
}

fs::path select_worker(Json &lock, const fs::path &directory) {
    bool graph = lock.at("profile") == "hypergraph";
    bool is_field = lock.at("profile") == "field";
    if (is_field)
        field::preflight(lock);
    else if (!graph)
        life::preflight(lock);
    auto cpu_path = directory / (graph      ? "biosphere-hypergraph"
                                 : is_field ? "biosphere-field"
                                            : "biosphere-life");
    auto &exec = lock.at("recipe").at("execution");
    auto &params = lock.at("recipe").at("model").at("parameters");
    auto w = params.value("width", uint64_t{0}), h = params.value("height", uint64_t{0});
    auto path = [&](const std::string &backend) {
        auto binary = cpu_path;
        if (backend != "cpu")
            binary += "-" + backend;
#ifdef _WIN32
        binary += ".exe";
#endif
        return binary;
    };
    auto required = operations(lock);
    auto qualify = [&](const std::string &backend) {
        check_budget(lock, backend);
        auto binary = path(backend);
        auto threads = exec.contains("cpu_threads") ? exec.at("cpu_threads").dump() : "";
        auto result = probe(binary, backend, std::to_string(w), std::to_string(h), threads);
        if (result.value("cpu_threads", Json(nullptr)) != exec.value("cpu_threads", Json(nullptr)))
            throw std::runtime_error("CPU thread preflight mismatch");
        check_operations(result, required);
        result["binary_sha256"] = file_digest(binary);
        result["transfers"] = backend == "cpu" ? Json::array()
                               : Json::array({"initial_upload", "state_readback"});
        if (exec.at("placement") != "auto")
            result.erase("probe_ns");
        return result;
    };
    if (lock.contains("placement")) {
        verify_placement(lock);
        const auto &pin = lock.at("placement");
        auto backend = pin.at("backend").get<std::string>();
        auto current = qualify(backend);
        if (current.at("binary_sha256") != pin.at("binary_sha256") ||
            current.at("device") != pin.at("device"))
            throw std::runtime_error("native worker changed or pinned device unavailable");
        return path(backend);
    }
    Json results = Json::array();
    for (const auto &entry : providers(exec)) {
        try {
            results.push_back(qualify(entry.get<std::string>()));
            if (exec.at("placement") != "auto")
                break;
        } catch (const std::exception &e) {
            results.push_back({{"backend", entry}, {"rejection", e.what()}});
        }
    }
    lock["placement"] = decide(lock, results);
    return path(lock.at("placement").at("backend").get<std::string>());
}
} // namespace biosphere
