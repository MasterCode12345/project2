"""Design of the GUI ("cabin console", plan-ui-console.md): every colour, size and duration in one place.

* ``THEMES``: the colour tokens of the light and the dark theme. ``SIGNAL``: the four light colours, the same in
  both themes and used only for the light (strip, disc, dot) and the two message bands.
* ``TYPE`` and ``font(role, lang)``: type roles. Be Vietnam Pro (OFL, ``assets/fonts``) when it loads, else the
  system font. Numbers use the system font with tabular figures (Be Vietnam Pro has no ``tnum``). Chinese,
  Japanese and Korean text names its system font, so Japanese kanji are not drawn with the Chinese font.
* ``qss(tokens)`` and ``palette(tokens)``: one application stylesheet and palette per theme (base style Fusion).
* ``icon(name, colour)``: the few icons, drawn with ``QPainter``.
* ``ThemeController``: the "Giao diện" choice (Theo hệ thống / Sáng / Tối), saved with ``QSettings``, following
  macOS's light/dark mode while the app is open.
* ``contrast`` and ``text_pairs``: WCAG contrast of every text/background pair the GUI uses.

Widgets never call ``setStyleSheet``: they set an ``objectName`` or a ``role``/``kind`` property and the
application stylesheet does the rest; painted widgets read ``active`` in ``paintEvent``.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from string import Template

from PySide6.QtCore import QObject, QPointF, QRectF, QSettings, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QIcon, QImage, QPainter, QPainterPath,
                           QPalette, QPen, QPixmap, QPolygonF)

# ----------------------------------------------------------------- colours
SIGNAL = {"green": "#1E8E5A", "yellow": "#D99A00", "red": "#C8372D", "off": "#9AA5B1"}

_LIGHT = {
    "name": "light",
    # from the approved design
    "cabin": "#EEF1F3", "desk": "#FFFFFF", "panel": "#FFFFFF",
    "text": "#1D2733", "text_sub": "#5B6876", "line": "#D7DDE3", "border": "#C9D1D8",
    "accent": "#2F5DA8", "on_accent": "#FFFFFF",
    # derived (plan-ui-console.md §3.1): contrast and interaction states
    "accent_text": "#2F5DA8", "focus": "#2F5DA8", "accent_hover": "#295294",
    "hover": "#E5E8EB", "pressed": "#DCE1E6", "field": "#FFFFFF", "disabled": "#999EA3",
    "error_bg": SIGNAL["red"], "error_fg": "#FFFFFF", "warn_bg": "#FCF2D9", "warn_fg": "#1D2733",
    "tooltip_bg": "#1D2733", "tooltip_fg": "#FFFFFF",
}
_DARK = {
    "name": "dark",
    "cabin": "#1A222C", "desk": "#232D39", "panel": "#2A3542",
    "text": "#E6EBF0", "text_sub": "#9AA6B2", "line": "#33404E", "border": "#3A4757",
    "accent": "#3A67B5", "on_accent": "#FFFFFF",
    "accent_text": "#8DB0EA", "focus": "#8DB0EA", "accent_hover": "#4A73BB",
    "hover": "#28303A", "pressed": "#313B47", "field": "#1F2833", "disabled": "#7B828B",
    "error_bg": SIGNAL["red"], "error_fg": "#FFFFFF", "warn_bg": "#3A3220", "warn_fg": "#F1D184",
    "tooltip_bg": "#E6EBF0", "tooltip_fg": "#1A222C",
}
THEMES = {"light": _LIGHT, "dark": _DARK}
active: dict = dict(_LIGHT)  # the theme in use; painted widgets read it in paintEvent


def signal_color(level: str) -> str:
    return SIGNAL.get(level, SIGNAL["off"])


# ----------------------------------------------------------------- sizes, motion
SPACE = (4, 8, 12, 16, 24)  # the only spacings
RADIUS_FRAME, RADIUS_BUTTON, RADIUS_STRIP = 12, 6, 0
SIDEBAR_WIDTH = 232
DRAWER_WIDTH = 344
STRIP_HEIGHT, COMPACT_STRIP_HEIGHT = 6, 4
DISC, HALO = 44, 56
# The running text's content column (translation, source, latency, divider) is at most this wide, left-aligned:
# on a very wide (full-screen) window a line stays short enough to read. Narrower, it follows the window.
TRANSCRIPT_MAX_WIDTH = 960
# Motion only when the user or the state changes something (never a running effect). Read at each change,
# so the screenshot script can set them to 0.
LIGHT_FADE_MS = 150
DRAWER_SLIDE_MS = 180

# ----------------------------------------------------------------- type
FONT_DIR = Path(__file__).parent / "assets" / "fonts"
FAMILY = "Be Vietnam Pro"
# role: (points, weight, tabular figures)
TYPE = {
    "translation": (20, 400, False),
    "status": (18, 500, False),
    "channel": (15, 600, False),
    "title": (15, 600, False),
    "source": (13, 400, False),
    "body": (13, 400, False),
    "button": (13, 500, False),
    "label": (12, 400, False),
    "label_strong": (12, 600, False),
    "latency": (12, 400, True),
    "stat": (15, 600, True),
    "log": (12, 400, False),
}
# System fonts for Chinese, Japanese, Korean text: named so that Japanese kanji use a Japanese font (Qt's own
# fallback draws them with PingFang SC). Latin letters inside such a sentence then use that font's own Latin.
# Missing on another system: Qt falls back as before.
CJK_FAMILIES = {"zh": "PingFang SC", "ja": "Hiragino Sans", "ko": "Apple SD Gothic Neo"}
_family: str | None = None
_loaded_from: Path | None = None


def load_fonts(directory: Path | None = None) -> str | None:
    """Load Be Vietnam Pro once per process (needs a QGuiApplication). Returns the family, or None when it
    could not be loaded (then the system font is used)."""
    global _family, _loaded_from
    directory = Path(directory or FONT_DIR)
    if _loaded_from == directory:
        return _family
    families: set[str] = set()
    for path in sorted(directory.glob("*.ttf")):
        fid = QFontDatabase.addApplicationFont(str(path))
        if fid >= 0:
            families.update(QFontDatabase.applicationFontFamilies(fid))
    _family = FAMILY if FAMILY in families else None
    _loaded_from = directory
    return _family


def font_family() -> str | None:
    return _family


def system_family() -> str:
    # The macOS UI font by name: offscreen, the generic system font is an alias that costs a lookup.
    if sys.platform == "darwin":
        return ".AppleSystemUIFont"
    return QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()


def font(role: str, lang: str | None = None) -> QFont:
    """The font of a type role; ``lang`` (app code) adds that language's system font after the main one."""
    points, weight, tabular = TYPE[role]
    f = QFont()
    if tabular:
        f.setFamilies([system_family()])
        f.setFeature(QFont.Tag("tnum"), 1)
    elif role == "log":
        f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    else:
        families = [_family or system_family()]
        if lang in CJK_FAMILIES:
            # First, not second: Qt caches the fallback of the first family per script, so with Be Vietnam Pro
            # first, whichever of zh/ja was drawn first would win for the other (kanji in the Chinese font).
            families.insert(0, CJK_FAMILIES[lang])
        f.setFamilies(families)
    f.setPointSizeF(points)
    f.setWeight(QFont.Weight(weight))
    return f


