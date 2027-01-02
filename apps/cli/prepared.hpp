#pragma once
#ifdef __APPLE__
#include "core/prepared.hpp"
#include "compute/api/metal_session.hpp"
#include <iostream>

namespace biosphere {
// The probe has already returned and released all simulation buffers.
// Only the immutable Metal pipeline and its serial queue are retained.
inline int prepared_main(char **argv, int (*run)(int, char **)) {
    if (setpgid(0, 0))
        return 126;
    char mode[] = "--preflight";
    argv[1] = mode;
    metal::preparing = true;
    int status = run(5, argv);
    if (status)
        return status;
    std::cout << "READY\n" << std::flush;
    char path[4096];
    iovec payload{path, sizeof(path)};
    alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))]{};
    msghdr msg{};
    msg.msg_iov = &payload;
    msg.msg_iovlen = 1;
    msg.msg_control = control;
    msg.msg_controllen = sizeof(control);
    auto n = recvmsg(STDOUT_FILENO, &msg, MSG_WAITALL);
    auto header = CMSG_FIRSTHDR(&msg);
    if (n < 2 || path[n - 1] || path[0] != '/' || !header || (msg.msg_flags & MSG_CTRUNC) ||
        header->cmsg_level != SOL_SOCKET || header->cmsg_type != SCM_RIGHTS ||
        header->cmsg_len != CMSG_LEN(sizeof(int)))
        return 126;
    int lease;
    std::memcpy(&lease, CMSG_DATA(header), sizeof(lease));
    const fs::path dir(path);
    auto redirect = [](int fd, const fs::path &file, int flags) {
        int log = open(file.c_str(), flags, 0600);
        if (log < 0 || dup2(log, fd) < 0)
            return false;
        if (log != fd)
            close(log);
        return true;
    };
    constexpr int flags = O_CREAT | O_EXCL | O_WRONLY;
    if (!redirect(STDOUT_FILENO, dir / "logs/stdout.log", flags) ||
        !redirect(STDERR_FILENO, dir / "logs/stderr.log", flags) ||
        !redirect(STDIN_FILENO, "/dev/null", O_RDONLY))
        return 126;
    auto input = (dir / "input.json").string(), output = (dir / "output").string();
    char *args[] = {argv[0], input.data(), output.data(), nullptr};
    status = run(3, args);
    if (!status && !metal::reused)
        status = 126;
    close(lease);
    return status;
}
} // namespace biosphere
#endif
