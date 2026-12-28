#include "machine.hpp"
namespace biosphere::vm {
namespace {
void require(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid VM program, state or operation");
}
} // namespace
Machine::Machine(std::string id, Program program, Tape tape, uint32_t budget)
    : identity(std::move(id)), code(std::move(program)), data(std::move(tape)), limit(budget) {
    require(!identity.empty() && identity.size() <= 128 && !code.empty() && code.size() <= 256 &&
            !data.empty() && data.size() <= 256 && limit > 0);
    for (auto [op, arg] : code) {
        require(op <= Op::send);
        if (op == Op::jump || op == Op::jump_zero)
            require(arg < code.size());
        if (op == Op::halt || op == Op::commit || op == Op::receive)
            require(arg == 0);
    }
    require(code.back().op == Op::halt || code.back().op == Op::jump);
    draft.reserve(data.size());
    inbox.reserve(64);
}
void Machine::deliver(Byte symbol) {
    require(inbox.size() < 64 && (status == Status::ready || status == Status::quota ||
                                  status == Status::waiting || status == Status::output));
    inbox.push_back(symbol);
    if (status == Status::waiting)
        status = Status::ready;
}
Status Machine::execute(uint32_t quantum) {
    require(quantum > 0 && quantum <= 65536);
    if (status != Status::ready && status != Status::quota)
        return status;
    while (quantum-- && used < limit) {
        auto [op, arg] = code[pc];
        if (op == Op::receive && inbox.empty())
            return status = Status::waiting;
        ++used;
        if ((op == Op::load || op == Op::store || op == Op::copy) && arg >= data.size())
            return status = Status::tape_fault;
        switch (op) {
        case Op::halt:
            return status = Status::halted;
        case Op::jump:
            pc = arg;
            continue;
        case Op::jump_zero:
            if (!acc) {
                pc = arg;
                continue;
            }
            break;
        case Op::load:
            acc = data[arg];
            break;
        case Op::store:
            data[arg] = acc;
            break;
        case Op::literal:
            acc = arg;
            break;
        case Op::xor_value:
            acc ^= arg;
            break;
        case Op::copy:
            if (draft.size() == data.size())
                return status = Status::copy_fault;
            draft.push_back(data[arg]);
            break;
        case Op::commit:
            if (draft.size() != data.size())
                return status = Status::copy_fault;
            return status = Status::output;
        case Op::receive:
            acc = inbox.front();
            inbox.erase(inbox.begin());
            break;
        case Op::send:
            return status = Status::output;
        }
        ++pc;
    }
    return status = used == limit ? Status::exhausted : Status::quota;
}
Request Machine::take() {
    require(status == Status::output);
    auto [op, channel] = code[pc];
    Request result{digest(Json::array({"vm.v1", identity, used, pc}).dump()), op, channel,
                   op == Op::commit ? draft : Tape{acc}};
    if (op == Op::commit)
        draft.clear();
    ++pc;
    status = used == limit ? Status::exhausted : Status::ready;
    return result;
}
Machine Machine::child() {
    require(status == Status::output && code[pc].op == Op::commit);
    auto r = take();
    return Machine(r.event, code, std::move(r.content), limit);
}
size_t Machine::storage() const {
    return sizeof(*this) + code.capacity() * sizeof(Instruction) + data.capacity() +
           draft.capacity() + inbox.capacity() + identity.size();
}
Json Machine::state() const {
    return {{"version", 1},   {"id", identity}, {"code", code},    {"tape", data},
            {"draft", draft}, {"inbox", inbox}, {"pc", pc},        {"acc", acc},
            {"limit", limit}, {"used", used},   {"status", status}};
}
std::string Machine::snapshot() const {
    auto body = state();
    return Json{{"body", body}, {"sha256", digest(body.dump())}}.dump();
}
Machine Machine::restore(const std::string &bytes) {
    require(bytes.size() <= 32768);
    auto body = parse_json(bytes).at("body");
    for (auto key : {"pc", "acc", "limit", "used", "status"})
        require(body.at(key).is_number_unsigned());
    for (auto key : {"tape", "draft", "inbox"})
        for (const auto &v : body.at(key))
            require(v.is_number_unsigned() && v <= 255);
    for (const auto &inst : body.at("code"))
        require(inst.at("op").is_number_unsigned() && inst.at("operand").is_number_unsigned());
    Machine m(body.at("id"), body.at("code"), body.at("tape"), body.at("limit"));
    m.draft = body.at("draft").get<Tape>();
    m.inbox = body.at("inbox").get<Tape>();
    m.pc = body.at("pc");
    m.acc = body.at("acc");
    m.used = body.at("used");
    m.status = body.at("status");
    require(m.pc < m.code.size() && m.used <= m.limit && m.status <= Status::exhausted &&
            m.inbox.size() <= 64 && m.draft.size() <= m.data.size() && m.snapshot() == bytes);
    auto op = m.code[m.pc].op;
    require(m.draft.size() <= m.used);
    if (m.status == Status::ready || m.status == Status::quota || m.status == Status::waiting)
        require(m.used < m.limit);
    if (m.status == Status::tape_fault)
        require((op == Op::load || op == Op::store || op == Op::copy) &&
                m.code[m.pc].operand >= m.data.size());
    if (m.status == Status::copy_fault)
        require((op == Op::commit && m.draft.size() != m.data.size()) ||
                (op == Op::copy && m.draft.size() == m.data.size()));
    if (m.status == Status::output)
        require(m.used &&
                (op == Op::send || (op == Op::commit && m.draft.size() == m.data.size())));
    if (m.status == Status::waiting)
        require(m.inbox.empty() && op == Op::receive);
    if (m.status == Status::exhausted)
        require(m.used == m.limit);
    if (m.status == Status::halted)
        require(op == Op::halt);
    return m;
}
} // namespace biosphere::vm
