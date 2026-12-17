# Bitcoin UTXO Lineage (TheGreyCow)

**TheGreyCow tells you, before you spend, which of your bitcoins should not
be spent together, and why.**

It is a read-only companion for a Bitcoin wallet that keeps a family tree for
every coin (UTXO): where it came from (an exchange that knows your name, a
P2P trade paid by bank transfer, cash) and which coinjoin rounds it went
through. With that tree it blocks, or warns about, spends that would undo a
coinjoin or link coins from origins you want to keep apart.

**Everything runs locally.** Your labels, your history and every calculation
stay on your machine, in an encrypted directory. There is no server, no
account and no telemetry. The only network traffic is reading the chain, from
Bitcoin nodes or an Electrum server you choose.

```console
$ tgc eval tests/scenarios/E02.yaml --coins m1,c1 --lang en
Verdict: Block
Cost: 6.14 bits (12,271 sats). Chain 6.14, recipient 6.14.
- c1 is the change of the input that produced m1: merging them reveals which of the 100 outputs is yours.
- It cancels the mixing of your coin from Kraken: from 70 possible origins to 1.
```

![Family tree of three coins in the desktop app: two Kraken withdrawals and a Bisq purchase are merged, then go through a coinjoin round that leaves two mixed coins and a toxic change](docs/images/lineage-tree.png)

The Python package is `thegreycow` and the command is `tgc`.

## Status: unmaintained

This is an unfinished personal project, published as is and no longer
maintained. Issues and pull requests may never get an answer.

- It has been tested on regtest and briefly on testnet4, **never on
  mainnet**. Tor support has not been tested against a real Tor network.
- The code has not had an external security review.
- Some design proposals were never settled, and three regtest integration
  tests and the regtest Wasabi image are known to be broken.

The software is provided "AS IS", without warranties or conditions of any
kind; see sections 7 and 8 of the Apache License 2.0 in `LICENSE`.

## What it does

- **Tracks lineage.** It builds the ancestry of each coin from the chain and
  from a short label you give each deposit, such as `KYC:Kraken`.
- **Measures privacy.** It estimates among how many possible origins an
  observer would have to guess, separately for anyone who reads the chain
  and for the person you pay.
- **Checks a spend before you make it.** It gives a verdict and explains each
  warning in a sentence.
- **Chooses coins.** It proposes the three cheapest combinations for a
  payment, counting lost privacy, fee and change cost in sats, and writes an
  unsigned PSBT.
