# Regtest environment

Bitcoin Core 29.5, electrs 0.11.1, a Wasabi 2.8.5 coordinator and four Wasabi
daemons (`alice`, `bob`, `carol`, and `dave`, which only restores), all in docker and all on regtest. Every
service shares the network namespace of `bitcoind`, because Wasabi in regtest
expects the node and the coordinator on localhost. Ports are published on
127.0.0.1 only. The credentials (`tgc:tgc`) are fixed test values for this
stack: never reuse them on a node of any other network.

```sh
make regtest-up        # build and start (the first build compiles Wasabi)
make regtest           # integration tests (tests/integration)
make regtest-validate  # TheGreyCow against Wasabi, ROUNDS=5 and OUT=regtest/results
make regtest-down      # stop, keep the chain
make regtest-reset     # stop and delete every volume
```

| Service | Port |
| --- | --- |
| Bitcoin Core RPC | 18443 |
| Bitcoin Core P2P, with compact block filters | 18444 |
| electrs | 50001 |
| Wasabi coordinator | 37126 |
| Wasabi daemons (JSON-RPC) | 37128, 37129, 37130, 37131 |

The node serves compact block filters (`-blockfilterindex -peerblockfilters`),
so the integration tests that read the chain run twice, with Electrum and
with the filters (`tests/chains.py`). `harness.py` talks to all of them. The Wasabi wallets hold the only private
keys of the environment; the harness keeps a wallet's mnemonic in memory to
act as the test signer and never prints it. TheGreyCow itself only sees the
public descriptors.

A round takes two to three minutes: the coordinator keeps input
registration open for two minutes, because the Wasabi client does not
register in the last minute of a round.

The validation also sends a mixed coin to itself (Wasabi halves its score
when the transaction confirms, its second analysis pass) and, at the end,
restores the observed wallet from its mnemonic on `dave`. Wallets of one
Wasabi daemon share their transaction store, so `dave` never hosts a wallet
that coinjoins: a restore next to another participant of the same rounds
gives other scores. The v1.0 run is in `regtest/results-v1.0`; the v0.2 one
stays in `regtest/results`, which the reference tests read.

The Wasabi image no longer builds: NuGet flags a dependency of Wasabi 2.8.5
(advisory GHSA-x33c-w48q-qrgc) and the project treats that warning as an
error (`NU1903`). An image built before still works: start the stack with
`docker compose -f regtest/compose.yaml up -d --no-build`.

## Images

`bitcoin/bitcoin` and `getumbrel/electrs` are third-party images (there is
no official Bitcoin Core image), pinned in `compose.yaml` by digest. To
update one, pull the new tag and copy its digest:

```sh
docker pull bitcoin/bitcoin:<tag>
docker image inspect --format '{{index .RepoDigests 0}}' bitcoin/bitcoin:<tag>
```

electrs stays on 0.11.1: the new index of electrs 0.12 needs Bitcoin Core
PR 33657, which 29.x does not include. Review it when Bitcoin Core is
upgraded.

## Why the deposits look alike

Wasabi scores 1 every output whose denomination only one wallet received.
In a round of three inputs, one per wallet, that is every output. So
`scenarios.py` gives the observed wallet and its peers deposits of similar
amounts, and runs several rounds, so that denominations overlap and the
comparison with Wasabi measures something.

## Signing a TheGreyCow PSBT with Sparrow (manual)

Sparrow must run on regtest against the
stack's Bitcoin Core.

Use a plain BIP39 wallet, not a Wasabi one: a Wasabi wallet has a SegWit
and a Taproot account, and a Sparrow wallet signs one script type only.

