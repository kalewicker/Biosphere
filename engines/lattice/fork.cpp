#include "engines/lattice/fork.hpp"
#include <algorithm>
#include <map>
#include <numeric>

namespace biosphere::life {
namespace {
void check(bool valid, const std::string &message) {
    if (!valid)
        throw std::runtime_error("Life fork: " + message);
}
} // namespace
// Replay the ordered write masks, then reduce the draft to one simultaneous
// intervention. Transient brush changes do not become simulated events.
static Json region(const Json &plan, Grid grid, const std::vector<uint8_t> *initial = nullptr) {
    const auto &events = plan.at("events");
    const Json brush = {{"version", 1}, {"quantization", "floor"}, {"interpolation", "bresenham"},
                        {"radius_unit", "cell"}, {"collision", "replace"}, {"rng", "none"}};
    check(plan.at("brush") == brush && plan.at("events_sha256") == digest(events.dump()),
          "unrecognized brush or altered region history");
    check(events.is_array() && !events.empty() && events.size() <= 128 &&
              plan.at("periodic") == (grid.boundary == Boundary::periodic),
          "invalid region history or boundary");
    std::map<size_t, std::pair<int, int>> sites;
    size_t total = 0;
    for (const auto &event : events) {
        auto &writes = event.at("writes");
        auto &points = event.at("points");
        auto &tool = event.at("tool");
        auto &radius = event.at("radius");
        check(event.size() == 7 && (tool == "rectangle" || tool == "lasso" || tool == "paint" ||
                  tool == "erase" || tool == "copy" || tool == "paste" || tool == "move") &&
                  points.is_array() && points.size() <= 2048 && radius.is_number_integer() &&
                  radius >= 0 && radius <= 32 && event.at("add").is_boolean() &&
                  event.at("clipped").is_number_unsigned() && writes.is_array() &&
                  !writes.empty() && writes.size() <= 4096,
              "invalid region gesture");
        check((tool == "copy" ? points.empty() : !points.empty()) &&
                  (tool != "lasso" || points.size() >= 3) &&
                  ((tool != "move" && tool != "paste") || points.size() == 1) &&
                  (tool == "paint" || tool == "erase" || radius == 0) &&
                  (tool == "lasso" || tool == "rectangle" || !event.at("add").get<bool>()),
              "inconsistent gesture options");
        for (auto &point : points)
            check(point.is_array() && point.size() == 2 && point[0].is_number_integer() &&
                      point[1].is_number_integer(), "invalid world point");
        auto mask = Json::array();
        bool select = tool == "rectangle" || tool == "lasso" || tool == "copy";
        total += writes.size();
        check(total <= 16384, "region history too large");
        for (const auto &write : writes) {
            check(write.is_array() && write.size() == 3 && write[0].is_number_unsigned() &&
                      write[0] < grid.size() && (mask.empty() || mask.back() < write[0]) &&
                      write[1].is_number_unsigned() && write[1] <= 1 &&
                      write[2].is_number_unsigned() && write[2] <= 1, "invalid region write");
            size_t index = write[0];
            int old = write[1], value = write[2];
            mask.push_back(index);
            auto [it, inserted] = sites.try_emplace(index, old, old);
            if (inserted && initial)
                check(initial->at(index) == old, "region checkpoint precondition failed");
            check(it->second.second == old && (!select || old == value) &&
                      (tool != "paint" || value == 1) && (tool != "erase" || value == 0),
                  "region precondition or tool mismatch");
            it->second.second = value;
        }
        check(event.at("mask_sha256") == digest(mask.dump()), "region mask digest mismatch");
    }
    auto commands = Json::array();
    for (auto [i, values] : sites) {
        if (values.first != values.second)
            commands.push_back({{"operation", "set_cell"}, {"x", i % grid.width},
                                {"y", i / grid.width}, {"old", values.first}, {"new", values.second}});
    }
    check(!commands.empty() && commands.size() <= 4096, "expected 1 to 4096 changed cells");
    return commands;
}

void verify_region(const Json &plan, Grid grid, std::vector<uint8_t> &cells) {
    auto commands = region(plan, grid, &cells);
    for (const auto &c : commands)
        cells.at(c.at("y").get<size_t>() * grid.width + c.at("x").get<size_t>()) = c.at("new");
    check(digest(snapshot(grid, plan.at("tick"), cells)) == plan.at("post_sha256").get<std::string>(),
          "region result digest mismatch");
}

void validate_plan(const Json &p, Grid grid, int stop) {
    if (p.is_object() && p.at("version").is_number_integer() && p.at("version") == 2) {
        check(p.size() == 11 && p.at("operation") == "set_region" && p.at("treatment").is_string()
                  && p.at("tick").is_number_unsigned() && p.at("tick") < stop &&
                  p.at("seed").is_number_unsigned() && p.at("checkpoint_sha256").is_string()
                  && p.at("post_sha256").is_string(), "invalid v2 region plan");
        return;
    }
    check(p.is_object() && p.size() == 9 && p.at("version").is_number_integer() &&
              p.at("version") == 1 && p.at("operation") == "set_cell" &&
              p.at("treatment").is_string(),
          "expected a v1 set_cell plan");
    for (auto key : {"tick", "x", "y", "expected", "value", "seed"}) {
        auto &v = p.at(key);
        check(v.is_number_integer() && v >= 0 && v <= INT32_MAX, std::string("invalid ") + key);
    }
    check(p.at("tick") < stop, "choose a checkpoint before the final tick");
    check(p.at("x") < grid.width && p.at("y") < grid.height, "cell outside the grid");
    check(p.at("expected") <= 1 && p.at("value") <= 1 && p.at("expected") != p.at("value"),
          "intervention must change a binary value");
}

Json fork_lock(const Json &source) {
    auto lock = compile(source.at("study").dump(), RecipeUse::fork);
    check(lock.at("profile") == "life" && lock.at("jobs").size() == 3 &&
              lock.at("models").size() == 1,
          "expected three matched Life jobs");
    bool multi = source.contains("life_fork_v2");
    auto &p = source.at(multi ? "life_fork_v2" : "life_fork_v1");
    check(p.at("version") == (multi ? 2 : 1), "fork version mismatch");
    auto &ref = source.at("reference");
    auto grid = grid_of(lock.at("models").begin().value());
    validate_plan(p, grid, lock.at("recipe").at("execution").at("stop").at("at"));
    Json edits;
    if (multi) {
        check(p.at("checkpoint_sha256") == ref.at("checkpoint_sha256"), "wrong region checkpoint");
        edits = region(p, grid);
    }
    lock["fork"] = {{"plan", p}, {"reference", ref}};
    auto study = digest(lock.dump());
    lock["study_sha256"] = study;
    Json hashes = Json::object();
    for (auto &job : lock["jobs"]) {
        auto role = job.at("treatment").get<std::string>();
        check(role == "control" || role == "sham" || role == "intervention", "unknown arm");
        auto id = digest(study + role);
        job["run_id"] = id;
        hashes[id] = ref.at("checkpoint_sha256");
        auto commands = Json::array();
        if (multi && role != "control") {
            commands = edits;
            if (role == "sham")
                for (auto &c : commands)
                    c["new"] = c.at("old");
        } else if (role != "control") {
            commands.push_back({{"operation", "set_cell"},
                                {"x", p.at("x")},
                                {"y", p.at("y")},
                                {"old", p.at("expected")},
                                {"new", role == "sham" ? p.at("expected") : p.at("value")}});
        }
        job["branch"] = {{"version", p.at("version")},
                         {"role", role},
                         {"tick", p.at("tick")},
                         {"commands", commands},
                         {"parent_attempt", ref.at("attempt")},
                         {"parent_run", ref.at("run")},
                         {"parent_campaign", ref.at("campaign")},
                         {"rng_policy", "deterministic_no_draws"},
                         {"undo", "fork_from_pre_intervention"},
                         {"placement", "host_before_backend_initialization"}};
    }
    lock["restore"] = {{"parent", ref.at("campaign")},
                       {"parent_run", ref.at("run")},
                       {"tick", p.at("tick")},
                       {"hashes", hashes}};
    if (source.contains("replay_of")) {
        lock["restore"]["replay_of"] = source.at("replay_of");
        lock["restore"]["replay_digests"] = source.at("replay_digests");
    }
    return lock;
}

Json apply_branch(const Json &job, Grid grid, std::vector<uint8_t> &cells) {
    auto journal = job.at("branch");
    auto &restore = job.at("restore");
    int tick = restore.at("tick");
    auto phase = [&]() {
        return Json{{"tick", tick},
                    {"live_count", std::accumulate(cells.begin(), cells.end(), 0)},
                    {"sha256", digest(snapshot(grid, tick, cells))}};
    };
    journal["run_id"] = job.at("run_id");
    journal["attempt_id"] = job.at("attempt_id");
    journal["pre_intervention"] = phase();
    check(journal.at("tick") == tick &&
              journal.at("pre_intervention").at("sha256") == restore.at("sha256"),
          "pre-intervention checkpoint mismatch");
    auto &commands = journal.at("commands");
    auto &role = journal.at("role");
    check(role == "control" ? commands.empty()
                            : (journal.at("version") == 2 ? !commands.empty() && commands.size() <= 4096
                                                          : commands.size() == 1),
          "unexpected command count");
    for (auto &command : commands) {
        auto x = command.at("x").get<uint32_t>(), y = command.at("y").get<uint32_t>();
        check(command.at("operation") == "set_cell" && x < grid.width && y < grid.height,
              "invalid cell command");
        auto &cell = cells.at(size_t(y) * grid.width + x);
        check(command.at("old") == cell, "cell precondition failed");
        auto value = command.at("new").get<int>();
        check((value == 0 || value == 1) && (value == cell) == (role == "sham"),
              "incorrect sham or edit");
        cell = static_cast<uint8_t>(value);
    }
    journal["post_intervention"] = phase();
    journal["next_update"] = tick + 1;
    return journal;
}

std::string trajectory_digest(const Json &trace) {
    return digest(Json::array({trace.at("counts"), trace.at("sha256")}).dump());
}

void compare_branches(const fs::path &root, Json &summary) {
    auto &traces = summary.at("life");
    auto &ref = summary.at("fork").at("reference");
    int tick = summary.at("restore").at("tick");
    for (auto &trace : traces) {
        auto &journal = trace.at("journal");
        auto run = trace.at("run_id").get<std::string>();
        auto dir = root / "runs" / run / "attempts/1";
        if (summary.at("restore").contains("replay_of"))
            check(summary.at("restore").at("replay_digests").at(run) == trajectory_digest(trace),
                  "replay diverged from recorded trajectory");
        auto input = parse_json(read(dir / "input.json", 8 * 1024 * 1024));
        auto grid = grid_of(input.at("model"));
        auto cells = decode(grid, tick, read(dir / "restore.life", grid.size() + 28));
        check(journal == apply_branch(input, grid, cells) &&
                  read(dir / "output/journal.json") == journal.dump() + "\n",
              "journal mismatch");
        check(trace.at("start") == tick &&
                  trace.at("sha256").at(std::to_string(tick)) ==
                      journal.at("post_intervention").at("sha256") &&
                  trace.at("counts").at(0) == journal.at("post_intervention").at("live_count"),
              "post-intervention sample mismatch");
    }
    if (traces.size() != 3)
        return;
    check(traces[0].at("journal").at("role") == "control" &&
              traces[1].at("journal").at("role") == "sham" &&
              traces[2].at("journal").at("role") == "intervention",
          "unexpected treatment order");
    auto &control = traces[0], &sham = traces[1], &edit = traces[2];
    check(control.at("counts") == ref.at("counts"), "control differs from parent counts");
    for (auto &[t, hash] : ref.at("sha256").items())
        check(control.at("sha256").at(t) == hash, "control differs from parent at " + t);
    check(control.at("sha256") == sham.at("sha256") && control.at("counts") == sham.at("counts"),
          "sham differs from control");
    Json differences = Json::array();
    Json first_count = nullptr, first_grid = nullptr;
    auto frame = [&](size_t arm, int t) {
        auto dir = root / summary.at("runs").at(arm).at("source").get<std::string>();
        return read(dir / "output" / (std::to_string(t) + ".life"), 16 * 1024 * 1024 + 28);
    };
    for (size_t i = 0; i < control.at("counts").size(); ++i) {
        int t = tick + int(i);
        auto left = frame(0, t), right = frame(2, t);
        check(left.size() == right.size() && left.compare(0, 28, right, 0, 28) == 0,
              "incompatible frames");
        int changed = 0;
        for (size_t j = 28; j < left.size(); ++j)
            changed += left[j] != right[j];
        if (changed && first_grid.is_null())
            first_grid = t;
        if (control.at("counts")[i] != edit.at("counts").at(i) && first_count.is_null())
            first_count = t;
        differences.push_back(changed);
    }
    if (summary.at("restore").contains("replay_of"))
        summary["replay_verified"] = true;
    auto &plan = summary.at("fork").at("plan");
    if (plan.at("version") == 2)
        check(edit.at("journal").at("post_intervention").at("sha256") == plan.at("post_sha256"),
              "region digest differs after execution");
    check(differences.at(0) == edit.at("journal").at("commands").size(),
          "unexpected number of changed sites");
    summary["comparison"] = {
        {"first_frame_difference", first_grid}, {"first_count_difference", first_count},
        {"control_matches_parent", true},       {"sham_matches_control", true},
        {"changed_sites", differences},         {"parent_grids_checked", ref.at("sha256").size()},
        {"contrast", "intervention_vs_control"}};
}
} // namespace biosphere::life
