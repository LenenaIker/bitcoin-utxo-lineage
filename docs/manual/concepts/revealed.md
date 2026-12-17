# Revealed coins

A coin can be tied to you **after** you received it. A data leak of an
exchange or a shop lists your addresses next to your name. You published an
invoice. You showed an address to someone. Whoever holds that data no longer
needs to analyse the blockchain to know those coins are yours, and the
blockchain does the rest: it shows everything those coins were spent with.

TheGreyCow cannot undo a leak, but it can stop you from making it worse. You
mark what was revealed, and from then on it keeps the rest of your coins
away from it.

## What you mark

A **revelation** has a name, such as `leak-2025`, and a list of references:

- an **address**: every coin of yours paid to it, spent or not, and any coin
  that comes to it later, even if it has not been used yet;
- a **coin** (`txid:vout`);
- a **transaction** (`txid`): every output of yours in it.

From the command line:

```
tgc reveal DIR leak-2025 ADDRESS TXID:VOUT ...
tgc reveal DIR leak-2025 --file leak.csv
tgc reveal DIR                     # list the revelations
tgc reveal DIR leak-2025 --drop    # undo one marked by mistake
```

The file may be plain text, one reference per line, or a CSV exported from
any spreadsheet: from each row TheGreyCow takes the first cell that is an
address, a `txid:vout` or a `txid`. In the desktop app, select coins and
choose **Mark as revealed…** in the **Coins** menu (or right-click the coin
list), or paste a list, or load the file; it shows what it found before
writing anything.

A leak usually lists many addresses that are not yours. TheGreyCow counts
them and drops them: they are **never stored**, and the file is not copied.

Revelations are kept in the wallet's BIP-329 labels, as a `tgc:rev:NAME`
word, so they travel with an export and survive a restore.

## What a revelation reaches

- **The whole cluster.** Whoever knows one coin is yours knows every coin
  the blockchain already ties to it for certain: the coins spent together
  with it, its change, the coins paid to the same address. That works
  backwards and forwards, and it includes what happened before the leak:
  the blockchain is public.
- **What comes after.** Every coin that descends from a revealed one carries
  the revelation in its [genome](genome.md), as one more founder.
- **Not back through a coinjoin.** Revealing an output of a round does not
  reveal which input was yours, nor the other outputs of the round.
- **Through a coinjoin, diluted.** An output of a round that a revealed coin
  went into is still tied to the revelation, but only with the probability
  the round gives: the coinjoin protects what comes out of it, not the coin
  that went in.
- **Not through a strong roundtrip.** A strong
  [roundtrip](lineage.md#an-origin-is-never-erased) breaks exactly the link a
  revelation is about. A weak one keeps it.

## The leak observer

When a wallet has revelations, TheGreyCow adds a third observer to the
[anonymity sets](anonset.md): the **leak**. It sees the blockchain, like the
chain observer, and it also knows every revealed coin is yours. For it a
revealed coin has `A = 1`, and the rest composes as for the chain. All
revelations are assumed to be in the same hands: leaks get passed around.

An example: a coin with 17.8 possible origins for the chain is revealed and
goes into a round with 49 other participants (`k = 50`). For the chain the
output has `17.8 + 49 × 0.7 = 52.1` possible origins. For the leak it starts
from 1: `1 + 34.3 = 35.3`.

As always, a spend costs what it costs the worst observer. Spending a
revealed coin with a private one costs the private coin's whole anonset for
the leak, plus the link between them.

## What changes in the rules

A revelation is a founder of class **REV**, in the identified group, with
sensitivity 1.0, as high as `KYC`. So:

- a revealed coin is identified, whatever its origin was. With a coin of
  another group, R1 blocks the spend, and coinjoin exclusions keep it out of
  rounds for that group;
- with a coin of the identified group, the link costs the most, even where
  your mixing table lets two exchanges meet: the table says which
  counterparts you do not mind joining, and a leak is someone else;
- two coins of the **same** revelation cost nothing extra to join: the leak
  already ties them.

Nothing here can be relaxed in the settings: the group of `REV` cannot be
moved, and `REV` is not a class you can label a deposit with.

## Undoing

`--drop` (or **Undo the revelation** in the app) removes the marks, and
every verdict goes back to what it was. Use it only for a mistake: if the
data really leaked, it still has.
