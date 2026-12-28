#pragma once
#include "engines/neural/sparse.hpp"
#include "engines/vm/machine.hpp"

namespace biosphere::substrate {
inline void require(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid substrate request or checkpoint");
}
inline uint32_t number(const Json &n, uint32_t maximum = UINT32_MAX) {
    require(n.is_number_unsigned() && n <= maximum);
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
inline Json machine(const Json &request, const Json &previous) {
    using namespace vm;
    require(request.size() == 3 + size_t(previous.is_null()));
    auto m = previous.is_null() ? start(request.at("initial"))
                                : Machine::restore(previous.at("checkpoint").dump());
    for (auto value : tape(request.at("inbox"), 64))
        m.deliver(value);
    auto status = m.execute(number(request.at("quantum"), 65536));
    static constexpr const char *names[] = {"ready",  "quota",      "waiting",    "output",
                                            "halted", "tape_fault", "copy_fault", "exhausted"};
    Json result = {{"status", names[unsigned(status)]}};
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
inline Json neural_steps(const Json &request, const Json &previous) {
    require(request.size() == 2 + size_t(previous.is_null()) + size_t(request.contains("edit")));
    auto net = previous.is_null() ? create(request.at("initial"))
                                  : neural::Network::restore(previous.at("checkpoint").dump());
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
        net.step(inputs.get<std::vector<double>>(), modulation);
        Json output = Json::array();
        for (auto &unit : net.units())
            output.push_back(unit.activity);
        outputs.push_back(output);
    }
    return {
        {"cancelled", dropped}, {"activity", outputs}, {"checkpoint", parse_json(net.snapshot())}};
}
inline Json run(const Json &request, const Json &previous) {
    auto kind = request.at("kind");
    require((kind == "vm" || kind == "neural") &&
            previous.is_null() == request.contains("initial"));
    if (!previous.is_null())
        require(previous.at("kind") == kind);
    auto result = kind == "vm" ? machine(request, previous) : neural_steps(request, previous);
    result["kind"] = kind;
    return result;
}
} // namespace biosphere::substrate
