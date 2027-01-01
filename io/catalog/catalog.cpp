#include "io/catalog/catalog.hpp"
#include <memory>
#include <sqlite3.h>

namespace biosphere {
void index(const fs::path &path, Json &report, IndexHook hook, std::future<Json> pages) {
    const auto &summary = report;
    auto stage = [hook](std::string_view name) {
        if (hook)
            hook(name);
    };
    sqlite3 *raw = nullptr;
    int rc = sqlite3_open(reinterpret_cast<const char *>(path.u8string().c_str()), &raw);
    std::unique_ptr<sqlite3, decltype(&sqlite3_close)> db(raw, sqlite3_close);
    auto check = [&](int status) {
        if (status != SQLITE_OK)
            throw std::runtime_error(sqlite3_errmsg(raw));
    };
    check(rc);
    check(sqlite3_exec(raw, R"sql(
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        PRAGMA foreign_keys=ON;
        BEGIN IMMEDIATE;
    )sql", nullptr, nullptr, nullptr));
    stage("begin");
    check(sqlite3_exec(raw, R"sql(
        DROP TABLE IF EXISTS external_commands;
        DROP TABLE IF EXISTS segments;
        DROP TABLE IF EXISTS samples;
        DROP TABLE IF EXISTS sample_streams;
        DROP TABLE IF EXISTS branches;
        DROP TABLE IF EXISTS checkpoints;
        DROP TABLE IF EXISTS attempts;
        DROP TABLE IF EXISTS runs;
        CREATE TABLE runs(run_id TEXT PRIMARY KEY, seed INTEGER NOT NULL, treatment TEXT NOT NULL,
                          state TEXT NOT NULL, UNIQUE(seed,treatment));
        CREATE TABLE attempts(attempt_id TEXT PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs,
                              ordinal INTEGER NOT NULL, state TEXT NOT NULL, reason TEXT NOT NULL,
                              selected INTEGER NOT NULL, value NUMERIC, path TEXT NOT NULL, detail TEXT,
                              UNIQUE(run_id,ordinal));
        CREATE TABLE external_commands(
            request_id TEXT PRIMARY KEY, attempt_id TEXT NOT NULL UNIQUE REFERENCES attempts,
            tick INTEGER NOT NULL, state TEXT NOT NULL, details TEXT NOT NULL);
        CREATE TABLE segments(
            attempt_id TEXT NOT NULL REFERENCES attempts, series TEXT NOT NULL,
            first INTEGER NOT NULL CHECK(first>=0), last INTEGER NOT NULL CHECK(last>=first),
            sequence_first INTEGER NOT NULL CHECK(sequence_first>=0), sequence_last INTEGER NOT NULL,
            schema TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE, csv_sha256 TEXT NOT NULL,
            rows INTEGER NOT NULL CHECK(rows BETWEEN 1 AND 64 AND rows=last-first+1
                                       AND rows=sequence_last-sequence_first+1),
            descriptor TEXT NOT NULL, PRIMARY KEY(attempt_id,series,first));
        CREATE INDEX segment_range ON segments(last,first);
        CREATE TRIGGER reject_segment_update BEFORE UPDATE ON segments
        BEGIN SELECT RAISE(ABORT,'immutable segment descriptor'); END;
        CREATE TRIGGER reject_overlap BEFORE INSERT ON segments WHEN EXISTS (
            SELECT 1 FROM segments WHERE attempt_id=NEW.attempt_id AND series=NEW.series
            AND ((first<=NEW.last AND last>=NEW.first) OR
                 (sequence_first<=NEW.sequence_last AND sequence_last>=NEW.sequence_first)))
        BEGIN SELECT RAISE(ABORT,'overlapping observation segments'); END;
        CREATE TABLE checkpoints(attempt_id TEXT NOT NULL REFERENCES attempts, batch INTEGER NOT NULL,
                                 manifest_sha256 TEXT NOT NULL, sha256 TEXT NOT NULL,
                                 PRIMARY KEY(attempt_id,batch),
                                 UNIQUE(attempt_id,batch,manifest_sha256));
        CREATE TABLE sample_streams(
            attempt_id TEXT PRIMARY KEY REFERENCES attempts, series TEXT NOT NULL,
            first INTEGER NOT NULL CHECK(first>=0), last INTEGER NOT NULL CHECK(last>=first),
            inherited INTEGER NOT NULL CHECK(inherited BETWEEN 0 AND last-first),
            manifest_sha256 TEXT NOT NULL,
            FOREIGN KEY(attempt_id,last,manifest_sha256)
                REFERENCES checkpoints(attempt_id,batch,manifest_sha256));
        CREATE TABLE samples(
            attempt_id TEXT NOT NULL REFERENCES sample_streams, step INTEGER NOT NULL,
            value_json TEXT NOT NULL, PRIMARY KEY(attempt_id,step));
        CREATE TABLE branches(run_id TEXT PRIMARY KEY REFERENCES runs, parent_campaign TEXT NOT NULL,
                              parent_run TEXT NOT NULL, parent_attempt TEXT NOT NULL, tick INTEGER NOT NULL,
                              role TEXT NOT NULL, commands TEXT NOT NULL, pre_sha256 TEXT NOT NULL,
                              post_sha256 TEXT NOT NULL);
        CREATE UNIQUE INDEX one_result ON attempts(run_id) WHERE selected=1;
    )sql",
                       nullptr, nullptr, nullptr));
    stage("schema");
    auto load = [&](const char *sql, const Json &rows) {
        sqlite3_stmt *s = nullptr;
        check(sqlite3_prepare_v2(raw, sql, -1, &s, nullptr));
        std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> stmt(s, sqlite3_finalize);
        auto data = rows.dump();
        check(sqlite3_bind_text(s, 1, data.c_str(), -1, SQLITE_TRANSIENT));
        if (sqlite3_step(s) != SQLITE_DONE)
            throw std::runtime_error(sqlite3_errmsg(raw));
    };
    load(R"sql(INSERT INTO runs SELECT value->>'run_id',value->>'seed',value->>'treatment',
            value->>'state' FROM json_each(?))sql",
         summary.at("runs"));
    stage("runs");
    load(R"sql(INSERT INTO attempts SELECT value->>'attempt_id',value->>'run_id',value->>'ordinal',
            value->>'state',value->>'reason',value->>'selected',value->>'value',value->>'path',value->>'detail'
            FROM json_each(?))sql",
         summary.at("attempts"));
    load(R"sql(INSERT INTO external_commands SELECT value->>'$.command.request_id',
            value->>'attempt_id',value->>'$.command.tick',value->>'$.command.state',value->'command'
            FROM json_each(?) WHERE json_type(value,'$.command')='object')sql",
         summary.at("attempts"));
    stage("attempts");
    if (summary.contains("fork"))
        load(R"sql(INSERT INTO branches SELECT value->>'run_id',value->>'$.journal.parent_campaign',
            value->>'$.journal.parent_run',value->>'$.journal.parent_attempt',value->>'$.journal.tick',
            value->>'$.journal.role',value->'$.journal.commands',value->>'$.journal.pre_intervention.sha256',
            value->>'$.journal.post_intervention.sha256' FROM json_each(?))sql",
             summary.at("life"));
    stage("branches");
    if (summary.contains("checkpoints"))
        load(
            R"sql(INSERT INTO checkpoints SELECT value->>'attempt_id',coalesce(value->>'batch',value->>'step'),
            value->>'manifest_sha256',value->>'sha256' FROM json_each(?))sql",
            summary.at("checkpoints"));
    stage("checkpoints");
    if (summary.contains("sample_streams")) {
        auto &streams = summary.at("sample_streams");
        // Keep dense observations out of the metadata query. The prepared
        // statement below inserts each value once at full JSON precision.
        auto headers = Json::array();
        for (const auto &stream : streams) {
            auto &header = headers.emplace_back(Json::object());
            for (auto key : {"attempt_id", "series", "first", "last", "inherited", "manifest_sha256"})
                header[key] = stream.at(key);
        }
        load(R"sql(INSERT INTO sample_streams SELECT value->>'attempt_id',value->>'series',
             value->>'first',value->>'last',value->>'inherited',value->>'manifest_sha256'
             FROM json_each(?))sql", headers);
        stage("watermarks");
        // json_each + json_quote round-trips reals through SQLite's decimal
        // formatter, which can lose precision and the sign of zero. Store
        // the same JSON representation as the committed report instead.
        sqlite3_stmt *s = nullptr;
        check(sqlite3_prepare_v2(raw, "INSERT INTO samples VALUES(?,?,?)", -1, &s, nullptr));
        std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> stmt(s, sqlite3_finalize);
        for (const auto &stream : streams) {
            auto id = stream.at("attempt_id").get<std::string>();
            auto step = stream.at("first").get<sqlite3_int64>();
            check(sqlite3_bind_text(s, 1, id.c_str(), -1, SQLITE_TRANSIENT));
            for (const auto &sample : stream.at("values")) {
                auto value = sample.dump();
                check(sqlite3_bind_int64(s, 2, step++));
                check(sqlite3_bind_text(s, 3, value.c_str(), -1, SQLITE_TRANSIENT));
                if (sqlite3_step(s) != SQLITE_DONE)
                    throw std::runtime_error(sqlite3_errmsg(raw));
                check(sqlite3_reset(s));
            }
        }
        stage("samples");
    }
    // Finish all immutable page checks before changing the report or
    // committing the transaction. A writer exception rolls back the index.
    if (pages.valid())
        report["segments"] = pages.get();
    if (summary.contains("segments")) {
        load(R"sql(INSERT INTO segments SELECT value->>'attempt_id', value->>'series',
             value->>'first',value->>'last',value->>'sequence_first',value->>'sequence_last',
             value->>'schema',value->>'sha256',value->>'csv_sha256',value->>'rows',value
             FROM json_each(?))sql", summary.at("segments"));
        stage("segments");
    }
    stage("before_commit");
    check(sqlite3_exec(raw, "COMMIT", nullptr, nullptr, nullptr));
    stage("committed");
}
} // namespace biosphere
