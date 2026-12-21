#include "io/catalog/catalog.hpp"
#include <algorithm>
#include <array>
#include <sstream>

namespace biosphere {
namespace {
// Flat Life endpoint table. All strings are validated identifiers or hexadecimal
// digests. A missing endpoint or difference must never become a numeric zero.
struct Column {
    const char *name;
    bool integer = false;
};
constexpr Column columns[] = {{"campaign_id"},
                              {"run_id"},
                              {"treatment"},
                              {"seed", true},
                              {"state"},
                              {"endpoint"},
                              {"value", true},
                              {"backend"},
                              {"comparison_role"},
                              {"paired_run_id"},
                              {"comparison_status"},
                              {"first_count_difference", true},
                              {"first_frame_difference", true}};

Json table(const Json &summary, const Json &study) {
    auto rows = Json::array();
    for (const auto &run : summary.at("runs")) {
        Json row = {{"campaign_id", summary.at("campaign_id")},
                    {"backend", summary.at("backend")},
                    {"endpoint", study.at("primary_endpoint")}};
        for (auto key : {"run_id", "treatment", "seed", "state"})
            row[key] = run.at(key);
        if (run.contains("value"))
            row["value"] = run.at("value");
        if (summary.contains("comparisons"))
            for (const auto &pair : summary.at("comparisons")) {
                const auto &ids = pair.at("run_ids");
                if (ids[0] != run.at("run_id") && ids[1] != run.at("run_id"))
                    continue;
                bool left = ids[0] == run.at("run_id");
                row["comparison_role"] = left ? "left" : "right";
                row["paired_run_id"] = ids[left ? 1 : 0];
                row["comparison_status"] = pair.at("status");
                for (auto key : {"first_count_difference", "first_frame_difference"})
                    row[key] = pair.at(key);
                break;
            }
        rows.push_back(std::move(row));
    }
    return rows;
}

std::string csv(const Json &rows) {
    std::ostringstream out;
    for (auto &c : columns)
        out << (&c == columns ? "" : ",") << c.name;
    out << '\n';
    for (const auto &row : rows) {
        for (auto &c : columns) {
            if (&c != columns)
                out << ',';
            if (!row.contains(c.name) || row.at(c.name).is_null())
                continue;
            const auto &v = row.at(c.name);
            out << (c.integer ? v.dump() : v.get<std::string>());
        }
        out << '\n';
    }
    return out.str();
}

// Parquet v1, one row group, one uncompressed PLAIN page per column.
// This bounded writer supports only the optional UTF8 and INT32 fields above.
// Metadata uses Thrift compact protocol with ascending field IDs.
void little32(std::string &out, uint32_t n) {
    for (unsigned shift = 0; shift < 32; shift += 8)
        out.push_back(static_cast<char>((n >> shift) & 255));
}
struct Compact {
    std::string bytes;
    unsigned last = 0;
    void varint(uint64_t n) {
        while (n >= 128) {
            bytes.push_back(static_cast<char>(128 | (n & 127)));
            n >>= 7;
        }
        bytes.push_back(static_cast<char>(n));
    }
    void field(unsigned id, unsigned type) {
        bytes.push_back(static_cast<char>(((id - last) << 4) | type));
        last = id;
    }
    void number(unsigned id, uint64_t n, bool wide = false) {
        field(id, wide ? 6 : 5);
        varint(n << 1); // All metadata integers are nonnegative.
    }
    void text(std::string_view s) {
        varint(s.size());
        bytes.append(s);
    }
    void list(unsigned id, size_t count, unsigned type) {
        field(id, 9);
        bytes.push_back(static_cast<char>((std::min<size_t>(count, 15) << 4) | type));
        if (count >= 15)
            varint(count);
    }
    void nested(unsigned id, const Compact &child) {
        field(id, 12);
        append(child);
    }
    void append(const Compact &child) {
        bytes += child.bytes;
        bytes.push_back(0);
    }
};

std::string parquet(const Json &rows) {
    std::string file = "PAR1";
    Compact footer, root, group;
    footer.number(1, 1);
    footer.list(2, std::size(columns) + 1, 12);
    root.field(4, 8);
    root.text("life");
    root.number(5, std::size(columns));
    footer.append(root);
    group.list(1, std::size(columns), 12);
    for (const auto &c : columns) {
        unsigned type = c.integer ? 1 : 6; // INT32 or BYTE_ARRAY
        Compact schema;
        schema.number(1, type);
        schema.number(3, 1); // OPTIONAL
        schema.field(4, 8);
        schema.text(c.name);
        if (!c.integer)
            schema.number(6, 0); // UTF8
        footer.append(schema);

        std::string values, body;
        Compact levels;
        for (const auto &row : rows) {
            bool present = row.contains(c.name) && !row.at(c.name).is_null();
            levels.varint(2); // RLE run of one definition level, bit width one
            levels.bytes.push_back(present);
            if (!present)
                continue;
            const auto &v = row.at(c.name);
            if (c.integer) {
                little32(values, v.get<uint32_t>());
            } else {
                const auto &s = v.get_ref<const std::string &>();
                little32(values, s.size());
                values += s;
            }
        }
        little32(body, levels.bytes.size());
        body += levels.bytes;
        body += values;
        Compact page, data;
        data.number(1, rows.size());
        data.number(2, 0); // PLAIN
        data.number(3, 3); // RLE definition levels
        data.number(4, 3); // RLE repetition levels
        page.number(1, 0); // DATA_PAGE
        page.number(2, body.size());
        page.number(3, body.size());
        page.nested(5, data);
        auto offset = file.size();
        file += page.bytes;
        file.push_back(0);
        file += body;

        Compact meta, chunk;
        meta.number(1, type);
        meta.list(2, 2, 5);
        meta.varint(0);
        meta.varint(3 << 1);
        meta.list(3, 1, 8);
        meta.text(c.name);
        meta.number(4, 0); // UNCOMPRESSED
        meta.number(5, rows.size(), true);
        meta.number(6, file.size() - offset, true);
        meta.number(7, file.size() - offset, true);
        meta.number(9, offset, true);
        chunk.number(2, 0, true);
        chunk.nested(3, meta);
        group.append(chunk);
    }
    group.number(2, file.size() - 4, true);
    group.number(3, rows.size(), true);
    footer.number(3, rows.size(), true);
    footer.list(4, 1, 12);
    footer.append(group);
    footer.bytes.push_back(0);
    file += footer.bytes;
    little32(file, footer.bytes.size());
    file += "PAR1";
    return file;
}
} // namespace

void export_life(const fs::path &dir, const Json &recipe, const Json &summary, std::ostream &md) {
    const auto &outputs = recipe.at("analysis").at("outputs");
    const auto rows = table(summary, recipe.at("study"));
    for (auto format : {"csv", "parquet"}) {
        if (std::find(outputs.begin(), outputs.end(), format) == outputs.end())
            continue;
        auto name = std::string("summary.") + format;
        publish(dir / name, std::string_view(format) == "csv" ? csv(rows) : parquet(rows));
        md << " · [" << format << "](" << name << ")";
    }
}
} // namespace biosphere
