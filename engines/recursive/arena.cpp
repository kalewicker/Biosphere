#include "engines/recursive/arena.hpp"
#include <algorithm>
#include <bit>
#include <deque>

namespace biosphere::recursive {
namespace {
constexpr uint32_t max_nodes = 1048576;
void require(bool ok, const char *message) {
    if (!ok)
        throw std::runtime_error(message);
}
// BSRCRS01, depth and count, followed by generations, then ordered lists.
uint64_t serialized(uint64_t nodes, uint64_t frontier) {
    return 16 + 8 * nodes + 8 * (4 + 3 * (frontier - 1));
}
uint32_t number(const Json &plan, const char *key, uint32_t maximum = UINT32_MAX) {
    auto &v = plan.at(key);
    require(v.is_number_unsigned() && v.get<uint64_t>() <= maximum, "invalid recursive limit");
    return v.get<uint32_t>();
}
} // namespace

Arena::Arena() : rows(3) {
    rows[0] = {0, 3, {{{0, 0}, {1, 0}, {2, 0}}}};
    rows[1] = {0, 1, {{{2, 0}}}};
}

const Node &Arena::at(Handle ref) const {
    const auto &node = rows.at(ref.slot);
    require(node.generation == ref.generation, "stale recursive handle");
    return node;
}

static Forecast predict(uint64_t width, const Limits &limit) {
    uint64_t next = 2 * width, n = 2 * next + 1;
    Forecast f{n, next, (2 * width + 1 + n) * sizeof(Node), serialized(n, next), ""};
    if (next > limit.frontier)
        f.reason = "frontier_cap";
    else if (n > std::min(limit.nodes, max_nodes))
        f.reason = "node_cap";
    else if (f.workspace > limit.workspace)
        f.reason = "workspace_bytes";
    else if (f.checkpoint > limit.checkpoint)
        f.reason = "checkpoint_bytes";
    return f;
}

Forecast Arena::forecast(const Limits &limit) const { return predict(frontier(), limit); }

void Arena::expand() {
    auto previous = static_cast<uint32_t>(rows.size());
    auto width = frontier();
    std::vector<Node> next(previous + 2 * width);
    std::copy(rows.begin(), rows.end(), next.begin());
    for (uint32_t i = 0; i < width; ++i) {
        uint32_t child = previous + 2 * i;
        next[previous - width + i] = {
            depth, 3, {{{0, 0}, {child, depth + 1}, {child + 1, depth + 1}}}};
        next[child].generation = next[child + 1].generation = depth + 1;
    }
    rows.swap(next);
    ++depth;
}
bool Arena::advance(const Limits &limit) {
    if (!forecast(limit).reason.empty())
        return false;
    expand();
    return true;
}

void Arena::grow(Provider &provider, uint32_t end, uint32_t budget, const Limits &limit) {
    require(depth <= end && end <= 18, "invalid recursive horizon");
    for (uint32_t g = depth; g < end; ++g)
        require(predict(1ull << g, limit).reason.empty(), "unadmitted recursive cohort");
    provider.grow(rows, depth, end, budget);
    depth = end;
    validate();
}

Json Arena::traverse(uint32_t budget, bool unique, uint32_t unfold_depth, Provider *provider) const {
    require(budget > 0 && budget <= 4000000, "invalid visit budget");
    std::deque<std::pair<Handle, uint32_t>> queue;
    std::vector<bool> seen(rows.size());
    queue.push_back({{0, 0}, 0});
    seen[0] = true;
    uint32_t visits = 0, links = 0, repeated = 0, distinct = 1, evaluated = 0;
    bool stopped = false;
    std::vector<Node> batch;
    if (provider)
        batch.reserve(std::min(budget, Provider::window));
    size_t cursor = 0;
    while (!queue.empty()) {
        // Prefetch only already scheduled visits. The ordered host loop decides
        // exactly where a partial walk ends, even inside a prefetched row.
        if (provider && cursor == batch.size()) {
            batch.resize(std::min<size_t>(queue.size(), Provider::window));
            for (size_t i = 0; i < batch.size(); ++i) {
                batch[i].generation = queue[i].first.slot;
                batch[i].count = queue[i].first.generation;
            }
            provider->gather(batch);
            cursor = 0;
        }
        auto [handle, level] = queue.front();
        queue.pop_front();
        ++visits;
        evaluated = level;
        const auto &node = provider ? batch[cursor++] : at(handle);
        require(node.count <= 3 && node.generation == handle.generation, "invalid recursive row");
        if (!unique && level == unfold_depth)
            continue;
        for (unsigned i = 0; i < node.count; ++i) {
            auto child = node.links[i];
            require(child.slot < rows.size(), "invalid recursive target");
            ++links;
            if (seen[child.slot]) {
                ++repeated;
                if (unique)
                    continue;
            }
            if (visits + queue.size() >= budget) {
                stopped = true;
                break;
            }
            if (!seen[child.slot]) {
                seen[child.slot] = true;
                ++distinct;
            }
            queue.emplace_back(child, level + 1);
        }
        if (stopped)
            break;
    }
    return {{"policy", unique ? "once" : "finite_unfolding"},
            {"visits", visits},
            {"links", links},
            {"unique_discovered", distinct},
            {"repeated_targets", repeated},
            {"evaluated_depth", evaluated},
            {"budget_stop", stopped}};
}

std::string Arena::snapshot() const {
    std::string bytes = "BSRCRS01";
    bytes.reserve(serialized(rows.size(), frontier()));
    auto put = [&](uint32_t v) {
        for (int i = 0; i < 4; ++i)
            bytes.push_back(static_cast<char>((v >> (8 * i)) & 255));
    };
    put(depth);
    put(rows.size());
    for (const auto &node : rows)
        put(node.generation);
    for (const auto &node : rows) {
        put(node.count);
        for (unsigned j = 0; j < node.count; ++j) {
            put(node.links[j].slot);
            put(node.links[j].generation);
        }
    }
    return bytes;
}

Arena Arena::restore(const std::string &bytes, const Limits &limit) {
    require(bytes.starts_with("BSRCRS01") && bytes.size() >= 16, "invalid recursive header");
    size_t offset = 8;
    auto get = [&]() {
        uint32_t v = 0;
        for (int i = 0; i < 4; ++i)
            v |= uint32_t(static_cast<unsigned char>(bytes.at(offset++))) << (8 * i);
        return v;
    };
    auto depth = get(), n = get();
    require(depth <= 18 && n == (2u << depth) + 1 && bytes.size() == serialized(n, 1u << depth),
            "invalid recursive extent");
    require(n <= limit.nodes && (1u << depth) <= limit.frontier &&
                n * sizeof(Node) <= limit.workspace && bytes.size() <= limit.checkpoint,
            "restored state exceeds budget");
    Arena result{std::vector<Node>(n)};
    result.depth = depth;
    // Install every identity before resolving any reference, including forward links.
    for (auto &node : result.rows)
        node.generation = get();
    for (auto &node : result.rows) {
        node.count = get();
        require(node.count <= 3, "invalid recursive degree");
        for (unsigned i = 0; i < node.count; ++i) {
            auto &target = node.links[i];
            target = {get(), get()};
            result.at(target);
        }
    }
    require(offset == bytes.size(), "invalid recursive payload");
    result.validate();
    return result;
}

void Arena::validate() const {
    const auto n = rows.size();
    require(n == (2u << depth) + 1, "invalid recursive row count");
    // Version one has a single deterministic growth law. Reject even in-range
    // changes to membership order or coalescing of structurally identical leaves.
    Arena seed;
    require(rows[0] == seed.rows[0] && rows[1] == seed.rows[1], "invalid seed links");
    for (uint32_t slot = 2; slot < n; ++slot) {
        auto &node = rows[slot];
        uint32_t epoch = std::bit_width(slot - 1) - 1;
        require(node.generation == epoch, "invalid allocation cohort");
        if (epoch == depth)
            require(node.count == 0, "invalid frontier member");
        else
            require(node.count == 3 && node.links[0] == Handle{0, 0} &&
                        node.links[1] == Handle{2 * slot - 1, epoch + 1} &&
                        node.links[2] == Handle{2 * slot, epoch + 1},
                    "invalid ordered membership");
    }
}

Json run(const Json &plan, const fs::path &root, const fs::path &parent, Provider *provider) {
    require(plan.is_object() && plan.size() == 7, "invalid recursive plan");
    Limits limit{number(plan, "node_cap", max_nodes), number(plan, "frontier_cap", max_nodes),
                 number(plan, "workspace_bytes"), number(plan, "checkpoint_bytes")};
    auto horizon = number(plan, "generations", 32), budget = number(plan, "visit_cap", 4000000),
         unfolding = number(plan, "unfold_depth", 64);
    require(budget > 0, "empty traversal budget");
    Arena state;
    Json source = nullptr;
    if (!parent.empty()) {
        auto bytes =
            read(parent / "state.bin", std::min(limit.checkpoint, serialized(524289, 262144)));
        auto manifest = parse_json(read(parent / "report.json"));
        source = digest(bytes);
        require(source == manifest.at("state_sha256"), "invalid parent digest");
        state = Arena::restore(bytes, limit);
    }
    require(state.generation() <= horizon && state.frontier() <= limit.frontier &&
                state.live_bytes() / sizeof(Node) <= limit.nodes &&
                state.live_bytes() <= limit.workspace &&
                serialized(2 * state.frontier() + 1, state.frontier()) <= limit.checkpoint,
            "initial state exceeds budget");
    Json steps = Json::array();
    std::string reason = "horizon";
    auto start = state.generation();
    uint32_t generation = start;
    while (generation < horizon) {
        auto f = predict(1ull << generation, limit);
        steps.push_back({{"nodes", f.nodes},
                         {"frontier", f.frontier},
                         {"workspace_bytes", f.workspace},
                         {"checkpoint_bytes", f.checkpoint},
                         {"admitted", f.reason.empty()}});
        if (!f.reason.empty()) {
            reason = f.reason;
            break;
        }
        ++generation;
    }
    if (root.empty()) {
        uint64_t width = 1ull << generation;
        return {{"generation", generation},
                {"nodes", 2 * width + 1},
                {"stop_reason", reason},
                {"peak_live_bytes", (2 * width + 1) * sizeof(Node)},
                {"checkpoint_bytes", serialized(2 * width + 1, width)},
                {"attempts", steps}};
    }
    if (provider)
        state.grow(*provider, generation, budget, limit);
    else
        while (state.generation() < horizon && state.advance(limit)) {
        }
    require(state.generation() == generation, "recursive forecast mismatch");
    auto bytes = state.snapshot();
    Json report = {{"format", "BSRCRS01"},
                   {"backend", "cpu"},
                   {"membership", "ordered"},
                   {"plan", plan},
                   {"parent_sha256", source},
                   {"state_sha256", digest(bytes)},
                   {"start", start},
                   {"generation", state.generation()},
                   {"frontier", state.frontier()},
                   {"nodes", 2 * state.frontier() + 1},
                   {"peak_live_bytes", state.live_bytes()},
                   {"checkpoint_bytes", bytes.size()},
                   {"stop_reason", reason},
                   {"attempts", steps},
                   {"once", state.traverse(budget, true, 0, provider)},
                   {"unfold", state.traverse(budget, false, unfolding, provider)}};
    if (provider) {
        report["placement"] = provider->placement();
        report["backend"] = report["placement"].at("backend");
    }
    require(fs::create_directory(root), "recursive output exists");
    publish(root / "state.bin", bytes);
    publish(root / "report.json", report.dump(2) + "\n");
    return report;
}
} // namespace biosphere::recursive
