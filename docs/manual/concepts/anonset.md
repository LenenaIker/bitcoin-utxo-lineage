# Anonymity sets

## What the number means

Imagine an analyst who looks at one of your coins and wants to know where it
came from. If the coin is a deposit straight from an exchange, there is only
one answer. If it came out of a coinjoin with 30 other people, the analyst
has to guess among all of them. The **effective anonymity set** `A(u)` of a
coin `u` is that number of possible origins, as an observer would estimate
it. It never goes below 1.

In bits, it is `log2 A(u)`: a coin with `A = 32` has 5 bits, and losing one
bit halves its possible origins.

From the anonset comes the **attribution**: the probability that an observer
ties the coin to a given founder `f` of its lineage,

```
p_f(u) = 1 / A(u)    if f is in the lineage of u, and 0 otherwise.
```

## Observers

Different people know different things, so each coin has one anonset per
observer, and decisions use the worst one:

- **Chain**: anyone reading the blockchain.
- **Recipient**: the recipient of a payment. Besides the chain, they know
  which output was your change, so the change of a payment has `A = 1` for
  them. Everything downstream of that change composes as it does for the
  chain.
- **Leak**: only in a wallet with [revealed coins](revealed.md). Besides the
  chain, they hold data that ties the revealed coins to you, so those have
  `A = 1` for them.

## An example first

You deposit a coin from an exchange: `A = 1`, everybody involved knows it is
yours. You send it to a coinjoin round where 8 outputs have the same amount,
one of them yours, and other people bring 10 coins.

- Of the 7 other equal outputs, TheGreyCow assumes that 30 % could belong to
  one person posing as several (a sybil), so it counts `7 × 0.7 = 4.9` of
  them.
- Your output now hides among your own origin plus those 4.9:
  `A = 1 + 4.9 = 5.9`.
- A second round of the same kind adds another 4.9: `A = 10.8`. Rounds add
  up, one after the other.

In the Default profile a coin needs `A = 20` to be spent freely, so it takes
about four such rounds. The rest of this page is the same calculation in
general form.

## How the anonset is composed

The anonset is computed from the family tree, transaction by transaction, the way
Wasabi Wallet's `BlockchainAnalyzer` does it, with a few deliberate
differences that make it more conservative.

**Deposit.** A coin you receive has `A = 1`: the sender knows it.

**Ordinary transaction.** Its outputs get the anonset of its inputs merged
together (see [Merging coins](merging.md)). With a single input, that is the
input's anonset.

**Coinjoin change.** The toxic change gets the smallest anonset of your
inputs in the round: it gains nothing.

**Equal output of a coinjoin (blind link).** For one of your outputs of
amount `a`, in a round with `k` outputs of that amount, `j` of them yours:

```
gain      = min((k - j)(1 - s) / j, foreign_inputs)
start     = min A(x)           over your inputs x of the round
start_s   = min (A(x) - P(x))  over your inputs x of the round
A(output) = max(start_s + gain, gain + 1, start)
```

- `k` is the count observed in that round, not a nominal size. Current
  coordinators give from about 5 to 14 equal outputs per amount.
- `s` is the **sybil discount** of the profile (0.3 by default, 0.5 in
  Maximum privacy): the share of the other participants that could be one
  actor in disguise. It turns `k - j` foreign outputs into fewer effective
  ones.
- The gain is capped by the round's foreign inputs, as Wasabi caps it.
- `P(x)` is the **remix penalty** of an input: the foreign outputs of an
  earlier round of the same lineage, of the same amount, that come back into
  this round as inputs. Those participants were already counted once, so
  they are not counted again. The penalty looks back at most 3 levels and
  has no sybil discount, so that TheGreyCow never ends above Wasabi.
- A coinjoin never lowers the anonset you came in with (`start`).

**Payjoin.** Received, its outputs start at `A = 1`, like a deposit: the
payer knows which input was yours. Sent, it is a payment.

Rounds compose by **adding** their gains, not by multiplying them. Adding is
the conservative estimate.

## Never above Wasabi

Next to its own anonset, TheGreyCow computes the one Wasabi would give the
same coin, with Wasabi's rules. The wallet's own figure must never be
higher: each simplification of the model is chosen so that it errs on the
low side. This is checked against a real Wasabi coordinator and client on
regtest.

The anonset is an estimate, not a guarantee. Sybils, mistakes made by other
participants and analysis techniques not modelled here can make the real
one lower. That is why the model discounts sybils, adds instead of
multiplying and takes the worst observer.
