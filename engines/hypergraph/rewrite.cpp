#include "engines/hypergraph/rewrite.hpp"
#include <algorithm>
#include <map>
#include <set>
#include <tuple>
#include <vector>

namespace biosphere::hypergraph {
namespace {
using Id = uint32_t;
using Names = std::vector<std::string>;
using Ids = std::vector<Id>;
using Bindings = std::map<std::string, Id>;
using Births = std::map<Id, std::string>;
constexpr unsigned max_edges = 4096, max_nodes = 32768, max_cases = 4096, max_visits = 1000000;

void require(bool ok, const std::string &why) {
    if (!ok)
        throw std::invalid_argument("rewrite: " + why);
}
void fields(const Json &row, std::initializer_list<std::string_view> allowed) {
    require(row.is_object(), "expected mapping");
    for (auto &[key, value] : row.items())
        require(std::find(allowed.begin(), allowed.end(), key) != allowed.end(),
                "unknown field " + key);
}
Id number(const Json &n, Id maximum = UINT32_MAX) {
    require(n.is_number_unsigned() && n.get<uint64_t>() <= maximum, "integer outside bounds");
    return n.get<Id>();
}
std::string name(const Json &v) {
    auto s = v.get<std::string>();
    require(!s.empty() && s.size() <= 48 &&
                s.find_first_not_of(
                    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-") ==
                    std::string::npos,
            "invalid identifier");
    return s;
}
Names names(const Json &list, size_t lo, size_t hi) {
    require(list.is_array() && list.size() >= lo && list.size() <= hi, "invalid list length");
    Names values;
    for (auto &n : list)
        values.push_back(name(n));
    return values;
}
struct Pattern {
    std::string edge;
    Names pins;
    bool read_only;
};
struct Emit {
    std::string edge;
    Names pins;
    bool create;
};
struct Rule {
    std::string id, hash;
    unsigned priority;
    std::vector<Pattern> match;
    std::vector<Emit> emit;
    Names order, distinct, less, fresh;
    unsigned creates = 0;
};

Rule validate(Json &doc) {
    fields(doc, {"rule_schema", "id", "version", "target", "phase", "priority", "match", "guard",
                 "replace", "order", "conflict", "limits", "fresh"});
    require(number(doc.at("rule_schema")) == 1 && number(doc.at("version")) &&
                doc.at("target") == "ordered_hypergraph" && doc.at("phase") == "rewrite" &&
                doc.at("conflict") == "ranked_disjoint_writes",
            "unsupported rule profile");
    Rule rule;
    rule.id = name(doc.at("id"));
    if (!doc.contains("priority"))
        doc["priority"] = 0u;
    rule.priority = number(doc["priority"]);
    auto &match = doc.at("match");
    require(match.is_array() && !match.empty() && match.size() <= 4, "expected 1–4 patterns");
    std::set<std::string> edges, nodes, writers, outputs;
    for (auto &row : match) {
        fields(row, {"edge", "pins", "read_only"});
        if (!row.contains("read_only"))
            row["read_only"] = false;
        Pattern p{name(row.at("edge")), names(row.at("pins"), 1, 8),
                  row.at("read_only").get<bool>()};
        require(edges.insert(p.edge).second, "duplicate edge binding");
        if (!p.read_only)
            writers.insert(p.edge);
        nodes.insert(p.pins.begin(), p.pins.end());
        rule.match.push_back(p);
    }
    require(!writers.empty(), "no writable edge");
    rule.order = names(doc.at("order"), match.size(), match.size());
    require(std::set<std::string>(rule.order.begin(), rule.order.end()) == edges,
            "invalid edge order");
    if (!doc.contains("guard"))
        doc["guard"] = Json::object();
    auto &guard = doc.at("guard");
    fields(guard, {"distinct", "less_than"});
    if (guard.contains("distinct")) {
        rule.distinct = names(guard.at("distinct"), 2, 32);
        std::sort(rule.distinct.begin(), rule.distinct.end());
        require(std::adjacent_find(rule.distinct.begin(), rule.distinct.end()) ==
                    rule.distinct.end(),
                "duplicate distinct binding");
        guard["distinct"] = rule.distinct;
    }
    if (guard.contains("less_than"))
        rule.less = names(guard.at("less_than"), 2, 2);
    for (auto *list : {&rule.distinct, &rule.less})
        for (auto &n : *list)
            require(nodes.contains(n), "unbound guard " + n);
    auto &limits = doc.at("limits");
    fields(limits, {"emits", "fresh_nodes"});
    if (!doc.contains("fresh"))
        doc["fresh"] = Json::array();
    rule.fresh = names(doc.at("fresh"), 0, number(limits.at("fresh_nodes"), 8));
    for (auto &n : rule.fresh)
        require(nodes.insert(n).second, "duplicate node binding");
    auto &replace = doc.at("replace");
    require(replace.is_array() && replace.size() <= number(limits.at("emits"), 8), "emit limit");
    std::set<std::string> used;
    for (auto &row : replace) {
        fields(row, {"create", "preserve", "pins"});
        bool create = row.contains("create");
        require(create != row.contains("preserve"), "expected one output owner");
        Emit e{name(row.at(create ? "create" : "preserve")), names(row.at("pins"), 1, 8), create};
        require(outputs.insert(e.edge).second, "duplicate output");
        require(create ? !edges.contains(e.edge) : writers.contains(e.edge), "undeclared writer");
        for (auto &n : e.pins) {
            require(nodes.contains(n), "unbound output " + n);
            used.insert(n);
        }
        rule.creates += create;
        rule.emit.push_back(e);
    }
    for (auto &n : rule.fresh)
        require(used.contains(n), "unused fresh node");
    rule.hash = digest(doc.dump());
    return rule;
}

Json compile_rules(const std::string &source, std::vector<Rule> &rules) {
    require(source.size() <= 16384, "rule source too large");
    auto draft = draft_source(source);
    auto &doc = draft.at("document");
    Json list = Json::array({doc});
    if (doc.contains("rules")) {
        fields(doc, {"schema", "rules"});
        require(doc.at("schema") == "rewrite-rules.v1", "unknown ruleset");
        list = doc.at("rules");
    }
    require(list.is_array() && !list.empty() && list.size() <= 16, "expected 1–16 rules");
    std::map<std::string, Json> normalized;
    Json paths = Json::object();
    for (size_t i = 0; i < list.size(); ++i) {
        auto r = validate(list[i]);
        require(normalized.emplace(r.id, list[i]).second, "duplicate rule ID");
        paths[r.id] = doc.contains("rules") ? "/rules/" + std::to_string(i) : "";
        rules.push_back(std::move(r));
    }
    Json semantics = {{"opcode_version", "ordered.rewrite.v1"},
                      {"numeric", "u32-reserved-max"},
                      {"rules", normalized}};
    return {{"schema", "rewrite-program.v1"},
            {"source", source},
            {"program", semantics},
            {"semantic_sha256", digest(semantics.dump())},
            {"paths", paths},
            {"locations", draft.at("locations")},
            {"budget",
             {{"edge_capacity", max_edges},
              {"node_capacity", max_nodes},
              {"candidates", max_cases},
              {"visits", max_visits}}}};
}

struct State {
    std::map<Id, Ids> edges;
    Births edge_births, node_births;
    Id next_edge = 0, next_node = 0, batch = 0;
    uint64_t accepted = 0;
};
std::string birth(const Json &key) { return digest(key.dump()).substr(0, 32); }
State initial(const Json &rows) {
    State s;
    require(rows.is_array() && rows.size() <= max_edges, "invalid edge list");
    for (const auto &row : rows) {
        fields(row, {"id", "pins"});
        auto id = number(row.at("id"), UINT32_MAX - 1);
        auto &pins = row.at("pins");
        require(pins.is_array() && !pins.empty() && pins.size() <= 8, "invalid pins");
        require(s.edge_births.emplace(id, birth({"initial.edge.v1", id, pins})).second,
                "duplicate edge ID");
        s.next_edge = std::max(s.next_edge, id + 1);
        for (auto &v : pins) {
            auto n = number(v, UINT32_MAX - 1);
            s.edges[id].push_back(n);
            if (!s.node_births.contains(n))
                s.node_births[n] = birth({"initial.node.v1", n});
            s.next_node = std::max(s.next_node, n + 1);
        }
    }
    return s;
}
Json checkpoint(const State &s, const Json &law, const std::string &mode) {
    Json edges = Json::array();
    for (auto &[id, pins] : s.edges)
        edges.push_back({{"id", id}, {"pins", pins}});
    Json body = {{"schema", "rewrite-checkpoint.v1"},
                 {"mode", mode},
                 {"law", law},
                 {"batch", s.batch},
                 {"accepted", s.accepted},
                 {"edges", edges},
                 {"edge_births", s.edge_births},
                 {"node_births", s.node_births},
                 {"next_edge", s.next_edge},
                 {"next_node", s.next_node}};
    return {{"state", body}, {"sha256", digest(body.dump())}};
}
State restore(const Json &saved, const Json &law, const std::string &mode) {
    auto &body = saved.at("state");
    State s = initial(body.at("edges"));
    s.batch = number(body.at("batch"));
    s.accepted = body.at("accepted").get<uint64_t>();
    require(s.accepted <= uint64_t(s.batch) * max_cases, "invalid cumulative count");
    auto load = [&](const char *key, Births &values) {
        std::set<std::string> seen;
        auto &rows = body.at(key);
        require(rows.is_array() && rows.size() == values.size(), "invalid birth count");
        for (auto &row : rows) {
            auto id = number(row.at(0));
            auto value = row.at(1).get<std::string>();
            require(values.contains(id) && value.size() == 32 &&
                        value.find_first_not_of("0123456789abcdef") == std::string::npos &&
                        seen.insert(value).second,
                    "invalid birth");
            values[id] = value;
        }
    };
    load("edge_births", s.edge_births);
    load("node_births", s.node_births);
    auto edge = number(body.at("next_edge")), node = number(body.at("next_node"));
    require(edge >= s.next_edge && node >= s.next_node, "invalid allocator");
    s.next_edge = edge;
    s.next_node = node;
    require(checkpoint(s, law, mode).dump() == saved.dump(), "checkpoint mismatch");
    return s;
}

struct Candidate {
    const Rule *rule;
    Bindings edges, nodes;
    Ids rank, writes, reads;
};
struct Budget {
    unsigned visits = 0, candidates = 0;
};

// Ordered incidence lists let a bound pin restrict the next join without
// collapsing parallel edges or imposing inequality on different node names.
struct Matcher {
    const State &state;
    Budget &budget;
    std::map<size_t, Ids> arity;
    std::map<std::tuple<size_t, size_t, Id>, Ids> index;
    std::vector<Candidate> proposals;

    Matcher(const State &s, Budget &b) : state(s), budget(b) {
        for (auto &[id, pins] : state.edges) {
            arity[pins.size()].push_back(id);
            for (size_t i = 0; i < pins.size(); ++i)
                index[{pins.size(), i, pins[i]}].push_back(id);
        }
    }
    void join(const Rule &rule, const Bindings &edges, const Bindings &nodes) {
        const Pattern *next = nullptr;
        const Ids *choices = nullptr;
        for (auto &p : rule.match) {
            if (edges.contains(p.edge))
                continue;
            const Ids *ids = &arity[p.pins.size()];
            for (size_t i = 0; i < p.pins.size(); ++i) {
                auto n = nodes.find(p.pins[i]);
                if (n == nodes.end())
                    continue;
                auto hit = index.find({p.pins.size(), i, n->second});
                if (hit == index.end())
                    return;
                if (hit->second.size() < ids->size())
                    ids = &hit->second;
            }
            if (!choices || ids->size() < choices->size()) {
                choices = ids;
                next = &p;
            }
        }
        if (next) {
            for (auto id : *choices) {
                require(++budget.visits <= max_visits, "join visit budget exceeded");
                if (std::any_of(edges.begin(), edges.end(),
                                [&](auto &kv) { return kv.second == id; }))
                    continue;
                Bindings local = nodes;
                auto &pins = state.edges.at(id);
                bool ok = true;
                for (size_t i = 0; i < pins.size(); ++i) {
                    auto [it, added] = local.emplace(next->pins[i], pins[i]);
                    if (!added && it->second != pins[i]) {
                        ok = false;
                        break;
                    }
                }
                if (ok) {
                    auto extended = edges;
                    extended[next->edge] = id;
                    join(rule, extended, local);
                }
            }
            return;
        }
        std::set<Id> distinct;
        for (auto &n : rule.distinct)
            if (!distinct.insert(nodes.at(n)).second)
                return;
        if (!rule.less.empty() && nodes.at(rule.less[0]) >= nodes.at(rule.less[1]))
            return;
        require(++budget.candidates <= max_cases, "candidate budget exceeded");
        Candidate c{&rule, edges, nodes, {}, {}, {}};
        for (auto &key : rule.order)
            c.rank.push_back(edges.at(key));
        for (auto &p : rule.match) {
            c.reads.push_back(edges.at(p.edge));
            if (!p.read_only)
                c.writes.push_back(edges.at(p.edge));
        }
        proposals.push_back(std::move(c));
    }
};

bool deletes(const Candidate &c, Id id) {
    for (auto &emit : c.rule->emit)
        if (!emit.create && c.edges.at(emit.edge) == id)
            return false;
    return true;
}

std::string event_id(const State &s, const Candidate &c) {
    Json parents = Json::array();
    for (auto id : c.rank) {
        Names pins;
        for (auto n : s.edges.at(id))
            pins.push_back(s.node_births.at(n));
        parents.push_back({s.edge_births.at(id), pins});
    }
    return digest(Json::array({"rewrite.event.v1", s.batch, c.rule->hash, parents}).dump());
}

// Read-only context may be shared with a snapshot writer but must remain live.
// Store ranks of the earliest winners for deterministic rejection evidence.
struct Claims {
    std::map<Id, size_t> writers, readers, removed;
    size_t blocker(const Candidate &c, size_t rank) const {
        auto check = [&](const auto &table, Id id) {
            if (auto it = table.find(id); it != table.end())
                rank = std::min(rank, it->second);
        };
        for (auto id : c.reads)
            check(removed, id);
        for (auto id : c.writes) {
            check(writers, id);
            if (deletes(c, id))
                check(readers, id);
        }
        return rank;
    }
    void take(const Candidate &c, size_t rank) {
        for (auto id : c.reads)
            readers.emplace(id, rank);
        for (auto id : c.writes) {
            writers.emplace(id, rank);
            if (deletes(c, id))
                removed.emplace(id, rank);
        }
    }
};

std::string advance(State &s, const std::vector<Rule> &rules, bool serial, Id edge_cap, Id node_cap,
                    Budget &budget, Json &trace) {
    Matcher matcher(s, budget);
    for (auto &rule : rules)
        matcher.join(rule, {}, {});
    auto &cases = matcher.proposals;
    std::sort(cases.begin(), cases.end(), [](const Candidate &a, const Candidate &b) {
        if (a.rule->priority != b.rule->priority)
            return a.rule->priority > b.rule->priority;
        return std::tie(a.rule->id, a.rank) < std::tie(b.rule->id, b.rank);
    });
    trace = {{"batch", s.batch}, {"proposals", Json::array()}};
    auto &proposals = trace.at("proposals");
    if (cases.empty())
        return "quiescence";
    Claims claims;
    std::vector<size_t> winners;
    for (size_t i = 0; i < cases.size(); ++i) {
        auto &c = cases[i];
        Json row = {{"rule", c.rule->id}, {"priority", c.rule->priority}, {"order", c.rank},
                    {"edges", c.edges},   {"bindings", c.nodes},          {"reads", c.reads},
                    {"writes", c.writes}, {"event", event_id(s, c)}};
        if (serial && i)
            row["decision"] = "rematch";
        else if (auto blocker = claims.blocker(c, i); blocker != i) {
            row["decision"] = "conflict";
            row["blocked_by"] = blocker;
        } else {
            claims.take(c, i);
            winners.push_back(i);
            row["decision"] = "uncommitted";
        }
        proposals.push_back(std::move(row));
    }

    // Count the entire next live set. Fresh variables are local to one
    // proposal and all are used, so their count is exact before allocation.
    std::set<Id> retained;
    for (auto &[id, pins] : s.edges)
        if (!claims.writers.contains(id))
            retained.insert(pins.begin(), pins.end());
    size_t new_nodes = 0, new_edges = 0;
    for (auto i : winners) {
        auto &c = cases[i];
        new_nodes += c.rule->fresh.size();
        new_edges += c.rule->creates;
        for (auto &emit : c.rule->emit)
            for (auto &pin : emit.pins)
                if (c.nodes.contains(pin))
                    retained.insert(c.nodes.at(pin));
    }
    auto edges = s.edges.size() - claims.removed.size() + new_edges;
    auto nodes = retained.size() + new_nodes;
    trace["reservation"] = {
        {"edges", edges}, {"nodes", nodes}, {"fresh_edges", new_edges}, {"fresh_nodes", new_nodes}};
    if (edges > edge_cap)
        return "edge_capacity";
    if (nodes > node_cap)
        return "node_capacity";
    if (new_edges > UINT32_MAX - s.next_edge || new_nodes > UINT32_MAX - s.next_node)
        return "id_exhaustion";
    require(s.batch != UINT32_MAX, "batch counter exhausted");

    State next = s;
    for (auto &[id, rank] : claims.removed) {
        next.edges.erase(id);
        next.edge_births.erase(id);
    }
    std::erase_if(next.node_births, [&](auto &kv) { return !retained.contains(kv.first); });
    for (auto i : winners) {
        auto &c = cases[i];
        auto &row = proposals[i];
        row["decision"] = "accepted";
        row["emitted"] = Json::array();
        row["fresh"] = Json::object();
        auto bindings = c.nodes;
        for (auto &n : c.rule->fresh) {
            auto id = next.next_node++;
            auto key = birth({"rewrite.node.v1", row.at("event"), n});
            next.node_births.emplace(id, key);
            bindings.emplace(n, id);
            row["fresh"][n] = {{"id", id}, {"birth", key}};
        }
        for (auto &emit : c.rule->emit) {
            Id id = emit.create ? next.next_edge++ : c.edges.at(emit.edge);
            if (emit.create)
                next.edge_births.emplace(id,
                                         birth({"rewrite.edge.v1", row.at("event"), emit.edge}));
            Ids pins;
            for (auto &n : emit.pins)
                pins.push_back(bindings.at(n));
            next.edges[id] = pins;
            row["emitted"].push_back({{"edge", emit.edge},
                                      {"id", id},
                                      {"pins", pins},
                                      {"birth", next.edge_births.at(id)}});
        }
    }
    require(next.edges.size() == edges && next.node_births.size() == nodes, "reservation mismatch");
    next.accepted += winners.size();
    ++next.batch;
    s = std::move(next);
    return "committed";
}
} // namespace

Json compile_rewrites(const std::string &source) {
    std::vector<Rule> rules;
    auto result = compile_rules(source, rules);
    require(result.dump().size() < 262144, "compiled program too large");
    return result;
}

Json execute_rewrites(const Json &program, const fs::path &world, const fs::path &previous) {
    std::vector<Rule> rules;
    require(compile_rules(program.at("source").get<std::string>(), rules).dump() == program.dump(),
            "changed program metadata");
    auto spec = draft_source(read(world, 262144)).at("document");
    fields(spec, {"schema", "mode", "steps", "edge_cap", "node_cap", "edges"});
    require(spec.at("schema") == "ordered-world.v1" && spec.contains("edges") == previous.empty(),
            "supply edges only for a new world");
    auto mode = spec.at("mode").get<std::string>();
    require(mode == "snapshot" || mode == "serial", "unknown execution mode");
    auto steps = number(spec.at("steps"), 128), edge_cap = number(spec.at("edge_cap"), max_edges),
         node_cap = number(spec.at("node_cap"), max_nodes);
    require(steps && edge_cap && node_cap, "empty budget");
    auto &law = program.at("semantic_sha256");
    State s =
        previous.empty()
            ? initial(spec.at("edges"))
            : restore(parse_json(read(previous, 64 * 1024 * 1024)).at("checkpoint"), law, mode);
    require(s.edges.size() <= edge_cap && s.node_births.size() <= node_cap,
            "initial capacity exceeded");
    auto before = checkpoint(s, law, mode).at("sha256");
    Budget budget;
    Json trace = Json::array();
    std::string status = "completed";
    for (unsigned i = 0; i < steps; ++i) {
        Json step;
        auto result = advance(s, rules, mode == "serial", edge_cap, node_cap, budget, step);
        step["status"] = result;
        trace.push_back(std::move(step));
        if (result != "committed") {
            status = result;
            break;
        }
    }
    return {{"schema", "rewrite-run.v1"},
            {"backend", "cpu"},
            {"status", status},
            {"initial_sha256", before},
            {"program_sha256", digest(program.dump())},
            {"world_sha256", digest(spec.dump())},
            {"trace", std::move(trace)},
            {"visits", budget.visits},
            {"candidates", budget.candidates},
            {"checkpoint", checkpoint(s, law, mode)}};
}
} // namespace biosphere::hypergraph
