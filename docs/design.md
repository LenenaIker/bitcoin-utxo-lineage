# Genetic UTXO wallet: design document

Nov 5, 2026 · Reviewed November 6, 2026

> Version 2.

## Summary and goals

TheGreyCow assigns each UTXO a genealogy that records its origin and lineage, and prevents signing transactions that combine incompatible coins. The idea comes from genealogical ledger management in livestock and zoos: just as one avoids crossing related animals, one avoids combining coins whose link a coinjoin had broken, and coins from origins with different traceability (KYC, P2P with a banking trail, cash).

The genetic analogy applies to the **structure** (genealogy, founders, ancestry, consanguinity understood as re-combining separated lineages). The **measurements** come from Bitcoin privacy: effective anonset and information an observer learns.

**Goals**

- Derive each UTXO's genealogy automatically from the chain and a few origin labels.
- Prevent fusions that undo a coinjoin or that combine different traceability groups.
- Choose each payment's input entries by minimizing, in a single unit (sats), the lost privacy, the fee, and the change cost.
- Explain each warning in a sentence.
- Work alongside existing wallets (Sparrow, Wasabi) via BIP-329 labels and PSBT.

**Out of scope**

- It is not a coinjoin coordinator: it uses external rounds (Wasabi, JoinMarket or others) and does not choose which inputs the coinjoin client records; it only recommends.
- It does not store private keys or sign: it generates PSBT for a cold wallet.
- It has no server: everything runs locally.
- It does not intend to hide the origin of funds from exchanges or evade AML controls; its purpose is privacy against chain observers and counterparties.

## Privacy concepts

Only transactions with real other people break the link between coins; moving funds between your own addresses does not.

| Concept | What it means | Consequence for the wallet |
| --- | --- | --- |
| Common-inputs heuristic | An observer assumes that all inputs of a normal transaction have the same owner | Combining two UTXOs joins their lineages forever |
| Coinjoin | Transaction between several people with equal-amount outputs | Its equal outputs are linked to your input only with low probability |
| Toxic change | What is left over from your input in a coinjoin | It remains linked to the input with certainty |
| Anonset | Number of possible origins among which a coin hides | Primary privacy measure; in bits, log₂ of the anonset |
| Intersection attack | Combining outputs of different rounds that come from the same origin allows crossing their candidates | Reduces the anonset much more than it appears |
| Sybil | A single actor controls many inputs of a round | The real anonset is smaller than the apparent one |
| Observers | Chain, payee, exchange, coordinator | Each knows different things; the worst case applies |

## Lineage model

### Ancestry graph

A directed acyclic graph with the wallet's transactions and the coinjoin rounds in which it participated. The other participants of a round count as anonymous founders; the full network is not modeled. At most a few thousand nodes: no GPU needed.

Edges are of two types:

- **Transparent** (normal transaction): the observer sees the link with certainty.
- **Blind** (equal-amount output of a coinjoin): the observer can only attribute it to your input with low probability.

Coinjoin change uses a transparent edge.

### Founders, classes and groups

Founders are external origins: each deposit arriving from outside. The user labels them; everything else is derived. Each founder has a **class**, and classes are distributed in **traceability groups** that never mix in strict mode.

| Group | Class | Examples | sens(f) |
| --- | --- | --- | --- |
| **2, Identified** | KYC | Withdrawal from a regulated exchange | 1.0 |
| | ID | Payroll, payment from a client who knows you | 0.8 |
| | UNK | Unknown | 0.8 |
| **1, Financial trail** | P2P-trace | P2P with SEPA or SEPA Instant, Bizum, Halcash, PayPal, Revolut or card | 0.6 |
| **0, No trail** | F2F-known | Cash in person, the counterparty knows who you are | 0.4 |
| | F2F-anon | Cash without identifying yourself, or by mail | 0.3 |
| | MIN | Own mining | 0.2 |

**Payjoin** (since v1.0): a transaction with own and external inputs that is not a coinjoin. If the wallet receives net money in it, that money is one more founder (a virtual root `txid:payjoin`, with R0 until labeled) that joins with the own inputs; otherwise, the external outputs are payments and the change has A = 1 against the payee. It gives no anonset gain.

