# Reading the core

A guide for auditors, and for anyone who wants to check what a verdict of TheGreyCow rests on. It says which folder answers which question, in what order to read them and which tests back each part. For the model itself read the [concepts](manual/concepts/index.md) and the [design document](design.md) first.

## Where the boundary is

The core is the folder `src/thegreycow/core`. It imports only Python's standard library, reads and writes no files, opens no connections and never sees a key. Everything else in `src/thegreycow` (sync, encrypted store, PSBT, command line, desktop app) is outside and enters only through `thegreycow.core`, the list of public names in `core/__init__.py`.

`tests/unit/test_boundary.py` checks all of this on every run: what each module imports, that the core loads with BDK, SQLite, YAML and Qt missing, and that nothing outside reaches an internal module.

## What each folder answers

| Folder | Question | Lines |
| --- | --- | --- |
| `core/model/` | What is in the wallet, and where does each coin come from? | 2200 |
| `core/privacy/` | How well is a coin hidden, what does spending it reveal, and what is advised? | 2050 |
| `core/rules/` | Which combinations are blocked or warned about, and why? | 800 |
| `core/select/` | Which coins pay an amount, at what fee, and how much fits? | 1400 |
| `core/cuts/` | Is a roundtrip (a *cut* in the code) strong or weak, and when is one worth it? | 650 |
| `core/presentation/` | How is a result put into words and drawings? | 3000 |

The folders group modules by question. They are not strict layers: the graph, for example, asks `cuts` whether a return inherits the ancestry of what was sent, and `model/detect.py` takes the text of its warnings from `presentation`.

## Recommended order

The first seven steps are enough to follow a verdict from the wallet to the answer.

1. `model/domain.py`: the types. A wallet is a list of transactions; everything else is derived from it.
2. `model/graph.py`: the ancestry graph. The distinction to keep in mind is between **blind** edges (an equal output of a coinjoin) and **transparent** ones (everything else, toxic change included).
3. `model/merge.py`: which rounds a set of coins undoes when they are spent together. Structure only, no numbers.
4. `privacy/params.py` and `privacy/verdict.py`: every number of the model, the profiles, and how bits become a severity.
5. `privacy/anonset.py`: the effective anonymity set of each coin for each observer, and of a set of coins.
6. `privacy/cost.py`: the privacy cost of a spend, in bits.
7. `rules/spend.py`, then `privacy/evaluate.py`: rules R0 to R9, one function each, and `evaluate_spend`, which joins rules and cost. The verdict is the most severe of both.
8. `model/detect.py` and `model/consistency.py`: how chain transactions become a wallet, when one is a coinjoin candidate, and what every wallet must satisfy.
9. `select/__init__.py`, `evaluator.py` and `search.py`: how coins are chosen. Then `genetic.py` (large wallets), `fees.py` and `maxspend.py`.
10. `cuts/cuts.py` and `cuts/cutplan.py`, with `rules/cut.py`.
11. `privacy/exclusions.py` with `rules/coinjoin.py` (what to keep out of the next round), `privacy/pockets.py`, `privacy/suggest.py` and `model/genome.py`.

`presentation/`, `model/lineage.py` (the ancestry tree that is drawn) and `model/edit.py` (assumptions for the demo) decide no verdict. Leave them for last or skip them.

## Claims worth checking, and their tests

| Claim | Code | Tests |
| --- | --- | --- |
| An anonymity set is never below 1, and the worst observer never sees more than Wasabi reports | `privacy/anonset.py` | `tests/properties/test_invariants.py`, `tests/unit/test_wasabi_reference.py` |
| Adding a coin never improves the cost or the verdict | `privacy/cost.py`, `privacy/evaluate.py` | `tests/properties/test_invariants.py` |
| Each rule raises the verdict of the design document | `rules/` | `tests/unit/test_rules.py`, `tests/test_scenarios.py` with `tests/scenarios/` |
| The selector never proposes a blocked combination, and matches an exhaustive search on small wallets | `select/` | `tests/properties/test_selector.py` |
| The maximum never blocks, and matches an exhaustive search | `select/maxspend.py` | `tests/properties/test_maxspend.py` |
| A weak roundtrip counts as if there were none | `cuts/cuts.py`, `model/graph.py` | `tests/properties/test_cuts.py` |
| What the user reads does not change by accident | `presentation/` | `tests/golden/`, compared by `tests/unit/test_golden.py` and `tests/unit/test_golden_data_dir.py` |

The property tests run on randomly generated wallets (`tests/properties/strategies.py`). `make check` runs everything except the integration tests, which need the [regtest stack](../regtest/README.md).

## What the core cannot tell you

- It trusts its input. Labels are what the user declared, and the round data comes from `sync.py` through `model/detect.py`.
- The anonymity sets are estimates of a model with stated assumptions, not measurements of what a given analyst knows.
- Keys, storage and network are outside: see `psbt.py`, `store.py`, `cbf.py` and `net.py`.