def prepare_app(app) -> None:
    """Once per application: Fusion as the base style (the stylesheet then looks the same on the Mac and
    offscreen), Tab through every control (macOS: by default only text fields), Be Vietnam Pro as the font."""
    if app.style().name().lower() != "fusion":
        app.setStyle("Fusion")
    app.styleHints().setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
    load_fonts()
    body = font("body")
    if app.font() != body:
        app.setFont(body)


# ----------------------------------------------------------------- stylesheet and palette
_QSS = Template("""
QWidget { color: $text; }
QMainWindow, QWidget#cabin, QWidget#logWindow { background: $cabin; }
QFrame#sidebar { background: $cabin; border: none; border-right: 1px solid $line; }
QFrame#desk, QWidget#desk { background: $desk; }
QWidget#compact { background: $desk; }
QLabel { background: transparent; color: $text; }
QLabel[role="sub"] { color: $text_sub; }
QLabel[role="accent"] { color: $accent_text; }
QLabel#lockNote { background: $warn_bg; color: $warn_fg; border-radius: ${r_button}px; padding: 8px 12px; }
QFrame[kind="error"] { background: $error_bg; border: none; }
QFrame[kind="error"] QLabel { color: $error_fg; }
QFrame[kind="error"] QPushButton { background: transparent; color: $error_fg; border: 1px solid $error_fg;
    border-radius: ${r_button}px; padding: 4px 12px; }
QFrame[kind="warn"] { background: $warn_bg; border: none; }
QFrame[kind="warn"] QLabel { color: $warn_fg; }
QFrame[kind] QToolButton { background: transparent; border: none; border-radius: ${r_button}px; padding: 4px; }
QFrame[kind="error"] QToolButton:focus, QFrame[kind="error"] QPushButton:focus { border: 2px solid $error_fg; }
QFrame[kind="warn"] QToolButton:focus { border: 2px solid $warn_fg; }
QFrame#stats { background: $desk; border: none; border-top: 1px solid $line; }
QFrame#drawer { background: $panel; border: none; border-left: 1px solid $line; }
QScrollArea#drawerScroll, QWidget#drawerBody { background: $panel; border: none; }
QPushButton { background: $desk; color: $text; border: 1px solid $border; border-radius: ${r_button}px;
    padding: 6px 12px; }
QPushButton:hover { background: $hover; }
QPushButton:pressed, QPushButton:checked { background: $pressed; }
QPushButton:focus { border: 2px solid $focus; padding: 5px 11px; }
QPushButton:disabled { color: $disabled; }
QPushButton#side { text-align: left; padding: 8px 12px; }
QPushButton#side:focus { padding: 7px 11px; }
QPushButton#side:checked { background: $pressed; border: 2px solid $focus; padding: 7px 11px; }
QPushButton#primary, QPushButton#iconPrimary { background: $accent; color: $on_accent; border: 1px solid $accent; }
QPushButton#primary { padding: 8px 16px; }
QPushButton#primary:hover, QPushButton#iconPrimary:hover { background: $accent_hover; }
QPushButton#primary:focus, QPushButton#iconPrimary:focus { border: 2px solid $text; }
QPushButton#primary:focus { padding: 7px 15px; }
QPushButton#primary:disabled, QPushButton#iconPrimary:disabled { background: $pressed; color: $disabled;
    border-color: $border; }
QPushButton#flat { background: transparent; border: none; color: $accent_text; padding: 4px 8px; }
QPushButton#flat:hover { background: $hover; }
QPushButton#flat:focus { border: 2px solid $focus; padding: 2px 6px; }
QPushButton#icon, QPushButton#iconPrimary, QToolButton#icon { padding: 0; }
QToolButton#icon { background: transparent; border: none; border-radius: ${r_button}px; }
QToolButton#icon:hover { background: $hover; }
QToolButton#icon:focus { border: 2px solid $focus; }
QPushButton[segment] { border-radius: 0; padding: 6px 8px; }
QPushButton[segment="first"] { border-top-left-radius: ${r_button}px; border-bottom-left-radius: ${r_button}px; }
QPushButton[segment="last"] { border-top-right-radius: ${r_button}px; border-bottom-right-radius: ${r_button}px; }
QPushButton[segment="mid"], QPushButton[segment="last"] { border-left: none; }
QPushButton[segment]:checked { background: $accent; color: $on_accent; border-color: $accent; }
QPushButton[segment]:focus { border: 2px solid $focus; padding: 5px 7px; }
QComboBox { background: $field; color: $text; border: 1px solid $border; border-radius: ${r_button}px;
    padding: 4px 8px; min-height: 22px; }
QComboBox:hover { border-color: $text_sub; }
QComboBox:focus { border: 2px solid $focus; padding: 3px 7px; }
QComboBox:disabled { color: $disabled; }
QComboBox::drop-down { border: none; width: 24px; subcontrol-origin: padding; subcontrol-position: center right; }
QComboBox::down-arrow { image: url("$arrow"); width: 10px; height: 6px; }
QComboBox::down-arrow:disabled { image: url("$arrow_disabled"); }
QComboBox QAbstractItemView { background: $panel; color: $text; border: 1px solid $border;
    selection-background-color: $accent; selection-color: $on_accent; outline: none; }
QCheckBox { color: $text; spacing: 8px; background: transparent; }
QCheckBox:disabled { color: $disabled; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid $text_sub; border-radius: 4px;
    background: $field; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; image: url("$check"); }
QCheckBox::indicator:disabled { border-color: $disabled; }
QCheckBox::indicator:checked:disabled { background: $disabled; border-color: $disabled; }
QCheckBox:focus { outline: none; }
QCheckBox::indicator:focus { border: 2px solid $focus; }
QListWidget#transcript { background: $desk; border: none; }
QPlainTextEdit { background: $desk; color: $text; border: none; selection-background-color: $accent;
    selection-color: $on_accent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 3px; min-height: 24px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border; border-radius: 3px; min-width: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QToolTip { background: $tooltip_bg; color: $tooltip_fg; border: none; padding: 4px 8px; }
""")