**Revealed coins** (since v1.0): a revelation (a leak, a published invoice) is a `rev:NAME` founder of class **REV**, in group 2 and with sens 1,0, that is not a root: it enters the genome of every coin whose lineage touches the final transparent cluster of what was revealed, like the payee's founder. A coinjoin dilutes it; a strong roundtrip does not pass it. REV cannot be moved between groups, the mixing table never leaves a pair with REV free, and it is not a class with which a deposit can be labeled. They are marked with `tgc reveal` and saved as `tgc:rev:NAME` words in the labels.

The group partition can be configured in settings (for example, merging groups 1 and 2). A coin's origin **is never deleted**: going through a coinjoin dilutes it, but does not remove it. A roundtrip (see "Roundtrips") breaks ancestry, but does not delete the group either.

### Effective anonset

Each coin u has an effective anonset A(u) per observer, composed as in Wasabi (`BlockchainAnalyzer`):

- **Blind edge**: `A(salida) = max(partida_s + ganancia, ganancia + 1, partida)`, with `partida = min A(x)` and `partida_s = min (A(x) − P(x))` over the own inputs x of the round. A coinjoin never lowers the partida anonset.
  - `ganancia = min((k − j) · (1 − s) / j, entradas_ajenas)`, with k equal-amount outputs of which j are yours. The external-inputs bound is Wasabi's: without it, TheGreyCow could exceed its anonset. The anonset never drops below 1.
  - Current coordinators give 5 to 14 equal outputs per denomination (about 8 on average at kruw.io), not 100. Always use the k observed in each output.
  - Sybil discount: `k_eff = 1 + (k − 1)(1 − s)`
  - Penalties `P(c) = n / j + max P(inputs of the round that created c)`, up to 3 levels: n are the external outputs of a previous round of our lineage that re-enter this one, with the same amount as ours. Without sybil discount, like Wasabi, so the worst observer never exceeds its anonset.
- **Transparent edge**:
  - Against the chain, outputs keep the minimum A of the inputs.
  - Against the payee of a payment, the change has A = 1.
- **Filtration** (only with revealed coins): a third observer who sees the chain and also all revelations. A revealed coin has A = 1 against him; the rest compose as for the chain. The `rev:` founders count in the cost only for this observer.
- **Attribution**: `p_f(u) = 1 / A(u)` if founder f is in the ancestry of u, and 0 otherwise.

Rounds compose by **adding**, not multiplying: that is the conservative estimate.

### Fusing a set of coins

Combining coins is a new observation for the analyst (same owner), so the anonset of the set S is recalculated conditional on the fusion:

- Floor: `A(S) = min A(u) / 2^(n − 1)`
- Also apply the most restrictive of these rules:
  - **a)** S contains toxic change or an ancestry before the mixing: k = 1 in that round.
  - **b)** Two outputs of the same round: use `k_par`, the number of participants that could have produced both.
  - **c)** Outputs of different rounds: blind jumps below the lowest common ancestor (intersection) are nulled. This is what the cluster intersection attack does (Goldfeder et al., PETS 2018): of two coins of the same owner only the common ancestors survive the crossing, so remixing separately does not free two sisters. The only open doubt is saturation with large rounds and many remixings, unmeasured.
- `A(S) = min(floor, A with the rules applied)`: the result of a rule is not divided again.
- Rules a and c are a single mechanism: blind rounds that lie below a point the observer already links with the other coin (common ancestor or cluster companion) are nulled, unless both coins come out of the same blind output. A round exposed for both coins is of sisters and uses `k_par` (1 if the round does not provide it). Past fusions are evaluated with the clusters before that transaction.

### Genome

The "genome" of a UTXO is the derived view shown to the user. It is not saved: it is computed from the graph.

| Field | Example | What it is for |
| --- | --- | --- |
| Founders | {KYC:Kraken} | Which origins it has in its ancestry |
| Group | 2, Identified | With which coins it can be combined |
| Anonset per observer | chain 35, payee 35 | How much privacy it has |
| Blind jumps | 2 | Accumulated coinjoin rounds |
| Toxic | yes or no | Coinjoin change |
| Diversity | 1 − Σp² | Visual indicator (Simpson index) |

## Rules

