#pragma once
#include "core/api.hpp"
#include <chrono>

namespace biosphere::external {
// A socket belongs to exactly one launch. Only the child end survives exec.
class Channel {
#ifdef _WIN32
    using Socket = std::uintptr_t;
#else
    using Socket = int;
#endif
    static constexpr Socket invalid = static_cast<Socket>(-1);
    Socket host = invalid, worker = invalid;
    Json hello, journal;
    fs::path file;
    std::string pending;
    bool eof = false, ready = false, pause_sent = false, pause_ack = false;
    int level;
    Json restore, command;
    unsigned queries = 0, retries = 0;
    bool waiting = false, checking = false;
    std::chrono::steady_clock::time_point deadline;
    void send_frame(const Json &frame);
    void request(bool status);
    void record_command(const char *state);
    void reply(const Json &message);
    void advance();
    unsigned frames = 0;
    void accept(const Json &message);

  public:
    Channel(const fs::path &dir, const Json &identity);
    Channel(const Channel &) = delete;
    ~Channel();
    Socket child_fd() const { return worker; }
    void in_child() const;
    void in_parent();
    void pump(bool finished);
    bool complete() const;
    bool paused() const { return pause_ack; }
    void poll_timeout();
    Json receipt() const;
};
Json capabilities(int level);
Json patched_view(const Json &view, const Json &patch);
Json read_progress(const fs::path &dir, const Json &identity);
Json receipt(const Json &journal);
} // namespace biosphere::external
