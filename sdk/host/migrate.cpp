#include "engines/lattice/life.hpp"
#include "sdk/host/cli.hpp"
#include "sdk/host/rule.hpp"
#include <map>

namespace biosphere::sdk {
namespace {
// The first migration supports the published BS-009 CPU study, including its
// pre-placement records. Derive every source filename from the compiled recipe.
constexpr auto study = "02c329cd6a909a03d466bb5d35e87e0f093d230c7b3e3458dad870548fbaa1bc";
struct Archive {
    fs::path root;
    std::map<std::string, std::string> files;
    Json hashes = Json::object();
    std::string fetch(const std::string &key) {
        auto path = root / key;
        check(fs::canonical(path) == fs::canonical(root) / key, "aliased evidence path");
        auto raw = read(path);
        files[key] = raw;
        hashes[key] = digest(raw);
        return raw;
    }
    Json load(const std::string &key) { return parse_json(fetch(key)); }
    Json convert() {
        auto recipe = fetch("study.yaml");
        auto lock = load("study.lock.json");
        auto plan = compile(recipe, RecipeUse::study, lock.value("overrides", Json::object()));
        check(plan.at("study_sha256") == study && plan.at("profile") == "life",
              "unsupported migration profile: expected BS-009 Life CPU");
        plan["campaign_id"] = lock.at("campaign_id");
        plan["binary_sha256"] = lock.at("binary_sha256");
        plan["recipe_sha256"] = digest(recipe);
        if (lock.contains("segment_protocol"))
            plan["segment_protocol"] = 1;
        if (lock.contains("sample_protocol"))
            plan["sample_protocol"] = 1;
        if (lock.contains("checkpoint_protocol"))
            plan["checkpoint_protocol"] = 1;
        if (lock.contains("placement")) {
            verify_placement(lock);
            plan["placement"] = lock.at("placement");
        }
        check(plan == lock, "legacy execution lock mismatch");
        auto summary = load("reports/summary.json");
        check(summary.at("campaign_id") == lock.at("campaign_id") &&
                  summary.at("study_sha256") == study && summary.at("backend") == "cpu" &&
                  summary.at("completed") == 2 && summary.at("attempts").size() == 2 &&
                  summary.at("life").size() == 2 && summary.at("runs").size() == 2,
              "incomplete historical report");
        Json rows = Json::array(), placements = Json::array();
        Json commits = Json::array();
        size_t index = 0;
        for (const auto &job : plan.at("jobs")) {
            auto run = job.at("run_id").get<std::string>();
            auto dir = "runs/" + run + "/attempts/1/";
            auto attempt = digest(lock.at("campaign_id").get<std::string>() + run + "1");
            auto model = plan.at("models").at(job.at("model_sha256").get<std::string>());
            auto input = load(dir + "input.json"), execution = load(dir + "execution.json"),
                 outcome = load(dir + "outcome.json");
            for (const auto *p : {&input, &execution, &outcome})
                check(p->at("protocol") == 1 && p->at("attempt_id") == attempt &&
                          p->at("run_id") == run &&
                          p->at("binary_sha256") == lock.at("binary_sha256") &&
                          p->at("seed") == job.at("seed") && p->at("ordinal") == 1,
                      "attempt identity mismatch");
            check(input.contains("checkpoint_protocol") == lock.contains("checkpoint_protocol") &&
                      input.value("checkpoint_protocol", 1) == 1 && input.at("model") == model &&
                      input.at("record") == plan.at("recipe").at("record") &&
                      input.at("stop") == 48 && !input.contains("restore") &&
                      !input.contains("branch") && outcome.at("state") == "completed",
                  "historical input mismatch");
            auto trace = load(dir + "output/evidence.json"),
                 result = load(dir + "output/result.json");
            check(hashes.at(dir + "output/evidence.json") == outcome.at("evidence_sha256") &&
                      hashes.at(dir + "output/result.json") == outcome.at("result_sha256") &&
                      result.at("run_id") == run && result.at("attempt_id") == attempt &&
                      trace.at("backend") == "cpu" &&
                      trace.at("operation") == "lattice.life.step.v1" &&
                      trace.at("dispatches") == 48 && trace.at("start") == 0 &&
                      trace.at("counts").size() == 49 && trace.at("sha256").size() == 13,
                  "legacy evidence mismatch");
            auto selected = outcome;
            selected["selected"] = true;
            selected["path"] = dir.substr(0, dir.size() - 1);
            check(selected == summary.at("attempts").at(index) && result.at("protocol") == 1 &&
                      trace.at("protocol") == 1 &&
                      trace.at("frames") ==
                          Json::array({0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48}) &&
                      trace.at("checkpoints") == Json::array({0, 12, 24, 36, 48}),
                  "legacy selection or cadence mismatch");
            if (trace.contains("placement")) {
                const auto &p = trace.at("placement");
                check(p.at("policy") == "require" && p.at("count_backend") == "cpu" &&
                          p.at("completed_steps") == 48 && p.at("kernel") == "cpu_life",
                      "invalid historical placement");
            }
            trace["run_id"] = run;
            const auto &reported = summary.at("runs").at(index);
            check(trace == summary.at("life").at(index) && reported.at("run_id") == run &&
                      reported.at("value") == result.at("value") &&
                      outcome.at("value") == result.at("value") &&
                      reported.at("treatment") == job.at("treatment") &&
                      reported.at("state") == "completed",
                  "historical report mismatch");
            placements.push_back(trace.value("placement", Json(nullptr)));
            auto grid = life::grid_of(model);
            std::vector<uint8_t> cells(grid.size());
            for (const auto &xy : model.at("initial").at("cells"))
                cells.at(xy.at(1).get<size_t>() * grid.width + xy.at(0).get<size_t>()) = 1;
            auto cpu = life::cpu(grid, cells);
            Json ticks = Json::array();
            for (unsigned t = 0; t <= 48; ++t) {
                if (t)
                    cpu->step();
                check(cpu->count() == trace.at("counts").at(t), "historical count mismatch");
                Json row = {{"tick", t}, {"live", cpu->count()}};
                if (t % 4 == 0) {
                    auto key = std::to_string(t);
                    auto raw = fetch(dir + "output/" + key + ".life");
                    check(trace.at("sha256").at(key) == digest(raw) &&
                              raw == life::snapshot(grid, t, cpu->cells()),
                          "snapshot mismatch at tick " + key);
                    row["state_sha256"] = digest(raw);
                }
                ticks.push_back(row);
            }
            if (lock.contains("checkpoint_protocol")) {
                auto valid =
                    checkpoint::verified(root / dir / "output", input, checkpoint::Format::life);
                check(valid.size() == 5, "missing or invalid checkpoint manifest");
                for (const auto &entry : valid) {
                    auto path = dir + "output/" + entry.at("step").dump() + ".manifest.json";
                    check(digest(fetch(path)) == entry.at("manifest_sha256").get<std::string>(),
                          "manifest changed");
                    commits.push_back(entry);
                }
            }
            check(cpu->count() == result.at("value"), "endpoint mismatch");
            rows.push_back({{"run_id", run}, {"treatment", job.at("treatment")}, {"ticks", ticks}});
            ++index;
        }
        if (lock.contains("checkpoint_protocol"))
            check(summary.at("checkpoints") == commits, "historical checkpoint mismatch");
        Json data = {{"schema", "life-history.v1"}, {"study_sha256", study}, {"runs", rows}};
        return {{"schema", "migration.v1"},
                {"campaign_id", lock.at("campaign_id")},
                {"source_sha256", hashes},
                {"historical_placement", placements},
                {"export_sha256", digest(data.dump() + "\n")},
                {"data", data}};
    }
};
} // namespace
Json inspect(const fs::path &path) {
    Archive archive{path / "original", {}};
    auto expected = archive.convert();
    auto data = read(path / "history.json");
    check(data == expected.at("data").dump() + "\n", "modified history");
    expected.erase("data");
    check(expected == parse_json(read(path / "migration.json")), "modified migration report");
    return expected;
}
Json migrate(const fs::path &source, const fs::path &target) {
    auto relative =
        fs::weakly_canonical(fs::absolute(target)).lexically_relative(fs::canonical(source));
    check(!relative.empty() && *relative.begin() == ".." && !fs::exists(target),
          "expected a fresh destination outside the source");
    Archive archive{source, {}};
    auto report = archive.convert();
    check(fs::create_directories(target), "migration destination exists");
    for (auto &[key, raw] : archive.files)
        publish(target / "original" / key, raw);
    publish(target / "history.json", report.at("data").dump() + "\n");
    report.erase("data");
    publish(target / "migration.json", report.dump() + "\n");
    return inspect(target);
}
} // namespace biosphere::sdk
