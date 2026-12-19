# BS-008 · Minimal Universe feedback graph

This read-only integration reproduces one existing graph-rewriting trial. The uniform scheduler makes the order of rewrites sensitive to the supplied seed. A different order can give exactly the same active edge count.

## Baseline

The upstream [R01 release receipt](https://github.com/kalewicker/minimal-universe/blob/fc3798d755bec7ec82263303106d474784f7200c/reports/r01-release-parallel.json) pins both the original arm64 executable and a 4,620-case trace. We checked both local files against those hashes before extracting [expected.json](expected.json) from line 3,090, case `[147,"loop1","uniform"]`. The [input](feedback.txt) matches the [upstream example](https://github.com/kalewicker/minimal-universe/blob/fc3798d755bec7ec82263303106d474784f7200c/examples/feedback.txt). The full trace and executable stay outside this repository.

The [adapter](../../../engines/external/adapters/minimal_universe.py) requires seed 20261024, one specific configuration and the simulator digest in the study. It launches the unmodified executable in the attempt output directory. It compares the SHA-256 of the entire sorted, compact JSON graph with a trailing newline against the frozen reference before publishing the edge count. This includes all event choices, producer links, edge identities, allocator state, stop reason and RNG state.

## Run

After the [CPU build](../../../README.md#build-and-run), set `BIOSPHERE_MSRU` to the trusted executable. With the original binary, run from the Biosphere root using a new campaign directory.

```sh
export BIOSPHERE_MSRU="/absolute/path/to/msru"
build/cpu-dev/biosphere run examples/acceptance/BS008/study.yaml campaigns/feedback --engine engines/external/adapters/minimal_universe.py
```

For a different build, use the following regression command. It binds the executable digest in a temporary study and leaves the reference fixed. Python 3.10+ is required for the adapter. CI builds the pinned revision above on both hosts. The offline CTest uses recorded output and injects failures.

```sh
python3 tests/contract/bs008.py build/cpu-dev/biosphere "$BIOSPHERE_MSRU"
```

## Observed result and limits

The original executable produced byte-identical stdout directly and through Biosphere. Both matched the archived graph with 12 events, 13 nodes, 25 active edges, next edge ID 37, RNG state 7681369315931781532 and stop reason `event_cap`. One attempt was allowed, with a five-second wall limit. The direct subprocess took 2.56 ms, the nested simulator took 3.13 ms and the whole adapter attempt took 181 ms on the development Mac. These single observations include process startup and do not estimate sustained performance.

The standard campaign runner handles naming, timeout, indexing and reporting. The report links the original JSON stdout as evidence. The integer endpoint alone cannot establish graph equivalence. Only this one historical case is covered. The adapter has no general graph parameter mapping, typed event stream, checkpoint handshake or intervention support. Recovery works at attempt boundaries. This check makes no scientific claim about structure formation.
