#include "io/catalog/catalog.hpp"
#include "io/checkpoint/publication.hpp"
#include <algorithm>
#include <future>
#include <memory>
#include <sqlite3.h>

namespace biosphere {
namespace {
void check_directory(const fs::path &root) {
    auto status = fs::symlink_status(root / "segments");
    if (fs::exists(status) && !fs::is_directory(status))
        throw std::runtime_error("invalid segment directory");
}

void emit(const fs::path &root, Json &segments, const Json &attempt, const Json &values,
          const std::string &series, int channel, int first, int last, int inherited) {
    const bool selected = attempt.at("selected");
    const bool observed =
        selected || (attempt.at("state") == "stopped" && attempt.at("reason") != "paused");
    if (first < 0 || first > last || last > checkpoint::max_grid_steps ||
        values.size() > static_cast<size_t>(last - first + 1) || (observed && values.empty()))
        throw std::runtime_error("invalid observation coverage");
    // Reuse the same 64 row objects and their invariant ID strings across pages.
    const Json base = {{"run_id", attempt.at("run_id")}, {"attempt_id", attempt.at("attempt_id")},
                       {"series", series}, {"selected", int(selected)}};
    auto rows = Json::array();
    for (int step = first; step <= last; ++step) {
        auto i = static_cast<size_t>(step - first);
        auto slot = i % 64;
        if (slot == rows.size())
            rows.push_back(base);
        auto &row = rows.at(slot);
        bool valid = observed && i < values.size();
        row["step"] = step;
        row["inherited"] = int(step - first < inherited);
        row["valid"] = int(valid);
        row["value"] = valid ? (channel < 0 ? values.at(i) : values.at(i).at(channel)) : Json(nullptr);
        row["missing_reason"] = valid ? Json(nullptr) : attempt.at("reason");
        if (slot == 63 || step == last) {
            if (slot + 1 < rows.size())
                rows.erase(rows.begin() + slot + 1, rows.end());
            auto descriptor = write_segment(root, rows, channel >= 0);
            descriptor["sequence_first"] = rows.front().at("step").get<int>() - first;
            descriptor["sequence_last"] = step - first;
            segments.push_back(std::move(descriptor));
        }
    }
}
} // namespace

Json segment_evidence(const fs::path &root, const Json &lock, const Json &summary) {
    check_directory(root);
    auto segments = Json::array();
    const auto &recipe = lock.at("recipe");
    const bool external = lock.at("profile") == "external";
    const int horizon = external ? 0 : recipe.at("execution").at("stop").at("at").get<int>();
    for (const auto &a : summary.at("attempts")) {
        // Open attempts can still change. Only terminal attempts have sealed observations.
        if (a.at("state") == "pending")
            continue;
        if (external) {
            auto values = Json::array();
            if (a.at("selected"))
                values.push_back(a.at("value"));
            emit(root, segments, a, values, recipe.at("study").at("primary_endpoint"), -1, 0, 0, 0);
            continue;
        }
        const auto &streams = summary.at("sample_streams");
        auto it = std::find_if(streams.begin(), streams.end(), [&](const auto &stream) {
            return stream.at("attempt_id") == a.at("attempt_id");
        });
        int first = lock.contains("restore") ? lock.at("restore").at("tick").get<int>() : 0;
        int inherited = 0;
        const Json empty = Json::array();
        const Json *samples = &empty;
        if (it != streams.end() && a.at("state") != "failed") {
            first = it->at("first");
            inherited = it->at("inherited");
            samples = &it->at("values");
        }
        const auto &values = *samples;
        if (lock.at("profile") == "field") {
            // Independent content-addressed pages. Use at most one helper for
            // long streams and merge only after both series pass readback.
            auto policy = horizon - first >= 128 ? std::launch::async | std::launch::deferred
                                                : std::launch::deferred;
            auto second = std::async(policy, [&] {
                auto pages = Json::array();
                emit(root, pages, a, values, "center_v", 1, first, horizon, inherited);
                return pages;
            });
            emit(root, segments, a, values, "center_u", 0, first, horizon, inherited);
            auto pages = second.get();
            for (auto &page : pages)
                segments.push_back(std::move(page));
        } else {
            emit(root, segments, a, values, lock.at("profile") == "life" ? "live_cells" : "live_edges",
                 -1, first, horizon, inherited);
        }
    }
    return segments;
}

Json query(const fs::path &root, int first, int last, const std::string &run,
           const std::string &series, bool selected) {
    if (first < 0 || last < first)
        throw std::runtime_error("invalid inclusive time range");
    check_directory(root);
    sqlite3 *raw = nullptr;
    // SQLite may need to recreate WAL sidecars after a clean close. Never create
    // a missing catalog, and disable writes before preparing the range query.
    auto filename = (root / "catalog.sqlite").u8string();
    auto rc = sqlite3_open_v2(reinterpret_cast<const char *>(filename.c_str()), &raw,
                              SQLITE_OPEN_READWRITE, nullptr);
    std::unique_ptr<sqlite3, decltype(&sqlite3_close)> db(raw, sqlite3_close);
    auto check = [&](int status) {
        if (status != SQLITE_OK)
            throw std::runtime_error(std::string("segment index unavailable, reindex campaign: ") +
                                     sqlite3_errmsg(raw));
    };
    check(rc);
    check(sqlite3_exec(raw, "PRAGMA query_only=ON", nullptr, nullptr, nullptr));
    const char *sql = R"sql(
        SELECT s.descriptor,a.run_id,a.attempt_id,a.selected,s.series,s.first,s.last,s.sha256,
               s.csv_sha256,s.schema,s.rows,s.sequence_first,s.sequence_last
        FROM segments s JOIN attempts a USING(attempt_id)
        WHERE s.last>=?1 AND s.first<=?2 AND (?3='' OR a.run_id=?3)
          AND (?4='' OR s.series=?4) AND (?5=0 OR a.selected=1)
        ORDER BY a.run_id,a.ordinal,s.series,s.first
    )sql";
    sqlite3_stmt *stmt = nullptr;
    check(sqlite3_prepare_v2(raw, sql, -1, &stmt, nullptr));
    std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> statement(stmt, sqlite3_finalize);
    check(sqlite3_bind_int(stmt, 1, first));
    check(sqlite3_bind_int(stmt, 2, last));
    check(sqlite3_bind_text(stmt, 3, run.c_str(), -1, SQLITE_TRANSIENT));
    check(sqlite3_bind_text(stmt, 4, series.c_str(), -1, SQLITE_TRANSIENT));
    check(sqlite3_bind_int(stmt, 5, selected));
    auto text = [&](int column) {
        auto data = sqlite3_column_text(stmt, column);
        if (!data)
            throw std::runtime_error("missing segment metadata");
        return std::string(reinterpret_cast<const char *>(data));
    };
    Json rows = Json::array();
    int count = 0;
    while ((rc = sqlite3_step(stmt)) == SQLITE_ROW) {
        auto descriptor = parse_json(text(0));
        auto step = sqlite3_column_int64(stmt, 5);
        if (step < 0 || step > sqlite3_column_int64(stmt, 6) ||
            sqlite3_column_int64(stmt, 6) > checkpoint::max_grid_steps ||
            descriptor.at("first") != step ||
            descriptor.at("last") != sqlite3_column_int64(stmt, 6) ||
            descriptor.at("run_id") != text(1) || descriptor.at("attempt_id") != text(2) ||
            descriptor.at("series") != text(4) || descriptor.at("sha256") != text(7) ||
            descriptor.at("csv_sha256") != text(8) || descriptor.at("schema") != text(9) ||
            descriptor.at("rows") != sqlite3_column_int64(stmt, 10) ||
            descriptor.at("sequence_first") != sqlite3_column_int64(stmt, 11) ||
            descriptor.at("sequence_last") != sqlite3_column_int64(stmt, 12))
            throw std::runtime_error("inconsistent segment index");
        auto page = read_segment(root, descriptor);
        for (auto &row : page) {
            if (row.at("step") != step || row.at("run_id") != text(1) ||
                row.at("attempt_id") != text(2) || row.at("series") != text(4) ||
                row.at("selected") != sqlite3_column_int(stmt, 3))
                throw std::runtime_error("inconsistent segment row");
            if (step >= first && step <= last)
                rows.push_back(std::move(row));
            ++step;
        }
        if (step - 1 != descriptor.at("last"))
            throw std::runtime_error("incomplete segment");
        ++count;
    }
    if (rc != SQLITE_DONE)
        check(rc);
    return {{"first", first}, {"last", last}, {"segments_read", count}, {"rows", std::move(rows)}};
}
} // namespace biosphere
