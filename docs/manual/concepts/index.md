# Concepts

This part explains the model TheGreyCow uses, in the order you need it. Each
page builds on the previous one. You do not need to read the formulas to use
TheGreyCow; they are there for whoever wants to check a number.

## Why coins need a family tree

A Bitcoin transaction shows which coins it spends and which coins it
creates. Anyone reading the blockchain can follow those links, and analysts
add a few assumptions on top. The most important one is the **common input
heuristic**: all the coins spent by an ordinary transaction belong to the
same person. Spend two coins together and, from then on, everything that
came before either of them is tied together.

That has two consequences for privacy:

1. **Merging origins.** If one coin came from an exchange that knows your
   name and another from a cash trade, spending them together tells the
   exchange (and anyone it shares data with) about the cash coin. The link
   is permanent.
2. **Undoing a coinjoin.** A coinjoin is one transaction made together with
   other people. Many of its outputs have the same amount, so nobody can
   tell which output belongs to which input. Its privacy only lasts while
   you keep the outputs apart. Spend two of them together, or one with the
   coin that went into the round, and an analyst can undo part of the
   mixing.

--8<-- "docs/manual/assets/diagrams/coinjoin-round.svg"

Only transactions with other real people break links. Moving funds between
your own addresses does not.

## What TheGreyCow keeps for each coin

- Its **lineage**: the family tree of transactions that led to it, back to
  the deposits that came from outside. Those deposits are its **founders**.
  Each one has an origin **class** (KYC, cash, and so on), and each class
  belongs to a **traceability group**. See [Lineage](lineage.md).
- Its **anonymity set**: among how many possible origins it hides, for each
  kind of observer. See [Anonymity sets](anonset.md).
- What happens to that number if it is spent together with other coins. See
  [Merging coins](merging.md).
- Whether it has been mixed enough to spend, and how many more rounds it
  needs. See [Maturity](maturity.md).

The [genome](genome.md) is the summary of all of this for one coin, as the
command line and the desktop app show it. If some of your coins were
revealed, for example in a data leak, see [Revealed coins](revealed.md).

## The rules

When you ask about a set of coins, TheGreyCow checks it against ten rules,
R0 to R9, and gives the most severe verdict any of them reaches. From
mildest to most severe, a verdict is **permit**, **information**,
**warning**, **strong warning** or **block**. A block means TheGreyCow will
not propose that spend. The pages of this part refer to the rules by
number, so here they are in one place.

| Rule | It looks for | Verdict |
| --- | --- | --- |
| R0 | A deposit without an origin label, or the change of a payment whose recipient you have not described | Block, until you label it |
| R1 | Coins of different traceability groups, or of two groups your profile keeps apart | Block |
| R2 | A mixed coin with the toxic change of its round, or with a coin from before the mix | Block |
| R3 | A mixed coin that has not been mixed enough yet (it is not **mature**) | Block; it can be turned off in a custom profile |
| R4 | Two outputs of the same coinjoin round | Strong warning; block in Maximum privacy |
| R5 | Two origins of the same group linked for the first time | Information, or higher if it costs many bits |
| R6 | A payment to an address that is already in your history | Strong warning |
| R7 | The change of a payment made with mixed coins: the person you paid knows it is yours | Information, or higher if it costs many bits |
| R8 | Two coins that come from the same coin through different rounds | Like R4 |
| R9 | A mixed coin spent less than about a day after its last round | Information; warning in Maximum privacy; never a block |

Besides the rules, every spend has a **privacy cost**, measured in bits
(see below). The more bits it loses, the more severe the verdict, even when
no rule speaks: under 1 bit it is at most information, from 3 bits on it is
at least a strong warning, in all three built-in profiles.

The three built-in **profiles**, Maximum privacy, Default and Economy, set
how strict all of this is: how mixed a coin must be, what each bit costs in
sats, which groups may meet. You can start from one and change any setting.

## Words used throughout

Anonymity set (anonset)
:   The number of possible origins among which a coin hides. 1 means an
    observer knows for certain where it came from; 50 means they can only
    guess among 50.

Bit
:   A way of counting anonymity on a halving scale: a coin with 32 possible
    origins has 5 bits, and losing one bit halves them. Costs and warning
    thresholds are in bits.

Observer
:   Someone who looks at your coins. TheGreyCow models two: anyone reading
    the blockchain, and the person you pay, who also knows which output of
    your payment was the change. A wallet with
    [revealed coins](revealed.md) has a third one, the leak.

Founder
:   A deposit that came into the wallet from outside: the root of a family
    tree.

Blind link
:   The link between your coin going into a coinjoin and one of the equal
    outputs that came out. An observer can only guess it. Dashed in the
    diagrams.

Transparent link
:   Any other link from a coin spent to a coin created: an observer sees it
    for certain. Solid in the diagrams.

Toxic change
:   What is left of your coin in a coinjoin besides the equal outputs. It
    stays tied to your coin for certain.

Sisters
:   Coins whose mixing would partly cancel out if they were spent together:
    two outputs of the same round, or two coins that come from the same coin
    through different rounds.

PSBT
:   A partially signed Bitcoin transaction (BIP-174): a transaction that is
    complete except for the signatures, so that another wallet can sign it.
