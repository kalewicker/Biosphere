# V4-062 recorded learning scores

Use this reader for the reduced-learning essential delta and its matching Markdown report. It answers a narrow question. Do the saved seed-level probabilities support the reported differences between native and reduced learners? It also preserves the raw-observer negative controls.

Run with a local archive, report and previously approved SHA-256 values for the archive and its internal freeze.json. Keep the audit output private. It contains source identifiers and scores.

```sh
biosphere project learning-062 "$ARCHIVE" "$REPORT" \
  --archive-sha256 "$ARCHIVE_SHA256" --freeze-sha256 "$FREEZE_SHA256"
```

The [reader](../../engines/neural/learning_archive.py) uses only the Python standard library. It checks the exact ZIP inventory, member sizes and hashes, external report bytes, frozen driver digest and matched geometry, source, temperature and history axes. It reads the compact arrays in memory without extraction, pickles or execution of archived scripts. The supplied pins establish byte identity. They cannot authenticate the source by themselves.

## How to read the audit

- The two seed banks, two geometries, fixed and mixed conditions and six model/observer combinations produce 132 scored records. Four additional array packages contain the draws. Each score record has 18 arms and 96 seeds. The number of decisions represented is calculated from the design. Import runs no new decisions.
- The reader checks retained array payloads against the field hashes, then recomputes the pooled and history-standardized means from expected scores. Each mean uses all 96 seeds at a fixed arm, phase, history probe and cue. The stored temperatures and physical lookup identities are metadata. The lookup tables themselves are absent.
- For each comparison the absolute difference is the magnitude of the difference between the two means. The contrast difference first subtracts the intact mean for the same model, phase and cue. The reader takes the largest magnitude across the prescribed conditions. Values in JSON are probability fractions. Multiply by 100 for percentage points.
- The audit compares means and maxima to stored records at absolute tolerance 1e-12. It also checks the rounded comparison, mixed and raw-control rows in the report. Inspect `observer_limits_met` explicitly. An internally consistent archive can report a failed threshold.
- The actual seed arrays and frozen seed lists must agree. The older descriptive seed-policy string is displayed separately and does not select the seed bank.

The importer checks numerical agreement of the recorded comparisons. It does not independently reproduce the underlying learner, every causal qualification gate, reference replay, omitted trajectories, physiological calibration or upstream archive chain. Full lookup replay requires the dependencies identified in the freeze. Physical validation needs separate source recordings.

This is a distinct reference from [V4-041 five-site playback](five-site.md). Never substitute probabilities or learned weights for voltage, calcium and signed channel charge. The [public regression](../../tests/contract/learning_archive.py) uses synthetic inputs only.
