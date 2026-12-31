#if defined(__METAL_VERSION__)
#define VM_ADDR device
#define VM_FN inline
#elif defined(__CUDACC__) || defined(__HIP__)
#define VM_ADDR
#define VM_FN __device__ inline
#else
#define VM_ADDR
#define VM_FN inline
#endif

// One private fixed-width record per instance. Instructions are op | arg << 8.
enum VmWord : unsigned {
    PC, ACC, USED, LIMIT, STATUS, QUANTUM, LENGTH, DRAFT_SIZE, INBOX_SIZE, READ_HEAD,
    CODE, TAPE = CODE + 256, DRAFT = TAPE + 256, INBOX = DRAFT + 256, STRIDE = INBOX + 64
};
enum VmStatus : unsigned { Ready, Quota, Waiting, Output, Halted, TapeFault, CopyFault, Exhausted };

VM_FN void vm_step(VM_ADDR unsigned *data, unsigned n, unsigned k) {
    if (k >= n)
        return;
    VM_ADDR unsigned *p = data + k * STRIDE;
    if (p[STATUS] != Ready && p[STATUS] != Quota)
        return;
    for (unsigned step = 0; step < p[QUANTUM] && p[USED] < p[LIMIT]; ++step) {
        unsigned inst = p[CODE + p[PC]], op = inst & 255u, arg = inst >> 8;
        if (op == 9 && p[READ_HEAD] == p[INBOX_SIZE]) {
            p[STATUS] = Waiting;
            return;
        }
        ++p[USED];
        if ((op == 1 || op == 2 || op == 7) && arg >= p[LENGTH]) {
            p[STATUS] = TapeFault;
            return;
        }
        switch (op) {
        case 0:
            p[STATUS] = Halted;
            return;
        case 1: p[ACC] = p[TAPE + arg]; break;
        case 2: p[TAPE + arg] = p[ACC]; break;
        case 3: p[ACC] = arg; break;
        case 4: p[ACC] ^= arg; break;
        case 5:
        case 6:
            if (op == 5 || !p[ACC]) {
                p[PC] = arg;
                continue;
            }
            break;
        case 7:
            if (p[DRAFT_SIZE] == p[LENGTH]) {
                p[STATUS] = CopyFault;
                return;
            }
            p[DRAFT + p[DRAFT_SIZE]++] = p[TAPE + arg];
            break;
        case 8:
            p[STATUS] = p[DRAFT_SIZE] == p[LENGTH] ? Output : CopyFault;
            return;
        case 9: p[ACC] = p[INBOX + p[READ_HEAD]++]; break;
        case 10:
            p[STATUS] = Output;
            return;
        }
        ++p[PC];
    }
    p[STATUS] = p[USED] == p[LIMIT] ? Exhausted : Quota;
}
#undef VM_FN
#undef VM_ADDR
