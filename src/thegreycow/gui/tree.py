"""Ancestry tree of the selected coins, drawn with QGraphicsView. The core
gives the graph (``lineage_tree``)
and the coordinates (``layered`` on ``drawing_graph``); this module only
draws them: one box per coin, coloured by kind, a small ellipse per
transaction (rounds and other spends) and a line per edge, dashed from a
round to a mixed output (a blind edge).

With several coins selected, an ancestor that more than one of them comes
from has a thick outline in ``SHARED_COLOUR`` and a "x N" tag with how
many."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QInputDevice,
    QKeyEvent,
    QMouseEvent,
    QNativeGestureEvent,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QWidget,
)

from thegreycow.core import (
    EdgeKind,
    LineageTree,
    NodeKind,
    TreeNode,
    TreeTx,
    TxType,
    drawing_graph,
    fmt_number,
    layered,
    tx_key,
)
from thegreycow.gui.colours import NODE_COLOURS, SHARED_COLOUR, theme, tint
from thegreycow.gui.common import InfoButton, short
from thegreycow.gui.strings import tr

NODE_W = 150.0
NODE_H = 60.0
TX_W = 110.0
TX_H = 34.0
X_GAP = 190.0
Y_GAP = 120.0
ZOOM_STEP = 1.15
BADGE_W = 30.0
SHARED_PEN = 3.5
DIM = 0.25
"""Opacity of what is off the lit path."""
DEFAULT_ASPECT = 1.6
MIN_VIEW = 50
RELAYOUT_MS = 200
RELAYOUT_CHANGE = 1.3
"""Pack the parts again when the view's shape changes more than this."""
CLICK_SLACK = 4
PAN_STEP = 80
"""Pixels Shift and an arrow move the drawing."""
"""Pixels a click may move and still be a click, not a drag."""


def shared_tag(reaches: int) -> str:
    """How many of the selected coins come from a shared ancestor."""
    return f"\u00d7{reaches}"


class NodeItem(QGraphicsRectItem):
    def __init__(self, node: TreeNode, lang: str, target: bool) -> None:
        super().__init__(-NODE_W / 2, -NODE_H / 2, NODE_W, NODE_H)
        self.node = node
        colour = NODE_COLOURS[node.kind]
        self.setBrush(QBrush(tint(colour, 0.35)))
        self.setPen(QPen(QColor(colour), 3.0 if target else 1.5))
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        label = f"{short(node.coin)}\n{fmt_number(node.amount, lang)} sats"
        if node.founder:
            label += f"\n{node.founder}"
        text = QGraphicsSimpleTextItem(label, self)
        text.setBrush(QBrush(theme(QPalette.ColorRole.Text)))
        box = text.boundingRect()
        text.setPos(-box.width() / 2, -box.height() / 2)
        self.setToolTip(node.coin)
        self.badge: QGraphicsRectItem | None = None
        self.shared: QGraphicsRectItem | None = None
        if node.reaches > 1:
            self.setPen(QPen(QColor(SHARED_COLOUR), SHARED_PEN))
            self.shared = corner_tag(
                self, shared_tag(node.reaches), -NODE_W / 2, -NODE_H / 2
            )

    def add_badge(self, label: str, colour: str) -> None:
        """The pocket of an unspent coin: its number on its colour, at the
        top right corner of the box."""
        self.badge = corner_tag(self, label, NODE_W / 2 - BADGE_W, -NODE_H / 2, colour)


def corner_tag(
    parent: QGraphicsItem,
    label: str,
    x: float,
    y: float,
    colour: str = SHARED_COLOUR,
) -> QGraphicsRectItem:
    """A small white label on ``colour`` with its top left corner at
    (``x``, ``y``) of ``parent``."""
    tag = QGraphicsRectItem(x, y, BADGE_W, 18, parent)
    tag.setBrush(QBrush(QColor(colour)))
    tag.setPen(QPen(Qt.PenStyle.NoPen))
    text = QGraphicsSimpleTextItem(label, tag)
    text.setBrush(QBrush(QColor("#ffffff")))
    box = text.boundingRect()
    text.setPos(x + BADGE_W / 2 - box.width() / 2, y + 1)
    return tag


