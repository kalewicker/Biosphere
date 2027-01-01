#include "core/windows_process.hpp"
#include "engines/external/live.hpp"
#include <cstdlib>

namespace biosphere::windows {
namespace {
void require(BOOL success, const char *what) {
    if (!success)
        throw std::system_error(GetLastError(), std::system_category(), what);
}
struct Attributes {
    std::vector<unsigned char> storage;
    LPPROC_THREAD_ATTRIBUTE_LIST list;
    Attributes() {
        SIZE_T bytes = 0;
        InitializeProcThreadAttributeList(nullptr, 2, 0, &bytes);
        storage.resize(bytes);
        list = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(storage.data());
        require(InitializeProcThreadAttributeList(list, 2, 0, &bytes), "create child attributes");
    }
    ~Attributes() { DeleteProcThreadAttributeList(list); }
};
} // namespace

fs::path python() {
    const auto value = _wgetenv(L"BIOSPHERE_PYTHON");
    fs::path path(value ? value : L"");
    if (!path.is_absolute() || !fs::is_regular_file(path) || path.extension() != ".exe")
        throw std::invalid_argument("set BIOSPHERE_PYTHON to the absolute path to python.exe");
    return path;
}

Exit execute(const fs::path &binary, const std::vector<fs::path> &args, HANDLE out, HANDLE err,
             int seconds, bool inherit_lease, external::Channel *channel) {
    const bool script = binary.extension() == ".py";
    const auto exe = script ? python() : fs::absolute(binary);
    // All arguments are file names or internal probe tokens, never shell expressions.
    std::wstring command = L"\"" + exe.wstring() + L"\"";
    if (script)
        command += L" -I -B \"" + fs::absolute(binary).wstring() + L"\"";
    for (const auto &arg : args) {
        if (arg.native().find(L'"') != std::wstring::npos || arg.native().ends_with(L'\\'))
            throw std::invalid_argument("invalid worker argument");
        command += L" \"" + arg.wstring() + L"\"";
    }
    Handle job(CreateJobObjectW(nullptr, nullptr));
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    require(SetInformationJobObject(job.value, JobObjectExtendedLimitInformation, &limits,
                                    sizeof(limits)), "configure worker job");
    SECURITY_ATTRIBUTES security{sizeof(security), nullptr, TRUE};
    Handle input(CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                             &security, OPEN_EXISTING, 0, nullptr));
    std::vector<HANDLE> inherited{input.value, out, err};
    if (inherit_lease && active_lease)
        inherited.push_back(active_lease);
    if (channel) {
        inherited.push_back(reinterpret_cast<HANDLE>(channel->child_fd()));
        command += L" " + std::to_wstring(channel->child_fd());
    }
    Attributes attributes;
    require(UpdateProcThreadAttribute(attributes.list, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                      inherited.data(), inherited.size() * sizeof(HANDLE),
                                      nullptr, nullptr), "restrict worker handles");
    // Assign before the first instruction, including when the coordinator dies during launch.
    require(UpdateProcThreadAttribute(attributes.list, 0, PROC_THREAD_ATTRIBUTE_JOB_LIST,
                                      &job.value, sizeof(HANDLE), nullptr, nullptr), "assign worker job");
    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = input.value;
    startup.StartupInfo.hStdOutput = out;
    startup.StartupInfo.hStdError = err;
    startup.lpAttributeList = attributes.list;
    PROCESS_INFORMATION info{};
    require(CreateProcessW(exe.c_str(), command.data(), nullptr, nullptr, TRUE,
                           EXTENDED_STARTUPINFO_PRESENT | CREATE_NO_WINDOW, nullptr, nullptr,
                           &startup.StartupInfo, &info), "launch worker");
    Handle process(info.hProcess), thread(info.hThread);
    if (channel)
        channel->in_parent();
    auto stop = [&](DWORD reason) {
        require(TerminateJobObject(job.value, reason), "stop worker job");
        require(WaitForSingleObject(process.value, INFINITE) == WAIT_OBJECT_0, "wait for exit");
    };
    using namespace std::chrono;
    const auto deadline = steady_clock::now() + std::chrono::seconds(seconds);
    for (;;) {
        auto wait = WaitForSingleObject(process.value, channel ? 5 : static_cast<DWORD>(seconds) * 1000);
        require(wait == WAIT_OBJECT_0 || wait == WAIT_TIMEOUT, "wait for worker");
        if (wait == WAIT_TIMEOUT && (!channel || steady_clock::now() >= deadline)) {
            stop(ERROR_TIMEOUT);
            return {true, ERROR_TIMEOUT};
        }
        if (channel) {
            try {
                channel->pump(wait == WAIT_OBJECT_0);
                if (wait == WAIT_TIMEOUT)
                    channel->poll_timeout();
            } catch (const std::system_error &) {
                stop(ERROR_WRITE_FAULT);
                throw;
            } catch (const std::exception &) {
                stop(ERROR_INVALID_DATA);
                return {false, ERROR_INVALID_DATA, true};
            }
        }
        if (wait == WAIT_OBJECT_0)
            break;
    }
    DWORD code;
    require(GetExitCodeProcess(process.value, &code), "read worker exit");
    return {false, code};
}

std::string probe(const fs::path &binary, const std::string &backend, const std::string &width,
                  const std::string &height, const std::string &threads) {
    SECURITY_ATTRIBUTES security{sizeof(security), nullptr, TRUE};
    HANDLE in, out;
    require(CreatePipe(&in, &out, &security, 8192), "create probe pipe");
    Handle reader(in), writer(out);
    Handle err(CreateFileW(L"NUL", GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                           &security, OPEN_EXISTING, 0, nullptr));
    std::vector<fs::path> args{"--preflight", backend, width, height};
    if (!threads.empty())
        args.emplace_back(threads);
    auto result = execute(binary, args, out, err.value, 30, false);
    if (result.code)
        throw std::runtime_error("required " + backend + " worker preflight failed");
    DWORD bytes = 0;
    require(PeekNamedPipe(in, nullptr, 0, nullptr, &bytes, nullptr), "inspect probe output");
    if (!bytes || bytes >= 4096)
        throw std::runtime_error("invalid preflight output");
    std::string text(bytes, '\0');
    DWORD count = 0;
    require(ReadFile(in, text.data(), bytes, &count, nullptr), "read probe result");
    if (count != bytes)
        throw std::runtime_error("short preflight output");
    return text;
}
} // namespace biosphere::windows
