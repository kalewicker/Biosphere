#pragma once
#include "core/api.hpp"
#ifdef __APPLE__
#include <cerrno>
#include <csignal>
#include <cstring>
#include <fcntl.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>
#include <chrono>
#include <utility>
#endif

namespace biosphere {
// One successful Metal preflight may serve one journaled attempt. Unselected
// workers and abandoned launches must never outlive their coordinator.
struct PreparedWorker {
#ifdef __APPLE__
    pid_t pid = -1;
    int socket = -1, lease = -1;
    PreparedWorker() = default;
    PreparedWorker(const PreparedWorker &) = delete;
    ~PreparedWorker() { cancel(); }

    void cancel() {
        if (socket >= 0)
            close(std::exchange(socket, -1));
        if (pid > 0) {
            kill(pid, SIGKILL);
            while (waitpid(pid, nullptr, 0) < 0 && errno == EINTR) {}
            pid = -1;
        }
    }

    Json receive() {
        using namespace std::chrono;
        int enabled = 1;
        if (setsockopt(socket, SOL_SOCKET, SO_NOSIGPIPE, &enabled, sizeof(enabled)))
            throw std::runtime_error("cannot configure Metal preflight");
        const auto deadline = steady_clock::now() + seconds(30);
        std::string data;
        while (data.size() < 4096) {
            auto ms = duration_cast<milliseconds>(deadline - steady_clock::now()).count();
            pollfd fd{socket, POLLIN, 0};
            if (ms <= 0)
                throw std::runtime_error("Metal preflight timeout");
            int ready = poll(&fd, 1, static_cast<int>(ms));
            if (ready < 0 && errno == EINTR)
                continue;
            if (ready <= 0)
                throw std::runtime_error("Metal preflight timeout");
            char buffer[4096];
            auto n = recv(socket, buffer, sizeof(buffer), 0);
            if (n < 0 && errno == EINTR)
                continue;
            if (n <= 0)
                throw std::runtime_error("Metal worker preflight failed");
            data.append(buffer, n);
            if (data.size() < 4096 && data.ends_with("\nREADY\n"))
                return parse_json(data.substr(0, data.size() - 6));
        }
        throw std::runtime_error("invalid Metal preflight output");
    }

    // Passing the existing flock descriptor keeps recovery excluded even
    // if the parent dies after the handoff. No second lock acquisition.
    pid_t activate(const fs::path &dir) {
        if (lease < 0 || !dir.is_absolute() || dir.native().size() >= 4096)
            return -1;
        iovec payload{const_cast<char *>(dir.c_str()), dir.native().size() + 1};
        alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))]{};
        msghdr msg{};
        msg.msg_iov = &payload;
        msg.msg_iovlen = 1;
        msg.msg_control = control;
        msg.msg_controllen = sizeof(control);
        auto header = CMSG_FIRSTHDR(&msg);
        header->cmsg_level = SOL_SOCKET;
        header->cmsg_type = SCM_RIGHTS;
        header->cmsg_len = CMSG_LEN(sizeof(int));
        std::memcpy(CMSG_DATA(header), &lease, sizeof(lease));
        if (sendmsg(socket, &msg, 0) != static_cast<ssize_t>(payload.iov_len))
            return -1;
        shutdown(socket, SHUT_WR);
        close(std::exchange(socket, -1));
        return std::exchange(pid, -1);
    }
#endif
};
} // namespace biosphere
