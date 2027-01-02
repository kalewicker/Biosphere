#include "core/prepared.hpp"
#include "core/evidence.hpp"
#ifdef _WIN32
#include "core/windows_process.hpp"
#else
#include "core/child_wait.hpp"
#endif
#include "core/api.hpp"
#include "engines/external/live.hpp"
#include <chrono>
#include <optional>
#ifndef _WIN32
#include <csignal>
#include <spawn.h>
#include <fcntl.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
#endif

namespace biosphere {
namespace {
using namespace std::chrono;
Json failure(const std::string &reason, int code) {
    return {{"state", "failed"}, {"reason", reason}, {"code", code}};
}
Json collect(const fs::path &dir, bool field) {
    auto file = dir / "output" / "result.json";
    if (!fs::exists(file))
        return failure("missing_output", 0);
    try {
        auto data = read(file, 65536);
        auto value = parse_json(data);
        auto input = parse_json(read(dir / "input.json", 8 * 1024 * 1024));
        if (!value.is_object() || value.size() != 4 || value.at("protocol") != 1 ||
            !value.at("protocol").is_number_integer() || value.at("run_id") != input.at("run_id") ||
            value.at("attempt_id") != input.at("attempt_id") ||
            (field ? !value.at("value").is_number() : !value.at("value").is_number_integer()) ||
            (value.at("value").is_number_unsigned() &&
             value.at("value").get<uint64_t>() > INT64_MAX))
            return failure("invalid_output", 0);
        Json outcome = {{"state", "completed"},
                        {"reason", "normal_exit"},
                        {"code", 0},
                        {"value", value.at("value")},
                        {"result_sha256", digest(data)}};
        auto evidence = dir / "output/evidence.json";
        if (fs::exists(evidence)) {
            auto raw = read(evidence, evidence_limit(field));
            parse_json(raw);
            outcome["evidence_sha256"] = digest(raw);
        }
        return outcome;
    } catch (const std::exception &) {
        return failure("invalid_output", 0);
    }
}
} // namespace
Json launch(const fs::path &binary, const fs::path &dir, int seconds_limit, bool field,
            const Json *live, [[maybe_unused]] PreparedWorker *prepared) {
    auto input = dir / "input.json", output = dir / "output";
    auto out = dir / "logs/stdout.log", err = dir / "logs/stderr.log";
    fs::create_directories(output);
    fs::create_directories(out.parent_path());
    std::optional<external::Channel> channel;
    if (live)
        channel.emplace(dir, *live);
    auto finish = [&](Json outcome) {
        if (channel)
            outcome["progress"] = channel->receipt();
        return outcome;
    };
#ifdef _WIN32
    SECURITY_ATTRIBUTES security{sizeof(security), nullptr, TRUE};
    auto log = [&](const fs::path &path) {
        return windows::Handle(CreateFileW(path.c_str(), GENERIC_WRITE, FILE_SHARE_READ,
                                          &security, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr));
    };
    auto stdout_log = log(out), stderr_log = log(err);
    try {
        auto status = windows::execute(binary, {input, output}, stdout_log.value, stderr_log.value,
                                       seconds_limit, true, live ? &*channel : nullptr);
        if (status.invalid_progress)
            return finish(failure("invalid_progress", ERROR_INVALID_DATA));
        if (status.timeout)
            return finish(failure("timeout", ERROR_TIMEOUT));
        if (field && status.code == 65)
            return finish(failure("numerical_failure", 65));
        // Only recognized fatal exception statuses qualify for crash retry.
        if (status.code == EXCEPTION_ACCESS_VIOLATION || status.code == EXCEPTION_ILLEGAL_INSTRUCTION ||
            status.code == EXCEPTION_STACK_OVERFLOW || status.code == EXCEPTION_INT_DIVIDE_BY_ZERO)
            return finish(failure("worker_exception", static_cast<int>(status.code)));
        if (status.code)
            return finish(failure("nonzero_exit", static_cast<int>(status.code)));
    } catch (const std::system_error &e) {
        return finish(failure("launch_failed", e.code().value()));
    }

#else
    auto deadline = steady_clock::now() + seconds(seconds_limit);
    // Preserve the campaign lease and child channel across exec. The
    // parent socket is close-on-exec. A fresh group keeps timeout cleanup
    // scoped to the worker and its descendants.
    const std::string descriptor = live ? std::to_string(channel->child_fd()) : "";
    const char *args[] = {binary.c_str(), input.c_str(), output.c_str(),
                          live ? descriptor.c_str() : nullptr, nullptr};
    pid_t pid;
#ifdef __APPLE__
    if (prepared && prepared->pid > 0) {
        pid = prepared->activate(dir);
        if (pid < 0) {
            prepared->cancel();
            return failure("launch_failed", EIO);
        }
    } else
#endif
    {
        posix_spawnattr_t attr;
        posix_spawn_file_actions_t actions;
        int error = posix_spawnattr_init(&attr);
        if (error)
            return finish(failure("launch_failed", error));
        error = posix_spawn_file_actions_init(&actions);
        if (!error) {
            error = posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETPGROUP);
            if (!error)
                error = posix_spawnattr_setpgroup(&attr, 0);
            constexpr int flags = O_CREAT | O_EXCL | O_WRONLY;
            if (!error)
                error = posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, out.c_str(), flags, 0600);
            if (!error)
                error = posix_spawn_file_actions_addopen(&actions, STDERR_FILENO, err.c_str(), flags, 0600);
            if (!error)
                error = posix_spawn_file_actions_addopen(&actions, STDIN_FILENO, "/dev/null", O_RDONLY, 0);
            if (!error)
                error = posix_spawn(&pid, binary.c_str(), &actions, &attr, const_cast<char **>(args), environ);
            posix_spawn_file_actions_destroy(&actions);
        }
        posix_spawnattr_destroy(&attr);
        if (error)
            return finish(failure("launch_failed", error));
    }
    if (channel)
        channel->in_parent();
    int status = 0;
    ChildWait wake(pid);
    auto stop = [&] {
        if (kill(-pid, SIGKILL) != 0)
            kill(pid, SIGKILL);
        while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {
        }
    };
    for (;;) {
        auto done = waitpid(pid, &status, WNOHANG);
        if (done == pid)
            break;
        if (done < 0) {
            if (errno == EINTR)
                continue;
            throw std::system_error(errno, std::generic_category(), "waitpid");
        }
        if (steady_clock::now() >= deadline) {
            stop();
            return finish(failure("timeout", SIGKILL));
        }
        if (channel) {
            try {
                channel->pump(false);
                channel->poll_timeout();
            } catch (const std::system_error &) {
                stop();
                throw;
            } catch (const std::exception &) {
                stop();
                return finish(failure("invalid_progress", SIGKILL));
            }
        }
        wake.pause();
    }
    if (channel) {
        try {
            channel->pump(true);
        } catch (const std::system_error &) {
            throw;
        } catch (const std::exception &) {
            return finish(failure("invalid_progress", WIFSIGNALED(status) ? WTERMSIG(status)
                                                                        : WEXITSTATUS(status)));
        }
    }
    if (WIFSIGNALED(status))
        return finish(failure("worker_signal", WTERMSIG(status)));
    if (field && WEXITSTATUS(status) == 65)
        return failure("numerical_failure", 65);
    if (WEXITSTATUS(status) != 0)
        return finish(failure("nonzero_exit", WEXITSTATUS(status)));
#endif
    if (channel && channel->paused())
        return finish({{"state", "stopped"}, {"reason", "paused"}, {"code", 0}});
    if (channel && !channel->complete())
        return finish(failure("invalid_progress", 0));
    return finish(collect(dir, field));
}
} // namespace biosphere
