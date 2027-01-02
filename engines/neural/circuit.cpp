#include "engines/neural/circuit.hpp"
#include "compute/api/point.hpp"
#include <algorithm>
#include <cmath>
#include <map>
#include <set>
#include <vector>

namespace biosphere::neural {
namespace {
using Tick = uint64_t;
constexpr Tick max_time = 1'000'000'000;
constexpr size_t max_events = 32768;

void check(bool ok, const std::string &path, const std::string &expect) {
    if (!ok)
        throw std::invalid_argument("neuro.circuit.v1 " + path + " expected " + expect);
}

void fields(const Json &value, std::initializer_list<const char *> names, const std::string &path) {
    check(value.is_object(), path, "object");
    for (auto name : names)
        check(value.contains(name), path + "/" + name, "required field");
    check(value.size() == names.size(), path, "no unknown fields");
}

Tick integer(const Json &value, const std::string &path, Tick low, Tick high) {
    check(value.is_number_unsigned() && value.get<Tick>() >= low && value.get<Tick>() <= high,
          path, "integer in [" + std::to_string(low) + "," + std::to_string(high) + "]");
    return value.get<Tick>();
}

double finite(double x, const std::string &path) {
    check(std::isfinite(x), path, "finite value");
    return x;
}

double quantity(Json &obj, const std::string &key, const std::string &path,
                const std::string &unit, const std::string &larger) {
    auto &q = obj.at(key);
    auto where = path + "/" + key;
    check(q.is_array() && q.size() == 2 && q[0].is_number(), where, "[value, unit]");
    check(q[1] == unit || q[1] == larger || (unit == "nS" && q[1] == "µS"),
          where, unit + " or " + larger + ", got " + q[1].dump());
    double x = finite(q[0].get<double>() * (q[1] == unit ? 1.0 : 1000.0), where);
    q = Json::array({x, unit});
    return x;
}

void identity(const Json &obj, const std::string &path) {
    for (auto key : {"id", "generation"})
        integer(obj.at(key), path + "/" + key, 1, UINT32_MAX);
}

double scalar(const Json &value, const std::string &path, double bound = 1e6) {
    check(value.is_number() && std::abs(value.get<double>()) <= bound, path, "bounded scalar");
    return value.get<double>();
}

PlasticMask mask_for(const Json &name) {
    if (name == "open") return PlasticMask::open;
    if (name == "freeze") return PlasticMask::freeze;
    if (name == "block_induction") return PlasticMask::induction;
    if (name == "block_expression") return PlasticMask::expression;
    if (name == "silence") return PlasticMask::transmission;
    throw std::invalid_argument("invalid learning mask");
}

struct Circuit {
    Json plan;
    Tick quantum, step, horizon, until, refractory = 0;
    size_t count;
    double initial, capacitance, leak, reversal, threshold = 0, reset = 0;
    bool spiking;
    std::vector<Pulse> pulses;
    std::vector<Contact> contacts;
    std::vector<Plasticity> rules;
    bool plastic = false;
    std::vector<size_t> observed;

    size_t resolve(const Json &ref, const std::string &path) const {
        check(ref.is_array() && ref.size() == 3, path, "[population, generation, cell]");
        const auto &population = plan.at("population");
        for (size_t k = 0; k < 2; ++k) {
            auto key = k ? "generation" : "id";
            check(ref[k].is_number_unsigned() && ref[k] == population.at(key), path,
                  std::string(key) + " " + population.at(key).dump() + ", got " + ref[k].dump());
        }
        return integer(ref[2], path + "/2", 0, count - 1);
    }

    Tick time(const Json &obj, const std::string &key, const std::string &path,
              Tick low, Tick high, Tick grid) const {
        Tick t = integer(obj.at(key), path + "/" + key, low, high);
        check(t % grid == 0, path + "/" + key, "multiple of " + std::to_string(grid) + " us");
        return t;
    }

