#include "sdk/host/expression.hpp"
#include "sdk/host/regional.hpp"
#include "sdk/host/rule.hpp"
#include <array>
#include <bit>
#include <map>
#include <optional>
#include <set>

namespace biosphere::sdk {
namespace {
using Domain = std::array<int64_t, 512>;
struct Register {
    unsigned index;
    std::string type;
};
struct Expression {
    life::Program program{};
    Json stream = Json::array(), locations = Json::array();
    std::vector<Domain> values;
    std::map<std::string, Register> names;
    std::set<std::string> reads;
    unsigned limit = 0;
    const Json *loaded = nullptr;

    // When loading, consume only the supplied words. Check every operand, type and
    // source binding against the syntax tree before making the program executable.
    Register put(std::string type, const std::string &path, unsigned op, unsigned a = 0,
                 unsigned b = 0, unsigned c = 0) {
        unsigned i = program.size;
        check(i < limit, path + ": instruction budget exceeded");
        Json instruction = {op, a, b, c};
        if (loaded) {
            check(i < loaded->at("instructions").size(), path + ": missing instruction");
            const auto &row = loaded->at("instructions").at(i);
            check(row.dump() == instruction.dump() && loaded->at("types").at(i) == type &&
                      loaded->at("paths").at(i) == path,
                  path + ": invalid instruction or source map");
            program.code[i] = {row[0].get<unsigned>(), row[1].get<unsigned>(),
                               row[2].get<unsigned>(), row[3].get<unsigned>()};
        } else {
            program.code[i] = {op, a, b, c};
            stream.push_back(instruction);
            locations.push_back(path);
        }
        ++program.size;
        register_types.push_back(type);
        values.emplace_back();
        return {i, std::move(type)};
    }

    Register input(const Json &input, const std::string &path) {
        unsigned bit = 4;
        bool count = false;
        if (input == Json{{"read", "self.alive"}, {"type", "bool"}})
            reads.insert("self.alive");
        else {
            reads.insert("neighbors.alive");
            if (input == Json{{"count_true", "neighbors.alive"}, {"neighborhood", "moore8"}})
                count = true;
            else {
                check(input.is_object() && input.size() == 3 &&
                          input.at("read") == "neighbors.alive" && input.at("type") == "bool",
                      path + ": unknown binding");
                bit = bounded(input.at("index"), 7, "Moore index");
                bit += bit >= 4;
            }
        }
        auto result = put(count ? "u32" : "bool", path, count ? 2 : 1, count ? 0 : bit);
        for (unsigned mask = 0; mask < 512; ++mask)
            values.back()[mask] =
                count ? unsigned(std::popcount(mask & ~16u)) : ((mask >> bit) & 1u);
        return result;
    }

    Register literal(const Json &v, const std::string &type, const std::string &path) {
        int64_t n;
        if (type == "bool")
            n = v.get<bool>();
        else if (type == "u32")
            n = bounded(v, UINT32_MAX, "u32");
        else {
            check(v.is_number_integer() &&
                      (!v.is_number_unsigned() || v.get<uint64_t>() <= INT32_MAX) &&
                      v.get<int64_t>() >= INT32_MIN && v.get<int64_t>() <= INT32_MAX,
                  path + ": invalid i32");
            n = v.get<int64_t>();
        }
        auto result = put(type, path, 0, static_cast<unsigned>(n));
        values.back().fill(n);
        return result;
    }