Before proposing a combination, the rules engine evaluates it. The blocking rules are **restrictions**: combinations that violate them are discarded before optimization. The rest generate warnings, and every accepted warning is recorded in the UTXO's history.

| Rule | Situation | Verdict |
| --- | --- | --- |
| R0 | Unlabeled external deposit | Block until labeled |
| R1 | Coins of different traceability groups | Block (optional permissive mode) |
| R2 | Output mixed with its toxic change, with an ancestry before the mixing, or with a coin of the same transparent cluster as its input | Block |
| R3 | Post-mix coin below A_min or the minimum blind jumps | Block, deactivatable |
| R4 | Sisters of the same round | Strong warning |
| R5 | First-time union of two founders of the same group | Per the bits |
| R6 | Payment to an already-used address or marked as KYC | Strong warning |
| R7 | Change of a post-mix spend (against the payee, the change has A = 1) | Per the bits |
| R8 | Outputs of different rounds with a common ancestor (intersection) | Strong warning |
| R9 | Post-mix coin spent before cooling off | Informational; never blocks |

- A block is only lifted by editing the rule in settings, never from the sending screen.
- R1 and R2 also apply to coinjoin inputs: putting coins of two groups in the same round would contaminate all outputs. Remixing sisters is allowed.
- Since TheGreyCow does not control the coinjoin client, it issues **exclusion recommendations** ("exclude these coins from the next round") to apply with Wasabi's "exclude from coinjoin" option.
- R1 in permissive mode (only in the Custom profile, with a notice when enabling it): groups may be crossed if, after the fusion, every founder of the other group has p ≤ 1/100. The cross counts with sens(f, g) = 1.0.
- "Unlabeled" (R0) is a state, not a class. UNK is a class the user chooses knowingly and can spend.

**Warning severity**

Severity is derived from the measured privacy cost, so the rules serve mainly to explain the warning:

| Privacy cost | Severity |
| --- | --- |
| Less than 1 bit | Informational |
| 1 to 3 bits | Warning |
| 3 bits or more | Strong warning |

R4, R6, R8 and the group cross in permissive mode are always, at minimum, a strong warning. Since v0.6, R4 and R8 block in profiles with the sisters setting in Block (by default, Maximum privacy), with the same bits. Their text says what to do: remixing separately does not free them, and what works is spending them in distinct payments.

## Profiles

Three built-in profiles that are chosen with buttons, like in Wasabi. Pressing one fills in the visible settings; if the user changes any, their profile becomes the starting one plus that change, and is saved that way (not as loose values). A button appears marked only if there are no changes. Each wallet has an active profile. The preferences are adjusted (this table, the warning thresholds and the R1 mode); the model (sensitivities, pair costs, `E`) is shown but not changed.

| Parameter | Maximum privacy (`strict`) | Default (`standard`) | Savings (`economy`) | Range |
| --- | --- | --- | --- | --- |
| Bit price `P_bit` | 20,000 sats | 2,000 sats | 500 sats | 0 to 1,000,000 |
| Sybil discount `s` | 0.5 | 0.3 | 0.3 | 0 to 0.9 |
| Minimum anonset to spend, A_min | 50 | 20 | 5 | 5 to 500 |
| Minimum blind jumps | 2 | 1 | 1 | 1 to 5 |
| Cooling (R9) | Warning and 1 bit of cost | Warning before 144 blocks | Warning before 144 blocks | 0 to 4,320 blocks |
| Maximum inputs per payment | 3 | 20 | 20 | 1 to 20 |
| R1 | Strict | Strict | Strict | Permissive only by hand, with warning |
| R1 permissive dilution threshold | 1/100 | 1/100 | 1/100 | 1/10,000 to 1/10, only by hand |
| Warning thresholds (information / strong warning) | 1 and 3 bits | 1 and 3 bits | 1 and 3 bits | 0 to 10 bits |
| Remix cost warning | 2 % of the amount | 2 % of the amount | 2 % of the amount | 0 to 100 % |
| Identified with identified | Costly | Free | Free | Free, Costly or Block |
| Financial trail with financial trail | Costly | Free | Free | Free, Costly or Block |
| Trail-less with trail-less | Costly | Free | Free | Free, Costly or Block |
| Financial trail with trail-less | Block | Block | Free | Free, Costly or Block |
| Identified with another group | R1 | R1 | R1 | Only permissive R1 |
| Coinjoin siblings (R4 and R8) | Block | Strong warning | Strong warning | Strong warning or Block |