def qss(tokens: dict) -> str:
    """The application stylesheet of a theme."""
    return _QSS.substitute(tokens, r_button=RADIUS_BUTTON, arrow=glyph_file("chevron", tokens["text_sub"]),
                           arrow_disabled=glyph_file("chevron", tokens["disabled"]),
                           check=glyph_file("check", tokens["on_accent"])).strip() + "\n"


ARROW_DIR = Path(tempfile.gettempdir()) / "audio-translator-ui"


# A stylesheet takes images from files: once a combo or a check box is styled, the base style no longer draws
# its arrow or its tick. Each glyph is drawn once per colour, at 2x (the "@2x" name tells Qt its pixel ratio).
_GLYPHS = {  # name: (width, height, points) in 2x pixels
    "chevron": (20, 12, ((3, 3), (10, 9), (17, 3))),
    "check": (24, 24, ((5, 12.5), (10, 17.5), (19, 7))),
}


def glyph_file(name: str, color: str) -> str:
    """A small line glyph (``chevron`` or ``check``) in ``color`` as a PNG file; returns its path."""
    width, height, points = _GLYPHS[name]
    path = ARROW_DIR / f"{name}-{color.lstrip('#').upper()}@2x.png"
    if not path.is_file():
        ARROW_DIR.mkdir(parents=True, exist_ok=True)
        img = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(color), 2.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
        p.end()
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        img.save(str(tmp), "PNG")
        os.replace(tmp, path)  # another process writing the same file: either copy is whole
    return path.as_posix()


