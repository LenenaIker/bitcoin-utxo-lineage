# Genome

The **genome** of a coin is the summary of what the model knows about it,
as the command line (`tgc genome`) and the desktop app show it. It is never
stored: it is computed from the family tree and the labels every time.

| Field | Example | What it tells you |
| --- | --- | --- |
| Founders | `KYC:Kraken` | Which outside origins are in its lineage |
| Group | 2, Identified | The most identified group of those founders: which coins it can be spent with |
| Anonset per observer | chain 35, recipient 35 | How well it hides, for each observer (and the leak, when the wallet has [revealed coins](revealed.md)) |
| Wasabi's anonset | 38 | The reference figure, computed with Wasabi's rules; TheGreyCow's own one never exceeds it |
| Blind hops | 2 | Rounds on its least mixed path |
| Toxic | yes or no | Whether it is the change of a coinjoin |
| Diversity | 0.99 | `1 - sum of p_f^2` over its founders, for the chain observer (Simpson's index): 0 when the coin is tied to its only founder for certain, closer to 1 the better it hides |
| Rounds left | 3 | What it still needs to mature under the active profile |

While a founder of its lineage is unlabelled, the coin has no group, and it
cannot be spent (R0).

The genome also lists explanations in plain sentences: what a payjoin in its
lineage did to it, and, when the rounds it still needs would cost more than
the profile's share of its amount, that warning.

## In exported labels

When you export BIP-329 labels with the summary option, the label of each
unspent coin ends with a short form of its genome:

```
[tgc g2 A35 cj2]
```

That is its group, its anonset for the worst observer and its blind hops.
The summary reveals part of the genome to whoever reads the file, so it is
off by default.