    Plasticity compile_rule(const Json &item) const {
        Plasticity rule;
        if (!item.contains("plasticity"))
            return rule;
        const auto &spec = item.at("plasticity");
        const std::string path = "/contacts/plasticity";
        auto type = spec.at("rule");
        if (type == "pair.v1") {
            fields(spec, {"rule", "mask", "weight", "low", "high", "eta", "tau_us"}, path);
            rule.rule = PlasticRule::pair;
        } else if (type == "triplet.v1") {
            fields(spec, {"rule", "mask", "weight", "low", "high", "eta", "tau_us", "slow_us"}, path);
            rule.rule = PlasticRule::triplet;
            rule.slow_tau = time(spec, "slow_us", path, quantum, max_time, quantum);
        } else {
            check(type == "reward.v1", path + "/rule", "pair.v1, triplet.v1 or reward.v1");
            fields(spec, {"rule", "mask", "weight", "low", "high", "eta", "tau_us",
                          "eligibility_us", "initial_eligibility", "rewards"}, path);
            rule.rule = PlasticRule::reward;
            rule.credit_tau = time(spec, "eligibility_us", path, quantum, max_time, quantum);
            rule.initial_credit = scalar(spec.at("initial_eligibility"), path);
            const auto &rewards = spec.at("rewards");
            check(rewards.is_array() && rewards.size() <= 4096, path, "ordered reward list");
            Tick first = 0;
            for (const auto &r : rewards) {
                fields(r, {"time_us", "value"}, path + "/rewards");
                auto t = time(r, "time_us", path, first, horizon - step, step);
                rule.rewards.push_back({uint32_t(t), scalar(r.at("value"), path)});
                first = t + step;
            }
        }
        rule.mask = mask_for(spec.at("mask"));
        rule.tau = time(spec, "tau_us", path, quantum, max_time, quantum);
        rule.weight = scalar(spec.at("weight"), path);
        rule.low = scalar(spec.at("low"), path);
        rule.high = scalar(spec.at("high"), path);
        rule.eta = scalar(spec.at("eta"), path);
        check(rule.low < rule.high && rule.low <= rule.weight && rule.weight <= rule.high &&
              rule.eta >= 0, path, "ordered weight bounds and nonnegative eta");
        if (rule.rule == PlasticRule::triplet)
            check(rule.slow_tau > rule.tau, path, "slow_us greater than tau_us");
        return rule;
    }