def palette(tokens: dict) -> QPalette:
    """For what the stylesheet does not draw (combo arrow, check box, selection, tooltips)."""
    p = QPalette()
    c = lambda k: QColor(tokens[k])  # noqa: E731
    roles = {
        QPalette.ColorRole.Window: "cabin", QPalette.ColorRole.WindowText: "text", QPalette.ColorRole.Base: "field",
        QPalette.ColorRole.AlternateBase: "hover", QPalette.ColorRole.Text: "text", QPalette.ColorRole.Button: "desk",
        QPalette.ColorRole.ButtonText: "text", QPalette.ColorRole.Highlight: "accent",
        QPalette.ColorRole.HighlightedText: "on_accent", QPalette.ColorRole.ToolTipBase: "tooltip_bg",
        QPalette.ColorRole.ToolTipText: "tooltip_fg", QPalette.ColorRole.PlaceholderText: "text_sub",
        QPalette.ColorRole.Link: "accent_text", QPalette.ColorRole.Mid: "border", QPalette.ColorRole.Dark: "border",
        QPalette.ColorRole.Light: "desk", QPalette.ColorRole.Midlight: "line", QPalette.ColorRole.Shadow: "line",
    }
    for role, key in roles.items():
        p.setColor(role, c(key))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, c("disabled"))
    return p


# ----------------------------------------------------------------- icons
def icon(name: str, color: str, size: int = 16) -> QIcon:
    """A small line icon in ``color`` (1x and 2x pixmaps): play, stop, expand, close, gear, list."""
    out = QIcon()
    for dpr in (1, 2):
        pm = QPixmap(size * dpr, size * dpr)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _draw_icon(p, name, QColor(color), float(size))
        p.end()
        out.addPixmap(pm)
    return out


