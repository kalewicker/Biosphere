#include "engines/external/live.hpp"
#include <climits>
#include <cstring>
#ifdef _WIN32
#include <winsock2.h>
#include "core/windows_process.hpp"
#else
#include <arpa/inet.h>
#include <cerrno>
#include <fcntl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace biosphere::external {
namespace {
void check(bool ok) {
    if (!ok)
        throw std::runtime_error("invalid external progress");
}
bool integer(const Json &n) {
    return n.is_number_integer() && (!n.is_number_unsigned() || n.get<uint64_t>() <= INT64_MAX);
}
void validate_view(const Json &view) {
    check(view.is_object() && view.size() == 2 && view.at("type") == "int64" &&
          view.at("fields").is_object() && !view.at("fields").empty() &&
          view.at("fields").size() <= 16);
    for (auto &[key, value] : view.at("fields").items())
        check(!key.empty() && key.size() <= 32 && integer(value) &&
              key.find_first_not_of(
                  "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_") ==
                  std::string::npos);
}
void validate(const Json &point, const Json &points, int level) {
    check(point.is_object() &&
          point.size() == (level == 2   ? 4u
                           : level == 3 ? 5u
                                        : 6u) &&
          point.at("seq").is_number_unsigned() && point.at("seq") == points.size() + 1 &&
          points.size() < 256 && point.at("tick").is_number_unsigned() &&
          point.at("total").is_number_unsigned() && point.at("total") > 0 &&
          point.at("tick") <= point.at("total") && point.at("total").get<uint64_t>() <= INT64_MAX &&
          point.at("value").is_number_integer() &&
          (!point.at("value").is_number_unsigned() ||
           point.at("value").get<uint64_t>() <= INT64_MAX));
    if (level >= 3)
        check(point.at("tick").get<uint64_t>() <= INT_MAX && point.at("sha256").is_string());
    if (level >= 4)
        validate_view(point.at("view"));
    if (!points.empty())
        check(points.back().at("tick") < point.at("tick") &&
              points.back().at("total") == point.at("total"));
}
Json initial(const Json &identity) {
    return {{"protocol", 1},
            {"level", identity.value("adapter_level", 2)},
            {"run_id", identity.at("run_id")},
            {"attempt_id", identity.at("attempt_id")},
            {"points", Json::array()}};
}
} // namespace

Json capabilities(int level) {
    return {{"progress", level >= 2},
            {"pause", level >= 3},
            {"restore", level >= 3},
            {"inspect", level >= 4},
            {"patch", level >= 5}};
}
Json patched_view(const Json &view, const Json &patch) {
    validate_view(view);
    check(patch.is_object() && patch.size() == 3 && patch.at("field").is_string() &&
          integer(patch.at("expected")) && integer(patch.at("delta")));
    auto key = patch.at("field").get<std::string>();
    auto &fields = view.at("fields");
    if (!fields.contains(key) || fields.at(key) != patch.at("expected"))
        throw std::runtime_error("external patch precondition failed");
    auto before = fields.at(key).get<int64_t>(), delta = patch.at("delta").get<int64_t>();
    if ((delta > 0 && before > INT64_MAX - delta) || (delta < 0 && before < INT64_MIN - delta))
        throw std::runtime_error("external patch overflow");
    auto result = view;
    result["fields"][key] = before + delta;
    return result;
}

