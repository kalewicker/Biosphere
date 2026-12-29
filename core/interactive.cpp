#include "core/interactive.hpp"
#include <chrono>
#include <cstdlib>
#include <thread>

namespace biosphere {
Interactive::Interactive(const fs::path &output, const Json &job) {
    auto flag = std::getenv("BIOSPHERE_INTERACTIVE");
    if (!flag)
        return;
    auto config = parse_json(flag);
    target = config.at("target");
    target["run"] = job.at("run_id");
    target["worker"] = job.at("attempt_id");
    if (job.contains("branch"))
        target["branch"] = job.at("branch").at("role");
    folder = fs::path(config.at("directory").get<std::string>()) /
             job.at("attempt_id").get<std::string>();
    ledger = output.parent_path() / "controls.json";
    if (!fs::create_directory(folder))
        throw std::runtime_error("interactive worker identity already used");
    publish(ledger, Json{{"target", target}, {"commands", history}}.dump());
}

void Interactive::boundary(uint32_t tick, bool terminal,
                           const std::function<std::string()> &snapshot) {
    using namespace std::chrono;
    if (folder.empty())
        return;
    auto next = steady_clock::now() + milliseconds(200);
    auto expose = [&] {
        Json view = {{"target", target}, {"revision", history.size()}, {"tick", tick},
                     {"state", terminal ? "finished" : state}};
        if (!terminal && state != "running") {
            auto bytes = snapshot();
            publish(folder / "preview", bytes);
            view["sha256"] = digest(bytes);
        }
        if (!history.empty())
            view["last"] = history.back();
        publish(folder / "status.json", view.dump());
    };
    auto record = [&] {
        publish(ledger, Json{{"target", target}, {"commands", history}}.dump());
    };
    if (stepping) {
        history.back()["effective"] = tick;
        history.back()["state"] = terminal ? "finished" : "paused";
        stepping = false;
        record();
    }
    if (terminal || state != "running")
        expose();
    if (terminal) {
        fs::remove(folder / "preview");
        return;
    }
    for (;;) {
        auto file = folder / (std::to_string(history.size()) + ".json");
        if (fs::exists(file)) {
            auto request = parse_json(read(file, 4096));
            auto action = request.at("action").get<std::string>();
            auto id = request.at("id").get<std::string>();
            bool valid = history.size() < 512 && (history.size() < 511 || action == "resume") &&
                         request.at("target") == target && request.at("revision") == history.size() &&
                         request.at("requested") <= tick && id.size() == 32 &&
                         (state == "paused" ? action == "step" || action == "resume" || action == "pace"
                                            : action == "pause" || action == "resume");
            for (const auto &prior : history)
                if (prior.at("id") == id)
                    valid = false;
            if (!valid)
                throw std::runtime_error("invalid interactive command");
            request.erase("target");
            history.push_back(std::move(request));
            if (action == "step") {
                stepping = true;
                return; // Publish the receipt only after one legal transition.
            }
            state = action == "pause" ? "paused" : action == "pace" ? "paced" : "running";
            history.back()["effective"] = tick;
            history.back()["state"] = state;
            record();
            expose();
        }
        if (state == "running" || (state == "paced" && steady_clock::now() >= next))
            return;
        std::this_thread::sleep_for(milliseconds(15));
    }
}
} // namespace biosphere