def _draw_icon(p: QPainter, name: str, color: QColor, s: float) -> None:
    pen = QPen(color, max(1.5, s / 10))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if name == "play":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(s * .28, s * .18), QPointF(s * .82, s * .5), QPointF(s * .28, s * .82)]))
    elif name == "stop":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(s * .24, s * .24, s * .52, s * .52), s * .08, s * .08)
    elif name == "close":
        p.setPen(pen)
        p.drawLine(QPointF(s * .25, s * .25), QPointF(s * .75, s * .75))
        p.drawLine(QPointF(s * .75, s * .25), QPointF(s * .25, s * .75))
    elif name == "expand":  # two arrows to opposite corners
        p.setPen(pen)
        a, b, h = s * .2, s * .8, s * .3
        p.drawLine(QPointF(s * .58, s * .42), QPointF(b, a))
        p.drawPolyline(QPolygonF([QPointF(b - h, a), QPointF(b, a), QPointF(b, a + h)]))
        p.drawLine(QPointF(s * .42, s * .58), QPointF(a, b))
        p.drawPolyline(QPolygonF([QPointF(a, b - h), QPointF(a, b), QPointF(a + h, b)]))
    elif name == "gear":
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.OddEvenFill)
        c = QPointF(s / 2, s / 2)
        path.addEllipse(c, s * .3, s * .3)
        path.addEllipse(c, s * .12, s * .12)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPath(path)
        p.translate(c)
        for _ in range(8):
            p.drawRoundedRect(QRectF(-s * .07, -s * .46, s * .14, s * .2), s * .03, s * .03)
            p.rotate(45)
    elif name == "list":
        p.setPen(pen)
        for y in (.28, .5, .72):
            p.drawPoint(QPointF(s * .18, s * y))
            p.drawLine(QPointF(s * .36, s * y), QPointF(s * .84, s * y))
    else:
        raise ValueError(f"unknown icon {name!r}")


# ----------------------------------------------------------------- theme choice
CHOICES = ("system", "light", "dark")
PREFS_KEY = "ui/theme"
PREFS_ORG, PREFS_APP = "audio-translator", "gui"
PREFS_FILE: Path | None = None  # tests and the screenshot script: an INI file instead of the user's settings


def open_prefs() -> QSettings:
    """Where the "Giao diện" choice is kept (macOS: ~/Library/Preferences/com.audio-translator.gui.plist)."""
    if PREFS_FILE is not None:
        return QSettings(str(PREFS_FILE), QSettings.Format.IniFormat)
    return QSettings(PREFS_ORG, PREFS_APP)


