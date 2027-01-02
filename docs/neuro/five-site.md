# Five-site recording playback

**RED01 is partial.** The installed importer can play a normalized, explicitly selected recording and reject incompatible inputs. The supplied import draft has an empty inclusion list. No approved V4-041 recording, amended calibration or independent pins were available for this check. The historical development failure and subsequent recalibration still need source verification. No historical score has been reproduced.

## Try one synthetic sample

From the repository root with a current build, run the following command. In an installation, substitute the installed binary and the directory under `share/biosphere/examples`. Requires the Python project runtime on a POSIX host with directory-relative, no-follow opens. No simulator, Qt, source-model code or Python dependencies are loaded by the reader.

```sh
build/neuro-metal/biosphere project five-site examples/five-site-synthetic \
  --synthetic --sample 1 \
  --manifest-sha256 c2833c44658287a6169138f0477d5c0e6b1a53781626e45cdc57920f2ab91192 \
  --calibration-sha256 0e30e48fef2c2e195fa2bdcd6084ec85d74c9823544b6e927f21e14828f7694b
```

At 10 ms, the parent at index 0 reads −75 mV in copy 0 and −74 mV in copy 1. Both have four recorded samples. Omitting `--sample` returns the entire episode. A selection filters the output only after validation of both complete traces. It includes the original episode summaries, action and reward even if the selected sample is early. Never feed this output to a learner as an input stream.

The [fixture](../../examples/five-site-synthetic/manifest.json) uses invented voltages, coefficients and source identifiers. It exercises serialization, ordering and rejection. Its values carry no biological interpretation.

## Trust boundary

Use an independently reviewed manifest digest and an independently approved calibration digest. Each pin covers the original file bytes, including whitespace. Recomputing both from an unreviewed directory defeats the provenance check. A digest proves correspondence to pinned bytes. It cannot establish consent, the truth of a partition label or the correctness of a source conversion.

Use a trusted local staging directory containing only the approved export. Keep raw checkpoints, sealed full-cell inputs and private receipts outside version control. The [reader](../../engines/neural/five_site.py) opens four fixed names relative to the selected directory. It never walks the directory, follows file symlinks, invokes source code or resolves paths from the manifest. It rejects hard-linked files, duplicate keys, unknown fields, empty files and nonregular inputs. Metadata files are limited to 256 KiB each and the trace to 16 MiB. A validation failure exits with status 2 and no playback on stdout. Successful stdout may contain private data.

## Accepted recording contract

The versioned JSON subset is a proposed interchange format. Compatibility with the original archive layout is unknown. Preserve source precision and units when normalizing. Document any conversion and obtain independent review before pinning the export. Do not substitute guessed preparation data or rename a synthetic study.

1. [Manifest](../../examples/five-site-synthetic/manifest.json) selects the three payloads by SHA-256. Historical mode requires study `v4_041_reference` and role `historical_regression`. The synthetic switch requires study `fixture` and role `synthetic`. Both modes require read-only access, sealed holdout and disabled integration. Unknown file entries invalidate the manifest before any payload is opened.
2. [Protocol](../../examples/five-site-synthetic/protocol.json) binds the model revision, source and gate-definition digests, ordered site IDs, parent, balancing currents, initial-state digests, explicit units, quadrature identifier, 20 and 30 ms observer windows and 17 ordered levels. The preparation starts at −76 mV without voltage clamp. Each episode resets both copies. Source, gates and initial-state hashes are provenance references only. Their underlying files are never opened.
3. [Calibration](../../examples/five-site-synthetic/calibration.json) binds its revision and scalar coefficients to the role, protocol digest and site order. A changed calibration requires independent authorization. Neither calibration nor observer values are fitted or recomputed.
4. [Trace](../../examples/five-site-synthetic/trace.json) binds the protocol and calibration digests, role and site order. It carries two synchronized copies with distinct IDs. Site vectors retain protocol order. Schedule events contain only site, time and level index. The reader checks initial voltage, monotone clocks through at least 30 ms, nonnegative calcium, signed charges, spike counts, probability normalization, eligibility, weights, selected action and reward. Action and level indices are zero-based. The result preserves identifiers and records the mapping to vector indices.

Playback is limited to one recorded episode. Stochastic bank replay, physical integration, candidate calibration and historical aggregate verification are outside this mode. The full-cell holdout remains sealed.

## Installed regression

```sh
ctest --test-dir build/neuro-metal -R '^neuro_five_site$' --output-on-failure
```

The [contract test](../../tests/contract/neuro_five_site.py) verifies exact trace preservation and checks that invalid metadata fails before reading the trace. It separately exercises changed calibration bytes, swapped sites, malformed input events, duplicate fields, mismatched clocks, redirected files and an unlisted synthetic sentinel. It checks input bytes and modification times after playback.