    Register apply(const std::string &name, const std::vector<Register> &args,
                   const std::string &path) {
        static const std::map<std::string, unsigned> ops = {
            {"eq", 3},   {"lt", 4},      {"all", 5},      {"any", 6},
            {"not", 7},  {"select", 8},  {"add", 9},      {"sub", 10},
            {"mul", 11}, {"div", 12},    {"min", 13},     {"max", 14},
            {"abs", 15}, {"add_mod", 9}, {"sub_mod", 10}, {"mul_mod", 11}};
        check(ops.contains(name), path + ": unknown operator " + name);
        const unsigned op = ops.at(name);
        check(args.size() == (op == 8               ? 3u
                              : op == 7 || op == 15 ? 1u
                                                    : 2u),
              path + ": wrong arity");
        auto type = args[0].type;
        if (op == 8) {
            check(type == "bool" && args[1].type == args[2].type, path + ": invalid select");
            type = args[1].type;
        } else {
            check(args.size() == 1 || args[1].type == type, path + ": operand type mismatch");
            if (op >= 5 && op <= 7)
                check(type == "bool", path + ": expected bool");
            else if (op != 3)
                check(type != "bool", path + ": expected integer");
            if (op >= 9 && op <= 11)
                check(type == (name.ends_with("_mod") ? "u32" : "i32"),
                      path + ": use checked signed or explicit modular arithmetic");
        }
        unsigned a = args[0].index, b = args.size() > 1 ? args[1].index : 0;
        unsigned c = op == 8 ? args[2].index : type == "i32" ? 0x80000000u : 0u;
        auto result = put(op < 8 ? "bool" : type, path, op, a, b, c);
        // Independent source semantics in widened host integers. Both arms of
        // select are pure and total, so no device can encounter a partial write.
        for (unsigned m = 0; m < 512; ++m) {
            int64_t x = values[a][m], y = values[b][m], v = 0;
            if (name == "eq")
                v = x == y;
            else if (name == "lt")
                v = x < y;
            else if (name == "all")
                v = x && y;
            else if (name == "any")
                v = x || y;
            else if (name == "not")
                v = !x;
            else if (name == "select")
                v = x ? y : values[c][m];
            else if (name == "add_mod")
                v = uint32_t(x + y);
            else if (name == "sub_mod")
                v = uint32_t(x - y);
            else if (name == "mul_mod")
                v = uint32_t(uint64_t(x) * uint64_t(y));
            else if (name == "add")
                v = x + y;
            else if (name == "sub")
                v = x - y;
            else if (name == "mul")
                v = x * y;
            else if (name == "div") {
                check(y != 0, path + ": zero divisor at neighborhood " + std::to_string(m));
                v = x / y;
            } else if (name == "min")
                v = std::min(x, y);
            else if (name == "max")
                v = std::max(x, y);
            else
                v = x < 0 ? -x : x;
            check(result.type != "i32" || (v >= INT32_MIN && v <= INT32_MAX),
                  path + ": signed overflow at neighborhood " + std::to_string(m));
            values.back()[m] = v;
        }
        return result;
    }

    Register walk(const Json &node, const std::string &path) {
        if (node.is_boolean() || node.is_number_unsigned())
            return literal(node, node.is_boolean() ? "bool" : "u32", path);
        check(node.is_object() && node.size() == 1, path + ": expected typed expression");
        auto entry = node.begin();
        auto name = entry.key();
        const auto &arg = entry.value();
        if (name == "var") {
            check(arg.is_string() && names.contains(arg.get<std::string>()),
                  path + ": unbound variable");
            return names.at(arg.get<std::string>());
        }
        if (name == "i32" || name == "u32")
            return literal(arg, name, path);
        check(arg.is_array() && !arg.empty() && arg.size() <= 64, path + ": invalid operand list");
        std::vector<Register> args;
        for (size_t i = 0; i < arg.size(); ++i) {
            args.push_back(walk(arg[i], path + "/" + name + "/" + std::to_string(i)));
            if ((name == "all" || name == "any") && args.size() == 2 && i + 1 < arg.size())
                args = {apply(name, args, path)};
        }
        return apply(name, args, path);
    }