- **Helps around coinjoins.** It says which coins to keep out of the next
  round, and when a [roundtrip](#roundtrips) is worth its cost.
- **Works with other wallets** through descriptors, PSBT and BIP-329 labels
  (Sparrow, Wasabi).

## What it does not do

- **It does not hold keys or funds.** It reads public descriptors and refuses
  any that contain a private key.
- **It does not sign or broadcast.** The wallet that holds your keys decides
  whether anything is ever sent.
- **It is not a service.** It does not charge fees, mix coins, talk to coinjoin
  coordinators or exchanges, or process transactions for anyone else.
- **It does not hide the origin of funds from an exchange**, or help anyone
  get around anti-money-laundering checks.
- **It does not give advice.** Its warnings and costs are the output of a
  model, not legal, tax or financial advice. You are responsible for
  complying with the laws that apply to you.

## Install and try it

TheGreyCow is not on PyPI. It needs Python 3.12 and
[uv](https://docs.astral.sh/uv/):

```sh
git clone https://github.com/LenenaIker/bitcoin-utxo-lineage.git
cd bitcoin-utxo-lineage
uv sync --python 3.12 --extra gui
uv run tgc demo --lang en
```

The demo opens example wallets in a desktop window. It works in memory: it
does not touch the blockchain or write to the example files. You can look at
the family tree of each coin, check combinations, and add made-up deposits,
coinjoin rounds and payments, which can be undone or exported to a new YAML
file. `tgc demo wallet.yaml` opens your own wallet file, or a directory of
them.

The best one to play with is the wallet in the screenshots. It is made up:
about two years of buying, spending and mixing, early mistakes included.

```sh
uv run tgc demo examples/mature-wallet.yaml --lang en
```

Pick `cj2:0` and `cj2:2` in the list and open the Spend bench to see a blocked
spend, or search for a payment in the Selector.

The examples below write `tgc` for `uv run tgc`. **Output is in Spanish by
default**; every command accepts `--lang en`, and `--json` for scripts.

## Usage

### Create a wallet directory

A wallet lives in an encrypted data directory, created from its public
two-path descriptors (`.../<0;1>/*`):

```sh
tgc init ~/tgc --network regtest --peer 127.0.0.1:18444 \
         --descriptor "wpkh([fp/84h/0h/0h]tpub.../<0;1>/*)"
```

A wallet that shows no descriptors, like Wasabi, can give its master
fingerprint and account xpubs instead. The key origin path comes from
`--wallet standard` (BIP84 and BIP86), `--wallet wasabi` or
`--path KIND:PATH`, and the composed descriptors are printed:

```sh
tgc init ~/tgc --network regtest --electrum tcp://127.0.0.1:50001 \
         --wallet wasabi --fingerprint 73c5da0a \
         --xpub segwit:tpub... --xpub taproot:tpub...
tgc init ~/tgc --fingerprint 73c5da0a --xpub segwit:-   # paste it: out of the shell history
```

### Sync and label

```sh
tgc sync  ~/tgc                           # read the chain, list what needs a label
tgc label ~/tgc                           # suggested origins for unlabelled deposits
tgc label ~/tgc <txid[:vout]> KYC:Kraken  # set the origin of a deposit
tgc label ~/tgc <txid[:vout]> --accept    # take suggestion 1 (or --accept N)
tgc coinjoin list    ~/tgc                # transactions that look like a coinjoin
tgc coinjoin confirm ~/tgc <txid> [--coordinator NAME]
tgc reveal ~/tgc leak-2025 <ref>...       # coins or addresses someone knows are yours
```

A deposit cannot be spent until it has an origin. A coinjoin candidate counts
as a normal transaction until you confirm it.

Labels use BIP-329, so they can be exchanged with Sparrow. The origin is a
`tgc:CLASS[:provider]` word inside the label:

```sh
tgc labels import <wallet> labels.jsonl
tgc labels export <wallet> out.jsonl [--summary]   # the summary reveals the genome
```

### Check and spend

```sh
tgc eval   <wallet> --coins m1,m2 [--to ADDR]   # can these be spent together?
tgc eval   <wallet> --coins m1,m2 --coinjoin    # or registered in one round?
tgc genome <wallet> m1                          # ancestry and privacy of a coin
tgc send   ~/tgc --to ADDR --amount 650000 --feerate 2 --psbt pay.psbt
tgc max    <wallet> --feerate 2                 # most you can send in one transaction
tgc send   ~/tgc --to ADDR --max --feerate 2 --psbt all.psbt
tgc pockets    <wallet>                         # groups of coins to spend together
tgc exclusions <wallet>                         # coins to keep out of the next round
```

`<wallet>` is a data directory, a YAML wallet file (format in
`src/thegreycow/wallet_file.py`) or a test scenario. `~/tgc` means that the
command needs a data directory.

`tgc send` shows the three cheapest combinations with their warnings and
writes the PSBT of the first one (`--option 2` or `3` for the others).
`tgc max` gives two figures, the most without a block and the most without a
serious warning (3 bits or more); `send --max` sends the second one to a
single output, with no change.

`tgc eval` and `tgc send` exit with 1 when nothing can be spent without a
block, and 2 on errors.

### Profiles

Each wallet has an active profile: `strict` (maximum privacy), `standard`
(the default) or `economy` (lower fees), plus your changes over it.

```sh
tgc profile <wallet>                    # which one, and what changed
tgc profile <wallet> --base economy     # start from another profile
tgc profile <wallet> --set a_min=10 --set r1_max_p=1/1000
tgc profile <wallet> --reset            # drop the changes
```

`tgc eval`, `send`, `max` and others accept `--profile` to use another one
just once.

### Roundtrips

**The problem is liquidity.** A wallet can hold enough for a payment and still
not be able to make it. Coins from different groups should not meet, and two
coins that came out of the same coinjoin round are sisters: spending them
together undoes part of the mix, and remixing them separately does not fix
it. In `examples/cartera-completa.yaml`, a payment of 2,400,000 sats is
blocked although the wallet holds far more, because only 2,378,692 can go out
without joining groups.

A roundtrip frees that money. A coin goes out to a service that cannot link
what goes in with what comes out (Fedimint or Cashu ecash, a Monero or Zcash
round trip) and comes back to a fresh address. Several coins can come back as
one.

**What it does and does not do:**

- **It breaks the public link.** On the chain, nothing joins the coin that
  comes back to the ones that went out. The time and the amount can still give
  it away: that is a weak roundtrip (see below). The service sees what you send
  it and what it pays out.
- **You keep the record.** Your labels say which coins went out, through which
  kind of service and which one came back. They stay in your encrypted
  directory, and in the BIP-329 file if you export them. What happens inside
  the service is not recorded: keep its receipts yourself.
- **It does not certify where the money came from.** The record is your own
  statement, not a proof. The coin that comes back keeps the traceability group
  of what was sent: money from an exchange still counts as identified.

TheGreyCow does not talk to those services or hold the hot wallet they need.
It says when a roundtrip is worth it, which coins to send and what it costs,
builds the PSBT of each outgoing coin, and checks the return. It offers one
only when a payment cannot go out without a block (or, in the strictest
profile, without a strong warning), or ahead of time for a planned large
payment, because a roundtrip charges a percentage while a coinjoin costs about
the same whatever the amount. The offer says why: what you want to pay, how
much fits without it and what it costs.

```console
$ tgc roundtrip plan examples/cartera-completa.yaml --amount 2400000 --feerate 2 --lang en
Why: you want to pay 2,400,000 sats and, without a roundtrip, at most 2,378,692 can be paid without a block. With one it fits, for about 14,414 sats (0.6 %).
...
```

```sh
tgc roundtrip plan   ~/tgc --amount 1500000 --feerate 2 [--kind fedimint]
tgc roundtrip new    ~/tgc c1 --kind fedimint --return ADDR   # a new address of your wallet
tgc roundtrip send   ~/tgc c1 --coin <txid:vout> --to SERVICE_ADDR --feerate 2 --psbt c1.psbt
tgc roundtrip list   ~/tgc                 # state, and whether it was strong or weak
tgc roundtrip return ~/tgc c1 <txid:vout>  # a return that did not come to ADDR
tgc roundtrip config ~/tgc --planned 2000000 --fee monero=2.5
```

Each coin goes out alone, whole and without change. A roundtrip is weak when
the return comes back within a week of the last outgoing coin, or with an
amount within 5 % of one of them (both are settings). A weak return keeps the
ancestry of what was sent, as if it had never gone out. A strong return has no
ancestry.

In the labels (`tgc:cut:ID`, `tgc:return:ID`), in wallet files, in the `--json`
output and in the Python API, a roundtrip is called a *cut*.

### Desktop app

```sh
tgc gui ~/tgc
```

It opens the same window as the demo on a real data directory, and offers to
create the directory if it is new. From there you can sync, label deposits,
import and export labels, confirm coinjoins, see what to exclude from a
round, change the profile and settings, and write the unsigned PSBT of the
chosen combination. Anything that writes data asks first.

The Spend bench checks the coins you pick. These two came out of the same
coinjoin, and one is its change, so spending them together is blocked:

![Spend bench tab with two coins selected and the verdict Block: one is the change of the input that produced the other, so merging them reveals which of the 30 outputs is yours](docs/images/blocked-spend.png)

The Selector proposes coins for a payment, with the cost and the warnings of
each option:

![Selector tab with three options for a payment of 1,100,000 sats: two marked Info and one marked Strong warning, each with its coins, cost and explanation](docs/images/payment-options.png)

### Network privacy

By default the chain comes from compact block filters (BIP-157/158): only the
blocks that matter to the wallet are downloaded, so no server sees your
addresses. Transactions that are not confirmed yet are not seen.

- `--peer IP[:PORT]` picks the nodes; by default, the DNS seeds give them.
- `--birthday HEIGHT` shortens the first sync on mainnet.
- `--electrum URL` uses an Electrum server instead. It sees every address, so
  use your own. One outside your machine or local network is only used
  through Tor, unless you allow it with `--allow-clearnet`.
- Tor is used when it is already running (127.0.0.1:9050, or 9150 for Tor
  Browser), also to resolve the DNS seeds. Without it, the nodes see your IP
  but not your addresses, and the sync says so. `--proxy none|IP:PORT`
  changes the proxy.

`tgc net ~/tgc` shows and changes these settings later.

### Encryption

The data directory is encrypted with SQLCipher. `tgc init` asks for a
password, and every command on the directory asks for it again.
`tgc passwd ~/tgc` changes it.

- For scripts, `--password-stdin` reads it from the first line of standard
  input (for `passwd`, the new one goes on the second). It cannot be given as
  an argument or environment variable, since other processes or the shell
  history could show it.
- The password may be empty, but then anyone who copies the directory can
  read it.
- The key is SQLCipher's own derivation (PBKDF2-HMAC-SHA512) of `tgc1:`
  followed by the password, so any SQLCipher tool can open the file.
- **Exported labels, PSBTs and YAML wallet files are not encrypted.**
- `tgc encrypt ~/old` migrates a directory made before encryption existed. It
  deletes the plain files only after checking the copy and asking you.

## Use only the core

Another program can use the engine without the command line, the desktop app
or any dependency. Install the package with `--no-deps` and import
`thegreycow.core`:

```sh
pip install --no-deps "git+https://github.com/LenenaIker/bitcoin-utxo-lineage.git"
```

The core reads no files and no chain: your program describes the wallet and
gets the verdict back. This is the example at the top of this page:

```python
from thegreycow.core import (
    BUILTIN_PROFILES,
    Founder,
    FounderClass,
    Output,
    RoundInfo,
    Tx,
    TxType,
    Wallet,
    evaluate_spend,
)

wallet = Wallet(
    founders={"K1": Founder("K1", FounderClass.KYC, provider="Kraken")},
    transactions=(
        # A withdrawal from the exchange...
        Tx(
            "d1",
            TxType.RECEIVE,
            inputs=(),
            outputs=(Output("u1", 150_000, own=True, founder="K1"),),
        ),
        # ...that goes through a coinjoin with 100 equal outputs.
        Tx(
            "cj1",
            TxType.COINJOIN,
            inputs=("u1",),
            outputs=(Output("m1", 100_000, own=True), Output("c1", 49_000, own=True)),
            round=RoundInfo(k={100_000: 100}, foreign_inputs=99),
        ),
    ),
)

report = evaluate_spend(wallet, ["m1", "c1"], BUILTIN_PROFILES["standard"], lang="en")
print(report.verdict.name)  # BLOCK
for line in report.explanations:
    print(line)
```

Other entry points are `select_coins`, `max_spend`, `pockets`, `exclusions`
and `genome`. `convert` builds the transactions from chain data and detects
coinjoins. Import only from `thegreycow.core`: the other modules are internal
and may change. The [API reference](docs/manual/reference/index.md) covers
every public name. It reads best built, with `make manual-serve`.

The `tgc` command does not work in an install without dependencies.

## How it works

The core (`thegreycow.core`) is pure Python with no network, database or Qt
code: lineage, anonymity sets, merge cost and the rules (R0 to R9). Around it
are the sync with BDK, the encrypted store, the command line and the desktop
app, which use the core only through that module.

- [Concepts](docs/manual/concepts/index.md): the model, step by step.
- [Design document](docs/design.md): rules, formulas and profiles.
- [Reading the core](docs/reading-the-core.md): a guide for auditors, with what
  each folder answers and in what order to read them.
- [Usage simulator](sim/README.md) and [regtest stack](regtest/README.md).
- `make manual-serve` builds the whole manual, with the API reference.

## Ideas for a fork

None of these ideas is built. The order is a judgement of how much each idea would
matter to Bitcoin users in general, most relevant first.

1. **Lineage-aware coin selection in existing wallets.** Every wallet chooses
   coins, and few know that two of them should not meet. The core can already
   be [used on its own](#use-only-the-core); what is missing is a package of
   its own and the integration in a wallet.
2. **Provenance proofs for exchanges and banks.** Let the owner of a coin show
   where it came from, even after a coinjoin or a roundtrip, without revealing
   the rest of the wallet. [How it would work](#how-a-provenance-proof-would-work).
3. **Payjoin.** TheGreyCow recognises payjoins that already happened. It could
   also recommend which coin to contribute when receiving one, and build them.
4. **Origins outside the chain.** Give coins that come back from Lightning,
   ecash or a swap their own origin classes. How traceable they are depends
   on the counterparty and on whether amounts and times match.
5. **A view per observer.** `tgc reveal` already marks coins that someone else
   knows are yours. The next step is to list everything that each exchange,
   merchant or leak knows, and queue those coins together for remixing or a
   roundtrip.
6. **Target coin sizes.** Aim for a useful spread of amounts (1, 2, 5, 10...),
   to avoid both dust and a few oversized coins, and recommend roundtrips
   when one family of sisters would block the payments you expect.
7. **A guard for AI agents that spend bitcoin.** The JSON output, exit codes
   and unsigned PSBTs already suit a check between an agent and the signer.
   It only protects if the signer accepts nothing that skipped the check.

### How a provenance proof would work

The user keeps the full history on their own machine, as TheGreyCow does
today. When they deposit a coin at a bank or exchange, they show the part that
explains that coin, and nothing else.

**What the bank would have**

- A verifier: a program that reads the proof, checks the signatures and
  compares the transactions with the chain, using the bank's own node.
- A nonce for each deposit, a random number to sign, so that an old or copied
  proof is useless.
- Its usual checks (its own rules, an analysis provider), applied only to the
  points where the money entered the user's hands, not to every hop.

It would not need an xpub, a view of the wallet or an account with
TheGreyCow.

**What the user would do**

1. Choose the coin to deposit and ask the bank for a nonce.
2. Export the proof locally. TheGreyCow cuts the history down to the ancestry
   of that coin.
3. Look at what is about to be revealed, and add receipts for the entry points
   (a withdrawal from an exchange, the bank transfer of a P2P trade).
4. Sign the nonce with BIP-322, in the wallet that holds the keys, for each
   address declared as theirs, including those already spent.
5. Send the proof with the deposit, and mark what it shows as revealed, since
   the bank now knows it.

**For example,** a user buys at an exchange, goes through two coinjoin rounds
and deposits one of the resulting coins:

| The bank sees | The bank does not see |
| --- | --- |
| The purchase and its receipt | The balance or the xpub |
| The user's input and output in each round that lead to this coin | Which other outputs of those rounds are the user's |
| Signatures for those addresses | Deposits and payments outside this coin's ancestry |

A roundtrip is shown the same way: the coins that went out and the one that
came back, both already in the local history.

**Limits.** The signatures prove that the user controls the addresses, not
that a given output came from a given input: the chain hides that step, so the
bank relies on the user's statement and on any receipts. Someone could also
sell the history of a clean coin to another participant in the round. To make
that harder, the wallet that does the coinjoin could sign and timestamp a
commitment to its inputs and outputs right after each round. Which signers
support BIP-322 is still to be checked.

Joining coins joins their histories, so the proof gets longer and reveals
more. Coin selection could warn before joining an easily proven coin with one
that is hard to prove.

## Development

```sh
uv sync --python 3.12   # the help tests fail on 3.13, which formats help differently
make check              # ruff, mypy --strict, unit, property and interface tests
                        # (Qt runs offscreen, no display needed)
make regtest-up         # Bitcoin Core, electrs and Wasabi in docker (regtest)
make regtest            # integration tests against that stack
make regtest-down
make dist               # reproducible wheel and sdist of HEAD into dist/
make dist-check         # build HEAD twice in two checkouts and compare the bytes
make manual             # the manual (docs/manual) into site/
make manual-serve       # read it at http://127.0.0.1:8000 (MANUAL_ADDR=IP:PORT)
```

## Dependencies and licenses

The wheel holds only TheGreyCow; pip or uv installs these from PyPI:

| Package | License | Notes |
| --- | --- | --- |
| bdkpython | MIT or Apache-2.0 | BDK and Kyoto (Rust) |
| sqlcipher3 | zlib | Links in SQLCipher (BSD-3-Clause) and OpenSSL (Apache-2.0) statically |
| PyYAML | MIT | |
| PySide6 (`gui` extra) | LGPL-3.0 | Only QtCore, QtGui and QtWidgets are used |

TheGreyCow itself is licensed under Apache-2.0. See `LICENSE` and `NOTICE`.
