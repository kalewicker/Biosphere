#include "core/cpu_threads.hpp"
#include "core/interactive.hpp"
#include "engines/hypergraph/hypergraph.hpp"
#include "io/storage/writer.hpp"
#include <algorithm>
namespace biosphere::hypergraph {
namespace {
Json decisions(const Edges &old, const Batch &batch) {
    auto candidates = Json::array(), wins = Json::array(), losses = Json::array();
    const auto n = old.size();
    if (batch.marks.size() != n * n || batch.output.size() != n)
        throw std::runtime_error("invalid batch length");
    for (size_t rank = 0; rank < n * n; ++rank) {
        auto mark = batch.marks[rank];
        if (mark == absent)
            continue;
        if (mark != accepted && mark != rejected)
            throw std::runtime_error("unresolved candidate");
        Json pair = Json::array({old[rank / n].id, old[rank % n].id});
        candidates.push_back(pair);
        (mark == accepted ? wins : losses).push_back(pair);
    }
    return {{"candidates", candidates},
            {"accepted", wins},
            {"rejected", losses},
            {"rounds", batch.rounds}};
}
} // namespace
Json growth_forecast(const Json &model, uint32_t horizon) {
    auto cap = model.at("parameters").at("edge_cap").get<uint32_t>();
    uint64_t next = model.at("initial").at("edges").at(0).at("id").get<uint64_t>() + 1;
    uint64_t live = 1;
    uint32_t batch = 0;
    std::string reason = "horizon";
    while (batch < horizon) {
        if (2 * live > cap) {
            reason = "edge_capacity";
            break;
        }
        if (next + 2 * live > UINT32_MAX) {
            reason = "id_exhaustion";
            break;
        }
        live *= 2;
        next += live;
        ++batch;
    }
    return {{"generation", batch}, {"edges", live}, {"stop_reason", reason},
            {"peak_live_bytes", (sizeof(Edge) + 32) * live},
            {"checkpoint_bytes", 28 + sizeof(Edge) * live}};
}

void worker(const fs::path &input, const fs::path &output, Factory &factory,
            checkpoint::Hook hook) {
    auto job = parse_json(read(input, 8 * 1024 * 1024));
    auto &model = job.at("model");
    auto cap = model.at("parameters").at("edge_cap").get<uint32_t>();
    uint32_t stop = job.at("stop"), period = job.at("record").at("checkpoint_every");
    auto s = initial(model);
    if (!period || !stop || stop > 128 || cap > 4096 || s.edges.size() > 128 ||
        s.edges.size() > cap || (s.grow && s.edges.size() != 1))
        throw std::runtime_error("invalid hypergraph request");
    const bool lineage = job.contains("birth_protocol");
    if (job.contains("restore")) {
        auto &ref = job.at("restore");
        auto bytes = read(input.parent_path() / "restore.hg");
        if (digest(bytes) != ref.at("sha256").get<std::string>())
            throw std::runtime_error("restore digest mismatch");
        s = decode(model, ref.at("tick"), bytes);
        if (lineage && !job.value("lineage_truncated", false) &&
            digest(Json(s.births).dump()) != job.at("parent_birth_sha256").get<std::string>())
            throw std::runtime_error("restore birth digest mismatch");
        if (s.batch > stop)
            throw std::runtime_error("checkpoint past horizon");
    }
    auto backend = factory();
    unsigned threads = 0;
    if (job.contains("cpu_threads"))
        threads = configure_cpu_threads(*backend, job.at("cpu_threads"));
    if (job.contains("device") && job.at("device") != backend->device)
        throw std::runtime_error("pinned device mismatch");
    if (backend->name != job.at("backend").get<std::string>())
        throw std::runtime_error("required backend mismatch");
    auto start = s.batch;
    Json counts = Json::array(), checkpoints = Json::array(),
         hashes = Json::object(), logs = Json::array();
    backend->meter.observe([&] { counts.push_back(s.edges.size()); });
    auto largest = s.grow ? 28 + 16 * cap : 128 + 48 * s.edges.size() * s.edges.size();
    Interactive interactive(output, job);
    storage::Writer writer(output, largest, storage::policy());
    auto save = [&]() {
        auto key = std::to_string(s.batch);
        if (hashes.contains(key))
            return;
        writer.drain();
        auto bytes = snapshot(s);
        hashes[key] =
            checkpoint::commit(output, job, checkpoint::Format::graph, s.batch, bytes, counts, hook,
                               false, lineage ? &s.births : nullptr);
        backend->meter.committed = backend->meter.accepted;
        writer.committed(bytes.size(), 0, 4096 + (lineage ? 35 * s.births.size() : 0));
        checkpoints.push_back(s.batch);
    };
    save();
    std::string reason = "horizon";
    uint32_t attempts = 0, candidates = 0, won = 0;
    while (s.batch < stop) {
        interactive.boundary(s.batch, false, [&] { return snapshot(s); });
        ++attempts;
        auto n = static_cast<uint32_t>(s.edges.size());
        if (!n) {
            reason = "quiescence";
            break;
        }
        if (s.grow) {
            // UINT32_MAX is the exhausted allocator sentinel. Never allocate it.
            if (n > cap / 2) {
                reason = "edge_capacity";
                break;
            }
            if (2 * n > UINT32_MAX - s.next_id) {
                reason = "id_exhaustion";
                break;
            }
        }
        auto per_edge = lineage ? 51u : 16u;
        if (writer.pressure(s.grow ? 28 + 2 * per_edge * n : largest, 8192 + 28 + per_edge * n)) {
            save();
            writer.finish(true, &backend->meter);
        }
        auto result = backend->apply(s.edges, s.grow, s.next_id);
        uint32_t accepted_count = n;
        if (s.grow) {
            if (result.output.size() != 2 * n)
                throw std::runtime_error("incomplete growth output");
            split_births(s);
            s.next_id += 2 * n;
            candidates += n;
            backend->meter.attempted += n;
        } else {
            auto detail = decisions(s.edges, result);
            auto bytes = detail.dump() + "\n";
            auto key = std::to_string(s.batch) + ".matches.json";

            accepted_count = detail.at("accepted").size();
            candidates += detail.at("candidates").size();
            backend->meter.attempted += detail.at("candidates").size();
            logs.push_back({{"batch", s.batch},
                            {"sha256", digest(bytes)},
                            {"rounds", result.rounds},
                            {"candidates", detail.at("candidates").size()},
                            {"accepted", accepted_count}});
            writer.enqueue(output / key, std::move(bytes));
            if (!accepted_count) {
                reason = "quiescence";
                break;
            }
        }
        s.edges.swap(result.output);
        s.rewrites += accepted_count;
        won += accepted_count;
        ++s.batch;
        backend->meter.commit(accepted_count);
        backend->meter.observe([&] { counts.push_back(s.edges.size()); });
        if (s.batch % period == 0)
            save();
    }
    save();
    interactive.boundary(s.batch, true, [&] { return snapshot(s); });
    writer.finish(false, &backend->meter);
    Json trace = {{"protocol", 1},
                  {"manifest_version", 1},
                  {"rule", model.at("parameters").at("rule")},
                  {"backend", backend->name},
                  {"start", start},
                  {"end", s.batch},
                  {"attempted_batches", attempts},
                  {"committed_batches", s.batch - start},
                  {"candidates", candidates},
                  {"accepted", won},
                  {"rejected", candidates - won},
                  {"total_rewrites", s.rewrites},
                  {"stop_reason", reason},
                  {"live_counts", counts},
                  {"next_id", s.next_id},
                  {"decisions", logs},
                  {"checkpoints", checkpoints},
                  {"sha256", hashes},
                  {"placement",
                   {{"policy", "require"},
                    {"device", backend->device},
                    {"runtime", backend->runtime},
                    {"group_width", backend->group_width},
                    {"dispatches", backend->dispatches},
                    {"kernel", s.grow ? "double_live" : "swap_middle"}}}};
    if (threads)
        trace["placement"]["cpu_threads"] = threads;
    if (backend->name != "cpu")
        trace["placement"]["buffer_bytes"] = backend->meter.device_peak_bytes;
    if (lineage) {
        trace["manifest_version"] = 2;
        trace["lineage"] = job.value("lineage_truncated", false) ? "truncated" : "complete";
    }
    Json result = {{"protocol", 1},
                   {"run_id", job.at("run_id")},
                   {"attempt_id", job.at("attempt_id")},
                   {"value", s.grow ? s.edges.size() : s.rewrites}};
    publish(output / "evidence.json", trace.dump() + "\n");
    publish(output / "result.json", result.dump() + "\n");
}
void summarize(const fs::path &root, Json &summary) {
    auto traces = Json::array();
    summary["checkpoints"] = Json::array();
    for (auto &a : summary.at("attempts")) {
        auto dir = root / a.at("path").get<std::string>();
        auto job = parse_json(read(dir / "input.json", 8 * 1024 * 1024));
        auto valid = checkpoint::verified(dir / "output", job, checkpoint::Format::graph);
        for (auto &entry : valid)
            summary["checkpoints"].push_back(entry);
        if (a.at("state") != "completed" && a.at("state") != "stopped")
            continue;
        auto &model = job.at("model");
        auto trace = evidence(dir, a);
        if (summary.contains("placement") &&
            trace.at("placement").value("cpu_threads", Json(nullptr)) !=
                summary.at("placement").value("cpu_threads", Json(nullptr)))
            throw std::runtime_error("CPU thread receipt mismatch");
        if (trace.at("backend") != summary.at("backend") ||
            trace.at("stop_reason") != a.at("reason"))
            throw std::runtime_error("inconsistent hypergraph evidence");
        for (auto &entry : trace.at("decisions")) {
            auto path = dir / "output" / (entry.at("batch").dump() + ".matches.json");
            if (file_digest(path) != entry.at("sha256").get<std::string>())
                throw std::runtime_error("corrupt rewrite decisions");
        }
        if (trace.contains("manifest_version")) {
            Json batches = Json::array();
            for (auto &entry : valid)
                batches.push_back(entry.at("batch"));
            if (batches != trace.at("checkpoints"))
                throw std::runtime_error("invalid checkpoint manifest");
        }
        for (auto &t : trace.at("checkpoints")) {
            auto raw = read(dir / "output" / (t.dump() + ".hg"));
            if (digest(raw) != trace.at("sha256").at(t.dump()).get<std::string>())
                throw std::runtime_error("corrupt hypergraph checkpoint");
            auto state = decode(model, t, raw);
            if (t == trace.at("end") &&
                (state.rewrites != trace.at("total_rewrites") ||
                 state.edges.size() != trace.at("live_counts").back() ||
                 (state.grow ? state.edges.size() : state.rewrites) != a.at("value")))
                throw std::runtime_error("inconsistent final graph");
        }
        trace["path"] = a.at("path");
        traces.push_back(trace);
    }
    summary["hypergraph"] = traces;
}
} // namespace biosphere::hypergraph
