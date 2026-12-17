"""UI "cabin console" (plan-ui-console.md), offscreen: theme, layout, channels, settings drawer, log window,
compact bar, motion, keyboard, strings, screenshots."""

import os
import re
import sys
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFontMetricsF, QTextLayout  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from audio_translator import gui_theme  # noqa: E402
from audio_translator.gui_theme import SIGNAL, THEMES, ThemeController, contrast, text_pairs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "audio_translator"


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _wait(qapp, cond, timeout=3.0):
    end = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < end, "timed out"
        qapp.processEvents()
        time.sleep(0.01)


# ------------------------------------------------------------ design tokens
def test_tokens_are_the_approved_colours():
    light, dark = THEMES["light"], THEMES["dark"]
    approved = {
        "cabin": ("#EEF1F3", "#1A222C"), "desk": ("#FFFFFF", "#232D39"), "panel": ("#FFFFFF", "#2A3542"),
        "text": ("#1D2733", "#E6EBF0"), "text_sub": ("#5B6876", "#9AA6B2"), "line": ("#D7DDE3", "#33404E"),
        "border": ("#C9D1D8", "#3A4757"), "accent": ("#2F5DA8", "#3A67B5"), "on_accent": ("#FFFFFF", "#FFFFFF"),
    }
    for key, (want_light, want_dark) in approved.items():
        assert (light[key], dark[key]) == (want_light, want_dark), key
    assert SIGNAL == {"green": "#1E8E5A", "yellow": "#D99A00", "red": "#C8372D", "off": "#9AA5B1"}


def test_light_colours_only_for_the_light_and_the_message_bands():
    for name, tokens in THEMES.items():
        sheet = gui_theme.qss(tokens)
        for level in ("green", "yellow", "red"):
            for line in sheet.splitlines():
                if SIGNAL[level].lower() in line.lower():
                    assert '[kind="error"]' in line or '[kind="warn"]' in line, (name, line)
        assert SIGNAL["yellow"].lower() not in sheet.lower()  # never as text (nor anywhere) in the stylesheet
        for key in ("text", "text_sub", "accent_text", "warn_fg", "error_fg", "tooltip_fg", "disabled"):
            assert tokens[key].upper() not in (SIGNAL["green"], SIGNAL["yellow"]), (name, key)
    assert THEMES["light"]["warn_fg"] == THEMES["light"]["text"]  # no yellow text on a light background


@pytest.mark.parametrize("name", ["light", "dark"])
def test_every_text_reaches_4_5_to_1_and_focus_rings_3_to_1(name):
    bad = [(what, fg, bg, round(contrast(fg, bg), 2)) for what, fg, bg, need in text_pairs(THEMES[name])
           if contrast(fg, bg) < need]
    assert not bad
    assert len(text_pairs(THEMES[name])) >= 20


def test_contrast_script_prints_both_tables():
    import subprocess

    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "ui_contrast.py")], capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0, out.stderr
    assert "### Theme sáng" in out.stdout and "### Theme tối" in out.stdout
    assert "Mọi cặp bắt buộc đều đạt." in out.stdout and "KHÔNG" not in out.stdout


def test_spacing_radius_and_motion_follow_the_design():
    assert gui_theme.SPACE == (4, 8, 12, 16, 24)
    assert (gui_theme.RADIUS_FRAME, gui_theme.RADIUS_BUTTON, gui_theme.RADIUS_STRIP) == (12, 6, 0)
    assert (gui_theme.SIDEBAR_WIDTH, gui_theme.DRAWER_WIDTH, gui_theme.STRIP_HEIGHT, gui_theme.DISC) == (232, 344, 6, 44)
    assert (gui_theme.LIGHT_FADE_MS, gui_theme.DRAWER_SLIDE_MS) == (150, 180)
    sizes = {role: spec[0] for role, spec in gui_theme.TYPE.items()}
    assert (sizes["translation"], sizes["status"], sizes["channel"], sizes["source"], sizes["label"],
            sizes["latency"]) == (20, 18, 15, 13, 12, 12)
    assert gui_theme.TYPE["status"][1] == 500 and gui_theme.TYPE["channel"][1] >= 600


# ------------------------------------------------------------ fonts
def test_be_vietnam_pro_ships_with_its_licence_and_loads(qapp):
    files = sorted(p.name for p in gui_theme.FONT_DIR.iterdir())
    assert files == ["BeVietnamPro-Medium.ttf", "BeVietnamPro-Regular.ttf", "BeVietnamPro-SemiBold.ttf", "OFL.txt"]
    assert "SIL Open Font License" in (gui_theme.FONT_DIR / "OFL.txt").read_text()
    assert gui_theme.load_fonts() == "Be Vietnam Pro"
    f = gui_theme.font("translation")
    assert f.families()[0] == "Be Vietnam Pro" and f.pointSizeF() == 20


