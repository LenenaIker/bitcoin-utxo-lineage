# Lineage

## The family tree of a coin

TheGreyCow keeps a family tree of your wallet's transactions and of the
coinjoin rounds your coins went through. Each coin comes from the coins
spent by the transaction that created it, and those come from earlier ones,
back to the deposits that came from outside. A coin's **lineage** is
everything upstream of it in that tree. (Technically, the tree is a
directed acyclic graph: links only go forward in time, and a coin can have
several parents.)

--8<-- "docs/manual/assets/diagrams/lineage-tree.svg"

TheGreyCow does not follow the other people's coins in a round: it counts
them as anonymous founders of that round. That keeps the tree small (a few
thousand transactions at most for a wallet), so every calculation runs on
an ordinary computer.

Each link from a coin spent to a coin created is one of two kinds:

- **Transparent** (solid): an ordinary transaction, or the change of a
  coinjoin. An observer sees the link for certain.
- **Blind** (dashed): from your coin going into a coinjoin to one of the
  equal outputs you got back. An observer can only guess it, with a low
  probability that [Anonymity sets](anonset.md) puts a number on.

## Founders

Founders are where your coins came from: every deposit someone else sent
you. You label them; everything else is worked out from the tree. A label is
a word `tgc:CLASS` or `tgc:CLASS:provider` in the coin's label, for example
`tgc:KYC:Kraken`. Labels follow BIP-329, the label format that wallets such
as Sparrow also read and write, so the same labels can travel between them.

A deposit without a label is **unlabelled**. That is a state, not a class:
rule R0 blocks spending it until you say where it came from. If you do not
know, label it `UNK` on purpose. UNK is a class like the others, treated as
identified because that is the safe assumption.

## Classes and groups

Each founder has a class, and each class belongs to a **traceability
group**: how much the world can know about where the money came from.
Merging coins of different groups would tie the less traced coins to the
more traced ones for good, so rule R1 blocks it.

--8<-- "docs/manual/assets/diagrams/groups.svg"

- The identified group never merges with another one. The only exception is
  a permissive R1, turned on by hand in a custom profile: it lets a merge
  through only when every founder of the other group ends up diluted below
  a threshold (1 in 100 by default).
- The financial trail group and the untraced group are kept apart in the
  Maximum privacy and Default profiles. The Economy profile lets them merge.
  Choosing it, or opening that pair by hand, asks you to confirm a warning
  that the cash would then be tied to the bank trail.

| Group | Class | Typical origin | Sensitivity |
| --- | --- | --- | --- |
| 2, Identified | `KYC` | Withdrawal from a regulated exchange | 1.0 |
| | `ID` | Salary, payment from a client who knows you | 0.8 |
| | `UNK` | Unknown | 0.8 |
| 1, Financial trail | `P2P-trace` | Peer-to-peer trade paid by bank transfer, card or a payment app | 0.6 |
| 0, Untraced | `F2F-known` | Cash in person; the other side knows who you are | 0.4 |
| | `F2F-anon` | Cash without identifying yourself, or by post | 0.3 |
| | `MIN` | Your own mining | 0.2 |

One more class, `REV`, is not an origin: it marks a
[revealed coin](revealed.md). It is always in the identified group, with
sensitivity 1.0, and you cannot label a deposit with it.

The **sensitivity** of a class says how much it hurts to lose privacy on a
coin of that origin: losing it on a KYC coin hurts the most. It weighs the
privacy cost of a spend. It is part of the model: the settings window shows
it but does not let you change it.

Which class goes to which group is a setting: for example, you can put the
financial trail group together with the identified one. The three built-in
groups are the default.

Inside a group, merging is allowed, but it is still a new link between
founders, and it has a cost in bits that the profile turns into a verdict
(rule R5).

## An origin is never erased

Passing through a coinjoin dilutes an origin: an observer can only tie the
coin to it with a low probability. It does not remove it. A coin keeps every
founder of its lineage, and its group is the most identified group among
them, for as long as the coin exists.

The only way to start a lineage afresh is a **roundtrip**. The coin leaves
for a service that cannot link what goes in with what comes out, and comes
back to a new address.

--8<-- "docs/manual/assets/diagrams/trail-cut.svg"

The coin that comes back is a new founder without ancestry, but it keeps
the traceability group of what was sent: a roundtrip hides the path, not the
fact that the money once came from an exchange. A roundtrip whose return
comes back too soon, or with an amount too close to what left, is weak: an
observer could still match the two, so TheGreyCow keeps the ancestry as if
there had been no roundtrip.

The chain no longer shows where that coin came from. Your labels do: they
keep which coins went out and which one came back. That record is your own
statement, not a proof, so a roundtrip does not certify the origin of the
money.

The code, the labels (`tgc:cut:ID`) and the [API](../reference/roundtrips.md)
call a roundtrip a *cut*.

## Payjoins and payments

A **payjoin** is a payment where the person paid also adds a coin of their
own, so that the transaction does not look like an ordinary payment. It
has inputs from two people but is not a coinjoin. If you receive money in
one, the sats that came in are one more founder (it needs a label like any
deposit), merged with your own coin. If you pay in one, it works like an
ordinary payment.

The **person you pay** also knows something: which output of the
transaction was your change. TheGreyCow records that recipient as a founder
of the change, so that the change's genome says who has seen it. You can
say what kind of recipient it was with a `tgc:CLASS` word on the payment's
transaction label; until you do, the change has an unlabelled founder, and
rule R0 asks you to describe it before spending it.
