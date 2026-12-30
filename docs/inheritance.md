# Inheritance and environmental carryover (EVO02)

Run the [three-agent example](../examples/inheritance.json) after a CPU build.

```sh
build/cpu-dev/biosphere project agents examples/inheritance.json > build/offspring-evo02.json
ctest --preset cpu-dev -R '^(inheritance|genome_variation|agent_phases)$' --output-on-failure
```

## Reconstruct a birth

The agent that requests a birth supplies the grant and population. Its ID
and tick still determine the child ID. A second parent can supply a segment
and selected state without funding the grant. All genetic sources refer to
the live roster at the start of the phase, including donors retiring at
the end of that phase. Newborns can act from the next phase.

The optional `inheritance` object specifies both `components` and `learned`
maps, plus an optional `cross`. Each map assigns a field to the parent
whose value to copy. An empty map resets the channel. Without this object
a child gets the first parent's components and no learned fields. Transient
values always reset. Each channel supports up to 16 named signed 32-bit
integers. Agent checkpoints preserve those values across a resume.

The `cross` object selects a prefix of the first genome and an interval
of the mate's genome. Both contributions must be nonempty. Coordinates
are zero-based, and lengths count symbols. For sequences the example takes
`ABCD[0:2]` and `wxyz[1:3]`, giving `ABxy`. A shared cut after index 1
takes `wxyz[2:4]` instead, giving `AByz`. Fixed direct arrays require a
shared cut and equal lengths. Other encodings support cloning and
[variation](genomes.md) only.

The example then transfers `QRST[1:3]` into position 2, yielding `ABRSxy`.
The donor contributes no vertical fields. The newborn gets speed 3 from
the first parent and cue 7 from the second. The receipt preserves the
pre-edit intervals, each realized transfer, and the final source of every
data position. Each locus names a parent or edit ID and a source index.
Grammar rules and graph edges use the separate variation log. Rejected
conceptions have no final positions or committed grant.

## Independent controls

The [agent API](../engines/coupled/agents.py) provides two checks.

* `replay_inheritance(state, phase, receipt)` re-executes the phase from
  trusted inputs, checks the receipt, reconstructs each child's symbols
  from the position map, and independently subtracts accepted claims and
  adds death returns to the opening stocks. It returns the verified next
  state. Preserve the original phase and pre-birth checkpoint for this.
* `common_environment(state, child, reference)` makes two new single-agent
  worlds. The resident arm uses the final stocks and the common arm uses
  supplied reference amounts for the same stock names. Both start at tick
  zero with the same specimen and no pending messages or previous agents.
  These are new assay inventories, separate from the conserved birth phase.

In the example the pool starts at 8, pays 5 and receives 1 on donor
death. The [test](../tests/contract/inheritance.py) gives each founder
a request for 7 units. With a starting balance of 2 the resident reaches
6 and the common arm reaches 9. This measures a resource difference.
Agent actions are explicit, so the comparison makes no claim about
learned behavior or reproductive fitness.
