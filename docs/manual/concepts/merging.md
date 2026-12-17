# Merging coins

Spending coins together tells an analyst something new: by the common input
heuristic, they have the same owner. So the anonymity set of a set of coins
spent together is not the anonymity set of any one of them. TheGreyCow
works it out again, assuming the analyst now knows they belong together.

## Three merges that undo mixing

Most merges only lose a little. Three kinds can undo a coinjoin, partly or
completely:

--8<-- "docs/manual/assets/diagrams/merge-cases.svg"

a)  **A coin with its toxic change, or with a coin from before the mix.**
    The change of a round is tied to your coin going in for certain. Spend
    a mixed output together with it and the analyst ties that output to
    your coin too: the round counts as if it had a single participant
    (`k = 1`) and gives nothing.

b)  **Two sisters of the same round.** Two equal outputs of the same round,
    spent together, only hide among the participants that could have got
    both of them, which is far fewer than all the participants. The round
    counts with that smaller number, `k_pair`, instead of `k`. When nothing
    says how many could have got both, TheGreyCow assumes the worst:
    `k_pair = 1`.

c)  **Two cousins: coins that came from the same coin through different
    rounds.** Each round hides `m1` and `m2` among many possible owners, but
    an analyst looks for the owners they could have in common, and that is
    only whoever owned `x`. Below that common ancestor, the rounds count for
    nothing. This is the cluster intersection attack (Goldfeder and others,
    PETS 2018). It means that mixing two sisters again, separately, does
    not free them.

Cases a and c are one mechanism seen from two sides. For each pair of coins,
TheGreyCow finds the **anchors** of one of them: the coins of its lineage
that the analyst already ties to the other one, such as a common ancestor,
or a coin known to belong to the same owner as one in the other's lineage.
A round is **exposed** when one of its blind links starts at an anchor (or
below one) and ends outside the anchors. A round exposed for both coins of
a pair is a sister round and counts with `k_pair` (case b); every other
exposed round is cancelled. If two coins come out of the same mixed output,
the merge reveals nothing new about that round.

## The numbers

Even when no round is exposed, each coin added to a spend at least halves
what is left. This is the **floor**, for a set `S` of `n` coins:

```
floor(S) = max(1, min A(u) / 2^(n - 1))
```

where `min A(u)` is the smallest anonymity set among the coins of `S`. Two
coins with 40 possible origins each, spent together, have at most 20.

The result is the smaller of the floor and the anonymity set with the
exposed rounds cancelled or reduced:

```
A(S) = min(floor(S), A with cases a, b and c applied)
```

The result of a, b and c is not halved again by the floor.

## Merges in the past

A merge that already happened is judged with what an observer knew just
before it: the coins known to belong together before that transaction, not
everything learned later.

## What this means in practice

- A coin and the change of its own coinjoin should never meet again; nor a
  mixed coin and a coin from before the mix. Rule R2 blocks both.
- Two outputs of the same round (rule R4), or two coins that come from the
  same coin through different rounds (rule R8), are **sisters**. Merging
  them is always at least a strong warning, and a block in Maximum privacy.
  Mixing them again does not help. What works is spending them in different
  payments, or a roundtrip.
