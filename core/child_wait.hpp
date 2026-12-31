#pragma once
#include <chrono>
#include <thread>
#include <unistd.h>
#if defined(__APPLE__)
#include <sys/event.h>
#elif defined(__linux__)
#include <poll.h>
#include <sys/syscall.h>
#endif

namespace biosphere {
// Wake the coordinator on child exit. Only waitpid consumes the status.
// Keep the existing polling bound for deadlines, live channels and hosts
// without process notifications (including sandboxed Linux workers).
class ChildWait {
    int fd = -1;

  public:
    explicit ChildWait(pid_t pid) {
#if defined(__APPLE__)
        fd = kqueue();
        if (fd >= 0) {
            struct kevent event;
            EV_SET(&event, pid, EVFILT_PROC, EV_ADD | EV_ONESHOT, NOTE_EXIT, 0, nullptr);
            if (kevent(fd, &event, 1, nullptr, 0, nullptr) < 0) {
                close(fd);
                fd = -1;
            }
        }
#elif defined(__linux__) && defined(SYS_pidfd_open)
        fd = static_cast<int>(syscall(SYS_pidfd_open, pid, 0));
#else
        (void)pid;
#endif
    }
    ChildWait(const ChildWait &) = delete;
    ChildWait &operator=(const ChildWait &) = delete;
    ~ChildWait() {
        if (fd >= 0)
            close(fd);
    }

    void pause() const {
        constexpr int interval_ms = 5;
        if (fd >= 0) {
#if defined(__APPLE__)
            struct kevent event;
            timespec timeout{0, interval_ms * 1000000};
            if (kevent(fd, nullptr, 0, &event, 1, &timeout) >= 0)
                return;
#elif defined(__linux__)
            pollfd event{fd, POLLIN, 0};
            if (poll(&event, 1, interval_ms) >= 0)
                return;
#endif
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(interval_ms));
    }
};
} // namespace biosphere