1. `make regtest-up`. Start Sparrow with `-n regtest`, and in *File >
   Preferences > Server* (*Sparrow > Preferences* on macOS) choose *Private Electrum*, `127.0.0.1`, port `50001`, no SSL
   (the stack's electrs).
2. *File > New Wallet*, *New or Imported Software Wallet*, *Mnemonic Words
   (BIP39)*. Any test mnemonic works on regtest, for example the BIP39 test
   vector (`abandon` eleven times, then `about`, fingerprint `73c5da0a`).
   Keep *Native Segwit* and the derivation Sparrow suggests, `m/84'/1'/0'`.
3. Fund a few addresses of that wallet from the miner (`BitcoinCore.send`
   in the harness) and mine a block.
4. `tgc init --descriptor 'wpkh([<fingerprint>/84h/1h/0h]<tpub>/<0;1>/*)'
   --electrum tcp://127.0.0.1:50001 --network regtest`, then `tgc sync`,
   `tgc label` for each deposit and `tgc send ... --psbt pay.psbt`.
5. In Sparrow: *File > Open transaction > File*, `pay.psbt`. Check that the
   inputs and outputs match what `tgc send` printed, sign and broadcast.
6. `tgc sync` sees the spend.

## Manual walkthrough of the app

A person goes through the flows of the
design in `tgc gui`, on regtest, the way a user would. Only two programs are
used: Sparrow, which holds the keys and signs, and `tgc gui`, which only
reads. `tests/integration/test_gui_regtest.py` runs the same flows without
a person; this walkthrough is for what only a person sees (wording, order,
what is confusing). Write down anything odd as you go.

Every step says what **you** do. What someone else would do in real life
(the exchange or the seller who pays you, the shop you pay, the miners) is
marked **Environment** and is one command of `walkthrough.py`, which holds
no key of your wallet. Nothing in the walkthrough asks you to edit a file.

Part 1 covers flows 1, 2, 5, 6 and 7 with Sparrow only. Part 2 covers
flows 3 and 4 (coinjoin and exclusions) with the Wasabi desktop GUI, which
holds the keys there.

### Before you start

**Environment.** Start the stack and keep a shortcut for the environment,
from the repository folder:

```sh
make regtest-up
alias wt='PYTHONPATH=regtest uv run python regtest/walkthrough.py'
```

**You.** Start Sparrow on regtest (`~/Applications/Sparrow/bin/Sparrow -n
regtest`) and in *File > Preferences > Server* (*Sparrow > Preferences*
on macOS) choose *Private Electrum*,
`127.0.0.1`, port `50001`, no SSL. That is the stack's electrs; with real
money it would be your own node.

### Part 1, Sparrow

1. **A new wallet in Sparrow.** *File > New Wallet*, name `paso11`, *New or
   Imported Software Wallet*, *Mnemonic Words (BIP39)*, *Generate New*.
   Keep *Native Segwit* and the derivation Sparrow suggests. A new wallet,
   not the one of the section above, so no coins from earlier tests show
   up.
2. **Get paid.** In Sparrow, tab *Receive*: take four addresses (*Get Next
   Address* each time).

   **Environment.** Kraken pays a withdrawal to the first two in one
   transaction, a Bisq seller pays to the third and a cash buyer to the
   fourth. Each payment is mined:
   ```sh
   wt pay <address 1>:600000 <address 2>:400000
   wt pay <address 3>:350000
   wt pay <address 4>:250000
   ```
3. **Label in Sparrow, as usual.** Tab *Transactions*: write a label for
   each one in your own words, for example `retirada Kraken`, `compra Bisq`
   and `venta en mano`. Then export them: *File > Export Wallet*, *Labels*
   (BIP-329), to a file such as `~/paso11-sparrow.jsonl`.
4. **Flow 1, create.** `uv run tgc gui ~/tgc-paso11`. The folder must not
   exist yet (if an earlier try left it, use another name), so the app asks
   for the wallet:
   - In Sparrow, tab *Settings*, *Export...*, *Output Descriptor*, copy
     everything it shows and paste it in the app. Sparrow gives three
     descriptors: the app keeps the two-path one (`/<0;1>/*`) and says it
     leaves out the other two, which are its halves.
   - Network `regtest`: while it is still `bitcoin`, the box under the
     descriptors already says the keys are of a test network. Electrum
     comes filled in (`tcp://127.0.0.1:50001`).
   - *Sincronizar*: four coins, all unlabelled, and the header says four
     deposits are left to label.
   - *Importar BIP-329* with the file Sparrow exported. Your words carry no
     class yet, so no deposit is labelled by the import; the message says
     they are a hint and how many coins have a suggestion (three: the cash
     one has none).
5. **Flow 2, label with suggestions.** *Etiquetar depósito*:
   - The first Kraken coin: the app suggests `KYC:Kraken` because your
     label names Kraken. *Usar*, OK, confirm.
   - The second Kraken coin: one button `KYC:Kraken` with two reasons
     under it, the same withdrawal as the coin you just labelled (H1) and
     your label (H2). Accept it.
   - The Bisq coin: it suggests `P2P-trace:Bisq` and says the class
     depends on how you paid. Accept it, or choose `F2F-known` or
     `F2F-anon` if you paid cash.
   - The cash coin: no suggestion (`venta en mano` names no provider).
     Choose `F2F-anon` yourself.
   - The header says no deposit is left, and the list shows each coin's
     origin (`KYC:Kraken`...) on the colour of its group.
6. **Flow 5, pay.**

   **Environment.** The shop gives you an address: `wt address`.

   **You.** Tab *Selector*: amount `300000`, fee rate `2`, the shop's
   address as destination, *Buscar combinaciones*. There are several
   options (each Kraken coin alone, the Bisq coin alone). Click one that is
   not the first: its coins are selected in the list. *Escribir la PSBT de
   la opción elegida*, a new file, confirm.
7. **Sign in Sparrow.** *File > Open Transaction > File*, the PSBT. The
   input must be the coin of the card you clicked, and the outputs the
   payment and the change. *Finalize Transaction for Signing*, *Sign*,
   *Broadcast Transaction*.

   **Environment.** The miners confirm it: `wt mine`.
8. **Flow 6, see it.** *Sincronizar* in the app: the coin you spent leaves
   the list and the change appears. It needs no label: it is yours and
   keeps the group of the coin it came from.
9. **Flow 5 again, the maximum.** **Environment.** `wt address` for another
   shop. **You.** That address as destination, *Escribir la PSBT del
   máximo*: the app selects the coins of the most you can send without a
   serious warning and asks before writing it, with no change. Sign and
   broadcast it in Sparrow as in step 7, **Environment** `wt mine`, and
   *Sincronizar*.
10. **Flow 7, back to Sparrow.** *Exportar BIP-329*: the genome summary is
    unticked. Export to a new file and import it into Sparrow (*File >
    Import Wallet*, *Labels*): the labels now carry the class you chose
    (`tgc:KYC:Kraken` and so on). Export again with the summary ticked and
    look at what Sparrow shows: the label of every unspent coin ends in
    `[tgc ...]`, its genetics, for whoever gets the file. That is why it is
    unticked.

### Part 2, Wasabi

Wasabi plays the part Sparrow played: it holds the keys and runs the
coinjoin. `tgc gui` only reads, says which coins to keep out of the round,
and asks you to confirm the round when it sees it.

1. **Wasabi, ready to use.** **Environment.** Build the GUI once (from the
   same pinned commit as the stack's daemons, into
   `~/.cache/thegreycow/wasabi-gui`, outside the repository) and open it in
   a second terminal, set up for the stack (node, coordinator, regtest, no
   Tor). For a real user this is opening Wasabi:
   ```sh
   make wasabi-gui
   wt wasabi-gui
   ```
2. **A wallet in Wasabi.** *Add Wallet*, *Create a new wallet*, name
   `paso11-wasabi`, any password, and write down the words. A Wasabi
   wallet of an earlier try also works: its coins show up too and are
   labelled the same way. In *Wallet Settings*, tab *Coinjoin*, untick
   *Automatically start coinjoin*: otherwise Wasabi may start mixing before
   you have kept a coin out (step 6).
3. **Get paid.** *Receive* three times. Wasabi asks who knows each address:
   write `Kraken` for the first two and `efectivo` for the third.

   **Environment.** Kraken pays a withdrawal to the first two in one
   transaction and a cash buyer pays to the third. Coinjoin rounds need
   coins of millions of sats on this stack (smaller ones give Wasabi no
   output denomination), hence the amounts:
   ```sh
   wt pay <address 1>:6000000 <address 2>:4000000
   wt pay <address 3>:2500000
   ```
4. **Flow 1, create by keys.** `uv run tgc gui ~/tgc-paso11-wasabi`. Wasabi
   gives no descriptor, so in the app choose the tab *Huella y xpub*:
   - In Wasabi, *Wallet Info* (it asks for the password): copy *Extended
     Master Fingerprint* and the two *Extended Account Public Key*, SegWit
     and Taproot, into the three fields. The keys are the long strings
     (`tpub...` on regtest), not the *Key Path* shown next to them; if a
     path lands in a key field the box below says so.
   - *Cartera* `Wasabi`, network `regtest`. The paths fill in (`84h/0h/0h`
     and `86h/0h/0h`: Wasabi uses coin type 0 on regtest, not 1) and below
     you see the two descriptors the app will store. Accept.
   - *Sincronizar*: three coins, unlabelled.
5. **Flow 2, label.** Wasabi does not export BIP-329, so label in the app:
   the first Kraken coin `KYC:Kraken` by hand; the second one gets the
   suggestion `KYC:Kraken` because it comes from the same withdrawal;
   the cash coin `F2F-anon`.
6. **Flow 4, what to keep out of the round.** Tab *Exclusiones*, *Grupo de
   la ronda* `identificado` (the Kraken coins are the ones to mix). The
   table lists
   the cash coin, with its amount and label and why (`R1`: mixing it with
   the Kraken coins would taint every output). In Wasabi, type `Exclude`
   in the search box at the top and open *Exclude Coins* (the coinjoin
   must be stopped): tick that coin (same amount, label `efectivo`).
7. **Flow 3, the round.** **Environment.** Two other participants with
   funds start mixing:
   ```sh
   wt peers
   ```
   **You.** In Wasabi, start the coinjoin (the play button of the coinjoin
   box).

   **Environment.** Wait for the round with your coins, mine it and stop
   the participants (it takes a few minutes; rounds of the two
   participants alone are mined on the way):
   ```sh
   wt wait-round
   ```
8. **Flow 3 in the app.** *Sincronizar*: the Kraken coins that went into
   the round are gone (Wasabi chooses which coins go into each round, so it
   may be only one of the two), the mixed coins appear, and the cash coin is
   still there. *Candidatas a
   coinjoin*: the round is pending, because the app does not decide on its
   own that a transaction with that shape is a coinjoin. Confirm it with a
   coordinator name (for example `regtest`); the next candidate will come
   with that name filled in. The new coins now carry the round in their
   genetics (tabs *Genoma* and *Árbol*). Select your two outputs of the
   round (the mixed one and Wasabi's change) in *Banco de gasto*: before
   confirming the round, merging them costs nothing and a note says why;
   after, it is a block (`R4`: they came out of the same round).

The GUI keeps its wallets in `~/.cache/thegreycow/wasabi-gui-data`; they are
regtest wallets for the walkthrough only.
