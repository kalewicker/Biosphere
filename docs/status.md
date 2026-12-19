# First sprint review

| Ticket | Current evidence | Remaining work |
|---|---|---|
| BS-001 | CPU presets, CLI, CTest, source checks and hosted CI configuration | Windows process and build support |
| BS-002 | Three native probe targets, one real Metal receipt | Compile and execute CUDA and ROCm on real runners |
| BS-003 | Two explicit v1 profiles, two-job boundary expansion and invalid recipe checks | General plugin resolution, resource estimation and other study profiles |
| BS-004 | Campaign-local SQLite index rebuilt from immutable attempt records | Project-wide catalog, durable recovery beyond process crashes |
| BS-005 | External integer fixture, timeout, exit, duplicate, malformed, stale and missing output tests | Additional endpoint types and resource controls |
| BS-006 | Crash, bounded retry, accepted selection and coordinator interruption tests | More extensive lease and storage fault injection |
| BS-007 | Offline Markdown and JSON reconstruction for successful and partially failed runs | Broader endpoint types and reporting |
| BS-008 | [Minimal Universe feedback](../examples/acceptance/BS008/) matched the archived R01 graph in full | One fixed case, no live event or checkpoint interface |

The existing runner handled the Minimal Universe trial without another scheduler, retry script or manual results table. The next software milestone is BS-009, the CPU Life worker with canonical snapshots and a tick-12 restore compared at tick 48. Accelerator parity and release qualification remain open.
