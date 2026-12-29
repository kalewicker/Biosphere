#include "sdk/host/regional.hpp"
#include "sdk/host/expression.hpp"
#include "sdk/host/rule.hpp"
#include <bitset>
#include <map>
#include <tuple>

namespace biosphere::sdk {
namespace {
constexpr unsigned side = 256;
using Mask = std::bitset<side * side>;

int32_t signed_value(const Json &v) {
    check(v.is_number_integer() && (!v.is_number_unsigned() || v.get<uint64_t>() <= INT32_MAX) &&
              v.get<int64_t>() >= INT32_MIN && v.get<int64_t>() <= INT32_MAX,
          "invalid i32");
    return v.get<int32_t>();
}

std::vector<unsigned> sites(const Json &scope, unsigned w, unsigned h) {
    std::vector<unsigned> result;
    if (scope.contains("rect")) {
        auto &r = scope.at("rect");
        check(r.is_array() && r.size() == 4, "expected rectangle");
        auto x = bounded(r[0], w, "x"), y = bounded(r[1], h, "y");
        auto end_x = bounded(r[2], w, "x"), end_y = bounded(r[3], h, "y");
        check(x < end_x && y < end_y, "empty rectangle");
        for (auto j = y; j < end_y; ++j)
            for (auto i = x; i < end_x; ++i)
                result.push_back(j * w + i);
    } else {
        auto &cells = scope.at("cells");
        check(cells.is_array() && !cells.empty() && cells.size() <= w * h, "expected cell mask");
        for (auto &xy : cells) {
            check(xy.is_array() && xy.size() == 2, "expected cell coordinates");
            result.push_back(bounded(xy[1], h - 1, "y") * w + bounded(xy[0], w - 1, "x"));
        }
        std::sort(result.begin(), result.end());
        check(std::adjacent_find(result.begin(), result.end()) == result.end(),
              "duplicate mask site");
    }
    return result;
}

void validate_windows(Json &windows, const Json &rules, unsigned w, unsigned h) {
    check(windows.is_array() && windows.size() <= 32, "invalid override count");
    struct Window {
        unsigned first, until, priority;
        Mask mask;
    };
    std::vector<Window> checked;
    for (auto &scope : windows) {
        check(scope.is_object() && scope.size() == 4 &&
                  scope.contains("rect") != scope.contains("cells"),
              "expected one mask and explicit precedence");
        check(rules.contains(scope.at("rule").get<std::string>()), "unknown regional rule");
        auto &interval = scope.at("ticks");
        check(interval.is_array() && interval.size() == 2, "expected tick interval");
        Window current{bounded(interval[0], UINT32_MAX, "start tick"),
                       bounded(interval[1], UINT32_MAX, "end tick"),
                       bounded(scope.at("precedence"), UINT32_MAX, "precedence"),
                       {}};
        check(current.first < current.until, "empty tick interval");
        for (auto i : sites(scope, w, h))
            current.mask.set(i);
        for (auto &prior : checked)
            check(current.priority != prior.priority || current.first >= prior.until ||
                      prior.first >= current.until || (current.mask & prior.mask).none(),
                  "ambiguous regional precedence");
        if (scope.contains("cells"))
            std::sort(scope.at("cells").begin(), scope.at("cells").end());
        checked.push_back(current);
    }
    // Resolution paints low precedence first. A tie can only touch disjoint sites or ticks.
    std::sort(windows.begin(), windows.end(), [](const Json &a, const Json &b) {
        if (a.at("precedence") != b.at("precedence"))
            return a.at("precedence") < b.at("precedence");
        return a < b;
    });
}
} // namespace

Json compile_regional(const std::string &source) {
    auto draft = draft_source(source);
    auto doc = draft.at("document");
    check(doc.is_object() && doc.size() == 9 && doc.at("schema") == "regional-rules.v1",
          "invalid regional rule set");
    auto id = doc.at("id").get<std::string>();
    auto version = bounded(doc.at("version"), UINT32_MAX, "version");
    auto w = bounded(doc.at("width"), side, "width"), h = bounded(doc.at("height"), side, "height");
    bool binary = doc.at("profile") == "binary";
    check(!id.empty() && id.size() <= 100 && version && w && h &&
              (binary ? w >= 3 && h >= 3 : doc.at("profile") == "increment_i32"),
          "invalid regional profile");
    auto &rules = doc.at("rules");
    check(rules.is_object() && !rules.empty() && rules.size() <= 16 &&
              rules.contains(doc.at("default").get<std::string>()),
          "invalid default or rule count");
    validate_windows(doc.at("overrides"), rules, w, h);
    unsigned limit = 0;
    Json programs = Json::array(), keys = Json::array();
    for (auto &[name, rule] : rules.items()) {
        check(!name.empty() && name.size() <= 64, "invalid rule name");
        keys.push_back(name);
        if (binary) {
            auto local = compile_expression(rule.dump());
            auto n = bounded(rule.at("limits").at("instructions"), 64, "instructions");
            limit = std::max(limit, n);
            rule = {{"id", local.at("id")},
                    {"version", local.at("version")},
                    {"limit", n},
                    {"semantic_sha256", local.at("semantic_sha256")}};
            programs.push_back(std::move(local));
        } else {
            check(rule.is_object() && rule.size() == 1, "expected checked increment");
            programs.push_back(signed_value(rule.at("increment")));
        }
    }
    Json result = {{"schema", "regional-program.v1"},
                   {"source", source},
                   {"id", id},
                   {"version", version},
                   {"plan", doc},
                   {"keys", keys},
                   {"programs", std::move(programs)},
                   {"instruction_limit", limit},
                   {"semantic_sha256", digest(doc.dump())},
                   {"locations", draft.at("locations")}};
    check(result.dump().size() < 262144, "regional program too large");
    return result;
}

Schedule::Schedule(const Json &program, unsigned width, unsigned height) : size(width * height) {
    auto &plan = program.at("plan");
    check(plan.at("width") == width && plan.at("height") == height, "regional grid mismatch");
    std::map<std::string, uint8_t> codes;
    for (auto &key : program.at("keys")) {
        auto index = codes.size();
        codes.emplace(key.get<std::string>(), static_cast<uint8_t>(index));
    }
    fallback = codes.at(plan.at("default").get<std::string>());
    for (auto &scope : plan.at("overrides")) {
        auto &t = scope.at("ticks");
        overrides.push_back({t[0].get<unsigned>(), t[1].get<unsigned>(),
                             codes.at(scope.at("rule").get<std::string>()),
                             sites(scope, width, height)});
    }
}

std::vector<uint8_t> Schedule::resolve(unsigned tick) const {
    std::vector<uint8_t> owners(size, fallback);
    for (auto &window : overrides)
        if (window.first <= tick && tick < window.until)
            for (auto i : window.sites)
                owners[i] = window.owner;
    return owners;
}
std::string Schedule::record(const std::vector<uint8_t> &owners) {
    std::string encoded;
    for (auto index : owners)
        encoded.push_back("0123456789abcdef"[index]);
    return encoded;
}

Json run_increments(const Json &program, const fs::path &world, const fs::path &previous) {
    check(compile_regional(program.at("source").get<std::string>()).dump() == program.dump(),
          "changed regional program");
    auto &plan = program.at("plan");
    auto spec = draft_source(read(world, 262144)).at("document");
    check(spec.is_object() && spec.size() == 2 + size_t(previous.empty()) &&
              spec.at("schema") == "increment-world.v1",
          "expected increment-world.v1");
    auto steps = bounded(spec.at("steps"), 256, "steps");
    Schedule schedule(program, plan.at("width"), plan.at("height"));
    check(steps && schedule.size * (steps + 1) <= 1048576, "invalid world budget");
    Json initial;
    unsigned start = 0;
    auto &law = program.at("semantic_sha256");
    if (previous.empty())
        initial = spec.at("values");
    else {
        auto saved = parse_json(read(previous, 32 * 1024 * 1024)).at("checkpoint");
        auto &body = saved.at("state");
        check(saved.size() == 2 && saved.at("sha256") == digest(body.dump()) && body.size() == 4 &&
                  body.at("schema") == "increment-checkpoint.v1" && body.at("law") == law,
              "invalid regional checkpoint");
        start = bounded(body.at("tick"), UINT32_MAX - steps, "tick");
        initial = body.at("values");
    }
    check(initial.is_array() && initial.size() == schedule.size, "invalid initial values");
    std::vector<int32_t> current, increments;
    for (auto &v : initial)
        current.push_back(signed_value(v));
    for (auto &v : program.at("programs"))
        increments.push_back(signed_value(v));
    Json frames = Json::array({{{"tick", start}, {"values", current}}});
    for (unsigned i = 0; i < steps; ++i) {
        auto owners = schedule.resolve(start + i);
        auto next = current;
        for (unsigned j = 0; j < current.size(); ++j) {
            int64_t v = int64_t(current[j]) + increments[owners[j]];
            check(v >= INT32_MIN && v <= INT32_MAX, "regional signed overflow");
            next[j] = static_cast<int32_t>(v);
        }
        current.swap(next);
        frames.push_back(
            {{"tick", start + i + 1}, {"values", current}, {"owners", Schedule::record(owners)}});
    }
    Json body = {{"schema", "increment-checkpoint.v1"},
                 {"law", law},
                 {"tick", start + steps},
                 {"values", current}};
    return {{"schema", "increment-run.v1"},
            {"backend", "cpu"},
            {"keys", program.at("keys")},
            {"semantic_sha256", law},
            {"program_sha256", digest(program.dump())},
            {"world_sha256", digest(spec.dump())},
            {"frames", std::move(frames)},
            {"checkpoint", {{"state", body}, {"sha256", digest(body.dump())}}}};
}
} // namespace biosphere::sdk