    Circuit(const Json &input, bool device) : plan(input) {
        fields(plan, {"kind", "precision", "voltage_frame", "clock", "population",
                      "pulses", "contacts", "observer", "until_us"}, "");
        auto precision = device ? "fp32" : "fp64";
        check(plan.at("precision") == precision, "/precision", precision);
        check(plan.at("voltage_frame") == "absolute_inside_minus_outside",
              "/voltage_frame", "absolute_inside_minus_outside");
        auto &clock = plan.at("clock");
        fields(clock, {"quantum_us", "interval_us", "horizon_us"}, "/clock");
        quantum = integer(clock.at("quantum_us"), "/clock/quantum_us", 1, max_time);
        step = time(clock, "interval_us", "/clock", quantum, max_time, quantum);
        horizon = time(clock, "horizon_us", "/clock", step, max_time, step);
        until = time(plan, "until_us", "", 0, horizon, step);
        plan.erase("until_us");

        auto &pop = plan.at("population");
        spiking = pop.at("model") == "lif.linear.v1";
        if (spiking)
            fields(pop, {"id", "generation", "count", "model", "initial", "capacitance",
                         "leak", "reversal", "threshold", "reset", "refractory_us", "spike_bin"},
                   "/population");
        else {
            check(pop.at("model") == "passive.rc.v1", "/population/model", "passive.rc.v1 or lif.linear.v1");
            fields(pop, {"id", "generation", "count", "model", "initial", "capacitance",
                         "leak", "reversal"}, "/population");
        }
        identity(pop, "/population");
        count = integer(pop.at("count"), "/population/count", 1, 65536);
        initial = quantity(pop, "initial", "/population", "mV", "V");
        reversal = quantity(pop, "reversal", "/population", "mV", "V");
        capacitance = quantity(pop, "capacitance", "/population", "pF", "nF");
        leak = quantity(pop, "leak", "/population", "nS", "uS");
        check(capacitance > 0, "/population/capacitance", "positive pF");
        check(leak >= 0, "/population/leak", "nonnegative nS");
        if (spiking) {
            threshold = quantity(pop, "threshold", "/population", "mV", "V");
            reset = quantity(pop, "reset", "/population", "mV", "V");
            check(initial < threshold && reset < threshold, "/population", "initial and reset below threshold");
            check(pop.at("spike_bin") == "ceiling", "/population/spike_bin", "ceiling");
            refractory = time(pop, "refractory_us", "/population", step, max_time, step);
        }

        for (auto key : {"pulses", "contacts"}) {
            auto &items = plan.at(key);
            std::string base = std::string("/") + key;
            check(items.is_array() && items.size() <= 4096, base, "array of at most 4096 entries");
            std::set<Tick> ids;
            for (size_t i = 0; i < items.size(); ++i) {
                auto path = base + "/" + std::to_string(i);
                auto &item = items[i];
                identity(item, path);
                check(ids.insert(item.at("id").get<Tick>()).second, path, "unique scoped id");
                if (base == "/pulses") {
                    fields(item, {"id", "generation", "target", "start_us", "end_us", "current"}, path);
                    Tick a = time(item, "start_us", path, 0, horizon - quantum, quantum);
                    time(item, "end_us", path, a + quantum, horizon, quantum);
                    resolve(item.at("target"), path + "/target");
                    quantity(item, "current", path, "pA", "nA");
                } else {
                    auto contact = item;
                    if (contact.erase("plasticity"))
                        plastic = true;
                    fields(contact, {"id", "generation", "from", "to", "model", "delay_us",
                                  "tau_us", "amplitude"}, path);
                    check(spiking && item.at("model") == "exp.current.v1", path, "LIF exponential current");
                    resolve(item.at("from"), path + "/from");
                    resolve(item.at("to"), path + "/to");
                    time(item, "delay_us", path, step, max_time, step);
                    time(item, "tau_us", path, quantum, max_time, quantum);
                    quantity(item, "amplitude", path, "pA", "nA");
                }
            }
            std::sort(items.begin(), items.end(), [](const Json &a, const Json &b) {
                return a.at("id") < b.at("id");
            });
        }
        for (auto &p : plan.at("pulses"))
            pulses.push_back({resolve(p.at("target"), "/target"), p.at("start_us").get<Tick>(),
                              p.at("end_us").get<Tick>(), p.at("current")[0].get<double>()});
        for (auto &c : plan.at("contacts"))
            contacts.push_back({resolve(c.at("from"), "/from"), resolve(c.at("to"), "/to"),
                                c.at("delay_us").get<Tick>(), c.at("tau_us").get<Tick>(),
                                c.at("amplitude")[0].get<double>()});
        if (plastic) {
            size_t count_rewards = 0;
            for (auto &item : plan.at("contacts")) {
                rules.push_back(compile_rule(item));
                count_rewards += rules.back().rewards.size();
                check(count_rewards <= 65536, "/contacts", "at most 65536 rewards");
            }
        }
        auto &obs = plan.at("observer");
        fields(obs, {"id", "generation", "cells"}, "/observer");
        identity(obs, "/observer");
        auto &cells = obs.at("cells");
        check(cells.is_array() && cells.size() <= count, "/observer/cells", "cell list");
        std::set<size_t> seen;
        for (auto &ref : cells) {
            auto cell = resolve(ref, "/observer/cells");
            check(seen.insert(cell).second, "/observer/cells", "distinct cells");
            observed.push_back(cell);
        }
        Tick work = count + pulses.size() + contacts.size();
        check((horizon / step + 2 * pulses.size()) * work <= 16'000'000,
              "/clock", "at most 16 million cell and mechanism visits");
        check((horizon / step) * (1 + observed.size()) <= 200000, "/observer", "bounded trace");
    }
};

struct State {
    Tick now = 0;
    std::vector<double> voltage, currents;
    std::vector<Tick> held_until;
    // At most one emission per contact per bin. Dense indices are canonical ID order.
    std::set<std::pair<Tick, size_t>> pending;
    std::string fingerprint;
    Json journal = Json::array();
    std::vector<PlasticState> learning;
    std::vector<Plasticity> rules;
    size_t retired;


