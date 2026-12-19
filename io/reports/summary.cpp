#include "io/catalog/catalog.hpp"
#include <sstream>

namespace biosphere {
void render(const fs::path &root, const Json &lock, const Json &summary) {
    bool native = lock.at("profile") == "life";
    auto &study = lock.at("recipe").at("study");
    std::ostringstream md;
    auto text = [](const Json &v) { return v.get<std::string>(); };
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
       << "` · [recipe](../study.yaml) · [lock](../study.lock.json) · [data](summary.json)\n\n"
       << (native ? "Conway Life with required backend `" + text(summary.at("backend")) +
                        "` and synchronous byte grids. Times are elapsed "
                        "milliseconds per attempt.\n\n"
                  : "Requested placement is CPU. The external process reports one integer per "
                    "completed run. "
                    "Its actual device use is unverified. Times are elapsed milliseconds "
                    "per attempt.\n\n")
       << "## Logical runs\n\n"
       << "Planned " << summary.at("planned") << ", started " << summary.at("started")
       << ", completed " << summary.at("completed") << ", retried " << summary.at("retried")
       << ", failed " << summary.at("failed") << ", pending " << summary.at("pending") << ".\n\n"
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
    if (native) {
        md << "\n## Life observations\n\n";
        if (summary.contains("restore")) {
            auto &restore = summary.at("restore");
            md << "Restored tick " << restore.at("tick") << " from campaign `"
               << text(restore.at("parent")) << "`. Samples begin at the restored tick.\n\n";
        }
        for (auto &trace : summary.at("life")) {
            for (auto &row : summary.at("runs")) {
                if (row.at("run_id") != trace.at("run_id"))
                    continue;
                auto prefix = "../" + text(row.at("source")) + "/output/";
                md << "- " << text(row.at("treatment"));
                if (trace.contains("placement")) {
                    auto &placement = trace.at("placement");
                    md << " on " << text(placement.at("device")) << " via `"
                       << text(placement.at("kernel")) << "`";
                }
                md << " ran " << trace.at("dispatches") << " updates with "
                   << trace.at("counts").size() << " counts and " << trace.at("frames").size()
                   << " sampled grids. Checkpoints";
                for (auto &tick : trace.at("checkpoints"))
                    md << " [" << tick << "](" << prefix << tick << ".life)";
                md << "\n";
            }
        }
        if (summary.contains("comparison")) {
            auto &stats = summary.at("comparison");
            auto describe = [](const Json &v) {
                return v.is_null() ? " was absent" : " appeared at tick " + v.dump();
            };
            md << "\nThe first count difference" << describe(stats.at("first_count_difference"))
               << ". The first sampled grid difference"
               << describe(stats.at("first_frame_difference")) << ".\n";
        }
        md << "\nThis reference worker writes JSON and Markdown only. It retains every scheduled "
              "checkpoint.\n";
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
           << " | " << a.at("code") << " | " << a.at("elapsed_ms") << " | "
           << (a.at("selected") == true ? "yes" : "no") << " | [start](" << dir
           << "execution.json)";
        if (a.contains("evidence_sha256"))
            md << " [evidence](" << dir << "output/evidence.json)";
        for (auto name : {"outcome.json", "logs/stdout.log", "logs/stderr.log"})
            if (fs::is_regular_file(root / text(a.at("path")) / name))
                md << " [" << name << "](" << dir << name << ")";
        md << " |\n";
    }
    if (native) {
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