def test_without_the_font_files_the_system_font_is_used(qapp, tmp_path):
    try:
        assert gui_theme.load_fonts(tmp_path) is None
        assert gui_theme.font("translation").families() == [gui_theme.system_family()]
    finally:
        assert gui_theme.load_fonts() == "Be Vietnam Pro"


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS system font has tabular figures")
def test_numbers_have_equal_width_digits(qapp):
    for role in ("latency", "stat"):
        m = QFontMetricsF(gui_theme.font(role))
        assert m.horizontalAdvance("1111") == m.horizontalAdvance("0000") == m.horizontalAdvance("8888")
    m = QFontMetricsF(gui_theme.font("label"))  # Be Vietnam Pro itself has none: why numbers use the system font
    assert m.horizontalAdvance("1111") < m.horizontalAdvance("0000")


def _runs(text, font):
    lay = QTextLayout(text, font)
    lay.beginLayout()
    line = lay.createLine()
    line.setLineWidth(4000)
    lay.endLayout()
    return [(r.rawFont().familyName(), list(r.glyphIndexes())) for r in line.glyphRuns()]


@pytest.mark.skipif(sys.platform != "darwin", reason="the fonts named are macOS system fonts")
def test_chinese_japanese_korean_use_their_own_system_font_in_any_order(qapp):
    gui_theme.load_fonts()
    texts = {"ja": "会議は午後三時に始まります。", "zh": "你好。很高兴见到你们。", "ko": "회의는 오후 세 시에 시작합니다."}
    want = {"ja": "Hiragino Sans", "zh": "PingFang SC", "ko": "Apple SD Gothic Neo"}
    for lang in ("ja", "zh", "ko", "zh", "ja"):  # Qt caches fallbacks: the order must not matter
        for role in ("translation", "source", "label"):
            runs = _runs(texts[lang], gui_theme.font(role, lang))
            assert runs and all(0 not in glyphs for _, glyphs in runs), (lang, role)  # no missing glyph
            assert {family for family, _ in runs} == {want[lang]}, (lang, role, runs)
    vi = _runs("Tôi sẽ gửi báo cáo cho bạn vào sáng mai.", gui_theme.font("translation", "vi"))
    assert {family for family, _ in vi} == {"Be Vietnam Pro"} and all(0 not in g for _, g in vi)


@pytest.mark.parametrize("name", ["play", "stop", "expand", "close", "gear", "list"])
def test_icons_are_drawn(qapp, name):
    ic = gui_theme.icon(name, "#1D2733", 16)
    img = ic.pixmap(16, 16).toImage()
    assert not ic.isNull() and any(img.pixelColor(x, y).alpha() for x in range(16) for y in range(16))


# ------------------------------------------------------------ theme choice
def test_theme_choice_defaults_to_system_is_saved_and_read_back(qapp):
    c = ThemeController(qapp)
    try:
        assert c.choice == "system" and c.name == "light"  # offscreen: no dark system scheme
        assert gui_theme.active["desk"] == "#FFFFFF" and "#FFFFFF" in qapp.styleSheet()
        c.set_choice("dark")
        assert c.name == "dark" and gui_theme.active["desk"] == "#232D39" and "#232D39" in qapp.styleSheet()
        assert gui_theme.open_prefs().value("ui/theme") == "dark"
        c2 = ThemeController(qapp)  # next launch
        assert (c2.choice, c2.name) == ("dark", "dark")
        c2.set_choice("system")
        c2.close()
    finally:
        c.close()


def test_system_choice_follows_macos_while_open_and_a_forced_one_does_not(qapp):
    c = ThemeController(qapp)
    seen = []
    c.changed.connect(seen.append)
    hints = qapp.styleHints()
    try:
        hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)  # macOS switched to dark
        assert c.name == "dark" and seen[-1] == "dark"
        hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
        assert c.name == "light"
        c.set_choice("light")
        hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
        assert c.name == "light"  # forced: macOS does not change it
        c.set_choice("dark")
        hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
        assert c.name == "dark"
    finally:
        c.set_choice("system")
        c.close()
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)  # a closed controller no longer listens
    assert c.name == "light"


def test_unknown_saved_choice_falls_back_to_system(qapp):
    gui_theme.open_prefs().setValue("ui/theme", "purple")
    c = ThemeController(qapp)
    try:
        assert c.choice == "system"
        with pytest.raises(ValueError):
            c.set_choice("purple")
    finally:
        c.close()
