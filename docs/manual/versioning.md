# Versioning and compatibility

TheGreyCow uses [semantic versions](https://semver.org/spec/v2.0.0.html):
`MAJOR.MINOR.PATCH`. The first public release will be **1.0.0**; until then,
the version is `1.0.0.devN`, and anything may still change.

This page says what each kind of release may change, so that you know what
to check before upgrading. Every change is listed in `CHANGELOG.md`, in the
source code.

## What each number means

| Release | It may | Example |
| --- | --- | --- |
| Patch (1.0.**1**) | Fix bugs. It changes no contract and no verdict | A crash on an unusual transaction |
| Minor (1.**1**.0) | Add things, or change the model (see below) | A new command, a new origin class |
| Major (**2**.0.0) | Break one of the contracts below | A command removed |

## The contracts

Only these are public. Anything else may change in any release.

| Contract | What would break it |
| --- | --- |
| The API of `thegreycow.core` (the names in its `__all__`, documented in the [API reference](reference/index.md)) | Removing or renaming a name, or changing a signature in a way that breaks a caller. Any other module of the package is internal |
| The command line | Removing or changing a command or an option, an exit code, or a field of the `--json` output. The text meant for people may change in any release |
| The data directory | A version that cannot open a directory made by an earlier one. Directories are always upgraded forward, automatically, when opened. A directory made by a newer version is refused with an error, never damaged |
| The wallet file (YAML) | No longer reading a file that an earlier version read |
| Origin labels (`tgc:CLASS` and `tgc:CLASS:provider` in BIP-329) | **Never broken, not even in a major release.** Labels travel to other wallets and to backups, so they must always be read. New classes may be added; existing ones are never removed or changed |
| Exported files (PSBT, BIP-329 labels) | No longer being valid for the programs that read them |

## Model changes

A change to a formula, a rule or a default setting breaks no program, but the
same coins may get a different verdict, or a different number of rounds
still needed. Such a change only comes in a **minor** release, never in a
patch, and the changelog lists it under its own heading, **Model changes**:
what changed, why, and whether it is stricter or more permissive than
before.

Read that section before upgrading. A spend that was allowed may be blocked
after the upgrade, or the other way round.

## Removing things

A name of `thegreycow.core` or an option of the command line is not removed
at once. It is marked as deprecated for at least one minor release, with a
warning when it is used and a line in the changelog, and removed in the
next major release.

## Releases

Each release is a signed git tag, `vMAJOR.MINOR.PATCH`. The wheel and the
source archive are reproducible: building the tag again gives the same
bytes. Their SHA-256 hashes are published with the release, so that anyone
can check that a download comes from the tagged code.