    void branch(const Circuit &c, const Json &command, bool restore) {
        const auto &action = command.at("action");
        auto t = c.time(command, "boundary_us", "/branch", 0, now, c.step);
        check((restore || t == now) && journal.empty(), "/branch", "one command at resume boundary");
        if (action == "retire_contact") {
            if (restore)
                fields(command, {"boundary_us", "action", "contact", "generation", "cancelled_us"}, "/branch");
            else
                fields(command, {"boundary_us", "action", "contact", "generation"}, "/branch");
            retired = contact_index(c, command);
            Json entry = command;
            if (restore) {
                const auto &times = command.at("cancelled_us");
                check(times.is_array() && times.size() <= max_events && currents[retired] == 0,
                      "/branch", "retired contact with no residual current");
                auto delay = c.contacts[retired].delay;
                Tick first = std::max(t, delay + c.step);
                for (const auto &value : times) {
                    auto due = integer(value, "/cancelled_us", first, t + delay);
                    check(due % c.step == 0, "/cancelled_us", "aligned arrival");
                    first = due + c.step;
                }
            } else {
                entry["cancelled_us"] = Json::array();
                currents[retired] = 0;
            }
            for (auto it = pending.begin(); it != pending.end();) {
                if (it->second != retired) {
                    ++it;
                    continue;
                }
                check(!restore, "/pending", "no stale delivery to retired contact");
                entry["cancelled_us"].push_back(it->first);
                it = pending.erase(it);
            }
            journal.push_back(entry);
            return;
        }
        if (action == "set_mask") {
            fields(command, {"boundary_us", "action", "contact", "generation", "mask"}, "/branch");
            auto index = contact_index(c, command);
            check(c.plastic && rules[index].rule != PlasticRule::fixed, "/branch", "plastic contact");
            rules[index].mask = mask_for(command.at("mask"));
            journal.push_back(command);
            return;
        }
        fields(command, {"boundary_us", "action", "contact", "generation", "arrival_us"}, "/branch");
        auto arrival = c.time(command, "arrival_us", "/branch", t, c.horizon - c.step, c.step);
        auto i = contact_index(c, command);
        auto delay = c.contacts[i].delay;
        check(arrival >= delay + c.step && arrival <= t + delay &&
              (arrival < now || pending.contains({arrival, i})), "/branch", "pending event at boundary");
        check(command.at("action") == "sham" || command.at("action") == "suppress_delivery",
              "/branch/action", "sham or suppress_delivery");
        journal.push_back(command);
    }