#ifdef _WIN32
namespace {
struct Winsock {
    Winsock() {
        WSADATA data{};
        int error = WSAStartup(MAKEWORD(2, 2), &data);
        if (error)
            throw std::system_error(error, std::system_category(), "start Winsock");
    }
    ~Winsock() { WSACleanup(); }
};
struct Endpoint {
    SOCKET value;
    explicit Endpoint(SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP)) : value(s) {
        check(value != INVALID_SOCKET);
    }
    Endpoint(const Endpoint &) = delete;
    ~Endpoint() {
        if (value != INVALID_SOCKET)
            closesocket(value);
    }
    SOCKET release() {
        auto result = value;
        value = INVALID_SOCKET;
        return result;
    }
};
void close_socket(SOCKET s) { closesocket(s); }
constexpr int nonblocking = 0; // FIONBIO is set on the coordinator endpoint only.
} // namespace
#else
static void close_socket(int fd) { close(fd); }
constexpr int nonblocking = MSG_DONTWAIT;
#endif
Channel::Channel(const fs::path &dir, const Json &identity)
    : journal(initial(identity)), file(dir / "progress.json"),
      level(identity.value("adapter_level", 2)),
      restore(identity.value("continuation", Json(nullptr))) {
    hello = {{"protocol", 1},
             {"level", identity.value("adapter_level", 2)},
             {"kind", "hello"},
             {"seq", 0},
             {"run_id", identity.at("run_id")},
             {"attempt_id", identity.at("attempt_id")},
             {"request_id", identity.at("attempt_id")},
             {"payload_ref", nullptr}};
    if (level >= 3) {
        hello["capabilities"] = capabilities(level);
        hello["restore_sha256"] = restore.is_null() ? Json(nullptr) : restore.at("sha256");
        if (restore.contains("patch")) {
            command = hello;
            command.update(
                {{"kind", "patch"}, {"tick", restore.at("tick")}, {"patch", restore.at("patch")}});
            command["request_id"] = digest(command.dump());
        }
    }
    auto bytes = hello.dump();
    uint32_t length = htonl(static_cast<uint32_t>(bytes.size()));
    bytes.insert(0, reinterpret_cast<const char *>(&length), sizeof(length));
#ifdef _WIN32
    static Winsock winsock;
    Endpoint listener, child;
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    BOOL exclusive = TRUE;
    check(setsockopt(listener.value, SOL_SOCKET, SO_EXCLUSIVEADDRUSE,
                     reinterpret_cast<const char *>(&exclusive), sizeof(exclusive)) == 0);
    check(bind(listener.value, reinterpret_cast<sockaddr *>(&address), sizeof(address)) == 0);
    check(listen(listener.value, 1) == 0);
    int size = sizeof(address);
    check(getsockname(listener.value, reinterpret_cast<sockaddr *>(&address), &size) == 0);
    check(connect(child.value, reinterpret_cast<sockaddr *>(&address), size) == 0);
    // Reject any other local peer before sending the handshake.
    sockaddr_in peer{}, local{};
    Endpoint parent(::accept(listener.value, reinterpret_cast<sockaddr *>(&peer), &size));
    check(getsockname(child.value, reinterpret_cast<sockaddr *>(&local), &size) == 0);
    check(peer.sin_addr.s_addr == local.sin_addr.s_addr && peer.sin_port == local.sin_port);
    u_long enabled = 1;
    check(ioctlsocket(parent.value, FIONBIO, &enabled) == 0);
    check(SetHandleInformation(reinterpret_cast<HANDLE>(child.value), HANDLE_FLAG_INHERIT,
                               HANDLE_FLAG_INHERIT) != 0);
    check(send(parent.value, bytes.data(), static_cast<int>(bytes.size()), 0) ==
          static_cast<int>(bytes.size()));
    host = parent.release();
    worker = child.release();
#else
    int ends[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, ends) != 0)
        throw std::system_error(errno, std::generic_category(), "progress socket");
    host = ends[0];
    worker = ends[1];
    if (fcntl(host, F_SETFD, FD_CLOEXEC) < 0) {
        close_socket(host);
        close_socket(worker);
        throw std::runtime_error("cannot isolate control socket");
    }
#ifdef SO_NOSIGPIPE
    int enabled = 1;
    if (setsockopt(host, SOL_SOCKET, SO_NOSIGPIPE, &enabled, sizeof(enabled)) != 0) {
        close_socket(host);
        close_socket(worker);
        throw std::runtime_error("cannot configure control socket");
    }
#endif
    // Queue the small handshake while both descriptors are still owned here.
    if (send(host, bytes.data(), bytes.size(), 0) != static_cast<ssize_t>(bytes.size())) {
        close_socket(host);
        close_socket(worker);
        throw std::runtime_error("cannot queue progress handshake");
    }
