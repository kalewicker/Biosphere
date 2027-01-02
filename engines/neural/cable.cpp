#include "engines/neural/circuit.hpp"
#include <algorithm>
#include <cmath>
#include <map>
#include <numbers>
#include <vector>

namespace biosphere::neural {
namespace {
using Tick = uint64_t;
using Values = std::vector<double>;

void expect(bool ok, const std::string &description) {
    if (!ok)
        throw std::invalid_argument("neuro.cable.v1 expected " + description);
}

void fields(const Json &obj, std::initializer_list<const char *> keys) {
    expect(obj.is_object(), "object");
    for (auto key : keys)
        expect(obj.contains(key), key);
    expect(obj.size() == keys.size(), "no unknown fields");
}

Tick natural(const Json &value, Tick low, Tick high, const char *name) {
    expect(value.is_number_unsigned() && value.get<Tick>() >= low &&
           value.get<Tick>() <= high, name);
    return value.get<Tick>();
}

double quantity(const Json &obj, const char *key, const char *unit) {
    const auto &q = obj.at(key);
    expect(q.is_array() && q.size() == 2 && q[0].is_number() && q[1] == unit &&
           std::abs(q[0].get<double>()) <= 1e9, std::string(key) + " in " + unit);
    return q[0].get<double>();
}

struct Volume {
    size_t parent;
    double half_MOhm, axial, mass, leak, reversal;
};

// Parents precede children. Retain the eliminated diagonal for every interval.
struct Tree {
    std::vector<Volume> nodes;
    Values diagonal, factor;

    void prepare() {
        diagonal.resize(nodes.size());
        factor.resize(nodes.size());
        for (size_t i = 0; i < nodes.size(); ++i) {
            auto &v = nodes[i];
            diagonal[i] = v.mass + v.leak;
            if (i) {
                v.axial = 1000 / (v.half_MOhm + nodes[v.parent].half_MOhm);
                expect(std::isfinite(v.axial) && v.axial > 0, "positive axial conductance");
                diagonal[i] += v.axial;
                diagonal[v.parent] += v.axial;
            }
        }
        for (size_t i = nodes.size(); i-- > 0;) {
            expect(std::isfinite(diagonal[i]) && diagonal[i] > 0, "positive finite pivot");
            if (i) {
                const auto &v = nodes[i];
                factor[i] = v.axial / diagonal[i];
                diagonal[v.parent] -= v.axial * factor[i];
            }
        }
    }

