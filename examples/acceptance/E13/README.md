# E13 qualification protocol v1

Use the installed Life recipe and E01 crash fixture. Run under a fresh home and
relocate the installation before launch. Test a 128-byte per-file limit during
initial publication and SQLite reindex in disposable directories. Both operations
must report errors. Require no partial study or temporary publication, intact
original records, exact regenerated Markdown and JSON, valid SQLite rows including
the killed attempt, and exact continuation from tick 12. Compare the installed
CPU migration with the historical BS-009 digest after removing the workers.

For endurance, initialize one periodic 64 by 64 Life world with live coordinates
(1,0), (2,1), (0,2), (1,2), (2,2). Every 64 updates compare all cells with
the initial mask translated by (16,16) per block modulo 64. Require count five,
exact dispatch accounting and constant declared buffer bytes. Warm up for
four blocks. Sample process resident bytes after warmup, at one-second intervals
and at exit. Fail if any sample exceeds baseline by 32 MiB, even transiently.
This engineering allowance covers runtime caching. It cannot exclude smaller
leaks or measure device allocations outside the reported buffers.

CTest runs 3 seconds per backend. Local pilots run 60 seconds. A family endurance
run requires 86,400 measured seconds on its actual GPU. Allow 120 seconds extra
for startup and the last block. Reject the first mismatch, timeout or failed
command, retaining the failure receipt. No automatic retries. A single run
cannot close the separate 72-hour mixed campaign or the release matrix.

## Mixed campaign

One cycle runs Life, Gray–Scott and competing rewrites in order on CPU and
then on the requested accelerator when present. Require strict placement,
endpoints [5, 4], F1 center V within the field fixture tolerance, and two
accepted rewrites. Reindex each campaign, compare both reports byte for byte
and require identical frame digests per backend across cycles. Discard only
the disposable cycle directories. Complete whole cycles until the monotonic
deadline, with 60 seconds per command. CTest runs one cycle. The mixed pilot
requests 60 seconds and the long campaign requests 259,200 seconds. This
exercises one host with serial jobs. It does not exercise E11 network leases.
