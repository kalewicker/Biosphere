# SYS08 · CPU random domains

Biosphere assigns a random word to a logical address. Repeating the address
replays the word. Use the same address for matched events and give unrelated
operations distinct addresses. The [CPU API](../runtime/event_rng.py)
uses the existing [rng.v2 generator](rng-v2.md) with a versioned
`address.v1` mapping for new streams. The two versions refer to different
parts of the calculation.

## Reproduce the thread and sampling check

With the CPU build on PATH, use a fresh output directory.

```sh
biosphere run examples/growth.yaml campaigns/sys08 --set /model/parameters/edge_cap=40
biosphere project lineage campaigns/sys08 --batch 3 --through 5 --keep 9 \
  --threads 1 --export campaigns/serial.json
biosphere project lineage campaigns/sys08 --batch 3 --through 5 --keep 9 \
  --threads 4 --observer-sample 3 --export campaigns/sampled.json
```

Compare `simulation_sha256` in both exports. For the seed 17 example the
expected value is
`643c027a2e63603de929608033f8e7484c72628bd2d5e165fb1173b57abb4f7c`.
It covers the seed, priority domain, admission policy, batch range,
initial births, intervention target and journal, shared count and full
control, sham and suppression records. The outer `sha256` also covers
execution settings, source, format and any observations.

The lineage command accepts 1–32 CPU threads and an observer sample
limit of 0–4096. Defaults are one thread and no sampling. Threads compute
candidate priorities by parent. Collection preserves native parent and
output-slot order. Admission sorts by priority and birth ID. The existing
`h2.priority` draw uses the proposed child's birth identity directly.
This preserves matched priorities even when suppression changes positions.

Before batch T the optional observer ranks live parents by
`Stream(seed, "h2", "observer").word(T, birth_id)` and breaks ties by
birth ID. It records the lowest K parents or the entire frontier if
smaller. Sampling uses the upcoming batch number and never alters the
frontier. The observer can therefore run between two simulated batches
without consuming draws belonging to either batch.

## Address and conversion rules

```python
from runtime.event_rng import Stream

mutation = Stream(17, "cell", "mutation")
choice = mutation.bounded(5, 10, 0, 7, slot=2)
probability = mutation.uniform(5, 10, 1, slot=2)
```

The stream binds a recipe seed in [0, 2³¹), a stable process name and
one of `initialization`, `simulation`, `mutation`, `observer` or `search`.
Use a logical tick and stable site, event or birth identity within that
process. Process names and textual sites match
`[A-Za-z0-9][A-Za-z0-9_.-]{0,63}`. Numeric sites, ticks and local draw
indices are unsigned 64-bit integers. Numeric 1 and textual "1" are
distinct. Child slots and retry counters are unsigned 32-bit integers.
Slot, index and retry default to zero for raw words. All ranges are
checked before hashing. Booleans are invalid integers.

Let H return the lowercase hexadecimal SHA-256 of a compact UTF-8 JSON
array with decimal integers and no whitespace.

```text
key    = H(["address.v1", process, tick, site, slot])
domain = "stream." + purpose
word   = uint64_be(first_8_bytes(SHA256(compact_json(
           ["rng.v2", seed, domain, key, index, retry]))))
```

Use separate slots for siblings and separate indices for draws within
a slot. A bounded draw owns all retries at its index. For a bound B in
[1, 2⁶⁴], reject words at or above 2⁶⁴ − (2⁶⁴ mod B) and increment only
the retry counter. Return the accepted word modulo B. Exhaustion raises
an error. A uniform binary64 value in [0, 1) uses the upper 53 bits
multiplied by 2⁻⁵³. No mutable stream cursor needs checkpointing. The
owner must restore the identity, logical time, slot and any local index
needed to reconstruct an address.

For seed 17, process `h2`, purpose `observer`, tick 5, site 10, slot 2
and index 0, retry zero gives `d2c2517dbbf0454b`. With B = 2⁶³ + 1 the
first word is rejected and retry one gives `7a3f7e560392470d`.

## Verification scope

The [lineage contract](../tests/contract/lineage.py) compares every
priority and admission in all three arms across 1, 2 and 4 threads and
sample limits 0, 3 and 4096, including a restored source. The
[domain tests](../tests/contract/random_domains.py) independently encode
addresses, force four workers into one batch and compare frozen E07 and
E09 word producers under concurrent scheduling and observer traffic.
Those studies retain their original encodings and execution protocols.
The native H2 growth worker itself remains deterministic.

These checks cover the CPU paths above. They do not establish device
parity, speedup, statistical independence, or deterministic replay for
extensions that maintain private random state.