    State(const Circuit &c, const Json &previous)
        : voltage(c.count, c.initial), currents(c.contacts.size()), held_until(c.count),
          rules(c.rules), retired(c.contacts.size()) {
        for (const auto &rule : rules)
            learning.push_back({rule.weight, 0, 0, 0, rule.initial_credit, 0});
        auto dynamics = c.plan;
        dynamics.erase("observer");
        // Both providers exchange canonical FP64 state. Preserve v1 CPU fingerprints.
        dynamics["precision"] = "fp64";
        fingerprint = digest(dynamics.dump());
        if (previous.is_null())
            return;
        auto &checkpoint = previous.at("checkpoint");
        auto &body = checkpoint.at("body");
        check(checkpoint.at("sha256") == digest(body.dump()), "/checkpoint", "intact digest");
        if (c.plastic) {
            fields(body, {"schema", "circuit_sha256", "time_us", "voltage_mV", "held_until_us",
                          "current_pA", "pending", "journal", "learning"}, "/checkpoint");
        } else {
            fields(body, {"schema", "circuit_sha256", "time_us", "voltage_mV", "held_until_us",
                          "current_pA", "pending", "journal"}, "/checkpoint");
        }
        check(body.at("schema") == (c.plastic ? "point.plastic.v1" : "point.state.v1") &&
              body.at("circuit_sha256") == fingerprint, "/checkpoint", "matching circuit and generation");
        now = c.time(body, "time_us", "/checkpoint", 0, c.until, c.step);
        if (c.plastic) {
            const auto &rows = body.at("learning");
            check(rows.is_array() && rows.size() == rules.size(), "/learning", "one state per contact");
            for (size_t i = 0; i < rules.size(); ++i) {
                const auto &row = rows.at(i);
                if (rules[i].rule == PlasticRule::fixed) {
                    check(row.is_null(), "/learning", "null for fixed contact");
                    continue;
                }
                fields(row, {"contact", "generation", "weight", "pre", "post", "slow",
                             "eligibility", "clips"}, "/learning");
                check(contact_index(c, row) == i, "/learning", "ordered contact identity");
                auto &x = learning[i];
                x.weight = scalar(row.at("weight"), "/weight");
                x.pre = scalar(row.at("pre"), "/pre");
                x.post = scalar(row.at("post"), "/post");
                x.slow = scalar(row.at("slow"), "/slow");
                x.credit = scalar(row.at("eligibility"), "/eligibility", 1e12);
                x.clips = integer(row.at("clips"), "/clips", 0, now / c.step);
                check(x.weight >= rules[i].low && x.weight <= rules[i].high &&
                      x.pre >= 0 && x.post >= 0 && x.slow >= 0 &&
                      (rules[i].rule == PlasticRule::triplet || x.slow == 0) &&
                      (rules[i].rule == PlasticRule::reward || x.credit == 0),
                      "/learning", "valid bounded rule state");
            }
        }
        auto restore = [&](const char *key, auto &values) {
            const auto &array = body.at(key);
            check(array.is_array() && array.size() == values.size(), key, "matching array size");
            for (size_t i = 0; i < values.size(); ++i) {
                check(array[i].is_number(), key, "numeric state");
                values[i] = finite(array[i].get<double>(), key);
            }
        };
        restore("voltage_mV", voltage);
        restore("current_pA", currents);
        const auto &holds = body.at("held_until_us");
        check(holds.is_array() && holds.size() == c.count, "/checkpoint", "hold per cell");
        for (size_t i = 0; i < c.count; ++i) {
            auto t = integer(holds[i], "/held_until_us", 0, now + c.refractory);
            check(!c.spiking || voltage[i] < c.threshold, "/voltage_mV", "subthreshold state");
            check(!t || (c.spiking && t % c.step == 0 && t >= c.step + c.refractory &&
                         t > now && voltage[i] == c.reset), "/held_until_us", "active reset hold");
            held_until[i] = t;
        }
        auto &events = body.at("pending");
        check(events.is_array() && events.size() <= max_events, "/pending", "bounded event list");
        for (auto &e : events) {
            fields(e, {"arrival_us", "contact", "generation"}, "/pending");
            auto t = c.time(e, "arrival_us", "/pending", now, max_time * 2, c.step);
            auto i = contact_index(c, e);
            auto delay = c.contacts[i].delay;
            check(t >= delay + c.step && t <= now + delay && pending.emplace(t, i).second,
                  "/pending", "unique event from a committed emission");
        }
        check(body.at("journal").is_array(), "/journal", "command array");
        for (auto &command : body.at("journal"))
            branch(c, command, true);
    }

    size_t contact_index(const Circuit &c, const Json &e) const {
        auto id = integer(e.at("contact"), "/pending/contact", 1, UINT32_MAX);
        auto generation = integer(e.at("generation"), "/pending/generation", 1, UINT32_MAX);
        const auto &links = c.plan.at("contacts");
        auto it = std::lower_bound(links.begin(), links.end(), id,
                                   [](const Json &a, Tick key) { return a.at("id") < key; });
        check(it != links.end() && it->at("id") == id && it->at("generation") == generation,
              "/pending", "current contact generation");
        return it - links.begin();
    }

    Json event(const Circuit &c, Tick t, size_t i) const {
        auto &link = c.plan.at("contacts")[i];
        return {{"arrival_us", t}, {"contact", link.at("id")}, {"generation", link.at("generation")}};
    }

