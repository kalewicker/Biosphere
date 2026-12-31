#include "engines/neural/sparse.hpp"
#include "engines/vm/machine.hpp"
#include <chrono>
#include <iostream>
#include <sys/resource.h>
#include "core/worker.hpp"

using namespace biosphere;
namespace {
using Clock = std::chrono::steady_clock;
auto elapsed(Clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
}
constexpr unsigned lanes = 1025, symbols = 256;
void require(bool ok) {
    if (!ok)
        throw std::runtime_error("invalid B08 execution");
}
uint8_t cue(unsigned lane, unsigned tick) {
    return (lane * 37 + tick * 17 + tick * tick * 3) % 251 < 125;
}
struct Virtual {
    vm::Machine machine;
    static vm::Program code(unsigned i) {
        vm::Program program = {{vm::Op::receive}};
        program.insert(program.end(), i < 256 ? 124 : 2, {vm::Op::xor_value, 1});
        program.push_back({vm::Op::send, 7});
        program.push_back({vm::Op::jump, 0});
        return program;
    }
    explicit Virtual(unsigned i) : machine(std::to_string(i), code(i), {0}, 128 * symbols) {}
    uint64_t execute(unsigned lane, char *out) {
        for (unsigned tick = 0; tick < symbols; tick++) {
            machine.deliver(cue(lane, tick));
            require(machine.execute(128) == vm::Status::output);
            auto request = machine.take();
            require(request.op == vm::Op::send && request.channel == 7 &&
                    request.content.size() == 1);
            out[tick] = char(request.content.front());
        }
        return machine.instructions();
    }
    size_t storage() const { return machine.storage(); }
    size_t delays() const { return 0; }
};
struct Sparse {
    neural::Network network;
    static neural::Network create(unsigned lane) {
        uint32_t n = lane < 256 ? 64 : 1;
        std::vector<neural::Unit> units = {{0}};
        std::vector<neural::Edge> edges;
        for (uint32_t j = 1; j <= n; ++j) {
            units.push_back({j});
            edges.push_back({j, j, 0, 1. / n, 2});
        }
        return {std::move(units), std::move(edges)};
    }
    explicit Sparse(unsigned lane) : network(create(lane)) {}
    uint64_t execute(unsigned lane, char *out) {
        std::vector<double> input(network.units().size());
        for (unsigned tick = 0; tick < symbols + 3; tick++) {
            std::fill(input.begin() + 1, input.end(), cue(lane, tick) ? 1. : -1.);
            network.step(input);
            auto value = network.units()[0].activity;
            if (tick < 3)
                require(value == 0);
            else {
                require(value == 1 || value == -1);
                out[tick - 3] = char(value == 1);
            }
        }
        return network.edge_visits();
    }
    size_t storage() const { return network.storage(); }
    size_t delays() const { return network.delay_bytes(); }
};

template <class Model> Json run(std::string_view schedule) {
    auto begin = Clock::now();
    unsigned width = schedule == "serial" ? 1 : 4;
    std::vector<Model> population;
    population.reserve(lanes);
    size_t bytes = 0, delays = 0;
    for (unsigned i = 0; i < lanes; ++i) {
        population.emplace_back(i);
        bytes += population.back().storage();
        delays += population.back().delays();
    }
    std::string sequence(lanes * symbols, '?');
    std::vector<uint64_t> work(width), times(width);
    std::vector<std::exception_ptr> errors(width);
    auto setup = elapsed(begin);
    begin = Clock::now();
    {
        std::vector<biosphere::Worker> workers;
        for (unsigned k = 0; k < width; k++)
            workers.emplace_back([&, k] {
                auto start = Clock::now();
                try {
                    bool stripe = schedule == "striped";
                    unsigned first = stripe ? k : k * lanes / width;
                    unsigned end = stripe ? lanes : (k + 1) * lanes / width;
                    for (unsigned i = first; i < end; i += stripe ? width : 1)
                        work[k] += population[i].execute(i, sequence.data() + i * symbols);
                    times[k] = elapsed(start);
                } catch (...) {
                    errors[k] = std::current_exception();
                }
            });
    }
    auto duration = elapsed(begin);
    for (auto error : errors)
        if (error)
            std::rethrow_exception(error);
    struct rusage usage{};
    require(getrusage(RUSAGE_SELF, &usage) == 0);
    uint64_t rss = usage.ru_maxrss;
#ifndef __APPLE__
    rss *= 1024;
#endif
    unsigned correct = 0;
    for (unsigned i = 0; i < lanes; ++i)
        for (unsigned j = 0; j < symbols; ++j)
            correct += sequence[i * symbols + j] == cue(i, j);
    return {{"setup_ns", setup},    {"elapsed_ns", duration}, {"worker_ns", times},
            {"work", work},         {"correct", correct},     {"sequence", digest(sequence)},
            {"model_bytes", bytes}, {"delay_bytes", delays},  {"peak_rss_bytes", rss}};
}
} // namespace
int main(int argc, char **argv) {
    try {
        if (argc != 3)
            return 2;
        std::string_view model = argv[1], schedule = argv[2];
        require(model == "vm" || model == "neural");
        require(schedule == "serial" || schedule == "blocked" || schedule == "striped");
        std::cout << (model == "vm" ? run<Virtual>(schedule) : run<Sparse>(schedule)).dump()
                  << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