The Savings values are provisional. No button relaxes R1 for the identified group.

**Mix table** (from v0.5): each type of group pair is treated as Free (the link costs 0 bits and leaves an information line), Costly (the model's `sens(f, g)`) or Block (R1). The model numbers do not change, and the loss of anonset is always charged. Opening the financial trail with trail-less pair, also when pressing Savings, repeats the warning that cash ends up tied to the bank trail.

**Coinjoin siblings** (from v0.6): joining two coins from the same round (R4), or that come from the same coin via different rounds (R8), is a strong warning or a block according to the profile. There is no softer option, because the sources do not give a number of rounds after which it is safe. It goes in the Mixes tab.

The values are a reasoned initial proposal. They are validated with the test scenarios.

**Maturity with current coordinators** (November 2026): with about 8 equal outputs per round, a coin matures in Standard after about 4 rounds and in Strict after about 14. Strict is equivalent to Wasabi's "Maximize Privacy" mode; with Whirlpool (5 per round) it is not practical.

- **Maturity progress**: each post-mix coin shows its A, the profile's A_min and the estimated rounds remaining, according to the average k observed in that coordinator's recent rounds for its denomination.
- **Remix cost warning**: if the estimated mining fees until maturity exceeds the configured percentage of the coin's amount, the app indicates it and suggests lowering the profile or spending it with R3 explicitly disabled.

## Coin selection

### Cost function

Everything is expressed in sats. The **bit price** converts privacy: how many sats you would pay in fees to avoid halving your possible origins.

```
Cost(S) = P_bit · [ Σ_f sens(f) · Δbits_f(S) + E · link(S) + warning_bits(S) ] + fee(S) + change_cost(S)

Δbits_f(S) = log2(1 / p_f before) − log2(1 / p_f after)        (founders already present)

link(S)    = Σ over pairs of founders (f, g) joined for the first time:
             sens(f, g) · min(p_f(S), p_g(S))
```

- **Δbits**: what the observer learns when the anonset shrinks (siblings, intersection, consolidation of mixed ones).
- **enlace**: union of lineages that were not previously joined. With mixed coins p is small and weighs little; unmixed weighs in full.
- **E = 10 bits**: a complete union is equivalent to reducing an anonset from about 1,000 to 1.
- **sens(f, g)**: 0.1 between deposits of the same KYC or ID provider; 0.3 between other KYC or ID; 0.5 if UNK is involved or between founders of the same class; 0.7 between different classes of the same group; 1.0 between groups in permissive mode.
- **coste_cambio**: the future cost of spending the change, as in the waste metric of Bitcoin Core.
- **bits_aviso**: fixed penalties from informational rules (R9 in the Strict profile).
- `p_f antes` is the one of the coin of S with the largest anonset that carries f (the one that hid it best). An already-joined pair in the history only pays the difference: `sens(f, g) · max(0, 1/A(S) − ya_vinculado)`, with `ya_vinculado` the largest `min(1/A(c), 1/A(d))` over coins c and d of the same transparent cluster (or the same coin) with f in c and g in d. The `sens(f, g)` cases are applied in this order: different groups, same provider, UNK, KYC or ID, same class, same group. The worst observer wins (tie: the chain).

### Optimizer

1. UTXOs and combinations that violate R1, R2 or R3 are filtered out.
2. **Branch and bound** over subsets up to the profile's maximum inputs, with pruning by amount and with a pairwise Δ matrix as the bound.
3. The best candidates are re-evaluated exactly with the full merge calculation.
4. For very large wallets, a genetic algorithm as a fallback (individual = bit vector, tournament of 3, uniform crossover with repair, mutation 1/n and targeted mutation that removes the most costly input).

The result shows the three best combinations, with their broken-down cost and each one's warnings explained in a sentence. For example: "reduces your possible origins from 99 to 12" or "joins for the first time your purchases from HodlHodl and Bisq".

From v0.6 the user can exclude coins from the Selector: a "Do not use in the Selector" box in the coin list, and `tgc send --exclude` in the CLI (also with `--max`). It only changes what the Selector can choose; the bank, the Pockets and the Maximums still see all. The exclusion is not saved.

From v1.0 unconfirmed coins follow Bitcoin Core's policy: the Selector, the Maximums and the Pockets use confirmed ones and the own trusted change (unconfirmed transaction with all its inputs own and parents confirmed or trusted). What is received from others and what leaves a transaction with foreign inputs waits for its first confirmation. The Selector first searches with only confirmed coins and uses unconfirmed change only if there is no unblocked option; there is no way to force the rest. It is shown on its own line, "Not used until confirmed", separate from the user's line.

### Pockets (v0.3)

Splitting the whole wallet into pockets that can be spent together safely, or planning which coins go to each reshuffle round. It is posed as a weighted graph coloring: the block rules are hard edges and the gradual costs weight them.

### Roundtrips

Remixing does not free the siblings (rule c); only taking the coin to a system that does not allow linking the input with the output (Fedimint or Cashu ecash, Monero, protected Zcash) and bringing it to a new address does. That is a roundtrip; the code, the labels and the API call it a *cut*. TheGreyCow does not integrate those services nor manage the hot wallet: it recommends, prepares the output PSBT and checks the return.

- **When**: if the Selector does not find an unblocked payment (in Maximum privacy, also without strong warning), it proposes the roundtrip that frees it, and `tgc max` shows the maximum with one. The proposal says why: the payment, how much fits without it and what it costs. With the "expected large payment" setting (in sats, empty by default) it warns in advance when synchronizing. Never for dust: a coinjoin costs almost fixed per coin and a roundtrip a percentage of the amount.
- **What**: the smallest amount that frees the payment, from a single group, starting with the most concentrated sibling family. Each coin goes alone, whole and without change, separated in time; several may return as one (consolidation). Different groups in the same roundtrip are R1 in front of the operator; siblings in the same roundtrip, warning. The cost in sats comes from fees the user configures.
- **Return**: each roundtrip is a record with state and reserved return address. The returning coin is a new founder with no ancestry nor siblings, with the union of groups and the most sensitive class of what was sent, and A = 1. If amount and time reveal the output, the roundtrip is weak and the return keeps the ancestry.
- **Weak**: if the first return arrives before 1,008 blocks (a week) since the last output, or if a return transaction is left less than 5 % from any output (Kappos and others, 2018; Béres and others, 2020; Kopyciok and others, 2025). While anything is unconfirmed, it is treated as weak. A weak return receives transparent edges from what was sent and the anonset of that join, as if there were no roundtrip.
- **Cost**: the founders that pass through a strong roundtrip count for the groups (R1), not for the cost in bits: the chain does not tie them to the coin, so spending it shows nothing about them.
- **Data**: a roundtrip lives in the BIP-329 tags (`tgc:cut:ID[:TIPO]` in what was sent, `tgc:return:ID[:TIPO]` in the return or in its address). The return address comes from the user's wallet; TheGreyCow checks that it is own and that it has not been used.

## Architecture

The app is read-only: it knows the wallet descriptor, never the keys, and hands over PSBT for signing outside. All processing happens locally.

```
 External sources            Local core (no keys)                         Output
 ----------------            --------------------                         ------
 CBF / node / Electrum  -->  [Sync BDK] --> [Ancestry graph, SQLite]
   (over Tor)                                       |
 Sparrow (BIP-329)  <---->  [Labels]     ---------->|
                                                    v
                                         [Lineage engine]
                                  founders, anonset per observer
                                                    |
                                                    v
                                         [Rules engine]   constraints and warnings R0-R9
                                                    |
                                                    v
                                         [Selector]   B&B, GA fallback
                                                    |
                                                    v
                                         [PSBT builder]  -->  Cold wallet (signs)
                                                    ^
                                         [CLI, then desktop]
```

| Module | Function |
| --- | --- |
| Sync | BDK over compact filters BIP-157/158 (default), own node or Electrum over Tor |
| Ancestry graph | Transactions, transparent and blind edges, rounds |
| Tags | User-entered origins; BIP-329 import and export |
| Lineage engine | Founders per coin, effective anonset per observer, merge calculation |
| Rules engine | R0 to R9 as constraints or warnings; exclusion recommendations |
| Selector | Cost function and optimization |
| PSBT constructor | Unsigned transaction |
| Interface | Command line (v0.1), desktop (v0.3) |

**Data model**

| Table | Key | Main fields |
| --- | --- | --- |
| utxo | txid:vout | amount, script type, address, height, gastada_por |
| tx | txid | type (normal, coinjoin, payjoin, reception), height, date |
| arista | input → output | type (transparent or blind), optional weight (Boltzmann in small txs) |
| ronda | txid | coordinator, denominations, k per denomination, own outputs per denomination |
| fundador | id | class, provider, method (e.g., Bizum), note |
| ascendencia | utxo, fundador | cache derived from the graph |
| anonset | utxo, observer | A, blind jumps, calculation date (cache) |
| grupo | class | traceability group (configurable) |
| aviso | id | txid or proposal, rule, verdict, explanation, accepted, date |
| perfil | name | parameters |

The `ascendencia` and `anonset` tables are caches: they can be deleted and recalculated from the graph and the tags.

**Technology**

- Python with BDK (bindings `bdkpython`) for descriptors, synchronization and PSBT.
- Encrypted SQLite (SQLCipher).
- Chain reading, in preference order: compact block filters BIP-157/158, own node (Bitcoin Core or Electrum Server), public Electrum over Tor.
- BIP-329 in JSONL to exchange tags with Sparrow and Wasabi.

## Flows, risks and roadmap

**Main flows**

1. **Onboarding**: import the cold wallet descriptor or xpub and, if they exist, the BIP-329 tags.
2. **Origin tagging**: the app lists external deposits without class. While they are untagged they cannot be spent (R0). The app suggests classes (e.g., "looks like a grouped exchange withdrawal") and the user confirms.
3. **After a coinjoin**: detection by shape or by tag of the participating wallet, with user confirmation if there is no tag. The round is created, the anonsets are calculated and the change is marked.
4. **Before a round**: exclusion recommendations for the coinjoin client.
5. **Send**: destination and amount; the engine proposes three combinations with their cost and their warnings, and generates the PSBT.
6. **Signing and broadcast**: in the cold wallet. The app updates the graph when it sees the transaction confirmed.
7. **Export**: genome summary at the end of the BIP-329 tag of each output, like `[tgc g2 A35 cj2]`. The origin class is read from a `tgc:CLASS[:provider]` mark in a deposit tag.

**Risks and limitations**

| Risk | Mitigation |
| --- | --- |
| Estimated anonset larger than the real one (sybils, others' errors) | Discount `s`, sum composition, pessimistic floors, cooling warning |
| Magnitude of the intersection rule | Backed by the literature (cluster intersection attack); saturation with large rounds remains unmeasured, until there are signet or regtest data with more wallets |
| `k_par` difficult to estimate with many denominations | Conservative default value |
| A mislabeled origin contaminates the whole lineage | UNK by default in the identified group; require tagging before spending |
| More groups fragment the wallet | Three groups by default, configurable |
| The app filters addresses when querying the chain | Compact filters by default; own node or Tor |
| The local database reveals the full map if leaked | Encryption at rest with password |
| The exported BIP-329 tag reveals the genome | Warn on export; option to export without summary |
| Shape-based coinjoin detection with false positives | User confirmation and priority to the participating wallet's tags |

**Roadmap**

1. **v0.1**: in-memory core, without network or database: ancestry graph, lineage engine and rules R0 to R9 in Python, with BIP-329 import and command line. Tests with synthetic transactions for the 20 test scenarios (`tests/scenarios`).
2. **v0.2**: SQLite persistence, BDK synchronization, selector (branch and bound and genetic algorithm) and PSBT generation. Validation on regtest with its own Wasabi coordinator: TheGreyCow's anonset must never exceed that of Wasabi's `BlockchainAnalyzer` in the same transactions.
3. **v0.3**: desktop interface with the genealogical tree of each UTXO, pockets and exclusion recommendations for coinjoin.
4. **v1.0**: complete profiles, encryption, compact filters and Tor, and tests with real wallets on signet.

## Distribution

Open source, Apache-2.0 licensed. No per-transaction fees and no server.
