# Ecological origin and turnover (MET08)

Run the [mixed population](../examples/ecology.json) after a CPU build.

```sh
bin=build/cpu-dev/biosphere
"$bin" project population examples/ecology.json > build/population.json
"$bin" project ecology build/population.json
"$bin" project ecology build/population.json --sample a b c d e
ctest --preset cpu-dev -R '^(ecology_audit|population_history)$' --output-on-failure
```

The [instrument](../engines/coupled/ecology.py) replays the entire
[history](population.md) before computing the census. Five founders,
three births, two immigrants and one death leave nine members. A live
sequence transfer changes a recipient's encoding without adding a member.
The two immigrants carry four units into the system, increasing total
inventory from ten to fourteen.

## Event order

Wrap one ordinary agent phase in a step with `phase` and `ecology` fields.
All changes commit together. The regular phase settles first. Births read
the opening genomes, even if the same parents later receive transfers.
Only agents present at the start and still alive after that phase may
merge or exchange sequences. New agents first act on the following tick.

1. Each entry in `mergers` is an ordered pair of disjoint sequence agents.
   Both retire. Their successor concatenates their sequences, sums their
   stores and takes the first population label. Other components and
   learned or transient fields reset. Pending deliveries to the retired
   identities are cancelled. The successor ID depends on tick and pair.
   Each merger reduces the census by one. Its two inputs remain visible
   as merger sources, separate from reproductive parents and deaths.
2. Each entry in `transfers` inserts a donor segment at the recipient's
   zero-based `at` position. All reads use opening coordinates `start`
   and `length`. Each recipient accepts at most one transfer per tick.
   Reciprocal transfers therefore read the same snapshot. The audit
   separates live transfers from transfers at conception.
3. Each entry in `arrivals` supplies a source name, event name and agent
   without an ID. Tick, source and event determine the immigrant ID.
   Each immigrant starts a local lineage with unknown external ancestry.
   The store posts once as external input. Inventory equals all world
   stocks plus all agent stores. The closing inventory must equal opening
   inventory plus arrivals, including for exact rational balances.

## Interpreting the measurements

**Reproduction.** Declare `eligible` as unique opening IDs, including all
primary parents who attempted a birth. Each ID represents one opportunity.
The example has three viable births in four opportunities. Rejections
consume opportunities. [Selection steps](selection.md) use the funded
roster count at the birth tick and zero opportunities in the preceding
resource phase. Ordinary ticks without eligibility data are listed under
`unmeasured_ticks` and excluded from both numerator and denominator.
A zero denominator yields null.

**Lineage turnover.** Each founder and immigrant defines a distinct root.
A child carries both parents' root sets and a fusion carries both source
sets. Sequence transfers do not transmit membership. Turnover is the
number of roots gained or lost divided by the union of roots represented
before and after a tick. In the example two roots enter and one disappears
among seven distinct roots, giving 3/7. A merger may preserve both roots
even though the census falls.

**Ancestry coverage.** The full reference contains all recorded reproductive
and fusion links across living and retired identities. A link is visible
when both endpoints appear in the sample. The default diagnostic takes
alternating IDs after sorting by a versioned hash of each ID. Pass
`--sample` with explicit IDs to check a particular subset. Coverage is
null when no links exist. Full coverage is relative to this local history
and makes no claim about ancestors outside the recorded world.