TX_LABELS = {
    TxType.COINJOIN: {"es": "Ronda", "en": "Round"},
    TxType.NORMAL: {"es": "Transacción", "en": "Transaction"},
    TxType.PAYJOIN: {"es": "Payjoin", "en": "Payjoin"},
    # A deposit with parents: the return of a weak trail cut, which keeps
    # the ancestry of what was sent.
    TxType.RECEIVE: {"es": "Roundtrip débil", "en": "Weak roundtrip"},
}


class TxItem(QGraphicsEllipseItem):
    def __init__(self, tx: TreeTx, lang: str) -> None:
        super().__init__(-TX_W / 2, -TX_H / 2, TX_W, TX_H)
        self.tx = tx
        self.setBrush(QBrush(theme(QPalette.ColorRole.AlternateBase)))
        self.setPen(QPen(theme(QPalette.ColorRole.PlaceholderText), 1.2))
        label = f"{TX_LABELS[tx.type][lang]}\n{short(tx.id)}"
        text = QGraphicsSimpleTextItem(label, self)
        text.setBrush(QBrush(theme(QPalette.ColorRole.Text)))
        box = text.boundingRect()
        text.setPos(-box.width() / 2, -box.height() / 2)
        self.setToolTip(tx.id)
        self.shared: QGraphicsRectItem | None = None
        if tx.reaches > 1:
            self.setPen(QPen(QColor(SHARED_COLOUR), SHARED_PEN))
            self.shared = corner_tag(
                self, shared_tag(tx.reaches), -BADGE_W / 2, -TX_H / 2 - 18
            )


class TreeLegend(QWidget):
    """The colours of the tree in one line, and the rest (lines, tags, mouse
    and keys) behind an "i"."""

    def __init__(self, lang: str) -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        keys = [
            (NODE_COLOURS[NodeKind.DEPOSIT], "legend_deposit"),
            (NODE_COLOURS[NodeKind.MIXED], "legend_mixed"),
            (NODE_COLOURS[NodeKind.TOXIC], "legend_toxic"),
            (NODE_COLOURS[NodeKind.OTHER], "legend_other"),
            (SHARED_COLOUR, "legend_shared"),
        ]
        for colour, key in keys:
            swatch = QLabel()
            swatch.setFixedSize(14, 14)
            swatch.setStyleSheet(
                f"background: {tint(colour, 0.35).name()}; border: 2px solid {colour};"
            )
            row.addWidget(swatch)
            row.addWidget(QLabel(tr(key, lang)))
            row.addSpacing(8)
        row.addWidget(QLabel(tr("legend_blind", lang)))
        row.addStretch(1)
        self.info = InfoButton(tr("legend", lang), lang)
        row.addWidget(self.info)


def is_touchpad(event: QWheelEvent) -> bool:
    """Two fingers on a touchpad, not a mouse wheel: by the device, or by the
    scroll phase only touchpads send."""
    device = event.device()
    if device is not None and device.type() == QInputDevice.DeviceType.TouchPad:
        return True
    return event.phase() != Qt.ScrollPhase.NoScrollPhase


def half_height(key: str, txs: set[str]) -> float:
    return TX_H / 2 if key in txs else NODE_H / 2


