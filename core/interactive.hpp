#pragma once
#include "core/api.hpp"
#include <functional>

namespace biosphere {
// Project workers only. A boundary never changes the model or observation schedule.
class Interactive {
    fs::path folder, ledger;
    Json target, history = Json::array();
    std::string state = "paused";
    bool stepping = false;

  public:
    Interactive(const fs::path &output, const Json &job);
    void boundary(uint32_t tick, bool terminal, const std::function<std::string()> &snapshot);
};
} // namespace biosphere
