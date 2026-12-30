# Delayed cue evaluation (EVO07 and MET09)

The [evaluation](../engines/neural/evaluation.py) uses the [E09 CPU worker](neural-e09.md)
and compares each returned state and prediction with the Python oracle.
This separate engineering fixture leaves the frozen E09-v1 schedule intact.

```sh
bin=build/cpu-dev/biosphere
"$bin" project learning > build/learning.json
"$bin" project learning --verify build/learning.json
ctest --preset cpu-dev -R '^(delayed_learning|neural_e09)$' --output-on-failure
```

## What the learner sees

At time zero a fixed sensory accumulator loads each of twelve cue bits
as +4 or −4. Each of d distractors adds +1 or −1 per bit. The recall
marker at d+1 reads the signs. The next response from the native readout
is scored. Only training jobs receive feedback. A asks for the original
low bit and B reverses its meaning. The worker receives the accumulated
signs. It has no access to task keys, scores or the distractor sequence.
The accumulator supplies short-term memory, so success cannot establish
that a model learned to maintain the cue unaided.

Each training block contains 64 cases with delays 1 and 2. Each held-out
task has 128 cases with delays 3 and 5 and temporally paired distractors.
Labels balance within each delay. Separate deterministic domains generate
each block. Generation excludes repeated raw cues and repeated readout
inputs across the entire deck. A learner with fewer sensors can still see
repeated projections. All training and intervention states are fixed
before held-out evaluation begins. Probes leave states unchanged.

## Paired controls

Each of eight founders supplies seven trajectories. A six-unit parent
first trains on its own A block. Only its readout weights cross into
the inherited and inherited-frozen arms. Their respective static and
frozen controls receive founder weights on the same six units. Activity,
usage and training counters start fresh. The paired differences in
`contrasts` use inherited minus reset accuracy. The other arms are a
growing learner, the same initial four units held frozen and a growing
learner with shuffled training feedback.

All arms train on A and then B for 64 trials each. The A retest after B
uses no rehearsal. A serialized continuation from the A checkpoint must
reproduce the B endpoint. Replay adds no founder. Each fresh B comparison
starts with the same inherited-state policy and skips the learner's A
training. It receives the same B trials and test budget. Transfer is the
difference in final B accuracy between the sequential and fresh learners.

## Measurements and limits

* Retention change is final A accuracy minus A accuracy immediately after
  training A. Forgetting is the highest earlier probe accuracy on A minus
  final A accuracy. A new peak gives negative forgetting.
* Mastery is the first observed B accuracy of at least 3/4, checked before B
  training and every 16 trials thereafter. Nonlearners retain their observed
  trials and work, with null crossing time and cost. The summary includes
  every founder. In the frozen six-unit control all eight trajectories were
  censored, accounting for 512 B trials and 3,072 unit presentations.
* A lesion removes the unit with greatest absolute weight, breaking ties
  by lowest ID. The sham retains the intact state. Equal-exposure repair
  gives both branches 32 B trials. Equal-work repair gives five damaged
  units 30 trials and six intact units 25. For the four-unit control the
  corresponding budgets are 32 and 24. Work counts active unit presentations,
  excluding the sensory accumulator, topology edits and evaluation.

The [installed test](../tests/contract/learning.py) independently reconstructs
the delayed inputs and held-out actions, checks the 0.8 to 0.6 retention
example and verifies censored and successful mastery costs. These results
describe a fixed delayed binary task and founder set.