    Json snapshot(const Circuit &c) const {
        Json events = Json::array();
        for (auto [t, i] : pending)
            events.push_back(event(c, t, i));
        Json body = {{"schema", "point.state.v1"}, {"circuit_sha256", fingerprint},
                     {"time_us", now}, {"voltage_mV", voltage}, {"held_until_us", held_until},
                     {"current_pA", currents}, {"pending", std::move(events)}, {"journal", journal}};
        if (c.plastic) {
            body["schema"] = "point.plastic.v1";
            body["learning"] = Json::array();
            for (size_t i = 0; i < rules.size(); ++i) {
                if (rules[i].rule == PlasticRule::fixed) {
                    body["learning"].push_back(nullptr);
                    continue;
                }
                const auto &x = learning[i];
                const auto &e = c.plan.at("contacts")[i];
                body["learning"].push_back({{"contact", e.at("id")}, {"generation", e.at("generation")},
                    {"weight", x.weight}, {"pre", x.pre}, {"post", x.post}, {"slow", x.slow},
                    {"eligibility", x.credit}, {"clips", x.clips}});
            }
        }
        return {{"sha256", digest(body.dump())}, {"body", std::move(body)}};
    }
};

// Entry traces are already decayed to t. Delivery uses the old weight.
// A post stamped t belongs to the previous committed interval.
void learn(const Plasticity &rule, PlasticState &x, bool pre, bool post, Tick t, Tick step) {
    if (rule.rule == PlasticRule::fixed || rule.mask == PlasticMask::freeze)
        return;
    if (rule.mask == PlasticMask::induction)
        pre = post = false;
    double pair = (post ? x.pre * (1 + x.slow) : 0) - (pre ? x.post : 0);
    double update = pair;
    if (rule.rule == PlasticRule::reward) {
        x.credit += pair;
        auto at = std::lower_bound(rule.rewards.begin(), rule.rewards.end(), t,
                                   [](const Reward &r, Tick time) { return r.time < time; });
        update = at != rule.rewards.end() && at->time == t ? at->value * x.credit : 0;
        x.credit *= std::exp(-double(step) / rule.credit_tau);
    }
    if (rule.mask != PlasticMask::expression) {
        double proposed = finite(x.weight + rule.eta * update, "plastic weight");
        x.weight = std::clamp(proposed, rule.low, rule.high);
        x.clips += proposed != x.weight;
    }
    const double decay = std::exp(-double(step) / rule.tau);
    x.pre = (x.pre + pre) * decay;
    x.post = (x.post + post) * decay;
    if (rule.rule == PlasticRule::triplet)
        x.slow = (x.slow + post) * std::exp(-double(step) / rule.slow_tau);
}

// Constant drive over this segment. expm1 avoids cancellation near zero leak.
// Crossing is computed before rounding to the enclosing committed boundary.
double integrate(const Circuit &c, double &v, double input, double ms) {
    double drive = finite(input + c.leak * (c.reversal - v), "net current");
    double dt = finite(ms / c.capacitance, "interval/capacitance");
    double x = finite(dt * c.leak, "leak exponent");
    if (c.spiking && drive > 0 && input > c.leak * (c.threshold - c.reversal)) {
        double distance = c.threshold - v;
        double fraction = c.leak * distance / drive;
        double crossing = c.leak == 0 || fraction == 0
                              ? distance / drive * c.capacitance
                              : -std::log1p(-fraction) * c.capacitance / c.leak;
        if (crossing <= ms) {
            v = c.reset;
            return crossing;
        }
    }
    v = finite(v + drive * (x == 0 ? dt : -std::expm1(-x) / c.leak), "voltage");
    // The asymptote can round to threshold without a finite crossing.
    if (c.spiking && v >= c.threshold)
        v = std::nextafter(c.threshold, -INFINITY);
    return -1;
}
} // namespace

Json circuit(const Json &request, const Json &previous, PointProvider *provider) {
    Json source = request;
    source.erase("branch");
    const bool batched = source.erase("metal_batch") != 0;
    if (batched)
        check(provider != nullptr, "/metal_batch", "explicit Metal placement");
    Circuit c(source, provider != nullptr);
    State s(c, previous);
    if (request.contains("branch")) {
        check(!previous.is_null(), "/branch", "previous checkpoint");
        s.branch(c, request.at("branch"), false);
    }
    Json dropped = Json::array();
    Json frames = Json::array(), emissions = Json::array(), arrivals = Json::array();
    auto start = s.now;
    PointParameters params{c.leak, c.reversal, c.capacitance, c.threshold, c.reset, c.spiking};
    check(!provider || s.now < c.until, "/until_us", "nonempty device interval");
    Json placement;
    auto finish = [&]() -> Json {
        if (provider && c.plastic && !batched)
            placement["host_operations"].push_back("plasticity");
        return {{"kind", request.at("kind")}, {"placement", std::move(placement)},
                {"plan", c.plan}, {"start_us", start}, {"phase", "post_commit"},
                {"frames", std::move(frames)}, {"emissions", std::move(emissions)},
                {"arrivals", std::move(arrivals)}, {"dropped", std::move(dropped)},
                {"checkpoint", s.snapshot(c)}};
    };
    if (batched) {
        const auto &options = request.at("metal_batch");
        fields(options, {"ticks", "storage"}, "/metal_batch");
        auto chunk = integer(options.at("ticks"), "/metal_batch/ticks", 1, 256);
        auto &mode = options.at("storage");
        check(mode == "shared" || mode == "private", "/metal_batch/storage", "shared or private");
        size_t mask = c.contacts.size();
        Tick arrival = 0;
        if (!s.journal.empty() && s.journal.front().at("action") == "suppress_delivery") {
            mask = s.contact_index(c, s.journal.front());
            arrival = s.journal.front().at("arrival_us").get<Tick>();
        }
        PointBatch state{params, uint32_t(c.step), uint32_t(start), uint32_t(c.until),
                         uint32_t(c.refractory), uint32_t(chunk), mode == "private",
                         c.pulses, c.contacts, c.observed, s.voltage, s.currents,
                         s.held_until, s.pending, mask, arrival, s.retired, s.rules, s.learning};
        auto result = provider->batch(state);
        placement = std::move(result.placement);
        for (const auto &event : result.events) {
            auto i = event.index;
            auto t = event.time_us;
            if (event.crossing_offset_us >= 0) {
                check(i < c.count && t > start && t <= c.until && event.crossing_offset_us <= c.step,
                      "/emissions", "valid batched emission");
                emissions.push_back({{"cell", i}, {"crossing_us", t - c.step + event.crossing_offset_us},
                                     {"emission_us", t}});
            } else {
                check(i < c.contacts.size() && t >= start && t < c.until,
                      "/arrivals", "valid batched arrival");
                auto record = s.event(c, t, i);
                if (i == mask && t == arrival) {
                    record["reason"] = "suppress_delivery";
                    dropped.push_back(record);
                } else {
                    arrivals.push_back(record);
                }
            }
        }
        size_t cursor = 0;
        for (Tick t = start + c.step; t <= c.until && !c.observed.empty(); t += c.step) {
            Json v = Json::array(), q = Json::array();
            for (size_t j = 0; j < c.observed.size(); ++j) {
                const auto &sample = result.samples.at(cursor++);
                v.push_back(finite(sample.voltage, "voltage"));
                q.push_back(finite(sample.charge, "charge"));
            }
            frames.push_back({{"time_us", t}, {"voltage_mV", std::move(v)}, {"injected_fC", std::move(q)}});
        }
        check(cursor == result.samples.size(), "/frames", "complete batched trace");
        s.now = c.until;
        return finish();
    }
    std::vector<std::vector<size_t>> stimuli(c.count), incoming(c.count);
    for (size_t i = 0; i < c.pulses.size(); ++i)
        stimuli[c.pulses[i].cell].push_back(i);
    for (size_t i = 0; i < c.contacts.size(); ++i)
        incoming[c.contacts[i].target].push_back(i);
    std::vector<double> charge(c.count);
    std::vector<bool> fired(c.count), delivered(s.rules.size());
    std::vector<Segment> segments;
    std::vector<uint32_t> offsets(c.count + 1);
    std::vector<double> crossing(c.count);
    for (; s.now < c.until; s.now += c.step) {
        const Tick end = s.now + c.step;
        std::fill(delivered.begin(), delivered.end(), false);
        while (!s.pending.empty() && s.pending.begin()->first == s.now) {
            size_t i = s.pending.begin()->second;
            s.pending.erase(s.pending.begin());
            if (!s.journal.empty()) {
                auto &command = s.journal.front();
                if (command.at("action") == "suppress_delivery" && command.at("arrival_us") == s.now &&
                    command.at("contact") == c.plan.at("contacts")[i].at("id")) {
                    auto drop = s.event(c, s.now, i);
                    drop["reason"] = "suppress_delivery";
                    dropped.push_back(drop);
                    continue;
                }
            }
            double gain = 1;
            if (c.plastic) {
                delivered[i] = true;
                gain = s.rules[i].mask == PlasticMask::transmission ? 0 : s.learning[i].weight;
            }
            s.currents[i] = finite(s.currents[i] + c.contacts[i].amplitude * gain, "release");
            arrivals.push_back(s.event(c, s.now, i));
        }
        for (size_t i = 0; i < s.rules.size(); ++i) {
            if (i == s.retired)
                continue;
            bool post = s.now > 0 && s.held_until[c.contacts[i].target] == s.now + c.refractory;
            learn(s.rules[i], s.learning[i], delivered[i], post, s.now, c.step);
        }
        std::fill(fired.begin(), fired.end(), false);
        std::fill(charge.begin(), charge.end(), 0);
        // Only split a cell at its own pulse edges. Unrelated discontinuities
        // must not change the numerical integration of a decaying contact.
        auto emit = [&](size_t i, double offset_us) {
            check(emissions.size() < max_events, "emissions", "event capacity");
            fired[i] = true;
            s.held_until[i] = end + c.refractory;
            emissions.push_back({{"cell", i}, {"crossing_us", s.now + offset_us},
                                 {"emission_us", end}});
        };
        segments.clear();
        std::vector<Tick> cuts;
        for (size_t i = 0; i < c.count; ++i) {
            cuts.clear();
            cuts.push_back(end);
            for (auto j : stimuli[i]) {
                const auto &p = c.pulses[j];
                for (Tick t : {p.start, p.end})
                    if (s.now < t && t < end)
                        cuts.push_back(t);
            }
            std::sort(cuts.begin(), cuts.end());
            Tick a = s.now;
            for (Tick b : cuts) {
                if (a == b)
                    continue;
                double input = 0;
                double ms = (b - a) / 1000.0;
                for (auto j : stimuli[i]) {
                    auto &p = c.pulses[j];
                    if (p.start <= a && a < p.end)
                        input += p.current;
                }
                for (auto j : incoming[i]) {
                    double x = double(b - a) / c.contacts[j].tau;
                    // Exact exponential charge, held as its mean for the membrane solve.
                    input += s.currents[j] * (-std::expm1(-x) / x);
                    s.currents[j] *= std::exp(-x);
                }
                charge[i] = finite(charge[i] + ms * input, "injected charge");
                if (s.held_until[i] <= a) {
                    if (provider) {
                        segments.push_back({input, uint32_t(a - s.now), uint32_t(b - a)});
                    } else {
                        auto offset = integrate(c, s.voltage[i], input, ms);
                        if (offset >= 0)
                            emit(i, double(a - s.now) + 1000 * offset);
                    }
                }
                a = b;
            }
            offsets[i + 1] = uint32_t(segments.size());
        }
        if (provider) {
            provider->advance(params, offsets, segments, s.voltage, crossing);
            for (size_t i = 0; i < c.count; ++i) {
                check(!c.spiking || s.voltage[i] < c.threshold, "/voltage", "subthreshold output");
                if (crossing[i] != -1) {
                    check(c.spiking && crossing[i] >= 0 && crossing[i] <= c.step &&
                          s.held_until[i] <= s.now, "/crossing", "valid device spike");
                    emit(i, crossing[i]);
                }
            }
        }
        for (size_t i = 0; i < c.contacts.size(); ++i) {
            auto &link = c.contacts[i];
            if (i != s.retired && fired[link.source]) {
                check(s.pending.size() + arrivals.size() < max_events, "pending", "event capacity");
                s.pending.emplace(end + link.delay, i);
            }
        }
        Json v = Json::array(), q = Json::array();
        for (auto i : c.observed) {
            v.push_back(s.voltage[i]);
            q.push_back(charge[i]);
        }
        for (auto &t : s.held_until)
            if (t <= end)
                t = 0;
        if (!c.observed.empty())
            frames.push_back({{"time_us", end}, {"voltage_mV", std::move(v)},
                              {"injected_fC", std::move(q)}});
    }
    placement = provider ? provider->placement() : Json{{"backend", "cpu"}, {"role", "reference"}};
    return finish();
}
} // namespace biosphere::neural
