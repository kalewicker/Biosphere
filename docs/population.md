# Population histories (EVO04)

Run the [four-founder example](../examples/population.json) after a CPU build.

```sh
build/cpu-dev/biosphere project population examples/population.json > build/pedigree.json
ctest --preset cpu-dev -R '^(population_history|agent_selection|inheritance)$' --output-on-failure
```

The input contains an [initial agent world](agents.md) and ordered
`steps`. Each ordinary step runs one agent phase. To take a
[selection branch](selection.md), put the resource phase in `phase`, the
selection policy in `selection` and the chosen label in `arm` (ecological,
explicit or null). This step commits a resource tick and a birth tick.
Only the chosen arm enters the pedigree.

An optional [ecology boundary](ecology.md) adds immigrants, live sequence
transfers and pair mergers. Merged sources retire with a successor and
a merger tick. Their lineage can persist through fusion while their
reproductive descendant count remains zero.

## Reading the report

The example census starts at four. At tick 1, a and b have a child.
The donor provides two symbols and dies. The fourth founder's conception
fails and that founder dies too. Three individuals remain. At tick 2,
a produces another child and both a and b die. Two children survive.
The donor and the fourth founder have extinct lineages, even though the
donor's symbols remain in the first child.

* `frames` records committed ticks, opening and closing state hashes,
  creations, rejected conceptions and deaths. Only agents alive at the
  start of a tick can contribute. A child can first reproduce on the next
  tick. A rejected conception has an event ID but creates no individual.
* `parents` describes reproductive descent. Both crossover sources count
  even if later edits replace their symbols. Birth records retain the
  [source intervals and vertical fields](inheritance.md). Transfers list
  the donor, original interval and retained pairs of child and donor
  indices at birth. A subsequent splice can remove the entire transfer.
* `summary.individuals` retains every lifetime and its children, donations
  and rejection count. `living_descendants` counts distinct surviving
  descendants at the last tick, excluding the individual. A shared
  grandchild counts once. `extinct` is the first tick by which the
  individual and all its descendants have died. A null value means the
  branch still has a living member at the observation boundary.

## Continue and verify

Save the original `history_sha256` separately. Supply that value as
`previous_sha256` with a new `steps` list in a continuation file. An empty
list verifies the prefix without advancing time.

```sh
build/cpu-dev/biosphere project population continuation.json build/pedigree.json > build/continued.json
```

The [population API](../engines/coupled/population.py) verifies the pinned
history by replaying the archived inputs before restoring the agent
checkpoint. It then appends new events. The same input phases produce
the same report whether run together or across a restore. `rebuild`
derives lifetimes from founders and committed frames alone. Use `verify`
with a trusted digest to check the full report against its source.

The CPU history supports up to 4,096 ticks and 2 MiB of compact frame
data. CLI files are limited to 4 MiB. A standalone agent checkpoint lacks
earlier parental records, so history starts from declared founders.
