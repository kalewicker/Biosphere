#pragma once
#include "graph.hpp"
#include "engines/neural/circuit.hpp"
#include "engines/neural/sparse.hpp"
#include "engines/particle/system.hpp"
#include "engines/vm/machine.hpp"

namespace biosphere::substrate {
inline void require(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid substrate request or checkpoint");
}
inline uint32_t number(const Json &n, uint32_t maximum = UINT32_MAX) {
    require(n.is_number_unsigned() && n.get<uint64_t>() <= maximum);
    return n.get<uint32_t>();
}
inline vm::Tape tape(const Json &values, size_t cap) {
    require(values.is_array() && values.size() <= cap);
    vm::Tape t;
    for (auto &n : values)
        t.push_back(number(n, 255));
    return t;
}
inline vm::Machine start(const Json &initial) {
    using namespace vm;
    const auto &code = initial.at("code");
    require(initial.size() == 4 && code.is_array() && code.size() <= 256);
    Program program;
    for (auto &inst : code) {
        require(inst.size() == 2);
        program.push_back(
            {Op(number(inst.at("op"), unsigned(Op::send))), Byte(number(inst.at("operand"), 255))});
    }
    return Machine(initial.at("id"), std::move(program), tape(initial.at("tape"), 256),
                   number(initial.at("budget")));
}
struct Instance {
    vm::Machine machine;
    uint32_t quantum;
    vm::Status status = vm::Status::ready;
};
inline Instance prepare_machine(const Json &request, const Json &previous) {
    using namespace vm;
    require(request.at("kind") == "vm" && request.size() == 3 + size_t(previous.is_null()) &&
            request.contains("initial") == previous.is_null());
    if (!previous.is_null())
        require(previous.at("kind") == "vm");
    auto m = previous.is_null() ? start(request.at("initial"))
                                : Machine::restore(previous.at("checkpoint").dump());
    for (auto value : tape(request.at("inbox"), 64))
        m.deliver(value);
    auto quantum = number(request.at("quantum"), 65536);
    require(quantum > 0);
    return {std::move(m), quantum};
}
inline Json finish_machine(Instance &instance) {
    using namespace vm;
    auto &m = instance.machine;
    auto status = instance.status;
    static constexpr const char *names[] = {"ready",  "quota",      "waiting",    "output",
                                            "halted", "tape_fault", "copy_fault", "exhausted"};
    Json result = {{"kind", "vm"}, {"status", names[unsigned(status)]}};
    if (status == Status::output) {
        auto r = m.take();
        if (r.op == Op::commit) {
            Machine child(r.event, m.program(), std::move(r.content), m.budget());
            result["child"] = {{"kind", "vm"}, {"checkpoint", parse_json(child.snapshot())}};
        } else
            result["message"] = {
                {"event", r.event}, {"channel", r.channel}, {"value", r.content.at(0)}};
    }
    result["checkpoint"] = parse_json(m.snapshot());
    return result;
}
using Interpreter = Json (*)(std::vector<Instance> &);
inline Json machines(const Json &request, const Json &previous, Interpreter dispatch = nullptr) {
    std::vector<Instance> instances;
    bool batch = request.at("kind") == "vm-batch";
    if (batch) {
        const auto &lanes = request.at("instances");
        require(request.size() == 2 && lanes.is_object() && !lanes.empty() && lanes.size() <= 256);
        if (!previous.is_null())
            require(previous.at("kind") == "vm-batch" && previous.at("instances").is_object() &&
                    previous.at("instances").size() == lanes.size());
        for (auto &[id, lane] : lanes.items()) {
            require(previous.is_null() || previous.at("instances").at(id).is_object());
            instances.push_back(prepare_machine(lane, previous.is_null()
                ? Json{} : previous.at("instances").at(id)));
            require(instances.back().machine.id() == id);
        }
    } else
        instances.push_back(prepare_machine(request, previous));
    Json placement;
    if (dispatch)
        placement = dispatch(instances);
    else
        for (auto &lane : instances)
            lane.status = lane.machine.execute(lane.quantum);
    Json result;
    if (batch) {
        result["kind"] = "vm-batch";
        for (auto &lane : instances)
            result["instances"][lane.machine.id()] = finish_machine(lane);
    } else
        result = finish_machine(instances.front());
    if (dispatch)
        result["placement"] = std::move(placement);
    return result;
}
inline auto topology(const Json &initial) {
    const auto &units = initial.at("units"), &edges = initial.at("edges");
    require(units.is_array() && units.size() <= 4096 && edges.is_array() && edges.size() <= 65536);
    for (auto &u : units) {
        number(u.at("id"));
        number(u.at("activation"), 1);
    }
    for (auto &e : edges)
        for (auto name : {"id", "from", "to", "delay"})
            number(e.at(name));
    auto nodes = units.get<std::vector<neural::Unit>>();
    auto links = edges.get<std::vector<neural::Edge>>();
    require(Json(nodes) == units && Json(links) == edges);
    return std::pair{std::move(nodes), std::move(links)};
}
inline neural::Network create(const Json &initial) {
    require(initial.size() == 3);
    auto [nodes, links] = topology(initial);
    auto rule = initial.at("rule").get<neural::Rule>();
    require(Json(rule) == initial.at("rule"));
    return neural::Network(std::move(nodes), std::move(links), rule);
}
inline Json neural_steps(const Json &request, const Json &previous,
                         neural::Provider *provider = nullptr) {
    require(request.size() == 2 + size_t(previous.is_null()) + size_t(request.contains("edit")));
    auto restore = [&]() {
        auto checkpoint = previous.at("checkpoint");
        if (provider) {
            auto &body = checkpoint.at("body");
            require(body.at("profile") == provider->profile() &&
                    checkpoint.at("sha256") == digest(body.dump()));
            body.erase("profile");
            checkpoint["sha256"] = digest(body.dump());
        }
        return neural::Network::restore(checkpoint.dump());
    };
    auto net = previous.is_null() ? create(request.at("initial")) : restore();
    uint64_t dropped = 0;
    if (request.contains("edit")) {
        auto &edit = request.at("edit");
        require(!previous.is_null() && edit.size() == 4);
        auto [units, links] = topology(edit);
        auto ids = [&](const char *key, size_t cap) {
            auto &values = edit.at(key);
            require(values.is_array() && values.size() <= cap);
            std::vector<uint32_t> result;
            for (auto &id : values)
                result.push_back(number(id));
            return result;
        };
        dropped = net.develop({ids("remove_units", 4096), ids("remove_edges", 65536),
                               std::move(units), std::move(links)});
    }
    const auto &steps = request.at("steps");
    require(steps.is_array() && !steps.empty() && steps.size() <= 256);
    Json outputs = Json::array();
    for (const auto &step : steps) {
        const auto &inputs = step.at("input");
        require(step.size() == 1 + size_t(step.contains("modulation")) && inputs.is_array());
        std::vector<double> modulation;
        if (step.contains("modulation")) {
            modulation = step.at("modulation").get<std::vector<double>>();
            require(modulation.size() == net.units().size());
        }
        auto input = inputs.get<std::vector<double>>();
        if (provider)
            provider->step(net, input, modulation);
        else
            net.step(input, modulation);
        Json output = Json::array();
        for (auto &unit : net.units())
            output.push_back(unit.activity);
        outputs.push_back(output);
    }
    auto checkpoint = parse_json(net.snapshot());
    if (provider) {
        checkpoint["body"]["profile"] = provider->profile();
        checkpoint["sha256"] = digest(checkpoint["body"].dump());
    }
    return {{"cancelled", dropped}, {"activity", outputs}, {"checkpoint", std::move(checkpoint)}};
}
inline particle::Vec point(const Json &v) {
    require(v.is_array() && v.size() == 2 && v[0].is_number() && v[1].is_number());
    return {v[0], v[1]};
}

inline Json particles(const Json &request, const Json &previous,
                      particle::ForceProvider *provider = nullptr, std::string backend = {}) {
    const auto schema = provider ? "particles.force32." + backend + ".v1" : "particles.v1";
    using namespace particle;
    require(request.size() == 2 + size_t(previous.is_null()));
    const unsigned steps = number(request.at("steps"), 256);
    require(steps > 0);
    unsigned tick = 0;
    Json world;
    if (previous.is_null())
        world = request.at("initial");
    else {
        const auto &checkpoint = previous.at("checkpoint");
        const auto &body = checkpoint.at("body");
        require(checkpoint.size() == 2 && checkpoint.at("sha256") == digest(body.dump()) &&
                body.size() == 3 && body.at("schema") == schema);
        tick = number(body.at("tick"), UINT32_MAX - steps);
        world = body.at("world");
    }
    auto &bodies = world.at("bodies");
    const auto &bonds = world.at("bonds");
    require(world.size() == 7 && bodies.is_array() && !bodies.empty() && bodies.size() <= 1024 &&
            bonds.is_array() && bonds.size() <= 4096 && world.at("periodic").is_boolean() &&
            world.at("cutoff").is_number() && world.at("dt").is_number());
    const Parameters params{point(world.at("extent")), world.at("cutoff"), world.at("dt"),
                            world.at("periodic"), number(world.at("pair_cap"), 65536)};
    State state;
    for (const auto &b : bodies) {
        require(b.size() == 6 && b.at("id").is_number_unsigned() && b.at("mass").is_number() &&
                b.at("radius").is_number() && b.at("stiffness").is_number());
        state.ids.push_back(b.at("id"));
        state.position.push_back(point(b.at("position")));
        state.velocity.push_back(point(b.at("velocity")));
        state.mass.push_back(b.at("mass"));
        state.radius.push_back(b.at("radius"));
        state.stiffness.push_back(b.at("stiffness"));
    }
    for (const auto &b : bonds) {
        require(b.size() == 4 && b.at("a").is_number_unsigned() && b.at("b").is_number_unsigned() &&
                b.at("rest").is_number() && b.at("stiffness").is_number());
        state.bonds.push_back({b.at("a"), b.at("b"), b.at("rest"), b.at("stiffness")});
    }
    const auto n = bodies.size();
    const auto candidates = n * (n - 1) / 2;
    require(n * (steps + 1) <= 65536 && candidates * steps <= 16777216);
    Json first;
    Json frames = Json::array();
    auto frame = [&](const State &s) {
        Json points = Json::array();
        for (auto v : s.position)
            points.push_back({v.x, v.y});
        frames.push_back({{"tick", tick}, {"positions", points}});
    };
    frame(state);
    for (unsigned i = 0; i < steps; ++i) {
        Interaction observed;
        state = advance(state, params, &observed, provider);
        if (provider && !i) {
            first = {{"pairs", observed.pairs}, {"forces", Json::array()}};
            for (auto force : observed.forces)
                first["forces"].push_back({force.x, force.y});
        }
        frames.back()["pairs"] = observed.pairs.size();
        frames.back()["coincident"] = observed.coincident;
        ++tick;
        frame(state);
    }
    for (size_t i = 0; i < n; ++i) {
        bodies[i]["position"] = {state.position[i].x, state.position[i].y};
        bodies[i]["velocity"] = {state.velocity[i].x, state.velocity[i].y};
    }
    const Json body = {{"schema", schema}, {"tick", tick}, {"world", world}};
    Json result = {{"ids", state.ids}, {"frames", frames},
            {"estimate", {{"pair_checks_upper_bound", candidates * steps},
                          {"pair_capacity", params.pair_cap}, {"bond_visits", bonds.size() * steps},
                          {"recorded_positions", n * (steps + 1)}}},
            {"checkpoint", {{"body", body}, {"sha256", digest(body.dump())}}}};
    if (provider)
        result["first_interaction"] = std::move(first);
    return result;
}

inline Json run(const Json &request, const Json &previous) {
    auto kind = request.at("kind");
    if (kind == "neuro.cable.v1")
        return neural::cable(request, previous);
    if (kind == "neuro.circuit.v1")
        return neural::circuit(request, previous);
    if (kind == "graph") {
        require(previous.is_null());
        return graph::reduce(request);
    }
    if (kind == "vm" || kind == "vm-batch")
        return machines(request, previous);
    require((kind == "neural" || kind == "particle") &&
            previous.is_null() == request.contains("initial"));
    if (!previous.is_null())
        require(previous.at("kind") == kind);
    auto result = kind == "particle" ? particles(request, previous)
                                       : neural_steps(request, previous);
    result["kind"] = kind;
    return result;
}
} // namespace biosphere::substrate
