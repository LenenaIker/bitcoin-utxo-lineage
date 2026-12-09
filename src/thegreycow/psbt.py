"""Unsigned PSBT for a selected spend.

BDK builds the transaction with exactly the chosen coins
(``manually_selected_only``), the payment and the fee of the ``FeePlan`` as
an absolute fee, so the change is exactly the planned one. It goes to the
change branch of the first descriptor whose script type is the plan's
``change_type`` (the payment's type when the wallet has it, see
``fees.change_type``). Coins of the other descriptors (the Taproot account
of a Wasabi wallet, say) enter as foreign UTXOs, with the PSBT input their
own BDK wallet produces, so signers find their derivation.

Every input gets ``nSequence`` 0xfffffffd and ``nLockTime`` discourages fee
sniping as Bitcoin Core 29 and Sparrow do: the current height, one time in ten
up to 99 blocks back, or
0 when the height is unknown. With every input at 0xffffffff, as BDK leaves
foreign UTXOs, the lock time would have no effect and only mark the
transaction.

After building, ``verify`` checks the PSBT spends exactly the selection,
pays the amount to the destination and leaves the planned change, of the
planned script type, and fee.
Any difference is an error: TheGreyCow never hands over a PSBT it did not
mean.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass

import bdkpython as bdk

from thegreycow.core import (
    FeePlan,
    ScriptType,
    descriptor_type,
)
from thegreycow.sync import ChainSource

SEQUENCE = 0xFFFFFFFD
"""Bitcoin Core's default (``MAX_BIP125_RBF_SEQUENCE``): enables the lock
time and signals replace-by-fee."""
LOCKTIME_BACK = 100
"""One time in ten the lock time goes back ``randrange(LOCKTIME_BACK)``
blocks (Core's ``DiscourageFeeSniping``)."""


class PsbtError(RuntimeError):
    pass


def anti_fee_sniping_locktime(height: int | None, rng: random.Random) -> int:
    """``nLockTime`` as Bitcoin Core 29 sets it, from the tip we know."""
    if not height or height <= 0:
        return 0
    if rng.randrange(10) == 0:
        return max(0, height - rng.randrange(LOCKTIME_BACK))
    return height


@dataclass(frozen=True)
class Built:
    psbt: bdk.Psbt
    txid: str
    fee: int
    change: int


def _builder() -> bdk.TxBuilder:
    return bdk.TxBuilder()  # type: ignore[no-untyped-call]  # untyped in bdkpython


def _outpoint(coin: str) -> bdk.OutPoint:
    txid, vout = coin.rsplit(":", 1)
    return bdk.OutPoint(txid=bdk.Txid.from_string(txid), vout=int(vout))


def _owner(source: ChainSource, coin: str) -> int:
    for i, wallet in enumerate(source.wallets):
        if any(
            f"{u.outpoint.txid}:{u.outpoint.vout}" == coin
            for u in wallet.list_unspent()
        ):
            return i
    raise PsbtError(f"{coin} is not an unspent coin of this wallet")


def _change_wallet(source: ChainSource, fees: FeePlan) -> int:
    """Index of the wallet that receives the change."""
    if not fees.has_change:
        return 0
    for i, text in enumerate(source.config.descriptors):
        if descriptor_type(text) == fees.change_type:
            return i
    raise PsbtError(f"no descriptor of type {fees.change_type} for the change")


def _script_kind(script: bytes) -> ScriptType | None:
    """Script type of an output script, ``None`` when it is none of ours."""
    n = len(script)
    if n == 34 and script[:2] == b"\x51\x20":
        return ScriptType.P2TR
    if n == 22 and script[:2] == b"\x00\x14":
        return ScriptType.P2WPKH
    if n == 34 and script[:2] == b"\x00\x20":
        return ScriptType.P2WSH
    if n == 23 and script[:2] == b"\xa9\x14" and script[-1] == 0x87:
        return ScriptType.P2SH_P2WPKH
    if n == 25 and script[:3] == b"\x76\xa9\x14" and script[-2:] == b"\x88\xac":
        return ScriptType.P2PKH
    return None


def _foreign_input(wallet: bdk.Wallet, coin: str) -> bdk.Input:
    """The PSBT input a wallet writes for one of its coins."""
    change = wallet.peek_address(bdk.KeychainKind.INTERNAL, 0).address.script_pubkey()
    draft = (
        _builder()
        .add_utxo(_outpoint(coin))
        .manually_selected_only()
        .drain_to(change)
        .fee_rate(bdk.FeeRate.from_sat_per_vb(1))
        .finish(wallet)
    )
    (inp,) = draft.input()
    return inp


def build(
    source: ChainSource,
    coins: Sequence[str],
    destination: str,
    amount: int,
    fees: FeePlan,
    *,
    rng: random.Random | None = None,
) -> Built:
    """``rng`` draws the lock time (system randomness by default)."""
    if not coins:
        raise PsbtError("no coins to spend")
    try:
        address = bdk.Address(destination, source.network)
    except Exception as exc:
        raise PsbtError(f"invalid destination for this network: {exc}") from None
    keeper = _change_wallet(source, fees)
    main = source.wallets[keeper]
    builder = _builder()
    local: list[bdk.OutPoint] = []
    for coin in coins:
        owner = _owner(source, coin)
        if owner == keeper:
            local.append(_outpoint(coin))
            continue
        other = source.wallets[owner]
        desc = bdk.Descriptor(
            other.public_descriptor(bdk.KeychainKind.EXTERNAL),
            source.network_kind,
        )
        builder = builder.add_foreign_utxo_with_sequence(
            _outpoint(coin),
            _foreign_input(other, coin),
            desc.max_weight_to_satisfy(),
            SEQUENCE,
        )
    if local:
        builder = builder.add_utxos(local)
    height = main.latest_checkpoint().height
    locktime = anti_fee_sniping_locktime(height, rng or random.SystemRandom())
    builder = (
        builder.manually_selected_only()
        .add_recipient(address.script_pubkey(), bdk.Amount.from_sat(amount))
        .fee_absolute(bdk.Amount.from_sat(fees.fee))
        .set_exact_sequence(SEQUENCE)
        .nlocktime(bdk.LockTime.BLOCKS(height=locktime))  # type: ignore[arg-type]  # enum variant, typed apart in bdkpython
    )
    try:
        psbt = builder.finish(main)
    except Exception as exc:
        raise PsbtError(f"BDK could not build the transaction: {exc}") from None
    source.persist()
    built = verify(source, psbt, coins, address, amount, fees, height=height)
    return built


def verify(
    source: ChainSource,
    psbt: bdk.Psbt,
    coins: Sequence[str],
    address: bdk.Address,
    amount: int,
    fees: FeePlan,
    *,
    height: int | None = None,
) -> Built:
    """``height``: the tip the lock time was drawn from, when known."""
    tx = psbt.extract_tx_unchecked_fee_rate()
    spent = {f"{i.previous_output.txid}:{i.previous_output.vout}" for i in tx.input()}
    if spent != set(coins) or len(tx.input()) != len(coins):
        raise PsbtError(f"the PSBT spends {sorted(spent)}, not {sorted(coins)}")
    pay_script = address.script_pubkey().to_bytes()
    payments = [o for o in tx.output() if o.script_pubkey.to_bytes() == pay_script]
    if [o.value.to_sat() for o in payments] != [amount]:
        raise PsbtError("the PSBT does not pay exactly the amount to the destination")
    others = [o for o in tx.output() if o.script_pubkey.to_bytes() != pay_script]
    if any(not source.is_mine(o.script_pubkey) for o in others):
        raise PsbtError("the PSBT pays an output that is not ours")
    change = sum(o.value.to_sat() for o in others)
    if change != fees.change or len(others) != (1 if fees.has_change else 0):
        raise PsbtError(f"the PSBT leaves {change} sats of change, not {fees.change}")
    if others and _script_kind(others[0].script_pubkey.to_bytes()) != fees.change_type:
        raise PsbtError(f"the change of the PSBT is not of type {fees.change_type}")
    if (
        others
        and source.keychain_of(others[0].script_pubkey) != bdk.KeychainKind.INTERNAL
    ):
        # A receive address as change tells which output is the change, and
        # may reuse an address.
        raise PsbtError("the change of the PSBT is not on the change branch")
    if any(i.sequence != SEQUENCE for i in tx.input()):
        raise PsbtError(f"an input of the PSBT does not have nSequence {SEQUENCE:#x}")
    locktime = tx.lock_time()
    if height is not None and not (
        locktime == 0 if not height else height - LOCKTIME_BACK < locktime <= height
    ):
        raise PsbtError(f"the PSBT locks to height {locktime}, not near {height}")
    if psbt.fee() != fees.fee:
        raise PsbtError(f"the PSBT pays {psbt.fee()} sats of fee, not {fees.fee}")
    return Built(psbt=psbt, txid=str(tx.compute_txid()), fee=psbt.fee(), change=change)
