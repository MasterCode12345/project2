"""Widgets of the GUI ("cabin console", plan-ui-console.md): light strip and disc, language channels, the
running text of translations, message bands, settings drawer, technical log window, compact bar.

They only display what ``gui.MainWindow`` hands them; none talks to the orchestrator. None calls
``setStyleSheet``: colours come from the application stylesheet (``gui_theme.qss``) through an
``objectName`` or a ``role``/``kind`` property, and painted widgets read ``gui_theme.active``.
"""

from __future__ import annotations

import re
import statistics
from typing import Callable

from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt,
                            QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import gui_theme
from .gui_strings import VI, fmt_seconds

MAX_SENTENCES = 200
LEVELS = ("green", "yellow", "red", "off")


def role(widget: QWidget, name: str) -> QWidget:
    """Tag a widget for the stylesheet (``QLabel[role="sub"]``…)."""
    widget.setProperty("role", name)
    return widget


def label(text: str = "", font_role: str = "label", style: str | None = None, *, wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    lab.setFont(gui_theme.font(font_role))
    lab.setWordWrap(wrap)
    if style:
        role(lab, style)
    return lab


# ------------------------------------------------------------------ light
class _Fader(QObject):
    """The colour of a light-coloured widget: a 150 ms fade when the level changes, nothing otherwise."""

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.widget = widget
        self.level = "off"
        self.color = QColor(gui_theme.signal_color("off"))
        self.target = QColor(self.color)
        self.anim = QVariantAnimation(self)
        self.anim.valueChanged.connect(self._step)

    def set_level(self, level: str) -> None:
        level = level if level in LEVELS else "off"
        self.level = level
        target = QColor(gui_theme.signal_color(level))
        if target == self.target:
            return
        self.target = target
        self.anim.stop()
        if gui_theme.LIGHT_FADE_MS <= 0:
            self._step(target)
            return
        self.anim.setDuration(gui_theme.LIGHT_FADE_MS)
        self.anim.setStartValue(QColor(self.color))
        self.anim.setEndValue(QColor(target))
        self.anim.start()

    def _step(self, value) -> None:
        self.color = QColor(value)
        self.widget.update()


class SignalStrip(QWidget):
    """The coloured band of the light: 6 px across the top of the window (4 px on the compact bar)."""

    def __init__(self, height: int = gui_theme.STRIP_HEIGHT, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.fader = _Fader(self)

    @property
    def level(self) -> str:
        return self.fader.level

    def set_level(self, level: str) -> None:
        self.fader.set_level(level)

    def color(self) -> QColor:
        return QColor(self.fader.color)

    def target_color(self) -> QColor:
        return QColor(self.fader.target)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        p = QPainter(self)
        p.fillRect(self.rect(), self.fader.color)


class StatusLight(QWidget):
    """The round light: a 44 px disc in a faint ring of the same colour; its name says the level in words."""

    def __init__(self, disc: int = gui_theme.DISC, halo: int = gui_theme.HALO, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.disc, self.halo = disc, halo
        self.setFixedSize(halo, halo)
        self.fader = _Fader(self)
        self.setAccessibleName(VI["light_names"]["off"])

    @property
    def level(self) -> str:
        return self.fader.level

    def set_level(self, level: str) -> None:
        self.fader.set_level(level)
        self.setAccessibleName(VI["light_names"][self.fader.level])

    def color(self) -> QColor:
        return QColor(self.fader.color)

    def target_color(self) -> QColor:
        return QColor(self.fader.target)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        ring = QColor(self.fader.color)
        ring.setAlphaF(0.22)
        p.setBrush(ring)
        p.drawEllipse(QRectF(0, 0, self.halo, self.halo))
        p.setBrush(self.fader.color)
        off = (self.halo - self.disc) / 2
        p.drawEllipse(QRectF(off, off, self.disc, self.disc))


# ------------------------------------------------------------------ language channels
class ChannelButton(QAbstractButton):
    """One language channel: the pair ("Việt → Anh", 15 pt) over its voice ("Giọng cloud", 12 pt). Checked: the
    channel colour. A keyboard focus ring is drawn outside the fill, so it shows on the checked one too."""

    PAD_X, PAD_Y, INSET = 12, 8, 3

    def __init__(self, pair: tuple[str, str], title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pair = pair
        self.title = title
        self.subtitle = ""
        self.setText(title)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.title_font = gui_theme.font("channel")
        self.sub_font = gui_theme.font("label")
        self.setAccessibleName(title)

    def set_subtitle(self, text: str) -> None:
        self.subtitle = text
        self.setAccessibleName(VI["channel_name"].format(pair=self.title, voice=text[:1].lower() + text[1:]))
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        t, s = QFontMetrics(self.title_font), QFontMetrics(self.sub_font)
        w = max(t.horizontalAdvance(self.title), s.horizontalAdvance(self.subtitle or " ")) + 2 * (self.PAD_X + self.INSET)
        return QSize(w, 2 * (self.PAD_Y + self.INSET) + t.height() + s.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(96, self.sizeHint().height())

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        t = gui_theme.active
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        fill = QRectF(self.rect()).adjusted(self.INSET, self.INSET, -self.INSET, -self.INSET)
        checked = self.isChecked()
        if not self.isEnabled():
            p.setOpacity(0.7 if checked else 0.55)
        bg = t["accent"] if checked else t["pressed"] if self.isDown() else \
            t["hover"] if self.underMouse() and self.isEnabled() else None
        if bg:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(bg))
            p.drawRoundedRect(fill, gui_theme.RADIUS_BUTTON, gui_theme.RADIUS_BUTTON)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(t["focus"]), 2))
            p.drawRoundedRect(outer, gui_theme.RADIUS_BUTTON + 2, gui_theme.RADIUS_BUTTON + 2)
        width = int(fill.width()) - 2 * self.PAD_X
        x = int(fill.left()) + self.PAD_X
        tm, sm = QFontMetrics(self.title_font), QFontMetrics(self.sub_font)
        top = int(fill.top()) + self.PAD_Y
        p.setFont(self.title_font)
        p.setPen(QColor(t["on_accent"] if checked else t["text"]))
        p.drawText(QRect(x, top, width, tm.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   tm.elidedText(self.title, Qt.TextElideMode.ElideRight, width))
        p.setFont(self.sub_font)
        p.setPen(QColor(t["on_accent"] if checked else t["text_sub"]))
        p.drawText(QRect(x, top + tm.height(), width, sm.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   sm.elidedText(self.subtitle, Qt.TextElideMode.ElideRight, width))


class ChannelList(QWidget):
    """The language channels (only ready pairs), one checked. ``pair_clicked`` is a user click;
    ``set_current`` checks one without a signal."""

    pair_clicked = Signal(object)

    def __init__(self, pairs: list[tuple[str, str]], titles: list[str], tooltips: list[str],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[ChannelButton] = []
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        for pair, title, tip in zip(pairs, titles, tooltips):
            b = ChannelButton(tuple(pair), title)
            b.setToolTip(tip)
            self.group.addButton(b)
            b.clicked.connect(lambda _checked=False, p=tuple(pair): self.pair_clicked.emit(p))
            col.addWidget(b)
            self.buttons.append(b)
        if self.buttons:
            self.buttons[0].setChecked(True)

    def count(self) -> int:
        return len(self.buttons)

    @property
    def pairs(self) -> list[tuple[str, str]]:
        return [b.pair for b in self.buttons]

    def button(self, i: int) -> ChannelButton:
        return self.buttons[i]

    def title(self, i: int) -> str:
        return self.buttons[i].title

    def subtitle(self, i: int) -> str:
        return self.buttons[i].subtitle

    def index_of(self, pair) -> int:
        pair = tuple(pair) if pair else None
        return next((i for i, b in enumerate(self.buttons) if b.pair == pair), -1)

    def current_pair(self) -> tuple[str, str] | None:
        b = self.group.checkedButton()
        return b.pair if b is not None else None

    def set_current(self, pair) -> bool:
        i = self.index_of(pair)
        if i >= 0:
            self.buttons[i].setChecked(True)
        return i >= 0

    def set_subtitles(self, subtitle: Callable[[tuple[str, str]], str]) -> None:
        for b in self.buttons:
            b.set_subtitle(subtitle(b.pair))


# ------------------------------------------------------------------ small pieces
class Rule(QWidget):
    """A thin line (1 px, ``line`` colour)."""

    def __init__(self, vertical: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        if vertical:
            self.setFixedWidth(1)
        else:
            self.setFixedHeight(1)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        QPainter(self).fillRect(self.rect(), QColor(gui_theme.active["line"]))


class ElidedLabel(QLabel):
    """One line, cut with "…" to its width; the whole text in the tooltip."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(1)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(self.width(), 8)))


# ------------------------------------------------------------------ running text of translations
class _Row(QWidget):
    """A row of the running text. Its content column starts ``PAD_X`` from the left and is at most
    ``TRANSCRIPT_MAX_WIDTH`` wide: on a wider row the right margin takes the rest (left-aligned, short lines on
    a full-screen window); on a narrower one the column follows the row's width, as before."""

    PAD_X, PAD_Y = 24, 12

    def margins_for(self, width: int) -> tuple[int, int, int, int]:
        extra = max(0, width - 2 * self.PAD_X - gui_theme.TRANSCRIPT_MAX_WIDTH)
        return self.PAD_X, self.PAD_Y, self.PAD_X + extra, self.PAD_Y

    def fit_width(self, width: int) -> int:
        """Lays the column out for a row ``width`` wide; returns the height the row needs (word-wrapped
        labels: the height follows the column's width, not the row's)."""
        self.layout().setContentsMargins(*self.margins_for(width))
        h = self.layout().heightForWidth(width)
        return h if h > 0 else self.sizeHint().height()

    def content_rect(self) -> QRect:
        """Where the column is in this row."""
        left, top, right, bottom = self.margins_for(self.width())
        return QRect(left, top, max(0, self.width() - left - right), max(0, self.height() - top - bottom))

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.layout().setContentsMargins(*self.margins_for(self.width()))
        super().resizeEvent(event)


class SentenceRow(_Row):
    """One sentence: the translation (20 pt) over its source (13 pt, secondary colour), the latency on the
    right of the column, a thin line underneath; no card, no shadow. ``vi``/``en`` are the source and
    translation labels (named after the first pair; any pair now)."""

    def __init__(self, vi: str, en: str, latency: float | None, source_lang: str | None = None,
                 target_lang: str | None = None) -> None:
        super().__init__()
        self.en = QLabel(en)
        self.en.setFont(gui_theme.font("translation", target_lang))
        self.en.setWordWrap(True)
        self.vi = role(QLabel(vi), "sub")
        self.vi.setFont(gui_theme.font("source", source_lang))
        self.vi.setWordWrap(True)
        self.vi.setVisible(bool(vi))
        self.latency = role(QLabel(fmt_seconds(latency)), "sub")
        self.latency.setFont(gui_theme.font("latency"))
        self.latency.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        grid = QGridLayout(self)
        grid.setContentsMargins(*self.margins_for(0))
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        grid.addWidget(self.en, 0, 0)
        grid.addWidget(self.latency, 0, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        grid.addWidget(self.vi, 1, 0)
        grid.setColumnStretch(0, 1)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        p = QPainter(self)
        col = self.content_rect()  # the line is as long as the column
        p.fillRect(QRect(col.left(), self.height() - 1, col.width(), 1), QColor(gui_theme.active["line"]))


class DividerRow(_Row):
    """The row put in when the language pair changes: "Đổi sang Việt → Pháp" between two lines, centred in
    the column."""

    def __init__(self, pair_text: str) -> None:
        super().__init__()
        self.label = role(QLabel(VI["divider"].format(pair=pair_text)), "accent")
        self.label.setFont(gui_theme.font("label_strong"))
        row = QHBoxLayout(self)
        row.setContentsMargins(*self.margins_for(0))
        row.setSpacing(12)
        row.addWidget(Rule(), 1, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.label)
        row.addWidget(Rule(), 1, Qt.AlignmentFlag.AlignVCenter)


class StatsBar(QFrame):
    """Three figures at the foot of the desk: last latency, median, sentences translated. They count the run
    from "Bắt đầu", every channel of it (a pair switch does not restart them); the median says so in its
    tooltip."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("stats")
        grid = QGridLayout(self)
        grid.setContentsMargins(24, 12, 24, 12)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(0)
        self.captions, values = [], []
        for col, key in enumerate(("stat_last", "stat_median", "stat_count")):
            cap = label(VI[key], "label", "sub")
            val = QLabel()
            val.setFont(gui_theme.font("stat"))
            if key == "stat_median":
                cap.setToolTip(VI["stat_median_tip"])
                val.setToolTip(VI["stat_median_tip"])
            grid.addWidget(cap, 0, col)
            grid.addWidget(val, 1, col)
            grid.setColumnStretch(col, 1)
            self.captions.append(cap)
            values.append(val)
        self.last, self.median, self.count = values

    def set_column(self, left: int, width: int | None) -> None:
        """``width`` given (a wide window): the three figures share the running text's column, from ``left``;
        None: the whole bar, as before."""
        right = self.width() - left - width if width is not None else 24
        self.layout().setContentsMargins(left if width is not None else 24, 12, max(24, right), 12)

    def set_values(self, last: float | None, median: float | None, count: int) -> None:
        self.last.setText(fmt_seconds(last))
        self.median.setText(fmt_seconds(median))
        self.count.setText(str(count))

    def values(self) -> tuple[str, str, str]:
        return self.last.text(), self.median.text(), self.count.text()


class TranscriptView(QWidget):
    """The running text: sentence rows newest last, at most ``MAX_SENTENCES`` rows; follows the newest row
    unless the user scrolled up. A divider row (``add_divider``) marks a language-pair switch. "Sao chép tất
    cả" and "Xóa" sit in the top-right corner; the session figures at the foot. On a wide window both line up
    with the running text's column (``TRANSCRIPT_MAX_WIDTH``)."""

    BAR_RIGHT = 16  # the corner buttons' right margin: their words then end 24 px from the edge, like the column
    FLAT_PAD_X = 8  # QPushButton#flat padding (gui_theme): the words sit this far inside the button

    def __init__(self, clipboard: Callable[[], object] | None = None) -> None:
        super().__init__()
        self.copy_button = QPushButton(VI["copy_all"])
        self.clear_button = QPushButton(VI["clear"])
        for b in (self.copy_button, self.clear_button):
            b.setObjectName("flat")
            b.setFont(gui_theme.font("label"))
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.bar = bar = QHBoxLayout()
        bar.setContentsMargins(24, 8, self.BAR_RIGHT, 0)
        bar.setSpacing(4)
        bar.addStretch(1)
        bar.addWidget(self.copy_button)
        bar.addWidget(self.clear_button)
        self.list = QListWidget()
        self.list.setObjectName("transcript")
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.stats = StatsBar()
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addLayout(bar)
        col.addWidget(self.list, 1)
        col.addWidget(self.stats)
        # one entry per list row: ("s", source, translation, latency) or ("d", divider text)
        self._rows: list[tuple] = []
        self.run_latencies: list[float] = []  # since "Bắt đầu" (or "Xóa"), across pair switches
        self._clipboard = clipboard or QApplication.clipboard
        self.copy_button.clicked.connect(self.copy_all)
        self.clear_button.clicked.connect(self.clear)
        self._update_stats()

    def at_bottom(self) -> bool:
        bar = self.list.verticalScrollBar()
        return bar.value() >= bar.maximum() - 4

    @property
    def sentences(self) -> list[tuple[str, str, float | None]]:
        return [r[1:] for r in self._rows if r[0] == "s"]

    def add(self, vi: str, en: str, latency: float | None, source_lang: str | None = None,
            target_lang: str | None = None) -> None:
        self._append(SentenceRow(vi, en, latency, source_lang, target_lang), ("s", vi, en, latency))
        if latency is not None:
            self.run_latencies.append(latency)
        self._update_stats()

    def add_divider(self, text: str) -> None:
        """``text`` is the new pair ("Việt → Pháp"): the sentences above belong to the other pair."""
        self._append(DividerRow(text), ("d", text))

    def _append(self, widget: QWidget, row: tuple) -> None:
        follow = self.at_bottom()
        item = QListWidgetItem()
        self.list.addItem(item)
        self.list.setItemWidget(item, widget)
        self._fit(item, widget)
        self._rows.append(row)
        while self.list.count() > MAX_SENTENCES:
            old = self.list.takeItem(0)
            del old
            self._rows.pop(0)
        if follow:
            self.list.scrollToBottom()
        self._align_to_column()

    def _fit(self, item: QListWidgetItem, block: "_Row") -> None:
        """Item height for the current width: the row's column is capped (``TRANSCRIPT_MAX_WIDTH``), and
        word-wrapped labels need height-for-width of the column."""
        width = max(self.list.viewport().width(), 200)
        item.setSizeHint(QSize(width, block.fit_width(width)))

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self.refit()
        self._align_to_column()

    def column(self) -> tuple[int, int, bool]:
        """The running text's column in this widget: (left, width, capped). Capped: the area is wider than
        ``TRANSCRIPT_MAX_WIDTH`` plus the rows' margins (a wide window)."""
        view = self.list.viewport()
        room = view.width() - 2 * _Row.PAD_X
        left = view.mapTo(self, QPoint(0, 0)).x() + _Row.PAD_X
        return left, max(0, min(room, gui_theme.TRANSCRIPT_MAX_WIDTH)), room > gui_theme.TRANSCRIPT_MAX_WIDTH

    def _align_to_column(self) -> None:
        """Wide window: "Xóa" ends where the column ends (as the latency does) and the three figures share the
        column's width. Narrower: both as before (the column then spans the area anyway)."""
        left, width, capped = self.column()
        right = self.width() - (left + width) - self.FLAT_PAD_X if capped else self.BAR_RIGHT
        self.bar.setContentsMargins(24, 8, right, 0)
        self.stats.set_column(left, width if capped else None)

    def refit(self) -> None:
        for i in range(self.list.count()):
            item = self.list.item(i)
            self._fit(item, self.list.itemWidget(item))

    def new_run(self) -> None:
        """"Bắt đầu" pressed: the figures count from here; the sentences stay on screen. A pair switch is not
        a new run (the orchestrator's new session is not either): the figures go on counting."""
        self.run_latencies = []
        self._update_stats()

    def clear(self) -> None:
        self.list.clear()
        self._rows = []
        self.run_latencies = []
        self._update_stats()

    def text_all(self) -> str:
        return "".join(f"{r[1]}\n{r[2]}\n\n" if r[0] == "s" else f"— {r[1]} —\n\n" for r in self._rows)

    def copy_all(self) -> None:
        self._clipboard().setText(self.text_all())

    def _update_stats(self) -> None:
        lat = self.run_latencies
        self.stats.set_values(lat[-1] if lat else None, statistics.median(lat) if lat else None, len(lat))

    def block(self, row: int) -> QWidget:
        return self.list.itemWidget(self.list.item(row))


# ------------------------------------------------------------------ message bands
class Banner(QFrame):
    """A message band under the light strip (``kind`` "error": red, "warn": yellow), hidden when empty, with
    an optional "Chi tiết" button and a close button."""

    details_clicked = Signal()

    def __init__(self, kind: str, *, details: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.setProperty("kind", kind)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setFont(gui_theme.font("button"))
        self.details_button = QPushButton(VI["details"])
        self.details_button.setFont(gui_theme.font("label"))
        self.details_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.details_button.setVisible(details)
        self.details_button.clicked.connect(self.details_clicked.emit)
        self.close_button = QToolButton()
        self.close_button.setAccessibleName(VI["close_banner_tip"])
        self.close_button.setToolTip(VI["close_banner_tip"])
        self.close_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.close_button.clicked.connect(self.clear)
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 8, 16, 8)
        row.setSpacing(12)
        row.addWidget(self.label, 1)
        row.addWidget(self.details_button)
        row.addWidget(self.close_button)
        self.retheme()
        self.clear()

    def retheme(self) -> None:
        self.close_button.setIcon(gui_theme.icon("close", gui_theme.active[f"{self.kind}_fg"], 14))

    def show_message(self, text: str, tooltip: str = "") -> None:
        self.label.setText(text)
        self.label.setToolTip(tooltip)
        self.setVisible(True)

    def text(self) -> str:
        return self.label.text() if not self.isHidden() else ""

    def clear(self) -> None:
        self.label.setText("")
        self.label.setToolTip("")
        self.setVisible(False)


# ------------------------------------------------------------------ settings drawer
class SegmentedControl(QWidget):
    """A row of joined, exclusive buttons (``QPushButton[segment=first|mid|last]`` in the stylesheet); the
    checked one has the accent background. ``changed`` carries the value of a click."""

    changed = Signal(str)

    def __init__(self, items: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        self._values = [value for value, _ in items]
        for i, (_value, text) in enumerate(items):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.setFont(gui_theme.font("body"))
            b.setProperty("segment", "first" if i == 0 else "last" if i == len(items) - 1 else "mid")
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.group.addButton(b, i)
            self.buttons.append(b)
            row.addWidget(b)
        self.group.idClicked.connect(lambda i: self.changed.emit(self._values[i]))

    def value(self) -> str | None:
        i = self.group.checkedId()
        return self._values[i] if i >= 0 else None

    def set_value(self, value: str) -> None:
        """Checks the button of ``value`` without emitting ``changed``."""
        if value in self._values:
            self.buttons[self._values.index(value)].setChecked(True)

    def button(self, value: str) -> QPushButton:
        return self.buttons[self._values.index(value)]


class SettingsDrawer(QFrame):
    """Slides in from the right over the desk (``DRAWER_WIDTH`` wide, the desk's height; ``DRAWER_SLIDE_MS``,
    out-cubic) and slides out before it hides: a title, a close button, and the settings in a scroll area
    (``add_row``). ``is_open`` and ``toggled`` follow the request at once, not the end of the slide."""

    toggled = Signal(bool)

    def __init__(self, host: QWidget) -> None:
        super().__init__(host)
        self.setObjectName("drawer")
        self.title = label(VI["settings"], "title")
        self.close_button = QToolButton()
        self.close_button.setObjectName("icon")
        self.close_button.setFixedSize(28, 28)
        self.close_button.setAccessibleName(VI["close_settings"])
        self.close_button.setToolTip(VI["close_settings"])
        self.close_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.close_button.clicked.connect(self.close_drawer)
        head = QHBoxLayout()
        head.setContentsMargins(24, 16, 16, 8)
        head.addWidget(self.title, 1)
        head.addWidget(self.close_button)
        self.body = QWidget()
        self.body.setObjectName("drawerBody")
        self.rows = QVBoxLayout(self.body)
        self.rows.setContentsMargins(24, 8, 24, 24)
        self.rows.setSpacing(4)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("drawerScroll")
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.body)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addLayout(head)
        col.addWidget(self.scroll, 1)
        self._open = False
        self.slide = QPropertyAnimation(self, b"pos", self)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.slide.finished.connect(self._slide_done)
        host.installEventFilter(self)
        self.retheme()
        self.hide()

    def retheme(self) -> None:
        self.close_button.setIcon(gui_theme.icon("close", gui_theme.active["text"], 14))

    def add_row(self, caption: str | None, *widgets: QWidget, gap: int = 12) -> QLabel | None:
        """A caption over one or more widgets; ``gap`` above the caption (the first row has none)."""
        if self.rows.count():
            self.rows.addSpacing(gap)
        cap = None
        if caption:
            cap = label(caption, "label", "sub")
            self.rows.addWidget(cap)
        for w in widgets:
            self.rows.addWidget(w)
        return cap

    @property
    def is_open(self) -> bool:
        return self._open

    def _rect(self, open_: bool) -> QRect:
        """Open: against the host's right edge. Closed: just past it (out of sight, the host clips it)."""
        host = self.parentWidget()
        w = min(gui_theme.DRAWER_WIDTH, host.width())
        return QRect(host.width() - (w if open_ else 0), 0, w, host.height())

    def _slide_to(self, open_: bool) -> None:
        self.slide.stop()
        if open_ and self.isHidden():  # (isVisible is False too while the window is not shown)
            self.setGeometry(self._rect(False))
            self.show()
        self.raise_()
        end = self._rect(open_)
        self.resize(end.size())
        if gui_theme.DRAWER_SLIDE_MS <= 0 or self.pos() == end.topLeft():
            self.move(end.topLeft())
            self._slide_done()
            return
        self.slide.setDuration(gui_theme.DRAWER_SLIDE_MS)
        self.slide.setStartValue(self.pos())
        self.slide.setEndValue(end.topLeft())
        self.slide.start()

    def _slide_done(self) -> None:
        if not self._open:
            self.hide()

    def open_drawer(self) -> None:
        if self._open:
            return
        self._open = True
        self._slide_to(True)
        self.toggled.emit(True)

    def close_drawer(self) -> None:
        if not self._open:
            return
        self._open = False
        self.toggled.emit(False)  # before it hides: the focus can still be found inside and handed back
        self._slide_to(False)

    def set_open(self, on: bool) -> None:
        self.open_drawer() if on else self.close_drawer()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize and not self.isHidden():
            self.slide.stop()  # a new size: straight to where the drawer belongs
            self.setGeometry(self._rect(self._open))
            self._slide_done()
        return False


# ------------------------------------------------------------------ technical log
class LogWindow(QWidget):
    """The technical log in a window of its own (not always on top); closing it only hides it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setObjectName("logWindow")
        self.setWindowTitle(VI["tech_log"])
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.log.setFont(gui_theme.font("log"))
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(self.log)
        self.resize(720, 420)

    def open(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        bar = self.log.verticalScrollBar()
        bar.setValue(bar.maximum())


# ------------------------------------------------------------------ compact window
def short_status(reason: str, font: QFont, width: int) -> str:
    """The light's main reason for the compact bar: without its bracketed numbers; still too wide, the phrase
    before its first comma ("Đang nghe, nói bình thường" -> "Đang nghe"); the full reason is in the tooltip."""
    text = re.sub(r"\s*\([^)]*\)", "", reason).strip()
    metrics = QFontMetrics(font)
    if metrics.horizontalAdvance(text) > width and "," in text:
        text = text.split(",", 1)[0].strip()
    return text


class CompactWindow(QWidget):
    """The compact bar, always on top: a 4 px light strip, a light dot, the short status, the newest
    translation (cut with "…", whole in the tooltip), an icon-only Start/Stop and an icon-only Expand.

    Not a ``Qt.Tool`` window: on macOS a tool window hides as soon as the app is inactive, i.e. when the user
    clicks into Meet/Zoom. It keeps the system title bar (to move it; its position is kept). Closing it expands
    back to the main window.
    """

    STATUS_WIDTH = 110
    TOP_OFFSET = 80  # below Chrome's toolbar and its "⋮" menu (real Meet test, 2026-11-14)
    RIGHT_MARGIN = 16
    SIZE = (420, 52)

    def __init__(self, on_button: Callable[[], None], on_expand: Callable[[], None]) -> None:
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setObjectName("compact")
        self.setWindowTitle(VI["compact_title"])
        self.strip = SignalStrip(gui_theme.COMPACT_STRIP_HEIGHT)
        self.dot = StatusLight(12, 12)
        self.status = ElidedLabel()
        self.status.setFont(gui_theme.font("label_strong"))
        self.status.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)  # its own width (set_light)
        self.en = ElidedLabel()
        self.en.setFont(gui_theme.font("label"))
        self.full_en = ""
        self.button = QPushButton()
        self.button.setObjectName("iconPrimary")
        self.button.clicked.connect(on_button)
        self.expand_button = QPushButton()
        self.expand_button.setObjectName("icon")
        self.expand_button.setAccessibleName(VI["expand"])
        self.expand_button.setToolTip(VI["expand"])
        self.expand_button.clicked.connect(on_expand)
        for b in (self.button, self.expand_button):
            b.setFixedSize(32, 28)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._on_expand = on_expand
        row = QHBoxLayout()
        row.setContentsMargins(12, 8, 8, 8)
        row.setSpacing(8)
        row.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.status)
        row.addSpacing(4)
        row.addWidget(self.en, 1)
        row.addWidget(self.button)
        row.addWidget(self.expand_button)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self.strip)
        col.addLayout(row, 1)
        self.resize(*self.SIZE)
        self.layout().activate()  # laid out while still hidden: the sentence is cut to its real width
        # Keyboard focus starts on the bar itself, not on Stop: no focus ring until the user presses Tab.
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setFocus()
        self._placed = False
        self._running = False
        self.set_sentence("")
        self.set_light("off")
        self.set_running(False)

    @property
    def level(self) -> str:
        return self.dot.level

    def set_light(self, level: str, reason: str = "", others: list[str] | None = None) -> None:
        self.strip.set_level(level)
        self.dot.set_level(level)
        text = short_status(reason, self.status.font(), self.STATUS_WIDTH) if reason else VI["light_off"]
        self.status.setFixedWidth(min(self.STATUS_WIDTH, self.status.fontMetrics().horizontalAdvance(text) + 2))
        self.status.set_full_text(text)
        tip = "\n".join([reason, *(others or [])]) if reason else VI["light_off"]
        for w in (self.status, self.dot, self.strip):
            w.setToolTip(tip)

    def set_sentence(self, en: str, lang: str | None = None) -> None:
        """The newest translation, in the target language's font; none yet: a grey placeholder."""
        self.full_en = en
        role(self.en, "" if en else "sub")
        self.en.style().unpolish(self.en)  # the colour of the new role; before the font, which polish resets
        self.en.style().polish(self.en)
        self.en.setFont(gui_theme.font("label", lang))
        self.en.set_full_text(en or VI["compact_no_sentence"])
        self.en.setToolTip(en)

    def set_running(self, running: bool) -> None:
        """Start or Stop: the icon, and the same words for the screen reader and the tooltip."""
        self._running = running
        word = VI["stop"] if running else VI["start"]
        self.button.setAccessibleName(word)
        self.button.setToolTip(word)
        self.retheme()

    def retheme(self) -> None:
        t = gui_theme.active
        self.button.setIcon(gui_theme.icon("stop" if self._running else "play", t["on_accent"], 14))
        self.expand_button.setIcon(gui_theme.icon("expand", t["text"], 14))

    def place_top_right(self) -> None:
        """First show: top-right, TOP_OFFSET below the top edge (clear of the browser toolbar), away
        from the call controls at the bottom."""
        if self._placed:
            return
        self._placed = True
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        g = screen.availableGeometry()
        self.move(g.x() + g.width() - self.width() - self.RIGHT_MARGIN, g.y() + self.TOP_OFFSET)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        # Never lose the app: closing the small window shows the main one again. The close is
        # accepted (not ignored), so a Cmd+Q that closes every window is never blocked here.
        event.accept()
        self._on_expand()
