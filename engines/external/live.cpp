#include "engines/external/live.hpp"
#include <arpa/inet.h>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

namespace biosphere::external {
namespace {
void check(bool ok) {
    if (!ok)
        throw std::runtime_error("invalid external progress");
}
void validate(const Json &point, const Json &points) {
    check(point.is_object() && point.size() == 4 && point.at("seq").is_number_unsigned() &&
          point.at("seq") == points.size() + 1 && points.size() < 256 &&
          point.at("tick").is_number_unsigned() && point.at("total").is_number_unsigned() &&
          point.at("total") > 0 && point.at("tick") <= point.at("total") &&
          point.at("total").get<uint64_t>() <= INT64_MAX &&
          point.at("value").is_number_integer() &&
          (!point.at("value").is_number_unsigned() || point.at("value").get<uint64_t>() <= INT64_MAX));
    if (!points.empty())
        check(points.back().at("tick") < point.at("tick") &&
              points.back().at("total") == point.at("total"));
}
Json initial(const Json &identity) {
    return {{"protocol", 1}, {"level", 2}, {"run_id", identity.at("run_id")},
            {"attempt_id", identity.at("attempt_id")}, {"points", Json::array()}};
}
} // namespace

Channel::Channel(const fs::path &dir, const Json &identity)
    : journal(initial(identity)), file(dir / "progress.json") {
    hello = {{"protocol", 1}, {"level", 2}, {"kind", "hello"}, {"seq", 0},
             {"run_id", identity.at("run_id")}, {"attempt_id", identity.at("attempt_id")},
             {"request_id", identity.at("attempt_id")}, {"payload_ref", nullptr}};
    auto bytes = hello.dump();
    uint32_t length = htonl(static_cast<uint32_t>(bytes.size()));
    bytes.insert(0, reinterpret_cast<const char *>(&length), sizeof(length));
    int ends[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, ends) != 0)
        throw std::system_error(errno, std::generic_category(), "progress socket");
    host = ends[0];
    worker = ends[1];
    // Queue the small handshake while both descriptors are still owned here.
    if (send(host, bytes.data(), bytes.size(), 0) != static_cast<ssize_t>(bytes.size())) {
        close(host);
        close(worker);
        throw std::runtime_error("cannot queue progress handshake");
    }
}
Channel::~Channel() {
    close(host);
    if (worker >= 0)
        close(worker);
}
void Channel::in_child() const { close(host); }
void Channel::in_parent() {
    close(worker);
    worker = -1;
}
void Channel::accept(const Json &message) {
    check(++frames <= 1024 && message.is_object() && message.at("protocol").is_number_integer() &&
          message.at("level").is_number_integer() && message.at("seq").is_number_unsigned());
    auto expected = hello;
    if (!ready) {
        expected["kind"] = "ready";
        check(message == expected);
        ready = true;
        return;
    }
    expected["kind"] = "progress";
    Json point;
    for (auto key : {"seq", "tick", "total", "value"}) {
        expected[key] = message.at(key);
        point[key] = message.at(key);
        check(point.at(key).is_number_integer());
    }
    check(message == expected);
    auto &points = journal.at("points");
    auto seq = point.at("seq").get<uint64_t>();
    if (seq > 0 && seq <= points.size()) {
        check(points.at(seq - 1).dump() == point.dump());
        return;
    }
    validate(point, points);
    points.push_back(point);
    publish(file, journal.dump() + "\n");
}
void Channel::pump(bool finished) {
    // Bound work per poll so a noisy worker cannot starve waitpid or the deadline.
    for (unsigned reads = 0; finished || reads < 4; ++reads) {
        char buf[8192];
        auto n = recv(host, buf, sizeof(buf), MSG_DONTWAIT);
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            check(!finished);
            return;
        }
        check(n >= 0);
        if (!n) {
            check(pending.empty());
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
    return {{"count", points.size()}, {"latest", points.back()},
            {"sha256", digest(journal.dump() + "\n")}};
}
Json Channel::receipt() const { return external::receipt(journal); }

Json read_progress(const fs::path &dir, const Json &identity) {
    auto path = dir / "progress.json";
    auto result = initial(identity);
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
    check(fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_size > 0 && st.st_size <= 65536);
    std::string bytes(st.st_size, '\0');
    size_t offset = 0;
    while (offset < bytes.size()) {
        auto n = ::read(fd, bytes.data() + offset, bytes.size() - offset);
        if (n < 0 && errno == EINTR)
            continue;
        check(n > 0);
        offset += n;
    }
    auto data = parse_json(bytes);
    check(data.at("points").is_array() && !data.at("points").empty());
    for (const auto &point : data.at("points")) {
        validate(point, result.at("points"));
        result.at("points").push_back(point);
    }
    check(result.dump() + "\n" == bytes);
    return result;
}
} // namespace biosphere::external