    void solve(Values &rhs) const {
        for (size_t i = nodes.size() - 1; i > 0; --i)
            rhs[nodes[i].parent] += factor[i] * rhs[i];
        rhs[0] /= diagonal[0];
        for (size_t i = 1; i < nodes.size(); ++i)
            rhs[i] = rhs[i] / diagonal[i] + factor[i] * rhs[nodes[i].parent];
    }
};
} // namespace

Json cable(const Json &request, const Json &previous) {
    fields(request, {"kind", "generation", "precision", "voltage_frame", "clock", "segments",
                     "subdivisions", "electrode", "until_us"});
    expect(request.at("precision") == "fp64" &&
           request.at("voltage_frame") == "absolute_inside_minus_outside", "absolute FP64 voltage");
    natural(request.at("generation"), 1, UINT32_MAX, "generation");
    const auto &clock = request.at("clock");
    fields(clock, {"interval_us", "horizon_us"});
    Tick step = natural(clock.at("interval_us"), 1, 1000000, "interval_us");
    Tick horizon = natural(clock.at("horizon_us"), step, 1000000000, "horizon_us");
    Tick until = natural(request.at("until_us"), step, horizon, "until_us");
    expect(horizon % step == 0 && until % step == 0, "aligned horizon and stop");
    size_t parts = natural(request.at("subdivisions"), 1, 255, "subdivisions");
    expect(parts % 2 == 1, "odd subdivisions for center sites");
    Json plan = request;
    plan.erase("until_us");
    auto &segments = plan.at("segments");
    expect(segments.is_array() && !segments.empty() && segments.size() <= 4096 / parts,
           "1 to 4096 control volumes");
    size_t n = segments.size() * parts;
    expect(n * (horizon / step) <= 200000, "bounded trace");
    std::map<Tick, std::vector<Tick>> children;
    std::map<Tick, size_t> index;
    std::vector<Tick> order;
    for (const auto &s : segments)
        fields(s, {"id", "parent", "length", "radius", "resistivity", "capacitance",
                   "leak", "reversal", "initial"});
    std::sort(segments.begin(), segments.end(), [](const Json &a, const Json &b) {
        return a.at("id") < b.at("id");
    });
    for (size_t i = 0; i < segments.size(); ++i) {
        const auto &s = segments[i];
        Tick id = natural(s.at("id"), 1, UINT32_MAX, "segment ID");
        expect(index.emplace(id, i).second, "distinct segment IDs");
        if (s.at("parent").is_null())
            order.push_back(id);
        else
            children[natural(s.at("parent"), 1, UINT32_MAX, "parent ID")].push_back(id);
    }
    expect(order.size() == 1, "one root");
    for (size_t i = 0; i < order.size(); ++i) {
        const auto &next = children[order[i]];
        order.insert(order.end(), next.begin(), next.end());
    }
    expect(order.size() == segments.size(), "connected tree without loops or missing parents");

    Tree tree;
    Values voltage;
    std::map<Tick, size_t> center;
    Json layout = Json::array();
    const double h = double(step) / 1000;
    for (auto id : order) {
        const auto &s = segments[index.at(id)];
        double length = quantity(s, "length", "um"), radius = quantity(s, "radius", "um");
        double rho = quantity(s, "resistivity", "ohm_cm");
        double cap = quantity(s, "capacitance", "pF"), leak = quantity(s, "leak", "nS");
        double reversal = quantity(s, "reversal", "mV"), initial = quantity(s, "initial", "mV");
        expect(length > 0 && radius > 0 && rho > 0 && cap > 0 && leak >= 0,
               "positive geometry, resistivity, capacitance and nonnegative leak");
        double half = 0.005 * rho * length / (std::numbers::pi * radius * radius * parts);
        expect(std::isfinite(half) && half > 0 && cap / parts / h > 0, "representable cylinder");
        size_t parent = s.at("parent").is_null() ? 0 : center.at(s.at("parent").get<Tick>()) + parts / 2;
        center[id] = tree.nodes.size() + parts / 2;
        for (size_t k = 0; k < parts; ++k) {
            tree.nodes.push_back({parent, half, 0, cap / parts / h, leak / parts, reversal});
            voltage.push_back(initial);
            layout.push_back({{"segment", id}, {"fraction", (k + 0.5) / parts},
                              {"parent_index", layout.empty() ? Json(nullptr) : Json(parent)}});
            parent = tree.nodes.size() - 1;
        }
    }
    tree.prepare();
    for (size_t i = 0; i < n; ++i)
        layout[i]["axial_to_parent_nS"] = tree.nodes[i].axial;
    const auto &electrode = request.at("electrode");
    fields(electrode, {"site", "reference", "start_us", "end_us", "current"});
    auto site = [&](const char *key) {
        auto id = natural(electrode.at(key), 1, UINT32_MAX, key);
        expect(center.contains(id), "existing electrode site");
        return center.at(id);
    };
    size_t target = site("site"), reference = site("reference");
    expect(target != reference, "distinct electrode and reference");
    Tick on = natural(electrode.at("start_us"), 0, horizon-step, "start_us");
    Tick off = natural(electrode.at("end_us"), on+step, horizon, "end_us");
    expect(on % step == 0 && off % step == 0, "aligned electrode pulse");
    double current = quantity(electrode, "current", "pA");
    auto fingerprint = digest(plan.dump());
    Tick start = 0;
    if (!previous.is_null()) {
        const auto &saved = previous.at("checkpoint");
        const auto &body = saved.at("body");
        fields(body, {"cable_sha256", "time_us", "voltage_mV"});
        expect(previous.at("kind") == request.at("kind") && saved.at("sha256") == digest(body.dump()),
               "intact cable checkpoint");
        expect(body.at("cable_sha256") == fingerprint, "matching cable and generation");
        start = natural(body.at("time_us"), step, until-step, "earlier checkpoint");
        const auto &values = body.at("voltage_mV");
        expect(start % step == 0 && values.is_array() && values.size() == n, "aligned cable state");
        for (size_t i = 0; i < n; ++i) {
            expect(values[i].is_number() && std::isfinite(values[i].get<double>()), "finite voltage");
            voltage[i] = values[i].get<double>();
        }
    }
    Json frames = Json::array();
    Values next(n), axial(n);
    double peak = 0;
    for (Tick t = start; t < until; t += step) {
        double drive = t >= on && t < off ? current : 0;
        for (size_t i = 0; i < n; ++i) {
            const auto &v = tree.nodes[i];
            next[i] = v.mass * voltage[i] + v.leak * v.reversal;
        }
        next[target] += drive;
        tree.solve(next);
        std::fill(axial.begin(), axial.end(), 0);
        for (size_t i = 1; i < n; ++i) {
            const auto &v = tree.nodes[i];
            double flow = v.axial * (next[v.parent] - next[i]);
            axial[i] += flow;
            axial[v.parent] -= flow;
        }
        for (size_t i = 0; i < n; ++i) {
            const auto &v = tree.nodes[i];
            double capacitive = v.mass * (next[i] - voltage[i]);
            double outward = v.leak * (next[i] - v.reversal);
            double residual = std::abs(capacitive + outward - axial[i] - (i == target ? drive : 0));
            expect(std::isfinite(next[i]) && std::isfinite(residual) &&
                   residual <= 1e-8 + 1e-12 * (std::abs(v.mass * voltage[i]) + std::abs(drive)),
                   "bounded solver residual");
            peak = std::max(peak, residual);
        }
        frames.push_back({{"time_us", t+step}, {"voltage_mV", next}, {"axial_in_pA", axial},
                          {"injected_pA", drive}, {"injected_fC", h * drive},
                          {"electrode_mV", next[target] - next[reference]}});
        voltage.swap(next);
    }
    Json body = {{"cable_sha256", fingerprint}, {"time_us", until}, {"voltage_mV", voltage}};
    return {{"kind", request.at("kind")}, {"plan", plan}, {"start_us", start},
            {"placement", {{"backend", "cpu"}, {"precision", "fp64"}, {"solver", "tree.backward_euler.v1"}}},
            {"layout", layout}, {"max_residual_pA", peak}, {"frames", std::move(frames)},
            {"checkpoint", {{"body", body}, {"sha256", digest(body.dump())}}}};
}
} // namespace biosphere::neural