    Json validate(const std::string &source, const Json *artifact = nullptr) {
        check(source.size() <= 16384, "rule source too large");
        auto draft = draft_source(source);
        const auto &doc = draft.at("document");
        check(doc.is_object() && doc.size() == 11 &&
                  bounded(doc.at("rule_schema"), 1, "schema") == 1 &&
                  doc.at("target") == "lattice.cell" && doc.at("phase") == "transition" &&
                  doc.at("scope").dump() == Json({{"region", "all"}, {"start_tick", 0}}).dump() &&
                  doc.at("writes") == Json::array({"next.alive"}) && doc.at("emit").is_object() &&
                  doc.at("emit").size() == 1,
              "invalid local transition");
        auto id = doc.at("id").get<std::string>();
        check(!id.empty() && id.size() <= 100 &&
                  bounded(doc.at("version"), UINT32_MAX, "version") > 0,
              "invalid revision");
        const auto &limits = doc.at("limits");
        check(limits.size() == 2 && bounded(limits.at("emits"), 1, "emits") == 1,
              "expected one emit");
        limit = bounded(limits.at("instructions"), 64, "instruction limit");
        const auto &bindings = doc.at("inputs");
        check(bindings.is_object() && bindings.size() <= 10, "invalid bindings");
        loaded = artifact;
        // Enforce the physical bound here. put() checks the source budget before
        // each register write so the loader and compiler report the same path.
        if (loaded)
            check(loaded->at("instructions").is_array() &&
                      loaded->at("instructions").size() <= 64,
                  "invalid instruction array");
        for (const auto &[key, value] : bindings.items()) {
            check(!key.empty() && key.size() <= 64 &&
                      key.find_first_not_of(
                          "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_") ==
                          std::string::npos,
                  "invalid binding name");
            names.emplace(key, input(value, "/inputs/" + key));
        }
        const auto &declared = doc.at("reads");
        check(declared.is_array() && declared.size() == reads.size() &&
                  declared.get<std::set<std::string>>() == reads,
              "invalid read set");
        auto out = walk(doc.at("emit").at("next.alive"), "/emit/next.alive");
        check(out.type == "bool", "next.alive must be bool");
        // Make the final register the output even when emitting an earlier binding.
        if (out.index + 1 != program.size)
            apply("all", {out, out}, "/emit/next.alive");
        std::string truth;
        for (unsigned mask = 0; mask < 512; ++mask) {
            auto value = unsigned(values.back()[mask]);
            check(life::local_eval(program, mask) == value, "local interpreter mismatch");
            truth.push_back(char('0' + value));
        }
        Json semantics = {{"opcode_version", "lattice.local.v1"},
                          {"numeric", "bool-u32mod-i32checked"},
                          {"priority", 0},
                          {"tie_policy", "exclusive"},
                          {"phase", "transition"},
                          {"instructions", loaded ? loaded->at("instructions") : stream},
                          {"types", register_types}};
        Json paths = loaded ? loaded->at("paths") : locations;
        Json map = Json::array();
        check(paths.is_array() && paths.size() == program.size, "invalid source paths");
        for (auto &p : paths)
            map.push_back(draft.at("locations").at(p.get<std::string>()));
        Json result = {{"schema", "local-program.v1"},
                       {"source", source},
                       {"id", id},
                       {"version", doc.at("version")},
                       {"semantic_sha256", digest(semantics.dump())},
                       {"paths", paths},
                       {"locations", map},
                       {"budget",
                        {{"registers", program.size},
                         {"instructions", program.size},
                         {"emits", 1},
                         {"neighbor_visits", 8},
                         {"register_bytes", 64u * 4},
                         {"program_bytes", sizeof(program)}}},
                       {"truth", truth}};
        result.update(semantics);
        check(result.at("instructions").size() == program.size && paths.size() == program.size,
              "unexpected instruction count");
        if (loaded)
            check(result.dump() == loaded->dump(), "changed program metadata");
        return result;
    }
    Json register_types = Json::array();
};
} // namespace

Json compile_expression(const std::string &source) { return Expression{}.validate(source); }
Json run_expression(const fs::path &artifact, const fs::path &world, std::string_view target,
                    life::Factory &factory) {
    auto saved = parse_json(read(artifact, 262144));
    Expression expression;
    bool regional = saved.at("schema") == "regional-program.v1";
    std::optional<Schedule> schedule;
    std::vector<uint8_t> tables, owners;
    if (regional) {
        check(compile_regional(saved.at("source").get<std::string>()).dump() == saved.dump() &&
                  saved.at("plan").at("profile") == "binary",
              "changed regional program");
        expression.limit = saved.at("instruction_limit").get<unsigned>();
        for (auto &program : saved.at("programs"))
            for (char v : program.at("truth").get<std::string>())
                tables.push_back(v - '0');
    } else
        expression.validate(saved.at("source").get<std::string>(), &saved);
    auto spec = draft_source(read(world, 262144)).at("document");
    bool dense = spec.is_object() && spec.value("schema", "") == "binary-grid.v1";
    check(spec.is_object() && spec.size() == (dense ? (regional ? 8u : 7u) : 6u) &&
              (dense || spec.at("schema") == "binary-world.v1"),
          "expected binary-world.v1");
    unsigned w = bounded(spec.at("width"), 256, "width"),
             h = bounded(spec.at("height"), 256, "height");
    unsigned steps = bounded(spec.at("steps"), 256, "steps");
    check(w >= 3 && h >= 3 && steps && w * h * (steps + 1) <= 1048576, "invalid world budget");
    unsigned start = 0;
    if (regional) {
        schedule.emplace(saved, w, h);
        if (dense)
            start = bounded(spec.at("start_tick"), UINT32_MAX - steps, "start tick");
    }
    bool periodic = spec.at("boundary") == "periodic";
    check(periodic || spec.at("boundary") == "fixed_zero", "unknown boundary");
    std::vector<uint8_t> initial(w * h);
    if (dense) {
        check(expression.limit <= bounded(spec.at("instruction_limit"), 64, "instruction limit"),
              "Instruction limit exceeds original authority");
        auto bits = spec.at("bits").get<std::string>();
        check(bits.size() == initial.size() && bits.find_first_not_of("01") == std::string::npos,
              "invalid dense grid");
        std::transform(bits.begin(), bits.end(), initial.begin(), [](char v) { return v - '0'; });
    } else {
        const auto &cells = spec.at("cells");
        check(cells.is_array() && cells.size() <= w * h, "invalid cells");
        for (const auto &xy : cells) {
            check(xy.is_array() && xy.size() == 2, "expected cell coordinate");
            auto i = bounded(xy[1], h - 1, "y") * w + bounded(xy[0], w - 1, "x");
            check(!initial[i], "duplicate cell");
            initial[i] = 1;
        }
    }
    life::Grid grid{w, h, periodic ? life::Boundary::periodic : life::Boundary::fixed_zero};
    auto backend = factory(grid, initial);
    check(backend->name() == target, "required backend mismatch");
    Json frames = Json::array();
    std::string previous;
    for (unsigned t = 0; t <= steps; ++t) {
        if (t && regional) {
            owners = schedule->resolve(start + t - 1);
            auto packed = owners;
            packed.insert(packed.end(), tables.begin(), tables.end());
            backend->regional(packed);
        } else if (t)
            backend->expression(expression.program);
        auto state = backend->cells();
        check(state.size() == grid.size(), "wrong grid size");
        std::string bits;
        for (unsigned i = 0; i < state.size(); ++i) {
            unsigned expected = initial[i];
            if (t) {
                unsigned mask = 0;
                for (int dy = -1; dy <= 1; ++dy)
                    for (int dx = -1; dx <= 1; ++dx) {
                        int x = int(i % w) + dx, y = int(i / w) + dy;
                        if (!periodic && (x < 0 || x >= int(w) || y < 0 || y >= int(h)))
                            continue;
                        auto j = ((y + int(h)) % h) * w + (x + int(w)) % w;
                        if (previous[j] == '1')
                            mask |= 1u << ((dy + 1) * 3 + dx + 1);
                    }
                expected =
                    regional ? tables[512 * owners[i] + mask] : expression.values.back()[mask];
            }
            if (state[i] != expected)
                throw std::runtime_error("device mismatch at tick " + std::to_string(t) + " cell " +
                                         std::to_string(i) + " expected " +
                                         std::to_string(expected) + " observed " +
                                         std::to_string(state[i]));
            bits.push_back(char('0' + state[i]));
        }
        frames.push_back({{"tick", t}, {"bits", bits}});
        if (regional && t)
            frames.back()["owners"] = Schedule::record(owners);
        previous = std::move(bits);
    }
    auto receipt = backend->receipt();
    check(receipt.steps == steps, "incomplete rule execution");
    Json result = {{"schema", regional ? "regional-run.v1" : "local-run.v1"},
                   {"backend", target},
                   {"device", receipt.device},
                   {"architecture", receipt.architecture},
                   {"runtime", receipt.runtime},
                   {"kernel", receipt.kernel},
                   {"program_sha256", digest(saved.dump())},
                   {"semantic_sha256", saved.at("semantic_sha256")},
                   {"world_sha256", digest(spec.dump())},
                   {"width", w},
                   {"height", h},
                   {"boundary", spec.at("boundary")},
                   {"instruction_limit", expression.limit},
                   {"steps", steps},
                   {"checked_writes", steps * w * h},
                   {"frames", std::move(frames)}};
    if (regional) {
        result["start_tick"] = start;
        result["keys"] = saved.at("keys");
    }
    return result;
}
} // namespace biosphere::sdk
