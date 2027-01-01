#include "core/api.hpp"
#include "schema.hpp"
#include <algorithm>
#include <map>
#include <regex>
#include <set>
#include <yaml-cpp/yaml.h>

namespace biosphere {
namespace {
void require(bool ok, const std::string &error) {
    if (!ok)
        throw std::runtime_error(error);
}
Json convert(const YAML::Node &node, int &remaining, size_t &bytes, int depth = 0,
             Json *locations = nullptr, const std::string &path = "") {
    require(--remaining >= 0 && depth < 40, "YAML expansion or nesting limit exceeded");
    require(node.Tag() == "?" || node.Tag() == "!" || node.Tag().empty(),
            "explicit YAML tags are unsupported");
    if (locations) {
        require(path.size() <= 4096 && locations->size() < 8192, "draft field limit exceeded");
        auto mark = node.Mark();
        (*locations)[path] = {mark.pos, mark.line, mark.column};
    }
    if (node.IsNull())
        return nullptr;
    if (node.IsMap()) {
        auto obj = Json::object();
        for (auto p : node) {
            require(p.first.IsScalar(), "expected string key");
            auto name = convert(p.first, remaining, bytes, depth + 1);
            require(name.is_string(), "expected string key");
            auto key = name.get<std::string>();
            require(!obj.contains(key), "duplicate key: " + key);
            auto child = locations ? (Json::json_pointer(path) / key).to_string() : "";
            obj[key] = convert(p.second, remaining, bytes, depth + 1, locations, child);
        }
        return obj;
    }
    if (node.IsSequence()) {
        auto a = Json::array();
        for (auto v : node)
            a.push_back(convert(v, remaining, bytes, depth + 1, locations,
                                locations ? path + "/" + std::to_string(a.size()) : ""));
        return a;
    }
    const auto &text = node.Scalar();
    require(text.size() <= bytes, "YAML scalar expansion limit exceeded");
    bytes -= text.size();
    if (node.Tag() == "?" &&
        (text == "true" || text == "false" ||
         (!text.empty() && (text[0] == '-' || (text[0] >= '0' && text[0] <= '9'))))) {
        auto v = Json::parse(text, nullptr, false);
        if (v.is_boolean() || v.is_number())
            return v;
    }
    return text;
}

// Interpret only the vocabulary used by the bundled profiles. Engine selection
// resolves the root oneOf before validation to give path-specific diagnostics.
void check(const Json &v, const Json &rule, const Json &schema, const std::string &path) {
    if (rule.contains("$ref")) {
        auto ptr = Json::json_pointer(rule.at("$ref").get<std::string>().substr(1));
        return check(v, schema.at(ptr), schema, path);
    }
    if (rule.contains("const")) {
        require(v == rule.at("const") &&
                    (!rule.at("const").is_number_integer() || v.is_number_integer()),
                path + " expected " + rule.at("const").dump());
        return;
    }
    if (rule.contains("enum")) {
        auto &options = rule.at("enum");
        require(std::find(options.begin(), options.end(), v) != options.end(),
                path + " received " + v.dump() + ", expected one of " + options.dump());
        return;
    }
    auto type = rule.at("type").get<std::string>();
    require(type == "integer" ? v.is_number_integer() : type == v.type_name(),
            path + " expected " + type);
    if (type == "object") {
        if (rule.at("additionalProperties") == true)
            return;
        for (auto &k : rule.at("required"))
            require(v.contains(k.get<std::string>()),
                    path + "/" + k.get<std::string>() + " is required");
        auto &props = rule.at("properties");
        for (auto &[k, x] : v.items()) {
            require(props.contains(k), path + "/" + k + " unknown property");
            // Override keys are themselves JSON Pointers. Keep them distinct from schema paths.
            auto location = k.starts_with("/") ? path + " override " + k : path + "/" + k;
            if (k == "set" && v.contains("id"))
                location += " (treatment " + v.at("id").dump() + ")";
            check(x, props.at(k), schema, location);
        }
    } else if (type == "array") {
        require(v.size() >= rule.at("minItems").get<size_t>() &&
                    v.size() <= rule.at("maxItems").get<size_t>(),
                path + " invalid length");
        for (size_t i = 0; i < v.size(); ++i)
            check(v[i], rule.at("items"), schema, path + "/" + std::to_string(i));
    } else if (type == "integer" || type == "number") {
        require(v.get<double>() >= rule.at("minimum").get<double>() &&
                    v.get<double>() <= rule.at("maximum").get<double>(),
                path + " out of range");
    } else if (type == "string") {
        auto &s = v.get_ref<const std::string &>();
        require(s.size() >= rule.value("minLength", 0u) &&
                    s.size() <= rule.value("maxLength", 65536u),
                path + " invalid string length");
        if (rule.contains("pattern"))
            require(std::regex_match(s, std::regex(rule.at("pattern").get<std::string>())),
                    path + " invalid identifier");
    }
}
void check_life(const Json &doc, const std::set<std::string> &ids) {
    auto &model = doc.at("model");
    auto &p = model.at("parameters");
    std::set<Json> cells;
    for (auto &xy : model.at("initial").at("cells")) {
        require(xy[0] < p.at("width") && xy[1] < p.at("height"), "initial cell out of bounds");
        require(cells.insert(xy).second, "duplicate initial cell");
    }
    std::map<std::string, int> series;
    for (auto &o : doc.at("record").at("observations"))
        require(series.emplace(o.at("id").get<std::string>(), o.at("every").get<int>()).second,
                "duplicate observation id");
    std::set<Json> endpoints;
    for (auto &e : doc.at("analysis").at("endpoints")) {
        require(endpoints.insert(e.at("id")).second, "duplicate endpoint");
        auto key = e.at("series").get<std::string>();
        require(series.contains(key), "unknown observation " + key);
        int at = e.at("at");
        require(at <= doc.at("execution").at("stop").at("at") && at % series.at(key) == 0,
                "endpoint has no scheduled sample");
    }
    require(endpoints.contains(doc.at("study").at("primary_endpoint")), "missing primary endpoint");
    for (auto &id : doc.at("analysis").at("compare"))
        require(ids.contains(id.get<std::string>()), "unknown comparison treatment");
}
// A treatment owns its writes. Neither the command line nor a project
// submission may implicitly change their precedence.
void apply_overrides(Json &doc, const Json &overrides) {
    require(overrides.is_object() && overrides.size() <= 128 && overrides.dump().size() <= 65536,
            "expected at most 128 overrides within 64 KiB");
    std::set<std::string> writes;
    for (const auto &t : doc.at("treatments"))
        for (const auto &[path, _] : t.at("set").items())
            writes.insert(path);
    for (const auto &[path, value] : overrides.items()) {
        require(path.starts_with("/model/parameters/") || path.starts_with("/model/initial/") ||
                    path.starts_with("/execution/") || path.starts_with("/record/") ||
                    path == "/replication/seeds" || path.starts_with("/replication/seeds/"),
                "unsupported override path: " + path);
        for (const auto &other : writes)
            require(path != other && !path.starts_with(other + "/") &&
                        !other.starts_with(path + "/"),
                    "conflicting overrides: " + other + " and " + path);
        writes.insert(path);
    }
    for (const auto &[path, value] : overrides.items()) {
        Json::json_pointer pointer(path);
        require(doc.contains(pointer), "missing override path: " + path);
        auto &slot = doc.at(pointer);
        require((slot.is_primitive() || path == "/replication/seeds") &&
                    (slot.type() == value.type() ||
                     (slot.is_number_integer() && value.is_number_integer())),
                "override type change or unsupported container: " + path);
        slot = value;
    }
}
} // namespace
static Json parse_source(const std::string &recipe, Json *locations) {
    auto docs = YAML::LoadAll(recipe);
    require(docs.size() == 1, "expected one YAML document");
    int remaining = 100000;
    size_t bytes = 1024 * 1024;
    return convert(docs.front(), remaining, bytes, 0, locations);
}

Json draft_source(const std::string &recipe) {
    auto locations = Json::object();
    auto doc = parse_source(recipe, &locations);
    return {{"document", doc}, {"locations", locations}};
}

Json compile(const std::string &recipe, RecipeUse use, const Json &overrides) {
    Json doc = parse_source(recipe, nullptr);
    const auto &engine = doc.at("model").at("engine");
    bool life = engine == "biosphere.lattice.life";
    bool field = engine == "biosphere.field.gray_scott";
    bool graph = engine == "biosphere.hypergraph.ordered";
    const auto profile = graph ? "hypergraph" : life ? "life" : field ? "field" : "external";
    require(graph || life || field || engine == "biosphere.external.batch",
            "unknown engine plugin " + engine.dump());
    static const auto schema = Json::parse(study_schema);
    check(doc, schema.at("$defs").at(profile), schema, "");
    apply_overrides(doc, overrides);
    if (!overrides.empty())
        check(doc, schema.at("$defs").at(profile), schema, "");
    const auto &execution = doc.at("execution");
    if (execution.contains("cpu_threads")) {
        require(execution.at("backend") == "cpu" && execution.at("placement") == "require",
                "cpu_threads requires pinned CPU placement");
        require(graph || execution.at("cpu_threads") <= doc.at("model").at("parameters").at("height"),
                "cpu_threads exceeds grid height");
    }
    if (execution.contains("alternatives")) {
        require(execution.at("placement") != "require", "require forbids alternatives");
        std::set<Json> pool{execution.at("backend")};
        for (const auto &entry : execution.at("alternatives"))
            require(pool.insert(entry).second, "duplicate placement provider");
    }
    std::set<std::string> ids;
    for (auto &t : doc.at("treatments"))
        require(ids.insert(t.at("id").get<std::string>()).second, "duplicate treatment");
    if (life) {
        check_life(doc, ids);
        const auto &pair = doc.at("analysis").at("compare");
        if (use == RecipeUse::study)
            require(pair.size() == 2 && pair[0] != pair[1],
                    "analysis.compare requires two distinct treatments");
        if (use == RecipeUse::fork)
            require(pair == Json::array({"control", "sham", "intervention"}),
                    "invalid Life fork comparison");
        if (use != RecipeUse::historical) {
            auto &keep = doc.at("record").at("keep");
            require(std::find(keep.begin(), keep.end(), "latest") != keep.end(),
                    "Life record.keep must include latest for recovery");
            require(std::set<Json>(keep.begin(), keep.end()).size() == keep.size(),
                    "duplicate retention policy");
        }
        const auto &record = doc.at("record");
        if (record.contains("pinned_ticks")) {
            const auto &keep = record.at("keep");
            require(std::find(keep.begin(), keep.end(), "pinned") != keep.end(),
                    "record.pinned_ticks requires pinned in record.keep");
            int stop = doc.at("execution").at("stop").at("at");
            int period = record.at("checkpoint_every");
            std::set<int> pins;
            for (int tick : record.at("pinned_ticks"))
                require(tick <= stop && (tick == stop || tick % period == 0) &&
                            pins.insert(tick).second,
                        "record.pinned_ticks requires distinct scheduled checkpoints");
        }
    }
    if (field) {
        auto &p = doc.at("model").at("parameters");
        std::set<std::pair<int, int>> points;
        for (auto &cell : doc.at("model").at("initial").at("cells")) {
            int x = cell.at("x"), y = cell.at("y");
            require(x < p.at("width") && y < p.at("height"), "field cell out of bounds");
            require(points.emplace(x, y).second, "duplicate field cell");
        }
        require(doc.at("study").at("primary_endpoint") == "final_center_v",
                "field endpoint must be final_center_v");
        require(doc.at("replication").at("seeds").size() == 1,
                "deterministic field requires one seed");
    }
    if (graph) {
        const auto &p = doc.at("model").at("parameters");
        const auto &edges = doc.at("model").at("initial").at("edges");
        std::set<uint32_t> unique;
        for (const auto &e : edges)
            require(unique.insert(e.at("id").get<uint32_t>()).second, "duplicate edge ID");
        require(edges.size() <= p.at("edge_cap").get<size_t>(), "initial edges exceed capacity");
        bool grow = p.at("rule") == "double_live";
        require(!grow || edges.size() == 1, "growth requires one live edge");
        require(doc.at("study").at("primary_endpoint") ==
                    (grow ? "live_edges" : "accepted_rewrites"),
                "incorrect hypergraph endpoint");
        require(doc.at("replication").at("seeds").size() == 1,
                "deterministic hypergraph requires one seed");
    }
    auto &seeds = doc.at("replication").at("seeds");
    require(std::set<Json>(seeds.begin(), seeds.end()).size() == seeds.size(), "duplicate seed");
    require(seeds.size() * ids.size() <= 4096, "job limit exceeded");
    auto jobs = Json::array();
    auto models = Json::object();
    const bool external = engine == "biosphere.external.batch";
    if (external && doc.at("model").value("adapter_level", 1) > 1)
        require(ids.size() == 1 && doc.at("treatments")[0].at("set").empty(),
                "live external adapters require one unchanged treatment");
    size_t expanded_bytes = 0;
    for (auto &t : doc.at("treatments")) {
        auto model = doc.at("model");
        for (auto &[pointer, value] : t.at("set").items()) {
            constexpr std::string_view prefix = "/model";
            require(pointer.starts_with("/model/"), "override must target the model");
            if (external)
                require(pointer.starts_with("/model/parameters/") && value.is_primitive(),
                        "external treatment must target a scalar parameter");
            auto &slot = model.at(Json::json_pointer(pointer.substr(prefix.size())));
            require(slot.type() == value.type(), "override type change: " + pointer);
            slot = value;
        }
        auto data = model.dump();
        auto model_key = digest(data);
        if (external && !models.contains(model_key)) {
            expanded_bytes += data.size();
            require(expanded_bytes <= 32 * 1024 * 1024, "external model expansion limit exceeded");
        }
        models[model_key] = std::move(model);
        for (auto &seed : seeds)
            jobs.push_back(
                {{"seed", seed}, {"treatment", t.at("id")}, {"model_sha256", model_key}});
    }
    if (execution.value("queue_order", "by_treatment") == "by_seed") {
        Json paired = Json::array();
        for (size_t i = 0; i < seeds.size(); ++i)
            for (size_t j = 0; j < ids.size(); ++j)
                paired.push_back(std::move(jobs[j * seeds.size() + i]));
        jobs = std::move(paired);
    }
    Json lock = {{"protocol", 1}, {"profile", profile}, {"recipe", doc}, {"jobs", jobs}};
    lock["models"] = std::move(models);
    auto id = digest(lock.dump());
    lock["study_sha256"] = id;
    for (auto &job : lock["jobs"])
        job["run_id"] = digest(id + job.dump());
    // Provenance does not distinguish equivalent expanded recipes.
    if (!overrides.empty())
        lock["overrides"] = overrides;
    return lock;
}
} // namespace biosphere
