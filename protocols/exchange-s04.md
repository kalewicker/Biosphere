# S04-001 · Selective transport and constructive integration

## Fixed design

Use the S03 laws at 2ea9b27ee0ccdadc330d9a6d5c19010aa13bb75d.
Run seeds 4101–4148 in six arms each. Use the same initial 144 atoms
per block, 16 × 16 grid, sixteen 4 × 4 tiles, ticks 0–384, reduced
cleavage, site heat, survival two and frozen levels. Keep the keyed
within-tile shuffle and 128 oriented reaction slots every transition.

| Arm | After tile shuffle | Reaction matching |
|---|---|---|
| S | No extra movement | Sealed S03 C0 |
| E | Whole-chain exchange | Sealed |
| B | No extra movement | Open for bonds only |
| EB | Whole-chain exchange | Open for bonds only |
| U | No extra movement | Unrestricted S03 C100 |
| P | Exchange chains of length ≥4 only | Sealed |

Exchange uses a separate keyed nearest-neighbor matching. On its
cross-tile edges only, swap an eligible intact molecule with a vacancy
in either direction. Keep identities, atom order and site heat. P uses
a physical size cutoff, with no detector access. S and U must reproduce
S03 on a prior seed. B and EB use U geometry but hold both endpoints
unchanged for any cross-tile hop or cleavage. Internal edges are ordinary.
Thus no fragment transfer or intact migration occurs through those
reaction edges. Wrapping versus holding changes realized opportunities.
E versus S adds movement, so it tests the exchange intervention as a
whole. Measure exposure and persistence without claiming mediation.

## Decisions and diagnostics

Y is any type confirmed at level ≥3 by tick 384. Test E − S (can
exchange alone help?) and EB − B (does exchange help with boundary
bonding available?). For each require a mean gain ≥0.10 across all
48 paired seed blocks AND a one-sided exact sign test p ≤0.025 among
nonzero differences, all ties p = 1. Six wins without losses suffice.
This bounded design has limited sensitivity to smaller effects. P,
U and all secondary outcomes are descriptive. No arm substitution.

Record first level-three and level-four ticks. For both ranks two
and three count pre-reaction clocks with distinct previously confirmed
types anywhere and within a tile. For every matched pair of distinct
types at that rank record both molecule birth tiles, reaction tiles,
tick, identities, types, bond or incompatible ends, survival for two
intervals and right censoring. Include failures. Distinguish surviving
products from new type confirmations. Measure S03 eight-clock precursor
survival and continuous residence, late entries, exchange counts, cross
slots, bonds, hops and cuts, occupied pairs and hot/cold chain–vacancy
exposures. Compare detector to identity census and audit conservation.

Register before fresh seeds. One fresh journal, 288 keys, at most four
workers, 20-minute launch deadline. Stop launching on detected failure,
drain pending tasks, no retries, replacements or early success. Missing
keys, pairing errors, conservation failures, incomplete histories or
detector disagreement block decisions. Preserve starts and outcomes.
Full replay checks reproducibility without increasing sample size.
