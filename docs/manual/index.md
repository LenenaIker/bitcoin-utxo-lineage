# Bitcoin UTXO Lineage (TheGreyCow)

**TheGreyCow tells you, before you spend, which of your bitcoins should
never be spent together, and why.**

Every time you spend two coins in the same transaction, anyone reading the
blockchain can assume they belong to the same person. That link is public
and permanent. It can tie a coin you bought with cash to your name at an
exchange, or quietly undo the privacy a coinjoin gave you.

--8<-- "docs/manual/assets/diagrams/merge-problem.svg"

TheGreyCow keeps a family tree for each of your coins: where it came from
and which coinjoin rounds it went through. With that tree it can see the
spends that would hurt you, and it stops them.

## What it looks like

You ask whether two coins can be spent together:

```console
$ tgc eval wallet.yaml --coins m1,c1
Verdict: Block
Cost: 6.14 bits (3,068 sats). Chain 6.14, recipient 6.14.
- c1 is the change of the input that produced m1: merging them reveals which of the 100 outputs is yours.
- It cancels the mixing of your coin from Kraken: from 70 possible origins to 1.
```

`m1` came out of a coinjoin, and `c1` is the change that the same coinjoin
gave back. Spent together, they show which output of the round was yours.
The coinjoin would have been for nothing, so TheGreyCow refuses. When a
spend is only risky, not harmful, it warns you instead and explains each
warning in one sentence.

!!! warning "Prototype"

    TheGreyCow is not ready for real funds yet. It has been tested against a
    real Wasabi coordinator and client on a private test network (regtest),
    and its sync and spends on the public test network (testnet4). Until
    1.0.0 is released, use it only with test coins.

## Who it is for

You will get the most out of TheGreyCow if you use coinjoin (today, with
Wasabi Wallet) and your coins come from places that know different things
about you: an exchange that checked your identity, a trade paid by bank
transfer, cash in person. Those are the origins it keeps apart, and the
coinjoin outputs are the coins it keeps from undoing each other.

## What it does

- **Builds the family tree of every coin** from the blockchain, plus a short
  label you give each deposit to say where it came from (for example
  `KYC:Kraken` or `F2F-anon` for cash without giving your name).
- **Measures how well hidden each coin is:** among how many possible origins
  an observer would have to guess. It measures it for anyone reading the
  chain and, separately, for the person you pay, who knows a little more.
- **Checks any set of coins before you spend it,** gives a verdict (permit,
  information, warning, strong warning or block) and explains it.
- **Proposes the cheapest way to pay.** It puts a price in sats on the
  privacy each option loses, adds the mining fee and what the change will
  cost to spend later, and picks the cheapest combination. It writes it as
  an unsigned transaction (a PSBT) for your hardware or offline wallet to
  sign.
- **Tells you which coins to keep out of the next coinjoin round,** so the
  round does not mix what should stay apart.

## What it does not do

- **It never holds your keys,** and it never signs or sends a transaction.
  It reads only your wallet's public keys (its descriptors) and hands the
  unsigned transaction to the wallet that holds the keys.
- **It has no server.** Everything runs on your computer. It reads the
  blockchain straight from Bitcoin nodes, without telling them your
  addresses (with compact block filters, BIP-157/158), or from your own
  node or your own Electrum server. It goes through Tor when Tor is
  running.
- **It is not a coinjoin coordinator or client.** It works next to one
  (Wasabi today) and recommends. It does not decide which coins the client
  registers in a round.
- **It does not hide your funds from an exchange,** nor help anyone get
  around anti-money-laundering checks. An exchange still knows what it sold
  you. TheGreyCow protects you from people who read the blockchain and from
  the people you pay.

## Try it

TheGreyCow is not on PyPI. Get the source code, install
[uv](https://docs.astral.sh/uv/) and Python 3.12, and run the demo from the
source directory:

```sh
uv sync --extra gui
uv run tgc demo
```

The demo opens a desktop window with example wallets kept in memory. You can
look at each coin's family tree, check combinations and add made-up
deposits, coinjoin rounds and payments, without touching the blockchain.

## Where to start

If you want to **use it**, read the [Concepts](concepts/index.md) first: what
the family tree is, how the hiding is measured and why some merges are
blocked. They explain every number TheGreyCow shows. The pages on using the
command line and the desktop app are still being written.

If you want to **build on it**, the [API reference](reference/index.md)
documents every public name of `thegreycow.core`, the pure-Python engine
that the command line and the desktop app are built on. It reads no files
and talks to no network. [Versioning and compatibility](versioning.md) says
what a new release may change.

## Why the name

The idea comes from livestock breeding. Breeders keep a studbook with the
ancestry of every animal so that they never cross two animals that are too
closely related. TheGreyCow keeps the same kind of record for coins, and
avoids "crossing" coins whose link a coinjoin had broken, or coins from
origins you want to keep apart (like a withdrawal from an exchange that
knows your name and a peer-to-peer purchase). That is why the manual speaks of founders,
ancestry and lineage. The numbers themselves come from Bitcoin privacy
research.

TheGreyCow is free software under the Apache-2.0 license.
