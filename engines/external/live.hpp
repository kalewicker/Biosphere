#pragma once
#include "core/api.hpp"

namespace biosphere::external {
// A socket belongs to exactly one launch. Only the child end survives exec.
class Channel {
    int host = -1;
    int worker = -1;
    Json hello, journal;
    fs::path file;
    std::string pending;
    bool ready = false;
    unsigned frames = 0;
    void accept(const Json &message);

  public:
    Channel(const fs::path &dir, const Json &identity);
    Channel(const Channel &) = delete;
    ~Channel();
    int child_fd() const { return worker; }
    void in_child() const;
    void in_parent();
    void pump(bool finished);
    bool complete() const;
    Json receipt() const;
};
Json read_progress(const fs::path &dir, const Json &identity);
Json receipt(const Json &journal);
} // namespace biosphere::external
