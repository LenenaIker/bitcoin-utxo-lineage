# Changelog

All notable changes to TheGreyCow are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the version
numbers follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html) as
the manual's "Versioning and compatibility" page defines it: what counts as
public, and what may change in a minor release.

**Model changes** has its own section. A change there breaks no program, but
the same coins may get a different verdict: read it before upgrading.

## [Unreleased]

Nothing has been released yet. The first public release will be 1.0.0.

### Added

- A third example wallet, `examples/mature-wallet.yaml`: about two years
  of a real user, with early mistakes (a consolidation across groups, a
  payment that joined cash and Kraken), several rounds and remixes, sisters,
  a roundtrip, a payjoin, a revealed pool payout, an undeclared payment and
  an unconfirmed withdrawal.
- Versioning policy: semantic versions, the public contracts and how
  deprecations work.
- Revealed coins: `tgc reveal` marks addresses, coins or transactions that
  someone else knows are yours (a data leak, a published invoice), from the
  command line, a text or CSV file, or the desktop app. References that are
  not of the wallet are dropped and never stored. Revelations are kept as
  `tgc:rev:NAME` words in the BIP-329 labels, and `--drop` undoes one.
- In `thegreycow.core`: `ORIGIN_CLASSES`, `REVELATION_NAME`,
  `revelation_founder` and `is_revelation_founder`, `Wallet.revealed`,
  `FounderClass.REV` and `Observer.LEAK`. Wallet files accept a `revealed`
  section.

### Changed

- Trail cuts are now called **roundtrips**: `tgc cut` is `tgc roundtrip`,
  without an alias, and the help, the messages, the desktop app and the
  manual use the new name. The labels (`tgc:cut:`, `tgc:return:`), the wallet
  files, the fields of `--json` and the names of `thegreycow.core` do not
  change.
- When TheGreyCow proposes a roundtrip (`tgc roundtrip plan`, `tgc send`, the
  notes of `tgc sync` and the desktop app), it says why: the payment, how much
  fits without one and what it costs. New in `thegreycow.core`: `needed_line`.
- The core is now the folder `thegreycow/core`, with its modules grouped by
  topic. `thegreycow.core` exports the same names; the internal modules have
  moved. `docs/reading-the-core.md` is a guide to read it.
- `tgc` help follows `--lang`, Spanish by default like the rest of the
  output: the help texts and argparse's own headings and errors.
- `tgc profile` names the mixing table values in words ("libre", "con
  coste", "bloqueo", "aviso fuerte") instead of `free`, `cost`, `block` and
  `warn`. The `--set` lines keep the values that are written.
- `tgc roundtrip config` lists the fee of each kind of roundtrip under a heading, with
  the kind's name ("Fedimint", "Otro").
- `tgc net` shows what applies to the source: the Electrum server and
  whether it may be used without Tor, or the compact filter nodes ("those
  the DNS seeds give" when there are none). The JSON does not change.
- Spending explanations: an immature coin (R3) only names what it lacks,
  the anonset or the rounds. When a weak roundtrip's return is a coinjoin
  sister (R4), the explanation says which output of the round it counts
  as; the finding carries it in `Sisters.via`.
- `tgc exclusions`: the origin column shows the class of an unnamed
  deposit (`F2F-anon`) instead of the start of its txid.
- Desktop app: long explanations (pockets, roundtrips, exclusions, the
  maximums strip, the settings, the reveal and new-wallet dialogs) are now
  a one-line summary with an "i" button: hovering shows the rest, and
  clicking it or pressing Space keeps it open. The tree's legend is one line
  of colour swatches. Safety notes (Electrum sees your addresses, the
  password, no PSBT) stay in sight.
- The package version is now `1.0.0.dev0`, to match the milestone under way.
  It is written only in `pyproject.toml`.
- Desktop app: the orders are in a menu bar (Wallet, Coins or Assumptions,
  Help), and the ones that act on the selected coins are also in the coin
  list's right-click menu. There is no toolbar; Sync is also a button in
  the status bar. Encrypting, changing the password and marking coins as
  revealed are only in the menus. The demo's examples are in the Wallet
  menu. Errors stay in a notice above the list until closed; results and
  the sync progress go to the status bar.
- Desktop app: everything is shown for the active profile only, without
  the side-by-side comparison profile. The maximums are a strip above the
  coin list instead of a tab; clicking a figure selects its coins. The
  tabs go by task, the Selector first, and the genome is shown under the
  tree instead of in a tab of its own. The destination and the fee rate
  are one field each, above the tabs. With several coins selected, the
  genome shows the one clicked last. The cards (options,
  pockets, roundtrips) can be chosen with the keyboard, and the colours follow a
  dark theme. The settings window splits fees from network settings and
  has a single "Back to the profile" button.
- Desktop app: the Tree tab draws every selected coin together, as the
  union of their ancestries. An ancestor that several of them share (a
  deposit, a round, a payment) is drawn once, with a crimson outline and a
  "×N" tag saying how many of the selected coins come from it. The genome
  under it still shows the coin clicked last.
- Desktop app: hovering or clicking a coin in the tree lights its path to
  the deposits and dims the rest. The tree can be used with the keyboard:
  arrows move between coins, Enter shows the genome, Escape stops the
  lighting, + and - zoom and 0 fits the drawing. Shift and the arrows, or
  two fingers on a touchpad, move the drawing; the mouse wheel and a pinch
  zoom, towards the pointer.
- Tree drawing: unrelated parts are drawn as separate blocks, placed in
  rows to fit the view; a deposit sits just above what it fed instead of
  always at the top; and nodes are placed with the method of Brandes and
  Köpf, so a node sits over its neighbours and long edges run straight.
- `lineage_tree` takes one coin or several. `LineageTree.coin` is now
  `LineageTree.coins`, and `TreeNode` and `TreeTx` have a `reaches` count.
  `layered` takes an `aspect` for packing the parts, and `Layout` has
  `parts`.

### Fixed

- The note of `tgc sync` about a planned payment that no longer fits suggests
  a command that runs as written: the amount has no separators and the fee
  rate is there.
- `tgc roundtrip drop` drops an orphan roundtrip (returns marked, nothing sent), and
  its returns become plain deposits again. It used to say the roundtrip had
  already sent something.
- The rounds a weak roundtrip's return still needs are estimated, as for the
  coin it stands for; they used to be missing.
- Desktop app: changing the selection after zooming and moving the tree
  no longer crashes the app.
- Desktop app: zooming in on the tree no longer snaps back to the whole
  drawing, so a zoomed tree can be moved around.
- Compact filters through Tor: each filter subdomain of the DNS seeds is
  asked several times, each through a new Tor circuit, because Tor gives one
  address per name. On testnet4 the seeds gave too few nodes with filters
  and the sync stopped. When the node never gets the peers it asked for,
  the error now says so.

### Model changes

- A revelation is a founder of the new class `REV` (identified group,
  sensitivity 1.0) that reaches the whole transparent cluster of what was
  revealed and everything that descends from it, diluted by coinjoins and
  not passed on by a strong roundtrip.
- A new observer, the leak, for wallets with revelations: a revealed coin
  has an anonset of 1 for it. A pair with a revelation is never free in the
  mixing table. Wallets without revelations get the same verdicts as
  before.
