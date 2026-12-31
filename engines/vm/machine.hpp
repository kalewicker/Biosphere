#pragma once
#include "core/api.hpp"
#include <cstdint>
#include <vector>

namespace biosphere::vm {
using Byte = uint8_t;
using Tape = std::vector<Byte>;
enum class Op : Byte {
    halt,
    load,
    store,
    literal,
    xor_value,
    jump,
    jump_zero,
    copy,
    commit,
    receive,
    send
};
struct Instruction {
    Op op;
    Byte operand = 0;
    NLOHMANN_DEFINE_TYPE_INTRUSIVE(Instruction, op, operand)
};
static_assert(sizeof(Instruction) == 2);
using Program = std::vector<Instruction>;
enum class Status : Byte {
    ready,
    quota,
    waiting,
    output,
    halted,
    tape_fault,
    copy_fault,
    exhausted
};
struct Request {
    std::string event;
    Op op;
    Byte channel;
    Tape content;
};
class Machine {
    friend struct DeviceState;
    std::string identity;
    Program code;
    Tape data, draft, inbox;
    uint32_t limit, used = 0;
    Byte pc = 0, acc = 0;
    Status status = Status::ready;
    Json state() const;

  public:
    Machine(std::string id, Program program, Tape tape, uint32_t budget);
    Status execute(uint32_t quantum);
    void deliver(Byte symbol);
    Request take();
    Machine child();
    const Tape &tape() const { return data; }
    const Program &program() const { return code; }
    const std::string &id() const { return identity; }
    uint32_t instructions() const { return used; }
    uint32_t budget() const { return limit; }
    size_t storage() const;
    std::string snapshot() const;
    static Machine restore(const std::string &bytes);
};
} // namespace biosphere::vm
