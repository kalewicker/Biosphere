#include "engines/neural/sparse.hpp"
#include "engines/vm/machine.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include "core/worker.hpp"

using namespace biosphere;
void check(bool ok) {
    if (!ok)
        throw std::runtime_error("substrate contract failure");
}
template <class F> void reject(F f) {
    try {
        f();
    } catch (const std::invalid_argument &) {
        return;
    }
    check(false);
}
void machine() {
    using namespace vm;
    Program copy = {{Op::copy, 0}, {Op::copy, 1}, {Op::copy, 2},
                    {Op::copy, 3}, {Op::commit},  {Op::halt}};
    Machine parent("root", copy, {9, 1, 0, 255}, 6);
    for (int i = 0; i < 4; i++) {
        check(parent.execute(1) == Status::quota);
        reject([&] { parent.child(); });
    }
    auto restored = Machine::restore(parent.snapshot());
    check(parent.execute(2) == Status::output && restored.execute(1) == Status::output);
    check(parent.snapshot() == restored.snapshot());
    auto pending = Machine::restore(parent.snapshot());
    check(pending.execute(1) == Status::output && pending.instructions() == 5);
    auto child = parent.child();
    check(child.snapshot() == restored.child().snapshot() &&
          child.snapshot() == pending.child().snapshot());
    check(child.id() != parent.id() && child.tape() == parent.tape() && child.instructions() == 0);
    reject([&] { parent.child(); });
    check(parent.execute(1) == Status::halted);
    check(child.execute(5) == Status::output && child.child().id() != child.id());
    Machine loop("loop", {{Op::jump, 0}}, {0}, 7);
    check(loop.execute(3) == Status::quota && loop.instructions() == 3);
    check(loop.execute(8) == Status::exhausted && loop.instructions() == 7);
    check(loop.execute(1) == Status::exhausted && loop.instructions() == 7);
    reject([&] { loop.execute(0); });
    reject([] { Machine("bad", {{Op::jump, 1}}, {1}, 1); });
    reject([] { Machine("bad", {{static_cast<Op>(99)}, {Op::halt}}, {1}, 1); });
    Machine bad("partial", {{Op::commit}, {Op::halt}}, {1}, 2);
    check(bad.execute(2) == Status::copy_fault);
    Machine mail("echo", {{Op::receive}, {Op::store, 0}, {Op::load, 0}, {Op::send, 7}, {Op::halt}},
                 {0}, 5);
    check(mail.execute(1) == Status::waiting && mail.instructions() == 0);
    for (Byte i = 0; i < 64; ++i)
        mail.deliver(i + 1);
    reject([&] { mail.deliver(1); });
    auto loaded = Machine::restore(mail.snapshot());
    check(loaded.execute(5) == Status::output);
    auto request = loaded.take();
    check(request.channel == 7 && request.content == Tape{1});
    auto doc = parse_json(mail.snapshot());
    doc["body"]["used"] = 1;
    reject([&] { Machine::restore(doc.dump()); });
    // A padded group cannot write into the next instance. Compare every trace byte.
    auto population = [](size_t width, bool reverse) {
        std::vector<Machine> lanes;
        for (int i = 0; i < 17; ++i)
            lanes.emplace_back(std::to_string(i),
                               Program{{Op::load, Byte(i == 8 ? 1 : 0)},
                                       {Op::xor_value, 3},
                                       {Op::store, 0},
                                       {Op::jump, 0}},
                               Tape{Byte(i)}, 9);
        if (reverse)
            std::reverse(lanes.begin(), lanes.end());
        std::vector<std::string> trace(17);
        for (int k = 0; k < 3; ++k) {
            std::vector<biosphere::Worker> workers;
            for (size_t i = 0; i < width; ++i)
                workers.emplace_back([&, i] {
                    for (size_t j = i; j < 32; j += width) {
                        if (j >= lanes.size())
                            continue;
                        auto &lane = lanes[j];
                        auto status = lane.execute(3);
                        if (lane.id() == "8")
                            check(status == Status::tape_fault && lane.instructions() == 1);
                        trace[std::stoi(lane.id())] += lane.snapshot();
                    }
                });
        }
        return trace;
    };
    check(population(1, false) == population(4, true));
}
void sparse() {
    using namespace neural;
    std::vector<Unit> units = {{1, 1}, {2}};
    std::vector<Edge> edges = {{10, 1, 2, .5}, {20, 2, 1, -1}};
    std::array<double, 2> zero{}, ones{1, 1};
    Network plastic(units, edges), frozen(units, edges);
    std::reverse(edges.begin(), edges.end());
    Network reversed(units, edges);
    auto weights = frozen.edges();
    for (int step = 1; step <= 2; step++) {
        plastic.step(zero, ones);
        reversed.step(zero, ones);
        frozen.step(zero);
        check(plastic.snapshot() == reversed.snapshot());
        for (auto net : {&plastic, &frozen}) {
            check(net->units()[0].activity == (step == 1 ? 0 : -.5));
            check(net->units()[1].activity == (step == 1 ? .5 : 0));
        }
        check(Json(weights) == Json(frozen.edges()));
        if (step == 1)
            check(plastic.edges()[0].weight == -1 && plastic.edges()[1].weight == .55);
    }
    Network delayed(units, {{10, 1, 2, .5, 2}});
    delayed.step(zero);
    auto restored = Network::restore(delayed.snapshot());
    for (int i = 0; i < 2; ++i) {
        delayed.step(zero, ones);
        restored.step(zero, ones);
        check(delayed.snapshot() == restored.snapshot() &&
              delayed.units()[1].activity == (i ? .5 : 0));
    }
    auto before = restored.snapshot();
    reject([&] { restored.step(zero, std::array<double, 2>{0, NAN}); });
    check(restored.snapshot() == before);
    Network growing({{1, 1}, {2}, {3}}, {{1, 1, 2, 1, 2}, {2, 1, 3, 1, 2}});
    std::array<double, 3> quiet{};
    growing.step(quiet);
    auto replay = Network::restore(growing.snapshot());
    Edit edit{{3}, {2}, {{4}}, {{3, 1, 4, 1, 2}}};
    for (auto *net : {&growing, &replay}) {
        auto old = net->snapshot();
        reject([&] { net->develop({{3}, {}, {}, {}}); });
        check(net->snapshot() == old);
        check(net->develop(edit) == 1);
        check(net->units()[2].id == 4 && net->units()[0].id == 1);
        reject([&] { net->develop({{}, {}, {{3}}, {}}); });
        reject([&] { net->develop({{}, {}, {}, {{2, 1, 4, 1}}}); });
    }
    replay = Network::restore(replay.snapshot());
    for (int i = 0; i < 3; ++i) {
        growing.step(quiet);
        replay.step(quiet);
        check(growing.snapshot() == replay.snapshot() && growing.units()[2].activity == 0);
        check(growing.units()[1].activity == (i == 1 ? 1. : 0.));
    }
    check(growing.edge_visits() == 8);
    Network capped(units, {{10, 1, 2, 2}, {11, 1, 2, 1, 0, false}});
    capped.step(zero, ones);
    check(capped.saturations() == 1 && capped.edges()[1].weight == 1 &&
          capped.edges()[1].trace == 0);
    reject([&] { Network(units, {{1, 1, 3, 1}}); });
    reject([&] { Network(units, {{1, 1, 2, 1}, {1, 2, 1, 1}}); });
}
int main() {
    machine();
    sparse();
}
