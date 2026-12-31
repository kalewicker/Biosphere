#include "compute/api/vm.hpp"
#include "compute/common/vm.h"
#include "substrate.hpp"
#include <algorithm>
#include <iostream>

namespace biosphere::vm {
struct DeviceState {
    static void pack(const substrate::Instance &lane, uint32_t *p) {
        const auto &m = lane.machine;
        p[PC] = m.pc;
        p[ACC] = m.acc;
        p[USED] = m.used;
        p[LIMIT] = m.limit;
        p[STATUS] = unsigned(m.status);
        p[QUANTUM] = lane.quantum;
        p[LENGTH] = m.data.size();
        p[DRAFT_SIZE] = m.draft.size();
        p[INBOX_SIZE] = m.inbox.size();
        for (size_t i = 0; i < m.code.size(); ++i)
            p[CODE + i] = unsigned(m.code[i].op) | (unsigned(m.code[i].operand) << 8);
        std::copy(m.data.begin(), m.data.end(), p + TAPE);
        std::copy(m.draft.begin(), m.draft.end(), p + DRAFT);
        std::copy(m.inbox.begin(), m.inbox.end(), p + INBOX);
    }
    static void unpack(substrate::Instance &lane, const uint32_t *p) {
        auto &m = lane.machine;
        substrate::require(p[PC] < m.code.size() && p[ACC] <= 255 &&
                           p[USED] >= m.used && p[USED] <= m.limit &&
                           p[USED] - m.used <= lane.quantum && p[STATUS] <= Exhausted &&
                           p[DRAFT_SIZE] <= m.data.size() && p[READ_HEAD] <= m.inbox.size());
        m.pc = p[PC];
        m.acc = p[ACC];
        m.used = p[USED];
        m.status = Status(p[STATUS]);
        substrate::require(std::all_of(p + TAPE, p + DRAFT + p[DRAFT_SIZE],
                                       [](auto b) { return b <= 255; }));
        m.data.assign(p + TAPE, p + TAPE + m.data.size());
        m.draft.assign(p + DRAFT, p + DRAFT + p[DRAFT_SIZE]);
        m.inbox.erase(m.inbox.begin(), m.inbox.begin() + p[READ_HEAD]);
        m = Machine::restore(m.snapshot());
        lane.status = m.status;
    }
};
Json execute(std::vector<substrate::Instance> &lanes) {
    Batch batch;
    batch.count = lanes.size();
    batch.data.resize(lanes.size() * STRIDE);
    for (size_t i = 0; i < lanes.size(); ++i)
        DeviceState::pack(lanes[i], batch.data.data() + STRIDE * i);
    accelerate(batch);
    for (size_t i = 0; i < lanes.size(); ++i)
        DeviceState::unpack(lanes[i], batch.data.data() + STRIDE * i);
    return {{"backend", batch.backend}, {"device", batch.device}, {"runtime", batch.runtime},
            {"operation", "vm.execute.v1"}, {"dispatches", 1}, {"instances", lanes.size()},
            {"group_width", batch.width}, {"device_buffer_bytes", batch.data.size() * 4}};
}
} // namespace biosphere::vm

int main(int argc, char **argv) {
    using namespace biosphere;
    try {
        substrate::require(argc == 2 || argc == 3);
        auto request = parse_json(read(argv[1], 32 * 1024 * 1024));
        Json previous;
        if (argc == 3) {
            previous = parse_json(read(argv[2], 64 * 1024 * 1024));
            substrate::require(previous.is_object());
        }
        std::cout << substrate::machines(request, previous, vm::execute).dump() << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
