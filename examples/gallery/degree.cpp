#include "engines/graph/state.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <nlohmann/json.hpp>

// A level-one adapter for the directed graph. Reduce one message per incoming link.
int main(int argc, char **argv) try {
    if (argc != 3)
        return 2;
    using Json = nlohmann::json;
    auto job = Json::parse(std::ifstream(argv[1]));
    const auto &p = job.at("parameters");
    const auto &nodes = p.at("vertices"), &edges = p.at("arcs");
    auto direction = p.at("direction").get<std::string>();
    if (!nodes.is_array() || !edges.is_array() ||
        (direction != "incoming" && direction != "outgoing"))
        throw std::invalid_argument("invalid graph or direction");
    std::map<std::string, uint32_t> index;
    for (const auto &node : nodes)
        if (!index.emplace(node.get<std::string>(), index.size()).second)
            throw std::invalid_argument("duplicate vertex");
    std::vector<uint32_t> vertices;
    for (const auto &node : index)
        vertices.push_back(node.second);
    std::vector<biosphere::graph::Link> arcs;
    for (const auto &edge : edges) {
        if (!edge.is_array() || edge.size() != 2)
            throw std::invalid_argument("expected a directed pair");
        auto from = index.at(edge.at(0).get<std::string>());
        auto to = index.at(edge.at(1).get<std::string>());
        arcs.push_back({{static_cast<uint32_t>(arcs.size()), from, to}});
    }
    biosphere::graph::State graph(vertices, std::move(arcs));
    auto subject = index.at(p.at("subject").get<std::string>());
    auto degree = graph.outgoing(subject).size();
    if (direction == "incoming")
        degree = graph.step(size_t{0}, [](size_t n, const auto &) { return n + 1; })
                     .first.at(subject);
    Json result = {{"protocol", 1}, {"run_id", job.at("run_id")},
                   {"attempt_id", job.at("attempt_id")}, {"value", degree}};
    std::ofstream output(std::filesystem::path(argv[2]) / "result.json");
    output << result.dump() << '\n';
    output.close();
    return output ? 0 : 1;
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 2;
}