class ThemeController(QObject):
    """The "Giao diện" choice and the theme in use.

    ``system`` follows macOS (``QStyleHints.colorScheme``, live through ``colorSchemeChanged``); ``light`` and
    ``dark`` force a theme and also set the application's colour scheme, so the macOS title bar matches.
    The choice is saved at once; no other setting of the app is saved.
    """

    changed = Signal(str)  # the theme in use: "light" or "dark"

    def __init__(self, app: QGuiApplication, prefs: QSettings | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.app = app
        self.prefs = prefs if prefs is not None else open_prefs()
        value = self.prefs.value(PREFS_KEY, "system")
        self.choice = value if value in CHOICES else "system"
        self.hints = app.styleHints()
        self.name: str | None = None
        load_fonts()
        self._force_scheme()
        self._system = self.hints.colorScheme()
        self.hints.colorSchemeChanged.connect(self.on_system_scheme)
        self._connected = True
        self.apply()

    def effective(self) -> str:
        if self.choice in ("light", "dark"):
            return self.choice
        return "dark" if self._system == Qt.ColorScheme.Dark else "light"

    def set_choice(self, choice: str) -> None:
        if choice not in CHOICES:
            raise ValueError(f"unknown theme choice {choice!r}")
        self.choice = choice
        self.prefs.setValue(PREFS_KEY, choice)
        self.prefs.sync()
        self._force_scheme()
        if choice == "system":
            self._system = self.hints.colorScheme()
        self.apply()

    def _force_scheme(self) -> None:
        if self.choice == "system":
            self.hints.unsetColorScheme()
        else:
            self.hints.setColorScheme(Qt.ColorScheme.Dark if self.choice == "dark" else Qt.ColorScheme.Light)

    def on_system_scheme(self, scheme) -> None:
        """macOS switched light/dark (or the app's own forced scheme took effect: then it is ignored)."""
        if self.choice != "system":
            return
        self._system = scheme
        self.apply()

    def apply(self) -> None:
        name = self.effective()
        tokens = THEMES[name]
        active.clear()
        active.update(tokens)
        sheet = qss(tokens)
        if self.app.styleSheet() != sheet:  # unchanged: no restyle of every widget
            self.app.setPalette(palette(tokens))
            self.app.setStyleSheet(sheet)
        self.name = name
        self.changed.emit(name)

    def close(self) -> None:
        if self._connected:
            self._connected = False
            try:
                self.hints.colorSchemeChanged.disconnect(self.on_system_scheme)
            except (RuntimeError, TypeError):
                pass


# ----------------------------------------------------------------- contrast (WCAG 2.x)
def _luminance(color: str) -> float:
    h = color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(fg: str, bg: str) -> float:
    hi, lo = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


TEXT_MIN, GRAPHIC_MIN = 4.5, 3.0


def text_pairs(tokens: dict) -> list[tuple[str, str, str, float]]:
    """(what, foreground, background, minimum) for every text and focus ring the GUI draws in this theme."""
    t = tokens
    pairs = []
    for bg in ("cabin", "desk", "panel", "field", "hover", "pressed"):
        pairs.append((f"chữ chính trên {bg}", t["text"], t[bg], TEXT_MIN))
    for bg in ("cabin", "desk", "panel", "field", "hover"):
        pairs.append((f"chữ phụ trên {bg}", t["text_sub"], t[bg], TEXT_MIN))
    pairs += [
        ("chữ trên màu kênh (kênh đang chọn, nút chính, đoạn đang chọn)", t["on_accent"], t["accent"], TEXT_MIN),
        ("chữ trên nút chính khi rê chuột", t["on_accent"], t["accent_hover"], TEXT_MIN),
        ("chữ màu kênh trên mặt bàn (dòng ngăn, nút phẳng)", t["accent_text"], t["desk"], TEXT_MIN),
        ("chữ màu kênh trên ngăn Cài đặt", t["accent_text"], t["panel"], TEXT_MIN),
        ("chữ trên băng lỗi", t["error_fg"], t["error_bg"], TEXT_MIN),
        ("chữ trên băng cảnh báo và dòng khóa", t["warn_fg"], t["warn_bg"], TEXT_MIN),
        ("chữ của tooltip", t["tooltip_fg"], t["tooltip_bg"], TEXT_MIN),
    ]
    for bg in ("cabin", "desk", "panel"):
        pairs.append((f"viền focus trên {bg}", t["focus"], t[bg], GRAPHIC_MIN))
    pairs += [
        ("viền focus của nút chính trên mặt bàn", t["text"], t["desk"], GRAPHIC_MIN),
        ("viền focus trên băng lỗi", t["error_fg"], t["error_bg"], GRAPHIC_MIN),
        ("viền focus trên băng cảnh báo", t["warn_fg"], t["warn_bg"], GRAPHIC_MIN),
        ("viền ô đánh dấu trên ngăn Cài đặt", t["text_sub"], t["panel"], GRAPHIC_MIN),
        ("dấu tích trên ô đã chọn", t["on_accent"], t["accent"], GRAPHIC_MIN),
    ]
    return pairs


def info_pairs(tokens: dict) -> list[tuple[str, str, str]]:
    """Reported, not required: disabled text (WCAG exempts it) and the light colours as shapes."""
    t = tokens
    out = [("chữ của mục bị khóa trên " + bg, t["disabled"], t[bg]) for bg in ("desk", "panel", "field")]
    for level in ("green", "yellow", "red", "off"):
        for bg in ("cabin", "desk"):
            out.append((f"đèn {level} (hình) trên {bg}", SIGNAL[level], t[bg]))
    return out