#endif
}
Channel::~Channel() {
    close_socket(host);
    if (worker != invalid)
        close_socket(worker);
}
void Channel::in_parent() {
    close_socket(worker);
    worker = invalid;
}
void Channel::send_frame(const Json &frame) {
    auto data = frame.dump();
    check(data.size() <= 4096);
    uint32_t size = htonl(static_cast<uint32_t>(data.size()));
    data.insert(0, reinterpret_cast<const char *>(&size), sizeof(size));
    int flags = nonblocking;
#ifdef MSG_NOSIGNAL
    flags |= MSG_NOSIGNAL;
#endif
    auto length = static_cast<int>(data.size());
    check(send(host, data.data(), length, flags) == length);
}
void Channel::advance() {
    auto next = hello;
    const auto &points = journal.at("points");
    pause_sent = !points.empty() && points.back().at("tick") != points.back().at("total") &&
                 fs::exists(file.parent_path() / "pause.request");
    next["kind"] = pause_sent ? "pause" : "advance";
    next["seq"] = points.size();
    send_frame(next);
}
void Channel::record_command(const char *state) {
    journal["command"] = {{"request_id", command.at("request_id")},
                          {"tick", command.at("tick")},
                          {"patch", command.at("patch")},
                          {"status_queries", queries},
                          {"retries", retries},
                          {"state", state}};
    publish(file.parent_path() / "command.json", journal.at("command").dump() + "\n");
}
void Channel::request(bool status) {
    auto frame = command;
    if (status) {
        frame["kind"] = "status";
        ++queries;
    }
    waiting = true;
    checking = status;
    record_command("unconfirmed");
    send_frame(frame);
    deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(250);
}
void Channel::poll_timeout() {
    if (waiting && std::chrono::steady_clock::now() >= deadline) {
        check(!checking);
        request(true);
    }
}
void Channel::reply(const Json &message) {
    auto expected = command;
    expected["kind"] = message.at("kind");
    check(message.dump() == expected.dump());
    if (message.at("kind") == "unknown") {
        check(waiting && checking && retries == 0);
        ++retries;
        request(false);
        return;
    }
    check(message.at("kind") == "applied");
    if (!waiting)
        return; // A delayed acknowledgement and a status reply can both arrive.
    waiting = false;
    record_command("applied");
    advance();
}
void Channel::accept(const Json &message) {
    check(++frames <= 1024 && message.is_object() && message.at("protocol").is_number_integer() &&
          message.at("level").is_number_integer() && message.at("seq").is_number_unsigned());
    auto expected = hello;
    if (!ready) {
        expected["kind"] = "ready";
        check(message.dump() == expected.dump());
        ready = true;
        if (!command.is_null())
            request(false);
        else if (level >= 3)
            advance();
        return;
    }
    if (!command.is_null() && message.at("request_id") == command.at("request_id")) {
        reply(message);
        return;
    }
    check(!waiting);
    if (pause_sent) {
        expected["kind"] = "paused";
        expected["seq"] = journal.at("points").size();
        check(message == expected && !pause_ack);
        pause_ack = true;
        return;
    }
    expected["kind"] = "progress";
    Json point;
    for (auto key : {"seq", "tick", "total", "value"}) {
        expected[key] = message.at(key);
        point[key] = message.at(key);
        check(point.at(key).is_number_integer());
    }
    if (level >= 3) {
        expected["payload_ref"] = "state.bin";
        expected["sha256"] = point["sha256"] = message.at("sha256");
    }
    if (level >= 4)
        expected["view"] = point["view"] = message.at("view");
    check(message == expected);
    auto &points = journal.at("points");
    auto seq = point.at("seq").get<uint64_t>();
    if (seq > 0 && seq <= points.size()) {
        check(points.at(seq - 1).dump() == point.dump());
        return;
    }
    validate(point, points, level);
    if (level >= 3) {
        if (points.empty() && !restore.is_null()) {
            check(point.at("tick") == restore.at("tick") &&
                  point.at("total") == restore.at("total"));
            if (command.is_null())
                check(point.at("sha256") == restore.at("sha256"));
            if (level >= 4)
                check(point.at("view") ==
                      (command.is_null() ? restore.at("view")
                                         : patched_view(restore.at("view"), restore.at("patch"))));
        }
        auto dir = file.parent_path();
        auto bytes = read(dir / "output/state.bin", 65536);
        check(!bytes.empty() && digest(bytes) == point.at("sha256").get<std::string>());
        publish(dir / "states" / (std::to_string(seq) + ".bin"), bytes);
    }
    points.push_back(point);
    publish(file, journal.dump() + "\n");
    if (level >= 3)
        advance();
}
void Channel::pump(bool finished) {
    if (eof)
        return;
    // Bound work per poll so a noisy worker cannot starve waitpid or the deadline.
    for (unsigned reads = 0; finished || reads < 4; ++reads) {
        char buf[8192];
        auto n = recv(host, buf, sizeof(buf), nonblocking);
#ifdef _WIN32
        if (n == SOCKET_ERROR) {
            int error = WSAGetLastError();
            if (error == WSAECONNRESET)
                n = 0;
            else if (error == WSAEWOULDBLOCK) {
                if (!finished)
                    return;
                fd_set sockets;
                FD_ZERO(&sockets);
                FD_SET(host, &sockets);
                timeval grace{0, 250000};
                check(select(0, &sockets, nullptr, nullptr, &grace) == 1);
                continue;
            }
        }
#else
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            check(!finished);
            return;
        }
#endif
        check(n >= 0);
        if (!n) {
            check(pending.empty());
            eof = true;
            return;
        }
        pending.append(buf, n);
        size_t used = 0;
        while (pending.size() - used >= 4) {
            uint32_t length;
            std::memcpy(&length, pending.data() + used, 4);
            length = ntohl(length);
            check(length > 0 && length <= 4096);
            if (pending.size() - used < 4 + length)
                break;
            accept(parse_json(pending.substr(used + 4, length)));
            used += 4 + length;
        }
        pending.erase(0, used);
    }
}
bool Channel::complete() const {
    const auto &points = journal.at("points");
    return ready && !points.empty() && points.back().at("tick") == points.back().at("total");
}
Json receipt(const Json &journal) {
    const auto &points = journal.at("points");
    if (points.empty())
        return nullptr;
    Json result = {{"count", points.size()},
                   {"latest", points.back()},
                   {"sha256", digest(journal.dump() + "\n")}};
    if (journal.contains("command"))
        result["command"] = journal.at("command");
    return result;
}
Json Channel::receipt() const { return external::receipt(journal); }

