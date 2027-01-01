#include "io/catalog/catalog.hpp"
#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <span>
#include <limits>
#include <sstream>

namespace biosphere {
namespace {
// Flat Life endpoint table. All strings are validated identifiers or hexadecimal
// digests. A missing endpoint or difference must never become a numeric zero.
struct Column {
    const char *name;
    bool integer = false;
    bool wide = false;
    bool floating = false;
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

std::string csv(const Json &rows, std::span<const Column> fields = columns) {
    std::string out;
    out.reserve(192 * rows.size() + 128);
    for (auto &c : fields) {
        if (&c != fields.data())
            out += ',';
        out += c.name;
    }
    out += '\n';
    for (const auto &row : rows) {
        for (auto &c : fields) {
            if (&c != fields.data())
                out += ',';
            auto it = row.find(c.name);
            if (it == row.end() || it->is_null())
                continue;
            if (it->is_number_unsigned())
                out += std::to_string(it->get<uint64_t>());
            else if (it->is_number_integer())
                out += std::to_string(it->get<int64_t>());
            else if (c.integer || c.floating)
                out += it->dump();
            else
                out += it->get_ref<const std::string &>();
        }
        out += '\n';
    }
    return out;
}

// Parquet v1, one row group, one uncompressed PLAIN page per column.
// Bounded schema with optional UTF8, INT32, INT64 and DOUBLE fields.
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

std::string parquet(const Json &rows, std::span<const Column> fields = columns,
                    Json *offsets = nullptr) {
    std::string file = "PAR1";
    Compact footer, root, group;
    footer.number(1, 1);
    footer.list(2, fields.size() + 1, 12);
    root.field(4, 8);
    root.text(offsets ? "observations" : "life");
    root.number(5, fields.size());
    footer.append(root);
    group.list(1, fields.size(), 12);
    for (const auto &c : fields) {
        unsigned type = c.floating ? 5 : c.wide ? 2 : c.integer ? 1 : 6;
        Compact schema;
        schema.number(1, type);
        schema.number(3, 1); // OPTIONAL
        schema.field(4, 8);
        schema.text(c.name);
        if (type == 6)
            schema.number(6, 0); // UTF8
        footer.append(schema);

        std::string values, body;
        Compact levels;
        for (const auto &row : rows) {
            auto it = row.find(c.name);
            bool present = it != row.end() && !it->is_null();
            levels.varint(2); // RLE run of one definition level, bit width one
            levels.bytes.push_back(present);
            if (!present)
                continue;
            const auto &v = *it;
            if (c.wide || c.floating) {
                auto bits = c.floating ? std::bit_cast<uint64_t>(v.get<double>())
                                       : std::bit_cast<uint64_t>(v.get<int64_t>());
                little32(values, static_cast<uint32_t>(bits));
                little32(values, static_cast<uint32_t>(bits >> 32));
            } else if (c.integer) {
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
        if (offsets)
            offsets->push_back(file.size());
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

namespace {
auto observation_columns(bool floating) {
    return std::array{Column{"run_id"}, Column{"attempt_id"}, Column{"series"},
                      Column{"step", true}, Column{"selected", true}, Column{"inherited", true},
                      Column{"valid", true}, Column{"value", !floating, !floating, floating},
                      Column{"missing_reason"}};
}

// Only decode our own bounded, uncompressed page layout. Re-encoding checks
// the complete schema, offsets, page headers, levels and footer before use.
struct Cursor {
    std::string_view data;
    uint64_t number(size_t width) {
        if (data.size() < width)
            throw std::runtime_error("truncated segment");
        uint64_t bits = 0;
        for (size_t i = 0; i < width; ++i)
            bits |= uint64_t(static_cast<unsigned char>(data[i])) << (8 * i);
        data.remove_prefix(width);
        return bits;
    }
    Json value(const Column &column) {
        if (column.floating) {
            auto v = std::bit_cast<double>(number(8));
            if (!std::isfinite(v))
                throw std::runtime_error("nonfinite segment value");
            return v;
        }
        if (column.wide)
            return std::bit_cast<int64_t>(number(8));
        if (column.integer)
            return number(4);
        auto n = number(4);
        if (n > 128 || n > data.size())
            throw std::runtime_error("invalid segment string length");
        std::string result(data.substr(0, n));
        data.remove_prefix(n);
        return result;
    }
};
} // namespace

Json read_segment(const fs::path &root, const Json &descriptor) {
    const auto hash = descriptor.at("sha256").get<std::string>();
    if (hash.size() != 64 || hash.find_first_not_of("0123456789abcdef") != std::string::npos ||
        descriptor.at("schema") != "observations.v1" ||
        (descriptor.at("type") != "int64" && descriptor.at("type") != "float64"))
        throw std::runtime_error("invalid segment descriptor");
    auto bytes = read(root / "segments" / (hash + ".parquet"), 128 * 1024);
    if (digest(bytes) != hash)
        throw std::runtime_error("corrupt Parquet segment");
    auto n = descriptor.at("rows").get<size_t>();
    if (!n || n > 64)
        throw std::runtime_error("invalid segment size");
    auto fields = observation_columns(descriptor.at("type") == "float64");
    Json rows = Json::array();
    for (size_t i = 0; i < n; ++i)
        rows.push_back(Json::object());
    for (size_t i = 0; i < fields.size(); ++i) {
        auto start = descriptor.at("offsets").at(i).get<size_t>();
        Cursor levels{std::string_view(bytes).substr(start)};
        if (levels.number(4) != 2 * n || levels.data.size() < 2 * n)
            throw std::runtime_error("invalid segment definition levels");
        Cursor values{levels.data.substr(2 * n)};
        for (auto &row : rows) {
            auto level = levels.number(2);
            auto &field = fields[i];
            if (level == 258)
                row[field.name] = values.value(field);
            else if (level == 2)
                row[field.name] = nullptr;
            else
                throw std::runtime_error("invalid segment presence bit");
        }
    }
    Json offsets = Json::array();
    if (parquet(rows, fields, &offsets) != bytes || offsets != descriptor.at("offsets"))
        throw std::runtime_error("unsupported Parquet segment layout");
    return rows;
}

Json write_segment(const fs::path &root, const Json &rows, bool floating) {
    auto fields = observation_columns(floating);
    Json offsets = Json::array();
    auto binary = parquet(rows, fields, &offsets);
    auto text = csv(rows, fields);
    auto seal = [&](const std::string &data, const char *extension) {
        auto hash = digest(data);
        auto path = root / "segments" / (hash + extension);
        if (!fs::exists(fs::symlink_status(path)))
            publish(path, data);
        if (read(path, 128 * 1024) != data)
            throw std::runtime_error("corrupt immutable segment " + path.filename().string());
        return hash;
    };
    return {{"schema", "observations.v1"}, {"type", floating ? "float64" : "int64"},
            {"offsets", offsets}, {"sha256", seal(binary, ".parquet")},
            {"csv_sha256", seal(text, ".csv")}, {"rows", rows.size()},
            {"first", rows.front().at("step")}, {"last", rows.back().at("step")},
            {"run_id", rows.front().at("run_id")}, {"attempt_id", rows.front().at("attempt_id")},
            {"series", rows.front().at("series")}};
}
} // namespace biosphere
