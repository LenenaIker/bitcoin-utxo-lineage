# Maturity

A coin that went through a coinjoin is **post-mix**. A post-mix coin is
**mature** when it has been mixed enough to spend under the active profile
(the profile you chose, or your own changes to it):

- its anonset is at least `A_min`, and
- it has at least the minimum number of **blind hops**: the rounds on the
  least mixed path from a founder to the coin. Taking the least mixed path is
  the conservative choice: a coin made from a mixed and an unmixed parent is
  only as mixed as the unmixed one.

--8<-- "docs/manual/assets/diagrams/least-mixed-path.svg"

Rule R3 blocks spending an immature post-mix coin. It can be turned off by
hand in a custom profile, never from the spending screen. A coin that never
went through a coinjoin is not post-mix, and R3 does not apply to it: its
risks are those of merging origins.

| Profile | `A_min` | Minimum blind hops |
| --- | --- | --- |
| Maximum privacy (`strict`) | 50 | 2 |
| Default (`standard`) | 20 | 1 |
| Economy (`economy`) | 5 | 1 |

In a custom profile, `A_min` goes from 5 to 500 and the minimum blind hops
from 1 to 5.

## Rounds still needed

For each immature coin, TheGreyCow estimates how many more rounds it needs.
It assumes that each future round gives the coin one own output, with the
average `k` and foreign inputs of the last 10 rounds of the same coordinator
and amount in the wallet:

```
gain per round = min((k_avg - 1)(1 - s), foreign_inputs_avg)
rounds left    = max(ceil((A_min - A) / gain), minimum hops - hops)
```

The estimate uses the worst observer. The change of a payment has `A = 1`
for its recipient, so it needs rounds too. When the wallet has no earlier
round of that coordinator and amount, there is no estimate.

With about 8 equal outputs per round, as current coordinators give, a coin
matures in the Default profile after about 4 rounds, and in Maximum privacy
after about 14.

If you set the mining fee of a remix round, TheGreyCow also estimates what
the remaining rounds will cost, and warns when that is more than a share of
the coin's amount (2 % by default). The warning suggests a less strict
profile, or spending the coin with R3 turned off on purpose.

## Cooldown

Spending a coin right after its last round makes timing analysis easier.
Rule R9 reports a post-mix coin spent less than 144 blocks (about a day)
after its last round. It never blocks. In Maximum privacy it is a warning
that adds 1 bit to the privacy cost; in the other profiles, a line of
information.