Json read_progress(const fs::path &dir, const Json &identity) {
    auto path = dir / "progress.json";
    auto result = initial(identity);
#ifdef _WIN32
    auto h = CreateFileW(path.c_str(), GENERIC_READ,
                         FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                         OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (h == INVALID_HANDLE_VALUE && GetLastError() == ERROR_FILE_NOT_FOUND)
        return result;
    windows::Handle handle(h);
    BY_HANDLE_FILE_INFORMATION info{};
    check(GetFileType(h) == FILE_TYPE_DISK && GetFileInformationByHandle(h, &info) &&
          !(info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)) &&
          !info.nFileSizeHigh && info.nFileSizeLow && info.nFileSizeLow <= 512 * 1024);
    std::string bytes(info.nFileSizeLow, '\0');
    DWORD count = 0;
    check(ReadFile(h, bytes.data(), info.nFileSizeLow, &count, nullptr) && count == bytes.size());
#else
    // Open once so concurrent atomic replacement cannot mix sizes and contents.
    int fd = open(path.c_str(), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0 && errno == ENOENT)
        return result;
    check(fd >= 0);
    struct Handle {
        int fd;
        ~Handle() { close(fd); }
    } handle{fd};
    struct stat st{};
    check(fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_size > 0 && st.st_size <= 512 * 1024);
    std::string bytes(st.st_size, '\0');
    size_t offset = 0;
    while (offset < bytes.size()) {
        auto n = ::read(fd, bytes.data() + offset, bytes.size() - offset);
        if (n < 0 && errno == EINTR)
            continue;
        check(n > 0);
        offset += n;
    }
#endif
    auto data = parse_json(bytes);
    check(data.at("points").is_array() && !data.at("points").empty());
    int level = result.at("level");
    if (data.contains("command")) {
        check(level >= 5);
        result["command"] = data.at("command");
    }
    for (const auto &point : data.at("points")) {
        validate(point, result.at("points"), level);
        if (level >= 3) {
            auto state = dir / "states" / (point.at("seq").dump() + ".bin");
            if (digest(read(state, 65536)) != point.at("sha256").get<std::string>())
                throw std::runtime_error("external checkpoint digest mismatch");
        }
        result.at("points").push_back(point);
    }
    check(result.dump() + "\n" == bytes);
    return result;
}
} // namespace biosphere::external
