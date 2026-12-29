#include "io/catalog/catalog.hpp"
#include <map>
#include <sstream>

namespace biosphere {
void render(const fs::path &root, const Json &lock, const Json &summary) {
    bool native = lock.at("profile") != "external";
    bool graph = lock.at("profile") == "hypergraph";
    bool field = lock.at("profile") == "field";
    auto &study = lock.at("recipe").at("study");
    std::ostringstream md;
    auto text = [](const Json &v) { return v.get<std::string>(); };
    std::map<std::string, std::string> paths;
    size_t invalid = 0;
    for (const auto &a : summary.at("attempts")) {
        paths.emplace(text(a.at("attempt_id")), text(a.at("path")));
        invalid += a.at("reason") == "invalid_output";
    }
    auto output = [&](const Json &entry) {
        return "../" + paths.at(text(entry.at("attempt_id"))) + "/output/";
    };
    auto question = text(study.at("question"));
    md << "# " << text(study.at("id")) << "\n\n";
    for (char c : question) {
        if (c == '\n' || c == '\r')
            md << ' ';
        else {
            if (std::string_view("\\<>[]*_#`&!").find(c) != std::string_view::npos)
                md << '\\';
            md << c;
        }
    }
    md << "\n\nCampaign `" << text(lock.at("campaign_id"))
       << "` · [recipe](../study.yaml) · [lock](../study.lock.json) · [data](summary.json)";
    if (lock.at("profile") == "life")
        export_life(root / "reports", lock.at("recipe"), summary, md);
    if (summary.contains("placement")) {
        const auto &placement = summary.at("placement");
        md << "\n\nPlacement policy `" << text(placement.at("policy")) << "` chose `"
           << text(placement.at("backend")) << "` (" << text(placement.at("reason")) << ").";
    }
    md << "\n\n"
       << (native ? std::string(graph   ? "Ordered hypergraph with required backend `"
                                : field ? "Gray–Scott FP32 with required backend `"
                                        : "Conway Life with required backend `") +
                        text(summary.at("backend")) +
                        "` and synchronous updates. Times are elapsed "
                        "milliseconds per attempt.\n\n"
                  : "Requested placement is CPU. The external process reports one integer per "
                    "completed run. "
                    "Its actual device use is unverified. Times are elapsed milliseconds "
                    "per attempt.\n\n")
       << "## Logical runs\n\n"
       << "Planned " << summary.at("planned") << ", started " << summary.at("started")
       << ", completed " << summary.at("completed") << ", retried " << summary.at("retried")
       << ", failed " << summary.at("failed")
       << (graph ? ", stopped " + summary.at("stopped").dump() : "") << ", pending "
       << summary.at("pending") << ".\n\n"
       << "Censored " << summary.value("stopped", 0)
       << " (resource stops or pauses). Invalid outputs included in failures " << invalid
       << ". Unstarted runs included in pending "
       << summary.at("planned").get<size_t>() - summary.at("started").get<size_t>()
       << ". Retried runs also count toward their final state.\n\n"
       << "| Treatment | Seed | State | " << text(study.at("primary_endpoint")) << " | Source |\n"
       << "|---|---:|---|---:|---|\n";
    for (auto &row : summary.at("runs")) {
        md << "| " << text(row.at("treatment")) << " | " << row.at("seed") << " | "
           << text(row.at("state")) << " | ";
        if (row.contains("value"))
            md << row.at("value") << " | [result](../" << text(row.at("source"))
               << "/output/result.json)";
        else
            md << "missing | —";
        md << " |\n";
    }
    if (graph) {
        md << "\n## Ordered rewrite history\n\n";
        if (summary.contains("restore")) {
            auto &r = summary.at("restore");
            md << "Restored batch " << r.at("tick") << " from campaign `" << text(r.at("parent"))
               << "`.";
            if (r.contains("manifest_sha256"))
                md << " Selected the latest valid checkpoint from manifest `"
                   << text(r.at("manifest_sha256")) << "`.";
            if (r.contains("previous_cap"))
                md << " Edge capacity increased from " << r.at("previous_cap") << " to "
                   << lock.at("recipe").at("model").at("parameters").at("edge_cap") << ".";
            md << "\n\n";
        }
        if (!summary.at("checkpoints").empty()) {
            auto &latest = summary.at("checkpoints").back();
            md << "Latest valid checkpoint at batch " << latest.at("batch") << ". "
               << "[Manifest](" << output(latest)
               << latest.at("batch") << ".manifest.json)\n\n";
        }
        for (auto &t : summary.at("hypergraph")) {
            auto dir = "../" + text(t.at("path")) + "/output/";
            md << "The " << text(t.at("rule")) << " rule ran on "
               << text(t.at("placement").at("device")) << ". "
               << "The worker attempted " << t.at("attempted_batches") << " batches and committed "
               << t.at("committed_batches") << ". It accepted " << t.at("accepted") << " of "
               << t.at("candidates") << " candidates. "
               << "Stop reason `" << text(t.at("stop_reason")) << "` at batch " << t.at("end")
               << ".\n\nLive edges";
            for (auto &count : t.at("live_counts"))
                md << " → " << count;
            md << ".\n\nCheckpoints";
            for (auto &batch : t.at("checkpoints"))
                md << " [" << batch << "](" << dir << batch << ".hg)";
            md << "\n\n";
            for (auto &log : t.at("decisions"))
                md << "- [Matches from batch " << log.at("batch") << "](" << dir << log.at("batch")
                   << ".matches.json) · " << log.at("accepted") << " accepted of "
                   << log.at("candidates") << " candidates\n";
        }
    } else if (native) {
        md << (field ? "\n## Field observations\n\n" : "\n## Life observations\n\n");
        if (summary.contains("restore")) {
            auto &restore = summary.at("restore");
            md << (field ? "Restored step " : "Restored tick ") << restore.at("tick")
               << " from campaign `" << text(restore.at("parent"))
               << "`. Samples begin at the restore point.\n\n";
        }
        if (summary.contains("checkpoints")) {
            md << "### Verified checkpoints\n\n";
            for (const auto &entry : summary.at("checkpoints"))
                md << "- Run `" << text(entry.at("run_id")) << "` [" << (field ? "step " : "tick ")
                   << entry.at("step") << "](" << output(entry) << entry.at("step")
                   << ".manifest.json)\n";
            md << "\n";
        }
        if (summary.contains("fork")) {
            auto &p = summary.at("fork").at("plan");
            md << "## Matched branches\n\nThe branches share one history from `"
               << text(p.at("treatment")) << "`"
               << " with seed " << p.at("seed") << ". At tick " << p.at("tick")
               << " the control makes no write. ";
            if (p.at("version") == 2)
                md << "The intervention applies the net changes from " << p.at("events").size()
                   << " region gestures. The sham rewrites the original values at those sites. ";
            else
                md << "The sham writes " << p.at("expected") << " back to (" << p.at("x") << ", "
                   << p.at("y") << ") and the intervention writes " << p.at("value") << " there. ";
            md << "The first sample follows the edit, before the next Life update.\n\n";
            if (summary.contains("comparison")) {
                auto &stats = summary.at("comparison");
                md << "Control matched every parent count and " << stats.at("parent_grids_checked")
                   << " stored parent grids. Sham matched control at every tick. "
                   << "Intervention differed from control at " << stats.at("changed_sites").back()
                   << " sites in the final grid. These branches are paired observations of one "
                      "deterministic world.\n\n";
            }
            if (summary.value("replay_verified", false))
                md << "All three trajectories matched campaign `"
                   << text(summary.at("restore").at("replay_of")) << "`.\n\n";
        }
        for (auto &trace : summary.at(field ? "field" : "life")) {
            for (auto &row : summary.at("runs")) {
                if (row.at("run_id") != trace.at("run_id"))
                    continue;
                auto prefix = "../" + text(row.at("source")) + "/output/";
                md << "- " << text(row.at("treatment"));
                if (trace.contains("journal"))
                    md << " · [pre-edit grid](" << prefix << "../restore.life) · [journal]("
                       << prefix << "journal.json)";
                if (trace.contains("placement")) {
                    auto &placement = trace.at("placement");
                    md << " on " << text(placement.at("device")) << " via `"
                       << text(placement.at("kernel")) << "`";
                }
                if (field) {
                    auto &center = trace.at("centers").back();
                    md << " ran " << trace.at("dispatches")
                       << " updates. Final center u = " << center[0] << ", v = " << center[1]
                       << ". Checkpoints";
                } else
                    md << " ran " << trace.at("dispatches") << " updates with "
                       << trace.at("counts").size() << " counts and " << trace.at("frames").size()
                       << " sampled grids. Checkpoints";
                for (auto &tick : trace.at("checkpoints"))
                    md << " [" << tick << "](" << prefix << tick << (field ? ".field)" : ".life)");
                md << "\n";
            }
        }
        if (summary.contains("comparison_error"))
            md << "\nComparison unavailable. " << text(summary.at("comparison_error")) << ".\n";
        if (summary.contains("comparisons")) {
            md << "\n## Paired comparisons\n\n";
            for (const auto &row : summary.at("comparisons")) {
                md << "- Seed " << row.at("seed") << " · ";
                for (int i = 0; i < 2; ++i) {
                    if (i)
                        md << " versus ";
                    md << "`" << text(row.at("treatments")[i]) << "` (" << text(row.at("states")[i])
                       << ", `" << text(row.at("run_ids")[i]) << "`)";
                }
                if (row.at("status") == "missing") {
                    md << ". Missing pair. No difference computed.\n";
                    continue;
                }
                auto describe = [](const Json &v) {
                    return v.is_null() ? " was absent" : " appeared at tick " + v.dump();
                };
                md << ". The first count difference" << describe(row.at("first_count_difference"))
                   << ". The first sampled grid difference"
                   << describe(row.at("first_frame_difference")) << ".\n";
            }
            md << "\nLife is deterministic. Repeated seeds are not independent replicates.\n";
        }
    }
    for (const auto &a : summary.at("attempts")) {
        if (a.contains("writer")) {
            auto &w = a.at("writer");
            md << "\nWriter for `" << text(a.at("run_id")) << "` published "
               << w.at("payload_bytes") << " bytes. Peak pending " << w.at("peak_pending_bytes")
               << " of " << w.at("capacity_bytes") << " bytes. Producer waits "
               << w.at("backpressure_waits") << ".";
            if (w.at("warning") == true)
                md << " Storage warning threshold reached.";
            if (w.at("protective_stop") == true)
                md << " Protective checkpoint saved.";
            md << "\n";
        }
        if (a.contains("observation_gap")) {
            auto &gap = a.at("observation_gap");
            md << "\n**Observation gap** for `" << text(a.at("run_id")) << "` from "
               << text(gap.at("clock")) << " " << gap.at("first") << " through " << gap.at("last")
               << ". All samples excluded (" << text(gap.at("reason")) << ").\n";
        }
    }
    if (summary.contains("capabilities")) {
        md << "\n## External safe points\n\n";
        if (summary.contains("restore"))
            md << "Restored from `" << text(summary.at("restore").at("parent")) << "` at tick "
               << summary.at("restore").at("tick") << ".\n\n";
        for (const auto &a : summary.at("attempts")) {
            if (a.contains("command")) {
                const auto &c = a.at("command");
                md << "[Command](../" << text(a.at("path")) << "/command.json) `"
                   << text(c.at("request_id")) << "` " << text(c.at("state")) << " at tick "
                   << c.at("tick") << ". Status queries " << c.at("status_queries") << ". Retries "
                   << c.at("retries") << ".\n\n";
            }
        }
        for (const auto &c : summary.at("checkpoints"))
            md << "- Attempt `" << text(c.at("attempt_id")) << "` [tick " << c.at("step") << "](../"
               << paths.at(text(c.at("attempt_id"))) << "/states/" << c.at("seq") << ".bin)\n";
    }
    if (summary.contains("segments") && !summary.at("segments").empty()) {
        md << "\n## Recorded observations\n\n"
           << "Missing values carry a reason. Only selected attempts supply endpoints.\n\n"
           << "| Run | Attempt | Series | Steps | Files |\n|---|---|---|---|---|\n";
        for (const auto &d : summary.at("segments")) {
            md << "| `" << text(d.at("run_id")) << "` | `" << text(d.at("attempt_id"))
               << "` | " << text(d.at("series")) << " | " << d.at("first") << "–"
               << d.at("last") << " | [Parquet](../segments/" << text(d.at("sha256"))
               << ".parquet) · [CSV](../segments/" << text(d.at("csv_sha256")) << ".csv) |\n";
        }
    }
    md << "\n## Attempt history\n\n"
       << summary.at("attempts").size() << " attempts, " << summary.at("failed_attempts")
       << " failed. "
       << "Only completed attempts supply results. No imputation or statistical inference.\n\n"
       << "| Seed | Attempt | Reason | Code | ms | Selected | Evidence "
          "|\n|---:|---:|---|---:|---:|---|---|\n";
    for (auto &a : summary.at("attempts")) {
        auto dir = "../" + text(a.at("path")) + "/";
        md << "| " << a.at("seed") << " | " << a.at("ordinal") << " | " << text(a.at("reason"))
           << (a.contains("detail") ? " (" + text(a.at("detail")) + ")" : "")
           << " | " << a.at("code") << " | " << a.at("elapsed_ms") << " | "
           << (a.at("selected") == true ? "yes" : "no") << " | [start](" << dir
           << "execution.json)";
        if (a.contains("progress") && !a.at("progress").is_null()) {
            const auto &latest = a.at("progress").at("latest");
            md << " [progress " << latest.at("tick") << "/" << latest.at("total") << "]("
               << dir << "progress.json)";
        }
        if (a.contains("evidence_sha256"))
            md << " [evidence](" << dir << "output/evidence.json)";
        for (auto name : {"outcome.json", "logs/stdout.log", "logs/stderr.log"})
            if (fs::is_regular_file(root / text(a.at("path")) / name))
                md << " [" << name << "](" << dir << name << ")";
        md << " |\n";
    }
    if (summary.contains("fork")) {
        md << "\nReplay the pinned branches from this campaign directory.\n\n```sh\nbiosphere "
              "replay . ../new-replay\n```\n";
    } else if (native) {
        md << "\nRun the full study again from the campaign directory.\n\n```sh\nbiosphere run "
              "study.yaml ../new-campaign\n```\n";
    } else
        md << "\nRun again from the campaign directory with the same executable (SHA-256 `"
           << text(lock.at("binary_sha256")) << "`).\n\n"
           << "```sh\nbiosphere run study.yaml ../new-campaign --engine \"$ENGINE\"\n```\n";
    publish(root / "reports/summary.json", summary.dump(2) + "\n");
    publish(root / "reports/summary.md", md.str());
}
} // namespace biosphere
