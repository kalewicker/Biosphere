// E09 CPU reference. Only training jobs can supply feedback.
#include <algorithm>
#include <array>
#include <cmath>
#include <iostream>
#include <nlohmann/json.hpp>
#include <set>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

namespace {
using Json = nlohmann::json;

void require(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid E09 job");
}

int integer(const Json &value, int lo, int hi) {
    require(value.is_number_integer() && value >= lo && value <= hi);
    return value.get<int>();
}

struct Unit {
    int id, weight, usage;
    NLOHMANN_DEFINE_TYPE_INTRUSIVE(Unit, id, weight, usage)
};

std::vector<int> permutation(const Json &values, int n) {
    require(values.is_array() && values.size() == static_cast<size_t>(n));
    std::vector<int> result;
    for (const auto &v : values)
        result.push_back(integer(v, 0, n - 1));
    require(std::set<int>(result.begin(), result.end()).size() == result.size());
    return result;
}

Json execute(const Json &job) {
    auto state = job.at("state");
    const auto &cues = job.at("cues");
    const bool training = job.contains("feedback");
    require(job.is_object() && job.size() == (training ? 3 : 2));
    require(cues.is_array() && !cues.empty() && cues.size() <= 512);
    const auto arm = state.at("arm").get<std::string>();
    const bool dynamic = arm == "developmental" || arm == "random_prune";
    require(dynamic || arm == "static6" || arm == "static4" || arm == "frozen6");
    const auto sensors = permutation(state.at("sensors"), 12);
    const auto prune = permutation(state.at("prune"), 8);
    const auto &weights = state.at("initial");
    require(weights.is_array() && weights.size() == 12);
    for (const auto &w : weights)
        require(std::abs(integer(w, -1, 1)) == 1);
    int episode = integer(state.at("episode"), 0, 160);
    int next = integer(state.at("next"), 4, 8);
    int work = integer(state.at("work"), 0, 1280);
    if (training)
        require(job.at("feedback").is_array() && job.at("feedback").size() == cues.size() &&
                episode + static_cast<int>(cues.size()) <= 160);
    std::vector<Unit> units;
    require(state.at("units").is_array() && !state.at("units").empty() &&
            state.at("units").size() <= 8);
    for (const auto &u : state.at("units")) {
        int id = integer(u.at("id"), 0, next - 1);
        require(units.empty() || units.back().id < id);
        units.push_back({id, integer(u.at("weight"), -16, 16), integer(u.at("usage"), 0, 2560)});
    }
    std::vector<int> actions;
    for (size_t k = 0; k < cues.size(); ++k) {
        int cue = integer(cues.at(k), 0, 4095);
        std::array<int, 12> rates{};
        for (auto &u : units)
            rates[u.id] = (cue & (1 << sensors[u.id])) ? 4 : -4;
        for (int tick = 0; tick < 2; ++tick)
            for (auto &u : units)
                rates[u.id] /= 2;
        int sum = 0;
        for (auto &u : units)
            sum += rates[u.id] * u.weight;
        int action = sum >= 0 ? 1 : -1;
        actions.push_back(action);
        if (!training)
            continue;
        int target = integer(job.at("feedback").at(k), -1, 1);
        require(target != 0);
        ++episode;
        work += static_cast<int>(units.size());
        if (arm == "frozen6")
            continue;
        for (auto &u : units) {
            u.usage += std::abs(u.weight * rates[u.id]);
            if (action != target)
                u.weight = std::clamp(u.weight - action * rates[u.id], -16, 16);
        }
        if (dynamic && (episode == 16 || episode == 32)) {
            for (int i = 0; i < 2; ++i) {
                require(next < 8);
                units.push_back({next, weights.at(next).get<int>(), 0});
                ++next;
            }
        }
        if (dynamic && episode == 48) {
            require(units.size() == 8);
            auto less = [&](const Unit &a, const Unit &b) {
                if (arm == "random_prune")
                    return std::find(prune.begin(), prune.end(), a.id) <
                           std::find(prune.begin(), prune.end(), b.id);
                return std::tie(a.usage, a.id) < std::tie(b.usage, b.id);
            };
            for (int i = 0; i < 2; ++i)
                units.erase(std::min_element(units.begin(), units.end(), less));
        }
    }
    if (training) {
        state["units"] = units;
        state["next"] = next;
        state["work"] = work;
        state["episode"] = episode;
    }
    return {{"state", state}, {"actions", actions}};
}
} // namespace

int main() {
    try {
        const auto batch = Json::parse(std::cin);
        require(batch.is_array() && !batch.empty() && batch.size() <= 512);
        Json results = Json::array();
        for (const auto &job : batch)
            results.push_back(execute(job));
        std::cout << results.dump() << '\n';
        return std::cout ? 0 : 1;
    } catch (const std::exception &err) {
        std::cerr << err.what() << '\n';
        return 2;
    }
}
