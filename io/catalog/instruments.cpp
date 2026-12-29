#include "io/catalog/catalog.hpp"
#include <cmath>
#include <map>
#include <tuple>

namespace biosphere {
namespace {
void check(bool ok, const char *message) {
    if (!ok)
        throw std::runtime_error(message);
}
uint64_t count(const Json &object, const char *name) {
    const auto &n = object.at(name);
    check(n.is_number_unsigned(), "invalid instrument counter");
    return n.get<uint64_t>();
}

Json resources(const fs::path &dir, const Json &attempt, const Json &backend) {
    if (!attempt.contains("writer") || !attempt.at("writer").contains("meter"))
        return {{"status", "missing"}, {"reason", "no worker meter"}};
    const auto &writer = attempt.at("writer");
    check(parse_json(read(dir / "output/writer.json", 4096)) == writer,
          "writer receipt differs from outcome");
    auto meter = writer.at("meter");
    const auto elapsed = count(meter, "host_elapsed_ns");
    check(meter.at("version") == 1 && count(meter, "writer_wait_ns") <= elapsed &&
              count(meter, "observer_ns") <= elapsed - count(meter, "writer_wait_ns") &&
              count(writer, "peak_pending_bytes") <= count(writer, "capacity_bytes") &&
              count(writer, "pending_bytes") == 0,
          "inconsistent worker cost");
    auto commands = count(meter, "gpu_commands"), untimed = count(meter, "gpu_untimed");
    check(untimed <= commands && count(meter, "gpu_ns") <= elapsed,
          "inconsistent device timing");
    if (backend == "cpu")
        check(!commands && !count(meter, "gpu_ns") && !count(meter, "device_peak_bytes") &&
                  !count(meter, "upload_bytes") && !count(meter, "download_bytes"),
              "unexpected device work on CPU");
    if (backend != "metal" && backend != "cpu") {
        for (auto key : {"gpu_ns", "gpu_commands", "gpu_untimed", "upload_bytes", "download_bytes",
                         "device_peak_bytes"})
            meter[key] = nullptr;
        meter["device_status"] = "unsupported";
    } else {
        meter["device_status"] = backend == "cpu" ? "not_applicable" : untimed ? "missing" : "valid";
        if (untimed)
            meter["gpu_ns"] = nullptr;
    }
    check(count(meter, "committed") <= count(meter, "accepted") &&
              count(meter, "accepted") <= count(meter, "attempted"),
          "inconsistent worker transition counts");
    meter["status"] = "valid";
    meter["writer_peak_bytes"] = writer.at("peak_pending_bytes");
    meter["payload_bytes"] = writer.at("payload_bytes");
    meter["scope"] = "backend_initialization_through_writer_drain";
    return meter;
}

Json work(const fs::path &dir, const Json &trace, const Json &model, const std::string &profile, const Json &cost,
          int last) {
    const auto &params = model.at("parameters");
    auto start = count(trace, "start");
    check(last >= 0 && start <= static_cast<uint64_t>(last), "invalid work interval");
    uint64_t steps = last - start, attempted = 0, accepted = 0, committed = 0;
    Json result = {{"first", start}, {"last", last}, {"committed_steps", steps},
                   {"device", trace.at("placement").at("device")}};
    if (profile == "hypergraph") {
        const auto &live = trace.at("live_counts");
        const bool growth = trace.at("rule") == "double_live";
        auto batches = count(trace, "attempted_batches");
        check(live.size() == steps + 1 && count(trace, "committed_batches") == steps &&
                  count(trace, "end") == static_cast<uint64_t>(last) &&
                  batches == steps + (trace.at("stop_reason") == "horizon" ? 0 : 1),
              "inconsistent graph batches");
        if (growth) {
            for (size_t i = 0; i < steps; ++i) {
                auto n = live.at(i).get<uint64_t>();
                check(live.at(i + 1) == 2 * n, "inconsistent growth count");
                attempted += n;
                accepted += n;
            }
        } else {
            for (const auto &decision : trace.at("decisions")) {
                auto n = count(decision, "candidates"), won = count(decision, "accepted");
                auto file = std::to_string(count(decision, "batch")) + ".matches.json";
                const auto pairs = parse_json(read(dir / "output" / file, 1024 * 1024));
                check(won <= n && pairs.at("candidates").size() == n &&
                          pairs.at("accepted").size() == won && pairs.at("rejected").size() == n - won,
                      "inconsistent rewrite candidate ledger");
                attempted += n;
                accepted += won;
            }
        }
        check(count(trace, "candidates") == attempted && count(trace, "accepted") == accepted &&
                  count(trace, "rejected") == attempted - accepted &&
                  trace.at("total_rewrites").get<uint64_t>() >= accepted,
              "inconsistent graph decisions");
        committed = accepted;
        result["unit"] = "rewrite";
        result["attempted_batches"] = batches;
        result["final_support"] = live.back();
        result["output_edge_writes"] = 2 * accepted;
    } else {
        const auto sites = count(params, "width") * count(params, "height");
        check(count(trace, "dispatches") == steps &&
                  count(trace.at("placement"), "completed_steps") == steps,
              "dispatch and commit clocks disagree");
        attempted = accepted = committed = sites * steps;
        result["unit"] = "site_update";
        result["sites"] = sites;
        result["final_support"] = profile == "life" ? trace.at("counts").back() : Json(nullptr);
        if (profile == "field")
            result["dt"] = params.at("dt");
    }
    if (cost.at("status") == "valid") {
        check(count(cost, "attempted") == attempted && count(cost, "accepted") == accepted &&
                  count(cost, "committed") == committed && count(cost, "steps") == steps,
              "worker work differs from committed evidence");
        if (trace.at("backend") == "metal") {
            auto commands = profile == "hypergraph" ? count(trace.at("placement"), "dispatches")
                                                      : steps + (profile == "life" ? 1 : 0);
            check(count(cost, "gpu_commands") == commands, "device dispatch count mismatch");
            if (profile != "hypergraph")
                check(count(cost, "device_peak_bytes") == count(trace.at("placement"), "buffer_bytes"),
                      "device allocation mismatch");
        }
    }
    result["attempted"] = attempted;
    result["accepted"] = accepted;
    result["rejected"] = attempted - accepted;
    result["committed"] = committed;
    result["status"] = "valid";
    return result;
}

Json definition(const std::string &series, const Json &clock) {
    bool field = series == "center_u" || series == "center_v";
    return {{"observer", series}, {"version", 1}, {"clock", clock}, {"phase", "post_commit"},
            {"width", 1}, {"stride", 1}, {"subject", field ? "center_cell" : "population"},
            {"units", field ? "dimensionless" : series == "live_cells" ? "cells" : "edges"},
            {"representation", field ? "fp32" : "integer"}, {"normalization", "none"},
            {"estimator", field ? "direct" : "census"}, {"null_model", nullptr},
            {"vocabulary", nullptr}, {"approximation", "none"}, {"uncertainty", nullptr},
            {"inclusion", "every_step"}, {"missing_policy", "no_imputation"}};
}
} // namespace

Json instruments(const fs::path &root, const Json &lock, const Json &summary, bool replay) {
    const auto profile = lock.at("profile").get<std::string>();
    const auto &stop = lock.at("recipe").at("execution").at("stop");
    const int horizon = stop.at("at");
    using Key = std::tuple<std::string, std::string, int>;
    std::map<Key, Json> index;
    if (replay) {
        auto page = query(root, 0, horizon, "", "", false);
        for (const auto &row : page.at("rows")) {
            Key key{row.at("attempt_id"), row.at("series"), row.at("step")};
            check(index.emplace(key, row).second, "duplicate replay sample");
        }
    }
    Json attempts = Json::array();
    std::map<std::string, const Json *> streams;
    for (const auto &s : summary.at("sample_streams"))
        streams.emplace(s.at("attempt_id").get<std::string>(), &s);
    for (const auto &a : summary.at("attempts")) {
        auto id = a.at("attempt_id").get<std::string>();
        auto dir = root / a.at("path").get<std::string>();
        auto input = parse_json(read(dir / "input.json", 8 * 1024 * 1024));
        bool pending = a.at("state") == "pending", failed = a.at("state") == "failed";
        check(!replay || !pending, "cannot replay an open attempt");
        const auto *s = !failed && streams.contains(id) ? streams.at(id) : nullptr;
        check(s || pending || failed, "missing terminal measurement stream");
        int first = s ? s->at("first").get<int>() : input.contains("restore") ?
                    input.at("restore").at("tick").get<int>() : 0;
        int last = s ? s->at("last").get<int>() : first - 1;
        int inherited = s ? s->at("inherited").get<int>() : 0;
        int end = pending ? last : horizon;
        check(first >= 0 && last <= horizon && last + 1 >= first + inherited, "invalid coverage");
        auto cost = resources(dir, a, summary.at("backend"));
        Json activity = {{"status", "missing"}, {"reason", a.at("state")}};
        if (!pending && !failed)
            activity = work(dir, evidence(dir, a), input.at("model"), profile, cost, last);
        if (failed && a.at("reason") == "storage_pressure" && cost.at("status") == "valid") {
            // A protective checkpoint remains useful for accounting and recovery only.
            check(streams.contains(id) && streams.at(id)->at("last") == first + count(cost, "steps")
                      && count(cost, "committed") == count(cost, "accepted"),
                  "protective checkpoint and worker work disagree");
            activity = {{"status", "protective_stop"}, {"first", first},
                        {"last", streams.at(id)->at("last")}, {"committed_steps", cost.at("steps")},
                        {"unit", profile == "hypergraph" ? "rewrite" : "site_update"},
                        {"attempted", cost.at("attempted")}, {"accepted", cost.at("accepted")},
                        {"committed", cost.at("committed")},
                        {"rejected", count(cost, "attempted") - count(cost, "accepted")}};
        }
        if (activity.contains("attempted")) {
            auto elapsed = cost.value("host_elapsed_ns", uint64_t{0});
            for (std::string metric : {"attempted", "committed"}) {
                auto units = activity.at(metric).get<uint64_t>();
                activity[metric + "_per_second"] = elapsed ? Json(1e9 * units / elapsed) : Json(nullptr);
            }
            activity["rate_status"] = elapsed ? "valid" : "missing";
        }
        Json series = Json::array();
        auto project = [&](const std::string &name, int channel) {
            auto def = definition(name, stop.at("clock"));
            Json samples = Json::array();
            for (int t = first; t <= end; ++t) {
                int ordinal = t - first;
                bool valid = t <= last;
                Json value, reason;
                if (valid) {
                    const auto &raw = s->at("values").at(ordinal);
                    value = channel < 0 ? raw : raw.at(channel);
                    check(value.is_number() && std::isfinite(value.get<double>()), "invalid sample");
                } else
                    reason = a.at("reason");
                if (replay) {
                    auto item = index.extract(Key{id, name, t});
                    check(!item.empty(), "missing replay sample");
                    const auto &row = item.mapped();
                    check(row.at("run_id") == a.at("run_id") && row.at("value") == value &&
                              row.at("valid") == int(valid) && row.at("missing_reason") == reason &&
                              row.at("selected") == int(a.at("selected").get<bool>()) &&
                              row.at("inherited") == int(ordinal < inherited),
                          "replay disagrees with committed observations");
                    value = row.at("value");
                }
                samples.push_back({{"ordinal", ordinal}, {"window", {t, t + 1}},
                                   {"actual_time", valid ? Json(t) : Json(nullptr)},
                                   {"expected", 1}, {"observed", int(valid)}, {"fraction", int(valid)},
                                   {"inherited", ordinal < inherited}, {"value", value},
                                   {"status", valid ? "valid" : "missing"}, {"reason", reason}});
            }
            def["samples"] = std::move(samples);
            series.push_back(std::move(def));
        };
        if (profile == "field") {
            project("center_u", 0);
            project("center_v", 1);
        } else
            project(profile == "life" ? "live_cells" : "live_edges", -1);
        attempts.push_back({{"run_id", a.at("run_id")}, {"attempt_id", id},
                            {"ordinal", a.at("ordinal")}, {"seed", a.at("seed")},
                            {"selected", a.at("selected")}, {"reason", a.at("reason")},
                            {"restore", input.value("restore", Json(nullptr))},
                            {"prefix_sha256", input.value("prefix_sha256", Json(nullptr))},
                            {"branch", input.value("branch", Json(nullptr))},
                            {"binary_sha256", a.at("binary_sha256")}, {"state", a.at("state")},
                            {"manifest_sha256", streams.contains(id) ? streams.at(id)->at("manifest_sha256") : Json(nullptr)},
                            {"right_censored", a.at("state") == "stopped" && last < horizon},
                            {"activity", activity}, {"resources", cost}, {"series", std::move(series)}});
    }
    check(index.empty(), "unmatched replay samples");
    return {{"schema", "biosphere.observations.v1"}, {"campaign_id", lock.at("campaign_id")},
            {"study_sha256", lock.at("study_sha256")}, {"backend", summary.at("backend")},
            {"scope", "native_committed_samples"}, {"profile", profile}, {"horizon", horizon}, {"attempts", std::move(attempts)}};
}
} // namespace biosphere
