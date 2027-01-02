#pragma once

namespace biosphere::metal {
// Scoped to a single worker's main thread. Normal standalone benchmarks
// and direct backend clients always compile independently.
inline thread_local bool preparing = false;
inline thread_local bool reused = false;
} // namespace biosphere::metal
