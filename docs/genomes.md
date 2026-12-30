# Agent genomes and mutation (EVO01)

Run the [example](../examples/genomes.json) through the [agent phase
engine](agents.md). The agent checkpoint includes the genome. Save the
receipt separately if you need to audit how the child was produced.

```sh
build/cpu-dev/biosphere project agents examples/genomes.json > build/offspring.json
ctest --preset cpu-dev -R '^(genome_variation|agent_phases)$' --output-on-failure
```

The first parent inserts `xy` at position 1 in `ABCD`, producing `AxyBCD`.
Deleting two symbols at position 2 then gives `AxCD`. The second parent
clones its grammar. Synchronous expansion produces A, AB, ABA, ABAAB.
The genome remains A with the original rules.

## Encodings

The [CPU interface](../engines/coupled/genomes.py) exposes required fields
in `SCHEMA`. Call `decode(genome)` to validate and get a detached phenotype
and development cost. All encodings use a nonempty `data` string of up
to 128 letters. Development checks growth before creating an oversized
output. Cost counts input symbols plus the work below. It is an estimate,
independent of the resource grant.

| kind | Interpretation | Additional cost |
| --- | --- | --- |
| direct | Fixed array of ASCII letters | Zero |
| sequence | Variable array of ASCII letters | Zero |
| graph | Node types by index and up to 128 sorted unique `edges` of the form `[source, target, type]` | Edge count |
| grammar | Axiom over up to 16 single-letter `rules` with nonempty replacements and 0–16 synchronous `steps` | Sum of generation lengths after the axiom |
| program | A or B appends that letter, D doubles the output, R reverses it. Final output must be nonempty. | Sum of output lengths after each instruction |

## Birth policy

A genome-bearing parent clones by default. [Inheritance](inheritance.md) can combine two parental intervals before variation. To vary the child, add
`variation` to the birth action with a nonnegative 31-bit `seed` and
up to 16 ordered `edits`. Each edit declares a unique `id`, an `op`
and a rational `chance` as `[numerator, denominator]`. Positions start
at zero and refer to the result of preceding edits.

* `substitute` tests every current data position independently and
  uniformly chooses a different permitted letter on success.
* Other operations draw once per edit. On a sequence, program or axiom,
  `insert` places `value` before `at`. An index equal to the length appends.
  `delete`, `duplicate` and `invert` act on `length` symbols from `at`.
  `transfer` inserts a segment of `length` from `start` in a compatible
  live `donor`'s pre-phase genome at the recipient's `at`.
* `edge` toggles a typed graph edge supplied as `edge`. The `rule`
  operation replaces the production for `symbol` with `value`.

The mutation stream uses the event-derived child ID, tick, edit ID and
site index. Slot zero tests the rate and slot one selects the replacement.
Malformed policies fail the phase. An out-of-range splice or nonviable
development after an edit rejects the conception without retry. The grant
stays with the parent and normal death settlement still applies. Aggregate
`rejections` and individual `conceptions` accompany successful `births`.
Compact mutation logs have a combined 2 MiB limit per phase.

For each conception, pass the pre-mutation genome (the crossover product for two parents), policy, pre-phase
actor map, expected child ID, tick and conception's `variation` log to
`replay`. It verifies the recorded draws, edits and outcome against those
inputs and reapplies accepted edits to a private copy. The receipt
distinguishes encoding changes from changes in the decoded phenotype.
The agent engine still uses explicit actions. These phenotypes do not
automatically determine behavior, fitness or selection.
