#pragma once
#include "core/api.hpp"
#include <windows.h>

namespace biosphere::external { class Channel; }
namespace biosphere::windows {
struct Handle {
    HANDLE value;
    explicit Handle(HANDLE h) : value(h) {
        if (!h || h == INVALID_HANDLE_VALUE)
            throw std::system_error(GetLastError(), std::system_category(), "Windows handle");
    }
    Handle(const Handle &) = delete;
    ~Handle() { CloseHandle(value); }
};

// A child retains its own campaign lease until Windows finishes terminating it.
// Nested restores hold the parent lease locally while executing the new campaign.
inline thread_local HANDLE active_lease = nullptr;
struct Lease {
    Handle file;
    HANDLE previous;
    explicit Lease(const fs::path &root)
        : file(open(root)), previous(active_lease) {
        active_lease = file.value;
    }
    ~Lease() { active_lease = previous; }
    static HANDLE open(const fs::path &root) {
        SECURITY_ATTRIBUTES security{sizeof(security), nullptr, TRUE};
        auto file = CreateFileW((root / ".lease").c_str(), GENERIC_READ | GENERIC_WRITE, 0,
                                &security, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (file == INVALID_HANDLE_VALUE && GetLastError() == ERROR_SHARING_VIOLATION)
            throw std::runtime_error("campaign busy");
        return file;
    }
};

struct Exit {
    bool timeout;
    DWORD code;
    bool invalid_progress = false;
};
fs::path python();
Exit execute(const fs::path &binary, const std::vector<fs::path> &args, HANDLE out, HANDLE err,
             int seconds, bool inherit_lease, external::Channel *channel = nullptr);
std::string probe(const fs::path &binary, const std::string &backend, const std::string &width,
                  const std::string &height, const std::string &threads);
} // namespace biosphere::windows
