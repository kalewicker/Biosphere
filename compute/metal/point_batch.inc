// Included within point.mm so the diagnostic and resident paths share the
// installed library, device and queue. No GPU pointer crosses the provider API.
BatchResult PointMetal::batch(PointBatch &s) {
    auto load_pipeline = [&](const char *name) {
        auto function = [library newFunctionWithName:[NSString stringWithUTF8String:name]];
        if (!function)
            throw std::runtime_error(std::string("missing Metal kernel ") + name);
        NSError *error = nil;
        auto value = [device newComputePipelineStateWithFunction:function error:&error];
        if (!value || !value.threadExecutionWidth ||
            value.threadExecutionWidth > value.maxTotalThreadsPerThreadgroup)
            throw std::runtime_error(std::string("invalid Metal pipeline ") + name);
        return value;
    };
    auto gather = load_pipeline(gather_kernel);
    auto scatter = load_pipeline(scatter_kernel);
    echo(1, 0x81000001u);
    const auto begin = std::chrono::steady_clock::now();
    const uint n = s.voltage.size(), m = s.contacts.size();
    const uint monitors = s.observed.size(), ticks = (s.until - s.start) / s.step;
    const auto &p = s.params;
    BatchArgs args{{n, uint(p.spiking), narrow(p.leak), narrow(p.reversal), narrow(p.capacitance),
                    narrow(p.threshold), narrow(p.reset)},
                   s.start, s.step, s.refractory, m, uint(s.suppress_index),
                   uint(s.suppress_us), monitors, 0, uint(s.retired), uint(!s.rules.empty())};
    if (p.spiking && args.model.reset >= args.model.threshold)
        throw std::invalid_argument("FP32 reset reaches threshold");
    if (s.step > (1u << 24))
        throw std::invalid_argument("point batch requires exact FP32 interval microseconds");

    // Ring slots are reserved before encoding any work. The capacity bound
    // applies to physical storage, independently of the logical event limit.
    std::vector<LinkGPU> edges;
    std::vector<std::vector<uint>> incoming(n), stimuli(n);
    uint slots = 0;
    for (uint j = 0; j < m; ++j) {
        const auto &e = s.contacts[j];
        uint depth = e.delay / s.step + 1;
        if (depth > 4'194'304u - slots)
            throw std::invalid_argument("point ring exceeds 4194304 slots");
        edges.push_back({uint(e.source), uint(e.delay), uint(e.tau), slots, narrow(e.amplitude)});
        slots += depth;
        incoming[e.target].push_back(j);
    }
    for (uint j = 0; j < s.pulses.size(); ++j)
        stimuli[s.pulses[j].cell].push_back(j);

    static_assert(uint(PlasticRule::fixed) == FixedRule && uint(PlasticRule::pair) == PairRule &&
                  uint(PlasticRule::triplet) == TripletRule && uint(PlasticRule::reward) == RewardRule);
    static_assert(uint(PlasticMask::open) == OpenState && uint(PlasticMask::freeze) == FreezeState &&
                  uint(PlasticMask::induction) == NoInduction && uint(PlasticMask::expression) == NoExpression &&
                  uint(PlasticMask::transmission) == NoTransmission);
    std::vector<RuleGPU> rules;
    std::vector<RewardGPU> rewards;
    for (const auto &r : s.rules) {
        uint first = rewards.size();
        for (const auto &reward : r.rewards)
            rewards.push_back({reward.time, narrow(reward.value)});
        rules.push_back({uint(r.rule), uint(r.mask), r.tau, r.slow_tau, r.credit_tau, first,
                         uint(rewards.size()), narrow(r.low), narrow(r.high), narrow(r.eta)});
        if (rules.back().low >= rules.back().high)
            throw std::invalid_argument("collapsed FP32 learning bounds");
    }

    // The binding numbers match point.metal. Only state buffers 1, 6, 7 and 12
    // need staging in private mode. Events and probes have one consumer.
    size_t sizes[] = {0, n * sizeof(CellGPU), n * sizeof(CellRow),
                      s.pulses.size() * sizeof(SegmentGPU), m * sizeof(uint),
                      m * sizeof(LinkGPU), m * sizeof(float), slots * sizeof(uint),
                      sizeof(StatusGPU), 65536 * sizeof(LogGPU), std::min(ticks, s.chunk) * monitors * sizeof(SampleGPU),
                      rules.size() * sizeof(RuleGPU), rules.size() * sizeof(LearningGPU),
                      rewards.size() * sizeof(RewardGPU)};
    id<MTLBuffer> host[14] = {}, gpu[14] = {};
    for (uint j = 1; j <= 13; ++j) {
        size_t bytes = std::max(sizes[j], size_t(4));
        host[j] = reserve(nil, bytes);
        peak += bytes;
        std::memset(host[j].contents, 0, bytes);
        if (s.private_state && (j == 1 || j == 6 || j == 7 || j == 12)) {
            gpu[j] = [device newBufferWithLength:bytes options:MTLResourceStorageModePrivate];
            if (!gpu[j])
                throw std::runtime_error("point private allocation failed");
            peak += bytes;
        } else {
            gpu[j] = host[j];
        }
    }
    auto cells = static_cast<CellGPU *>(host[1].contents);
    auto rows = static_cast<CellRow *>(host[2].contents);
    auto pulses = static_cast<SegmentGPU *>(host[3].contents);
    auto adjacency = static_cast<uint *>(host[4].contents);
    auto currents = static_cast<float *>(host[6].contents);
    auto ring = static_cast<uint *>(host[7].contents);
    auto status = static_cast<StatusGPU *>(host[8].contents);
    auto log = static_cast<LogGPU *>(host[9].contents);
    auto samples = static_cast<SampleGPU *>(host[10].contents);
    auto learning = static_cast<LearningGPU *>(host[12].contents);
    if (!rules.empty())
        std::memcpy(host[11].contents, rules.data(), sizes[11]);
    if (!rewards.empty())
        std::memcpy(host[13].contents, rewards.data(), sizes[13]);
    for (size_t j = 0; j < s.learning.size(); ++j) {
        const auto &x = s.learning[j];
        learning[j] = {narrow(x.weight), narrow(x.pre), narrow(x.post), narrow(x.slow),
                       narrow(x.credit), x.clips};
    }
    uint drive = 0, edge = 0;
    for (uint i = 0; i < n; ++i) {
        cells[i] = {narrow(s.voltage[i]), uint(s.held[i]), 0};
        if (p.spiking && cells[i].voltage >= args.model.threshold)
            throw std::invalid_argument("FP32 state reaches threshold on conversion");
        auto first_drive = drive, first_edge = edge;
        for (auto j : stimuli[i]) {
            auto &pulse = s.pulses[j];
            pulses[drive++] = {narrow(pulse.current), uint(pulse.start), uint(pulse.end - pulse.start)};
        }
        for (auto j : incoming[i])
            adjacency[edge++] = j;
        rows[i] = {first_drive, drive, first_edge, edge, monitors};
    }
    for (uint k = 0; k < monitors; ++k)
        rows[s.observed[k]].monitor = k;
    if (m)
        std::memcpy(host[5].contents, edges.data(), sizes[5]);
    for (uint j = 0; j < m; ++j)
        currents[j] = narrow(s.currents[j]);
    for (auto [due, j] : s.pending) {
        const auto &link = edges.at(j);
        uint slot = link.base + (due / s.step) % (link.delay / s.step + 1);
        if (ring[slot])
            throw std::invalid_argument("duplicate point ring slot");
        ring[slot] = uint(due);
    }
    status->reserved = s.pending.size();

    BatchResult result;
    result.samples.reserve(ticks * monitors);
    uint blits = 0;
    size_t blit_bytes = 0;
    for (uint first = 0; first < ticks; first += s.chunk) {
        @autoreleasepool {
            auto command = [queue commandBuffer];
            if (!command)
                throw std::runtime_error("point command buffer unavailable");
            auto transfer = [&](bool upload) {
                auto blit = [command blitCommandEncoder];
                if (!blit)
                    throw std::runtime_error("point blit encoder unavailable");
                for (uint j : {1u, 6u, 7u, 12u}) {
                    if (!sizes[j])
                        continue;
                    [blit copyFromBuffer:(upload ? host[j] : gpu[j]) sourceOffset:0
                                toBuffer:(upload ? gpu[j] : host[j]) destinationOffset:0 size:sizes[j]];
                    ++blits;
                    blit_bytes += sizes[j];
                }
                [blit endEncoding];
            };
            if (s.private_state && !first)
                transfer(true);
            const uint stop = std::min(first + s.chunk, ticks);
            auto encode = [&](id<MTLComputePipelineState> kernel, uint count) {
                auto encoder = [command computeCommandEncoder];
                if (!encoder)
                    throw std::runtime_error("point batch encoder unavailable");
                [encoder setComputePipelineState:kernel];
                [encoder setBytes:&args length:sizeof(args) atIndex:0];
                for (uint j = 1; j <= 13; ++j)
                    [encoder setBuffer:gpu[j] offset:0 atIndex:j];
                auto w = kernel.threadExecutionWidth;
                [encoder dispatchThreadgroups:MTLSizeMake((count + w - 1) / w, 1, 1)
                        threadsPerThreadgroup:MTLSizeMake(w, 1, 1)];
                [encoder endEncoding];
            };
            for (uint frame = first; frame < stop; ++frame) {
                args.frame = frame - first;
                args.now = s.start + frame * s.step;
                encode(gather, n);
                if (m)
                    encode(scatter, m);
            }
            if (s.private_state && stop == ticks)
                transfer(false);
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted)
                throw std::runtime_error("point batch command failed");
            record_time(command);
            ++submits;
            if (status->error)
                throw std::runtime_error("point batch aborted, device error " +
                                         std::to_string(status->error));
            // A complete chunk owns the staging tile until its timestamped
            // samples have been copied. Backpressure precedes the next submit.
            for (uint k = 0; k < (stop - first) * monitors; ++k) {
                const auto &sample = samples[k];
                if (sample.time != s.start + (first + k / monitors + 1) * s.step)
                    throw std::runtime_error("stale point sample");
                result.samples.push_back({sample.voltage, sample.charge});
            }
        }
    }
    elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now() - begin).count();

    if (status->emitted > 32768 || status->reserved > 32768 || status->arrived > status->reserved)
        throw std::runtime_error("point event count mismatch");
    for (uint k = 0; k < status->emitted + status->arrived; ++k) {
        const auto &e = log[k < status->emitted ? k : 32768 + k - status->emitted];
        if (e.time % s.step || !std::isfinite(e.offset) ||
            (k < status->emitted ? e.offset < 0 : e.offset != -1))
            throw std::runtime_error("invalid point event");
        result.events.push_back({e.time, e.index, e.offset});
    }
    // Only the returned trace uses this ordering. Simulation never reads the log.
    std::sort(result.events.begin(), result.events.end(), [](auto &a, auto &b) {
        return std::tie(a.time_us, a.index) < std::tie(b.time_us, b.index);
    });
    for (size_t j = 0; j < s.learning.size(); ++j) {
        auto &x = s.learning[j];
        const auto &value = learning[j];
        const auto &r = s.rules[j];
        if (r.rule == PlasticRule::fixed || r.mask == PlasticMask::freeze || s.retired == j)
            continue;
        if (!std::isfinite(value.weight) || !std::isfinite(value.credit) ||
            !std::isfinite(value.pre) || !std::isfinite(value.post) || !std::isfinite(value.slow))
            throw std::runtime_error("nonfinite learning state");
        // Preserve host precision for a weight that never changed on the device.
        if (value.weight != narrow(x.weight))
            x.weight = std::clamp(double(value.weight), r.low, r.high);
        x.pre = value.pre;
        x.post = value.post;
        x.slow = value.slow;
        x.credit = value.credit;
        x.clips = value.clips;
    }
    s.pending.clear();
    for (uint j = 0; j < m; ++j) {
        if (!std::isfinite(currents[j]))
            throw std::runtime_error("invalid final current");
        s.currents[j] = currents[j];
        auto &link = edges[j];
        uint depth = link.delay / s.step + 1;
        for (uint k = 0; k < depth; ++k) {
            uint t = ring[link.base + k];
            if (!t)
                continue;
            if (t < s.until || t > s.until + link.delay || t % s.step ||
                (t / s.step) % depth != k || !s.pending.emplace(t, j).second)
                throw std::runtime_error("stale point delivery");
        }
    }
    if (s.pending.size() + status->arrived != status->reserved)
        throw std::runtime_error("lost or duplicate point delivery");
    for (uint i = 0; i < n; ++i) {
        auto &cell = cells[i];
        if (!std::isfinite(cell.voltage) || (p.spiking && cell.voltage >= p.threshold) ||
            (cell.hold && (cell.hold <= s.until || cell.hold > s.until + s.refractory ||
                           cell.voltage != args.model.reset)))
            throw std::runtime_error("invalid final point state");
        s.held[i] = cell.hold;
        s.voltage[i] = cell.hold ? p.reset : cell.voltage;
    }
    result.placement = {
        {"backend", "metal"}, {"role", "resident"}, {"device", device.name.UTF8String},
        {"fallback", false}, {"precision", "fp32"}, {"storage", s.private_state ? "private" : "shared"},
        {"library_sha256", library_hash}, {"ticks_per_buffer", s.chunk},
        {"command_buffers", submits + probes}, {"layout_dispatches", probes},
        {"gpu_seconds", timestamps ? Json(gpu_seconds) : Json(nullptr)},
        {"dispatches", ticks * (m ? 2 : 1)}, {"elapsed_ns", elapsed},
        {"pipelines", {{gather_kernel, {{"width", gather.threadExecutionWidth}, {"dispatches", ticks}}},
                       {scatter_kernel, {{"width", scatter.threadExecutionWidth}, {"dispatches", m ? ticks : 0}}}}},
        {"blits", blits}, {"blit_bytes", blit_bytes}, {"peak_buffer_bytes", peak},
        {"plasticity_bytes", sizes[11] + sizes[12] + sizes[13]}, {"sample_tile_bytes", sizes[10]}, {"ring_slots", slots}, {"reserved", status->reserved}, {"consumed", status->arrived},
        {"host_operations", {"compile", "checkpoint", "order_trace"}}};
    return result;
}