class TreeView(QGraphicsView):
    """Zoom with the wheel, drag to move, click a coin to pick it.

    Hovering a coin, clicking it or moving to it with the keyboard lights its
    path to the deposits and dims the rest. Keys: arrows to move between coins
    (up to a parent,
    down to a child, left and right along the row), Enter to see the genome,
    Escape to stop lighting a path, + and - to zoom, 0 to fit."""

    coinPicked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setMouseTracking(True)
        self.nodes: dict[str, NodeItem] = {}
        self.txs: dict[str, TxItem] = {}
        self.edges: dict[tuple[str, str], QGraphicsPathItem] = {}
        self.tree: LineageTree | None = None
        self.lang = "es"
        self.marks: Mapping[str, tuple[str, str]] | None = None
        self.parent_keys: dict[str, list[str]] = {}
        """Drawing graph: key -> its parent keys (coins and transactions)."""
        self.child_keys: dict[str, list[str]] = {}
        self.pinned: str | None = None
        """The coin whose path stays lit: clicked or reached with the keys."""
        self.hovered: str | None = None
        self.focused: str | None = None
        """The keyboard's coin, drawn with a dashed ring."""
        self.ring: QGraphicsRectItem | None = None
        self.parts = 0
        self.aspect: float | None = None
        """The view's shape the drawing was packed for."""
        self.press: QPointF | None = None
        self.fitting = True
        """Fit the drawing to the view when it resizes: until the user zooms."""
        self.relayout = QTimer(self)
        self.relayout.setSingleShot(True)
        self.relayout.setInterval(RELAYOUT_MS)
        self.relayout.timeout.connect(self.draw)

    def show_tree(
        self,
        tree: LineageTree | None,
        lang: str,
        marks: Mapping[str, tuple[str, str]] | None = None,
    ) -> None:
        """``marks``: label and colour of the pocket of each unspent coin."""
        self.tree, self.lang, self.marks = tree, lang, marks
        coins = {n.coin for n in tree.nodes} if tree else set()
        if self.pinned not in coins:
            self.pinned = None
        if self.focused not in coins:
            self.focused = None
        self.hovered = None
        self.draw()

    def draw(self) -> None:
        # Drop every reference to the old items first, then retire the whole
        # scene and draw on a new one. Releasing our references after
        # scene.clear() reached items Qt had already deleted: a segfault on
        # a real display when the selection changed.
        self.nodes, self.txs, self.edges = {}, {}, {}
        self.parent_keys, self.child_keys, self.ring, self.parts = {}, {}, None, 0
        old = self.scene()
        scene = QGraphicsScene(self)
        self.setScene(scene)
        old.deleteLater()
        tree, lang = self.tree, self.lang
        if tree is None:
            return
        keys, links = drawing_graph(tree)
        for a, b in links:
            self.parent_keys.setdefault(b, []).append(a)
            self.child_keys.setdefault(a, []).append(b)
        self.aspect = self.view_aspect()
        lay = layered(keys, links, x_gap=X_GAP, y_gap=Y_GAP, aspect=self.aspect)
        self.parts = len(lay.parts)
        blind = {e.child for e in tree.edges if e.kind is EdgeKind.BLIND}
        tx_keys = {tx_key(tx.id) for tx in tree.txs}
        for a, b in links:
            route = lay.routes[(a, b)]
            path = QPainterPath(
                QPointF(route[0].x, route[0].y + half_height(a, tx_keys))
            )
            for p in route[1:-1]:
                path.lineTo(p.x, p.y)
            path.lineTo(route[-1].x, route[-1].y - half_height(b, tx_keys))
            pen = QPen(theme(QPalette.ColorRole.PlaceholderText), 1.6)
            if a in tx_keys and b in blind:
                pen.setStyle(Qt.PenStyle.DashLine)
            self.edges[(a, b)] = scene.addPath(path, pen)
        for tx in tree.txs:
            item = TxItem(tx, lang)
            pos = lay.positions[tx_key(tx.id)]
            item.setPos(pos.x, pos.y)
            scene.addItem(item)
            self.txs[tx.id] = item
        for node in tree.nodes:
            box = NodeItem(node, lang, target=node.coin in tree.coins)
            if self.marks and node.coin in self.marks:
                box.add_badge(*self.marks[node.coin])
            pos = lay.positions[node.coin]
            box.setPos(pos.x, pos.y)
            scene.addItem(box)
            self.nodes[node.coin] = box
        margin = 40.0
        scene.setSceneRect(
            QRectF(
                -NODE_W / 2 - margin,
                -NODE_H / 2 - margin,
                lay.width + NODE_W + 2 * margin,
                lay.height + NODE_H + 2 * margin,
            )
        )
        self.light()
        self.fit()

    def view_aspect(self) -> float:
        """Width / height of the view, or a usual shape while it has none."""
        size = self.viewport().size()
        if size.width() < MIN_VIEW or size.height() < MIN_VIEW:
            return DEFAULT_ASPECT
        return size.width() / size.height()

    # The lit path

    def path_of(self, coin: str) -> set[str]:
        """``coin`` and every key above it in the drawing graph."""
        keys, stack = {coin}, [coin]
        while stack:
            for parent in self.parent_keys.get(stack.pop(), []):
                if parent not in keys:
                    keys.add(parent)
                    stack.append(parent)
        return keys

    def lit(self) -> set[str] | None:
        """The keys lit now (None: all of them)."""
        coin = self.hovered or self.pinned
        return None if coin is None else self.path_of(coin)

    def light(self) -> None:
        keys = self.lit()

        def shade(item: QGraphicsItem, on: bool) -> None:
            item.setOpacity(1.0 if keys is None or on else DIM)

        for coin, box in self.nodes.items():
            shade(box, keys is not None and coin in keys)
        for txid, item in self.txs.items():
            shade(item, keys is not None and tx_key(txid) in keys)
        for (a, b), edge in self.edges.items():
            shade(edge, keys is not None and a in keys and b in keys)
        self.draw_ring()

    def draw_ring(self) -> None:
        if self.ring is not None:
            self.scene().removeItem(self.ring)
            self.ring = None
        box = self.nodes.get(self.focused) if self.focused else None
        if box is None:
            return
        pad = 6.0
        ring = QGraphicsRectItem(
            -NODE_W / 2 - pad, -NODE_H / 2 - pad, NODE_W + 2 * pad, NODE_H + 2 * pad
        )
        pen = QPen(theme(QPalette.ColorRole.Highlight), 2.0)
        pen.setStyle(Qt.PenStyle.DashLine)
        ring.setPen(pen)
        ring.setPos(box.pos())
        self.scene().addItem(ring)
        self.ring = ring

    def pin(self, coin: str | None) -> None:
        self.pinned = coin
        self.light()

    # Keyboard

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = Qt.Key(event.key())
        moves: dict[Qt.Key, Callable[[str], str | None]] = {
            Qt.Key.Key_Up: self.coin_above,
            Qt.Key.Key_Down: self.coin_below,
            Qt.Key.Key_Left: lambda c: self.coin_beside(c, -1),
            Qt.Key.Key_Right: lambda c: self.coin_beside(c, 1),
        }
        shift = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        if key in moves and shift:
            self.pan(key)
        elif key in moves and self.nodes:
            if self.focused is None:
                target = self.tree.coins[0] if self.tree else None
                coin = target if target in self.nodes else next(iter(self.nodes))
            else:
                coin = moves[key](self.focused) or self.focused
            self.move_to(coin)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.focused:
            self.pin(self.focused)
            self.coinPicked.emit(self.focused)
        elif key == Qt.Key.Key_Escape:
            self.pin(None)
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom(ZOOM_STEP)
        elif key == Qt.Key.Key_Minus:
            self.zoom(1 / ZOOM_STEP)
        elif key in (Qt.Key.Key_0, Qt.Key.Key_Home):
            self.fit()
        else:
            super().keyPressEvent(event)

    def move_to(self, coin: str) -> None:
        self.focused = coin
        self.pin(coin)
        self.ensureVisible(self.nodes[coin], 40, 40)

    def coin_above(self, coin: str) -> str | None:
        """The nearest parent coin (through its transaction)."""
        found = [
            p
            for tx in self.parent_keys.get(coin, [])
            for p in self.parent_keys.get(tx, [])
        ]
        return self.nearest(coin, found)

    def coin_below(self, coin: str) -> str | None:
        return self.nearest(coin, self.children_coins(coin))

    def children_coins(self, coin: str) -> list[str]:
        """The coins its transactions made."""
        return [
            c
            for tx in self.child_keys.get(coin, [])
            for c in self.child_keys.get(tx, [])
        ]

    def coin_beside(self, coin: str, side: int) -> str | None:
        """The nearest coin to the left (-1) or right (1), the same row first."""
        here = self.nodes[coin].pos()
        found = [
            c for c, box in self.nodes.items() if (box.pos().x() - here.x()) * side > 0
        ]
        if not found:
            return None
        return min(
            found,
            key=lambda c: (
                abs(self.nodes[c].pos().y() - here.y()) > 1,
                abs(self.nodes[c].pos().x() - here.x())
                + abs(self.nodes[c].pos().y() - here.y()),
            ),
        )

    def nearest(self, coin: str, found: list[str]) -> str | None:
        found = [c for c in found if c in self.nodes]
        if not found:
            return None
        x = self.nodes[coin].pos().x()
        return min(found, key=lambda c: abs(self.nodes[c].pos().x() - x))

    # View

    def pan(self, key: Qt.Key) -> None:
        """Shift and an arrow: move the drawing without changing coin."""
        bar = (
            self.horizontalScrollBar()
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right)
            else self.verticalScrollBar()
        )
        step = -PAN_STEP if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else PAN_STEP
        bar.setValue(bar.value() + step)

    def zoom(self, factor: float) -> None:
        """Zoom towards the pointer (the centre if it is elsewhere); from now
        on a resize keeps the zoom instead of fitting the drawing again."""
        self.fitting = False
        self.scale(factor, factor)

    def fit(self) -> None:
        """Show the whole tree, shrinking it if needed but never enlarging,
        and fit it again on every resize until the user zooms."""
        self.fitting = True
        self.resetTransform()
        rect = self.scene().sceneRect()
        view = self.viewport().rect()
        if rect.width() > view.width() or rect.height() > view.height():
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # Zooming in brings the scroll bars, which resize the viewport: fitting
        # then would undo the zoom at once.
        if not self.fitting:
            return
        self.fit()
        # Several parts are packed for the view's shape: pack them again
        # when it changes a lot, once the resizing stops.
        if self.parts > 1 and self.aspect is not None:
            change = self.view_aspect() / self.aspect
            if not 1 / RELAYOUT_CHANGE < change < RELAYOUT_CHANGE:
                self.relayout.start()

    def wheelEvent(self, event: QWheelEvent) -> None:
        """The mouse wheel zooms; two fingers on a touchpad scroll (with Ctrl
        they zoom, which is how some systems send a pinch)."""
        control = event.modifiers() & Qt.KeyboardModifier.ControlModifier
        if is_touchpad(event) and not control:
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta:
            self.zoom(ZOOM_STEP if delta > 0 else 1 / ZOOM_STEP)

    def viewportEvent(self, event: QEvent) -> bool:
        """A pinch on a touchpad zooms."""
        if (
            isinstance(event, QNativeGestureEvent)
            and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture
        ):
            self.zoom(1.0 + event.value())
            return True
        return super().viewportEvent(event)

    def coin_at(self, where: QPointF) -> str | None:
        item = self.itemAt(where.toPoint())
        while item is not None and not isinstance(item, NodeItem):
            item = item.parentItem()
        return item.node.coin if isinstance(item, NodeItem) else None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        super().mouseMoveEvent(event)
        coin = self.coin_at(event.position())
        if coin != self.hovered:
            self.hovered = coin
            self.light()

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        if self.hovered is not None:
            self.hovered = None
            self.light()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.press = event.position()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        moved = (
            self.press is not None
            and (event.position() - self.press).manhattanLength() > CLICK_SLACK
        )
        self.press = None
        if moved:
            return  # a drag of the drawing, not a click
        coin = self.coin_at(event.position())
        if coin is None:
            self.pin(None)
            return
        self.focused = coin
        self.pin(coin)
        self.coinPicked.emit(coin)
