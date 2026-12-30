# Collective reproduction and merger attribution (EVO08)

Run the installed [assay](../engines/coupled/collective.py) and replay its
complete report from a CPU build.

```sh
cmake --install build/cpu-dev --prefix build/installed
bin=build/installed/bin/biosphere
"$bin" project collective build/installed/share/biosphere/examples/collective.json > build/collective.json
"$bin" project collective build/collective.json --verify
ctest --preset cpu-dev -R '^collective_transfer$' --output-on-failure
```

The [fixture](../examples/collective.json) assigns one distinct sequence role
per member. The reference ring defines which predecessor signal each role
requires. Each branch begins with one stored unit per member and eight in
a common pool. The whole and shuffled transfers move identical agents to
a fresh recipient population. The sham serializes and restores the source
in its home context and must reproduce the entire baseline arm exactly.

Each cohort has three ticks. Members signal their successor, request one
unit through the delayed inbox, then give one unit to a clonal child if
funded. Unfunded members die and return their store. Parents that reproduce
remain alive but take no further actions. Children inherit their parents'
relative order, except that the contact control disperses them. The same
three ticks then test the children. A cohort is viable if every member
obtains its unit. A group fission requires a complete parent ring and
a complete, linked, viable daughter ring with the same directed role
adjacencies. A cyclic rotation preserves these adjacencies.

| Arm | First cohort viable | Individual births in first cohort | Confirmed daughter groups |
| --- | --- | ---: | ---: |
| Home baseline | Yes | 4 | 1 |
| Sham transfer | Yes | 4 | 1 |
| Whole transfer | Yes | 4 | 1 |
| Shuffled transfer | No | 1 | 0 |
| Temporary contact | Yes | 4 | 0 |
| Isolated member | No | 0 | 0 |
| Isolated with injected cue | Yes | 1 | 0 |

The rescue sends the expected cue through the isolated member's own
delayed inbox. The isolated failure can therefore be explained by missing
context in this model. With only four pool units the intact daughter
ring also fails the viability check. These are deterministic attribution
controls. The wiring and dispersal rules are authored, so the result
cannot establish spontaneous group formation or selection in nature.

## Reading the evidence

Each arm contains a replayable [population history](population.md),
a cohort record with member IDs and actual parent-to-child mappings,
and observer records of messages, claims, suppressions and remaining
stock. Within an arm, index edge endpoints by identity and tick. Group
IDs use a separate namespace. Descent and resource transfers are recorded
independently of group fission. Fission is credited only at the daughter's
funding tick. Contact alone creates no shared lineage. Compare corresponding
IDs across arms as counterfactuals. The verifier rebuilds the report from
its embedded specification. Preserve the original recipe separately to
check which experiment was requested.

The merger panel uses the [ecology fusion operation](ecology.md) on two
founders. Both retire at tick one. Durability means the fused successor
remains alive through tick three. A retirement control removes it at tick
two. An intact successor pools two units and can fund a two-unit birth.
The assay compares the child's sequence with both founder roles and repeats
the fusion with each founder's store independently withdrawn. Either
withdrawal prevents transmission while leaving a durable successor.
Reducing the grant to one removes that dependency. No fusion earns group
fission credit.
