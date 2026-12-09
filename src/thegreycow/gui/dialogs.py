"""The dialogs of the wallet window: labels and their suggestions, coinjoin
candidates, label export, a new data directory and passwords."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from thegreycow import net
from thegreycow.accounts import KINDS, WALLETS, Account, account_path, compose
from thegreycow.cbf import ChainError
from thegreycow.core import (
    CANDIDATE_STATUS,
    ORIGIN_CLASSES,
    FounderClass,
    Suggestion,
    fmt_number,
    message,
)
from thegreycow.datadir import CandidateRow
from thegreycow.gui.common import InfoRow, error_text, ok_cancel, selected_rows, short
from thegreycow.gui.strings import tr
from thegreycow.revdata import Revelation
from thegreycow.store import CoinjoinStatus
from thegreycow.sync import (
    NETWORKS,
    ChainConfig,
    DescriptorError,
    parse_descriptor,
    pick_descriptors,
)


class LabelDialog(QDialog):
    """Pick a deposit (or one of its coins) and its origin class. The
    unlabelled ones come first. The suggestions of the chosen one (step 9)
    only fill in the fields: the user still presses OK, and confirms."""

    def __init__(
        self,
        refs: list[str],
        unlabelled: list[str],
        chosen: str | None,
        lang: str,
        parent: QWidget | None = None,
        suggestions: Callable[[str], list[Suggestion]] | None = None,
    ) -> None:
        super().__init__(parent)
        self.lang = lang
        self.suggestions = suggestions or (lambda ref: [])
        self.found: list[Suggestion] = []
        self.setWindowTitle(tr("act_label", lang))
        self.refs = QComboBox()
        waiting = set(unlabelled)
        ordered = [r for r in refs if r in waiting] + [
            r for r in refs if r not in waiting
        ]
        for i, r in enumerate(ordered):
            shown = (
                short(r)
                if r not in waiting
                else f"{short(r)} ({tr('unlabelled', lang)})"
            )
            self.refs.addItem(shown, r)
            self.refs.setItemData(i, r, Qt.ItemDataRole.ToolTipRole)
        if chosen is not None and chosen in ordered:
            self.refs.setCurrentIndex(ordered.index(chosen))
        self.cls = QComboBox()
        for c in ORIGIN_CLASSES:
            self.cls.addItem(c.value, c.value)
        self.provider = QLineEdit()
        form = QFormLayout()
        form.addRow(tr("f_ref", lang), self.refs)
        form.addRow(tr("f_class", lang), self.cls)
        form.addRow(tr("f_provider", lang), self.provider)
        note = QLabel(tr("label_note", lang))
        note.setWordWrap(True)
        self.hints = QVBoxLayout()
        self.hint_box = QWidget()
        self.hint_box.setLayout(self.hints)
        buttons = ok_cancel(self)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.hint_box)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self.refs.currentIndexChanged.connect(self._show_suggestions)
        self._show_suggestions()

    def _show_suggestions(self, *_: object) -> None:
        while self.hints.count():
            item = self.hints.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        ref = self.refs.currentData()
        self.found = self.suggestions(str(ref)) if ref is not None else []
        lang = self.lang
        title = QLabel(
            tr("suggestions_title", lang)
            if self.found
            else tr("suggestions_none", lang)
        )
        title.setWordWrap(True)
        self.hints.addWidget(title)
        self.use_buttons: list[QPushButton] = []
        for group in by_tag(self.found):
            first = group[0]
            button = QPushButton(tr("suggestion_use", lang).format(tag=first.tag))
            button.clicked.connect(lambda _=False, sg=first: self.use(sg))
            self.hints.addWidget(button)
            for sg in group:
                reason = QLabel(f"{sg.heuristic}: {reason_text(sg, lang)}")
                reason.setWordWrap(True)
                self.hints.addWidget(reason)
            self.use_buttons.append(button)

    def use(self, sg: Suggestion) -> None:
        """Fill in the class and provider of a suggestion."""
        self.cls.setCurrentIndex(self.cls.findData(sg.cls.value))
        self.provider.setText(sg.provider or "")

    def ref(self) -> str:
        return str(self.refs.currentData())

    def tag(self) -> str:
        provider = self.provider.text().strip()
        cls = str(self.cls.currentData())
        return f"{cls}:{provider}" if provider else cls


def by_tag(found: Sequence[Suggestion]) -> list[list[Suggestion]]:
    """The suggestions grouped by the tag they fill in, in the order each tag
    first comes up: one button per tag, with all its reasons below."""
    groups: dict[str, list[Suggestion]] = {}
    for sg in found:
        groups.setdefault(sg.tag, []).append(sg)
    return list(groups.values())


def reason_text(sg: Suggestion, lang: str) -> str:
    """The reason of a suggestion with short ids, which fit in the dialog."""
    if sg.heuristic == "H1":
        return message(
            "suggest_h1", lang, coin=short(sg.coin), other=short(sg.source), tag=sg.tag
        )
    key = "suggest_h2_p2p" if sg.cls is FounderClass.P2P_TRACE else "suggest_h2_kyc"
    return message(key, lang, coin=short(sg.coin), text=sg.source, provider=sg.provider)


def usual_coordinator(rows: Sequence[CandidateRow]) -> str:
    """The coordinator of most confirmed candidates (the later one on a tie),
    to fill in the next confirmation; empty if none has one."""
    seen = [
        r.coordinator
        for r in rows
        if r.status is CoinjoinStatus.CONFIRMED and r.coordinator
    ]
    if not seen:
        return ""
    return max(reversed(seen), key=seen.count)


class RevealDialog(QDialog):
    """Name a revelation and give what it reveals: the selected coins, a
    pasted list or a loaded file."""

    def __init__(
        self,
        refs: Sequence[str],
        lang: str,
        parent: QWidget | None = None,
        *,
        load: Callable[[], str] | None = None,
    ) -> None:
        """``load`` asks for a file and returns its text ("" if none)."""
        super().__init__(parent)
        self.lang = lang
        self.setWindowTitle(tr("act_reveal", lang))
        layout = QVBoxLayout(self)
        layout.addWidget(
            InfoRow(tr("reveal_short", lang), tr("reveal_about", lang), lang)
        )
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("leak-2025")
        form.addRow(tr("f_reveal_name", lang), self.name)
        layout.addLayout(form)
        self.text = QPlainTextEdit("\n".join(refs))
        self.text.setPlaceholderText(tr("reveal_placeholder", lang))
        layout.addWidget(self.text, 1)
        row = QHBoxLayout()
        self.load_button = QPushButton(tr("act_reveal_file", lang))
        self.load_button.clicked.connect(lambda: self._load(load))
        row.addWidget(self.load_button)
        row.addStretch(1)
        buttons = ok_cancel(self)
        row.addWidget(buttons)
        layout.addLayout(row)
        self.resize(640, 420)

    def _load(self, load: Callable[[], str] | None) -> None:
        text = load() if load is not None else ""
        if text:
            current = self.text.toPlainText().rstrip()
            self.text.setPlainText(f"{current}\n{text}" if current else text)

    def revelation(self) -> str:
        return self.name.text().strip()

    def refs_text(self) -> str:
        return self.text.toPlainText()


class RevelationsDialog(QDialog):
    """The revelations, as ``tgc reveal DIR``, with a button to undo one."""

    drop = Signal(str)

    def __init__(
        self, rows: Sequence[Revelation], lang: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.lang = lang
        self.rows = list(rows)
        self.setWindowTitle(tr("act_revelations", lang))
        layout = QVBoxLayout(self)
        if not rows:
            layout.addWidget(QLabel(message("cli_reveal_none", lang)))
        headers = [
            tr(k, lang) for k in ("col_reveal", "col_refs", "col_coins", "col_unspent")
        ]
        self.table = QTableWidget(len(rows), len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for r, rev in enumerate(rows):
            values = (rev.name, str(rev.refs), str(rev.coins), str(rev.unspent))
            for c, value in enumerate(values):
                self.table.setItem(r, c, QTableWidgetItem(value))
        layout.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.drop_button = QPushButton(tr("act_reveal_drop", lang))
        self.drop_button.clicked.connect(self._drop)
        self.drop_button.setEnabled(bool(rows))
        close = QPushButton(tr("act_close", lang))
        close.clicked.connect(self.accept)
        row.addWidget(self.drop_button)
        row.addStretch(1)
        row.addWidget(close)
        layout.addLayout(row)
        self.resize(560, 300)

    def _drop(self) -> None:
        chosen = selected_rows(self.table)
        if chosen:
            self.drop.emit(self.rows[chosen[0]].name)


class CandidatesDialog(QDialog):
    """The coinjoin candidates, as ``tgc coinjoin list``, with a button to
    confirm or reject the chosen one."""

    verdict = Signal(str, bool, str)
    """txid, confirmed, coordinator."""

    def __init__(
        self,
        rows: list[CandidateRow],
        lang: str,
        parent: QWidget | None = None,
        *,
        coordinator: str | None = None,
    ) -> None:
        """``coordinator``: the usual one from the settings; without it, the
        one of most confirmed candidates."""
        super().__init__(parent)
        self.lang = lang
        self.rows = rows
        self.setWindowTitle(tr("act_candidates", lang))
        layout = QVBoxLayout(self)
        if not rows:
            layout.addWidget(QLabel(message("cli_no_candidates", lang)))
        headers = [
            tr(k, lang)
            for k in ("col_txid", "col_status", "col_own", "col_foreign", "col_k")
        ]
        self.table = QTableWidget(len(rows), len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.fill(rows)
        layout.addWidget(self.table, 1)
        self.coordinator = QLineEdit(coordinator or usual_coordinator(rows))
        form = QFormLayout()
        form.addRow(tr("f_coordinator", lang), self.coordinator)
        layout.addLayout(form)
        row = QHBoxLayout()
        self.confirm_button = QPushButton(tr("act_confirm", lang))
        self.reject_button = QPushButton(tr("act_reject", lang))
        self.confirm_button.clicked.connect(lambda: self._decide(True))
        self.reject_button.clicked.connect(lambda: self._decide(False))
        close = QPushButton(tr("act_close", lang))
        close.clicked.connect(self.accept)
        row.addWidget(self.confirm_button)
        row.addWidget(self.reject_button)
        row.addStretch(1)
        row.addWidget(close)
        layout.addLayout(row)
        self.resize(760, 320)

    def fill(self, rows: list[CandidateRow]) -> None:
        lang = self.lang
        for r, c in enumerate(rows):
            k = ", ".join(f"{n} x {fmt_number(a, lang)}" for a, n in c.k.items())
            values = (
                c.txid,
                CANDIDATE_STATUS[c.status.value][lang],
                str(c.own_inputs),
                str(c.foreign_inputs),
                k,
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(r, col, item)
        self.table.resizeColumnsToContents()
        if rows:
            self.table.selectRow(0)

    def chosen(self) -> str | None:
        rows = selected_rows(self.table)
        return self.rows[rows[0]].txid if rows else None

    def _decide(self, confirmed: bool) -> None:
        txid = self.chosen()
        if txid is not None:
            self.verdict.emit(txid, confirmed, self.coordinator.text())


class ExportDialog(QDialog):
    """Whether the export carries the genome summary, and what that reveals."""

    def __init__(self, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("act_export", lang))
        self.summary = QCheckBox(tr("f_summary", lang))
        self.summary.setChecked(False)
        note = QLabel(message("cli_summary_reveals", lang))
        note.setWordWrap(True)
        buttons = ok_cancel(self)
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def with_summary(self) -> bool:
        return self.summary.isChecked()


class InitDialog(QDialog):
    """Create a data directory (``tgc init``) from public descriptors, or from
    a master fingerprint and account xpubs, as Wasabi shows them. The
    descriptors composed from the keys are shown before anything is created."""

    def __init__(self, path: Path, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.lang = lang
        self.setWindowTitle(tr("init_title", lang).format(path=path))
        self.descriptors = QPlainTextEdit()
        self.descriptors.setPlaceholderText("wpkh([.../84h/0h/0h]xpub.../<0;1>/*)")
        self.network = QComboBox()
        for name in sorted(NETWORKS):
            self.network.addItem(name, name)
        self.network.setCurrentIndex(sorted(NETWORKS).index("bitcoin"))
        self.source = QComboBox()
        self.source.addItem(tr("source_cbf", lang), "cbf")
        self.source.addItem(tr("source_electrum", lang), "electrum")
        self.peers = QLineEdit()
        self.peers.setPlaceholderText("192.168.1.10:8333")
        self.birthday = QSpinBox()
        self.birthday.setRange(0, 10_000_000)
        self.birthday.setSpecialValueText(tr("birthday_none", lang))
        self.electrum = QLineEdit("tcp://127.0.0.1:50001")
        self.proxy = QLineEdit()
        self.proxy.setPlaceholderText("auto")
        self.clearnet = QCheckBox(tr("f_clearnet_box", lang))
        self.stop_gap = QSpinBox()
        self.stop_gap.setRange(20, 10_000)
        self.stop_gap.setValue(200)

        by_descriptor = QWidget()
        d_form = QFormLayout(by_descriptor)
        d_form.addRow(tr("f_descriptors", lang), self.descriptors)
        d_form.addRow(InfoRow(tr("init_short", lang), tr("init_note", lang), lang))
        self.d_preview = QPlainTextEdit()
        self.d_preview.setReadOnly(True)
        d_form.addRow(tr("f_preview", lang), self.d_preview)

        self.wallet = QComboBox()
        for name in WALLETS:
            self.wallet.addItem(tr(f"wallet_{name}", lang), name)
        self.fingerprint = QLineEdit()
        self.fingerprint.setPlaceholderText("73c5da0a")
        self.xpubs = {kind: QLineEdit() for kind in KINDS}
        self.paths = {kind: QLineEdit() for kind in KINDS}
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        by_keys = QWidget()
        k_form = QFormLayout(by_keys)
        k_form.addRow(tr("f_wallet", lang), self.wallet)
        k_form.addRow(tr("f_fingerprint", lang), self.fingerprint)
        for kind in KINDS:
            k_form.addRow(tr(f"f_xpub_{kind}", lang), self.xpubs[kind])
            k_form.addRow(tr("f_path", lang), self.paths[kind])
        k_form.addRow(InfoRow(tr("keys_short", lang), tr("keys_note", lang), lang))
        k_form.addRow(tr("f_preview", lang), self.preview)

        self.tabs = QTabWidget()
        self.tabs.addTab(by_descriptor, tr("tab_descriptors", lang))
        self.tabs.addTab(by_keys, tr("tab_keys", lang))
        form = QFormLayout()
        form.addRow(tr("f_network", lang), self.network)
        form.addRow(tr("f_source", lang), self.source)
        form.addRow(tr("f_peers", lang), self.peers)
        form.addRow(tr("f_birthday", lang), self.birthday)
        self.source_note = InfoRow(
            tr("source_cbf_short", lang), tr("source_cbf_note", lang), lang
        )
        form.addRow(self.source_note)
        form.addRow(tr("f_electrum", lang), self.electrum)
        form.addRow(tr("f_clearnet", lang), self.clearnet)
        form.addRow(tr("f_proxy", lang), self.proxy)
        form.addRow(InfoRow(tr("proxy_short", lang), tr("proxy_note", lang), lang))
        form.addRow(tr("f_stop_gap", lang), self.stop_gap)
        self.password_fields = password_fields(form, lang)
        note = QLabel(tr("init_private", lang))
        note.setWordWrap(True)
        note.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        buttons = ok_cancel(self)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

        self.wallet.currentIndexChanged.connect(self._fill_paths)
        self.network.currentIndexChanged.connect(self._fill_paths)
        self.network.currentIndexChanged.connect(self._show_picked)
        self.descriptors.textChanged.connect(self._show_picked)
        self.source.currentIndexChanged.connect(self._show_source)
        self.network.currentIndexChanged.connect(self._show_source)
        self.fingerprint.textChanged.connect(self._show_preview)
        for kind in KINDS:
            self.xpubs[kind].textChanged.connect(self._show_preview)
            self.paths[kind].textChanged.connect(self._show_preview)
        self._fill_paths()
        self._show_source()

    def filters(self) -> bool:
        return bool(self.source.currentData() == "cbf")

    def _show_source(self) -> None:
        """Peers and birthday for the filters, the server for Electrum. The
        birthday only shortens a mainnet sync: bdk-ffi starts every other
        network at its genesis block."""
        filters = self.filters()
        self.peers.setEnabled(filters)
        self.birthday.setEnabled(filters and self.network.currentData() == "bitcoin")
        self.electrum.setEnabled(not filters)
        self.clearnet.setEnabled(not filters)
        # Electrum's note is a warning: in sight whole, with nothing behind
        # the "i".
        if filters:
            self.source_note.set_texts(
                tr("source_cbf_short", self.lang), tr("source_cbf_note", self.lang)
            )
        else:
            self.source_note.set_texts(tr("source_electrum_note", self.lang), "")

    def _fill_paths(self) -> None:
        """The paths of the chosen wallet preset on the chosen network."""
        wallet = str(self.wallet.currentData())
        network = str(self.network.currentData())
        prefix = "xpub" if network == "bitcoin" else "tpub"
        for kind, field in self.paths.items():
            self.xpubs[kind].setPlaceholderText(f"{prefix}6C...")
            try:
                field.setText(account_path(wallet, kind, network))
            except DescriptorError:
                field.setText("")
        self._show_preview()

    def _accounts(self) -> tuple[Account, ...]:
        """The accounts with an xpub; an empty path is the preset's, which
        says why when the preset has none on that network."""
        wallet = str(self.wallet.currentData())
        network = str(self.network.currentData())
        return tuple(
            Account(
                kind,
                self.xpubs[kind].text().strip(),
                self.paths[kind].text().strip() or account_path(wallet, kind, network),
            )
            for kind in KINDS
            if self.xpubs[kind].text().strip()
        )

    def composed(self) -> tuple[str, ...]:
        """The descriptors of the keys tab, or ``DescriptorError``."""
        network = str(self.network.currentData())
        return compose(self.fingerprint.text(), self._accounts(), network)

    def _show_preview(self) -> None:
        typed = [f.text().strip() for f in (self.fingerprint, *self.xpubs.values())]
        if not any(typed):
            self.preview.setPlainText("")
            return
        try:
            text = "\n".join(self.composed())
        except DescriptorError as exc:
            text = error_text(exc, self.lang)
        self.preview.setPlainText(text)

    def _show_picked(self) -> None:
        """The descriptors that will be stored, checked against the chosen
        network as they are pasted (locally: nothing is asked to a server),
        or why they cannot be."""
        picked, left_out = pick_descriptors(self.descriptors.toPlainText())
        if not picked:
            self.d_preview.setPlainText("")
            return
        network = str(self.network.currentData())
        try:
            lines = [str(parse_descriptor(d, network)) for d in picked]
        except DescriptorError as exc:
            lines = [error_text(exc, self.lang)]
        if left_out:
            lines.append(tr("init_left_out", self.lang).format(n=left_out))
        self.d_preview.setPlainText("\n".join(lines))

    def password(self) -> str | None:
        """The new password, or None when the two fields differ."""
        return typed_password(self.password_fields)

    def config(self) -> ChainConfig:
        if self.tabs.currentIndex() == 1:
            descriptors = self.composed()
        else:
            descriptors, _ = pick_descriptors(self.descriptors.toPlainText())
        network = str(self.network.currentData())
        proxy = net.parse_proxy(self.proxy.text() or net.AUTO)
        if not self.filters():
            electrum = self.electrum.text().strip()
            if not electrum:  # an empty server would read as the filters
                raise ChainError("cbf_no_electrum")
            return ChainConfig(
                descriptors=descriptors,
                network=network,
                electrum=electrum,
                stop_gap=self.stop_gap.value(),
                proxy=proxy,
                clearnet=self.clearnet.isChecked(),
            )
        peers = tuple(self.peers.text().replace(",", " ").split())
        birthday = self.birthday.value() if network == "bitcoin" else 0
        return ChainConfig(
            descriptors=descriptors,
            network=network,
            stop_gap=self.stop_gap.value(),
            peers=peers,
            birthday=birthday or None,
            proxy=proxy,
        )


def password_fields(form: QFormLayout, lang: str) -> tuple[QLineEdit, QLineEdit]:
    """A new password, twice, with its note."""
    fields = (QLineEdit(), QLineEdit())
    for field in fields:
        field.setEchoMode(QLineEdit.EchoMode.Password)
    form.addRow(tr("f_password", lang), fields[0])
    form.addRow(tr("f_password_repeat", lang), fields[1])
    note = QLabel(tr("password_note", lang))
    note.setWordWrap(True)
    form.addRow(note)
    return fields


def typed_password(fields: tuple[QLineEdit, QLineEdit]) -> str | None:
    """The password typed twice, or None when the two differ."""
    first, second = (f.text() for f in fields)
    return first if first == second else None


class NewPasswordDialog(QDialog):
    def __init__(self, title: str, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        form = QFormLayout()
        self.fields = password_fields(form, lang)
        buttons = ok_cancel(self)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)


def ask_new_password(title: str, lang: str, parent: QWidget | None) -> str | None:
    """A new password typed twice; None when the user gives up (the tests
    replace it)."""
    dialog = NewPasswordDialog(title, lang, parent)
    while dialog.exec():
        password = typed_password(dialog.fields)
        if password is not None:
            return password
        QMessageBox.warning(parent, title, tr("password_mismatch", lang))
    return None


def ask_password(path: Path, lang: str, parent: QWidget | None) -> str | None:
    """The password of ``path``; None when the user gives up (the tests
    replace it)."""
    text, ok = QInputDialog.getText(
        parent,
        tr("password_title", lang),
        tr("password_label", lang).format(path=path),
        QLineEdit.EchoMode.Password,
    )
    return text if ok else None
