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
    assert gui_theme.TRANSCRIPT_MAX_WIDTH == 960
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


# ------------------------------------------------------------ main window
from audio_translator.config import Settings  # noqa: E402
from audio_translator.models import (  # noqa: E402
    ERROR, HEALTH, INFO, RESULT, RUNNING, STARTING, STATUS, STOPPED, STOPPING, WARNING, Event,
)


class Orch:
    """Orchestrator stand-in with a live pair switch (``switch_result``) and a session id."""

    def __init__(self, settings=None, switch_result=True):
        self.settings = settings if settings is not None else Settings()
        self.on_event = None
        self.state = STOPPED
        self.starts = []
        self.switch_calls = []
        self.switch_result = switch_result
        self.stopped = threading.Event()
        self.shutdowns = 0
        self.current_session = None

    def start(self, inp=None, out=None):
        self.starts.append((inp, out))
        self.state = STARTING
        return True

    def stop(self):
        self.stopped.set()

    def switch_pair(self, source, target):
        self.switch_calls.append((source, target))
        if self.switch_result:
            self.settings.source_lang, self.settings.target_lang = source, target
        return self.switch_result

    def shutdown(self):
        self.shutdowns += 1


@pytest.fixture
def make(qapp):
    made = []

    def _make(settings=None, outs=("Speakers", "BlackHole 2ch"), **kw):
        from audio_translator.gui import MainWindow

        orch = Orch(settings, **kw)
        w = MainWindow(orch, input_devices=["Mic A", "AirPods Pro"], output_devices=list(outs))
        made.append(w)
        return w, orch

    yield _make
    for w in made:  # explicit, ordered cleanup: Qt deletes the windows, not Python's GC
        w.shutdown()
        w.compact.hide()
        w.hide()
        w.compact.deleteLater()
        w.deleteLater()
    qapp.processEvents()


def run(w, orch, sid=1):
    w.button.click()
    orch.current_session = sid
    w.on_event(Event(STATUS, "Listening", sid, data={"state": RUNNING}))


def health(w, level, reason="", others=(), sid=1):
    w.on_event(Event(HEALTH, "", sid, data={"level": level, "reason": reason, "others": list(others)}))


def test_channels_are_the_ready_pairs_with_the_voice_each_uses(make):
    from audio_translator.languages import ready_pairs

    w, orch = make()
    assert w.channels.pairs == ready_pairs()
    assert [w.channels.title(i) for i in range(w.channels.count())] == [
        "Việt → Anh", "Anh → Việt", "Việt → Pháp", "Việt → Trung", "Việt → Nhật", "Việt → Hàn"]
    defaults = ["Giọng cloud", "Giọng máy tính", "Giọng máy tính", "Giọng cloud", "Giọng cloud", "Giọng cloud"]
    assert [w.channels.subtitle(i) for i in range(6)] == defaults
    assert w.channels.button(1).accessibleName() == "Anh → Việt, giọng máy tính"
    assert w.channels_title.text() == "Kênh ngôn ngữ"
    assert w.channels.button(0).isChecked() and w.channels.button(0).focusPolicy() == Qt.FocusPolicy.TabFocus
    i = w.voice_combo.findData("edge")  # the user picks the cloud voice: every channel says so
    w.voice_combo.setCurrentIndex(i)
    w.voice_combo.activated.emit(i)
    assert {w.channels.subtitle(k) for k in range(6)} == {"Giọng cloud"}


def test_channels_start_from_tts_engine_on_the_command_line(make):
    w, _ = make(Settings(tts_engine="macos", source_lang="vi", target_lang="ja"))
    assert w.selected_pair() == ("vi", "ja") and w.channels.button(4).isChecked()
    assert {w.channels.subtitle(k) for k in range(6)} == {"Giọng máy tính"}


def test_clicking_a_channel_while_stopped_writes_the_pair(make):
    w, orch = make()
    w.channels.button(2).click()
    assert (orch.settings.source_lang, orch.settings.target_lang) == ("vi", "fr") and orch.switch_calls == []
    assert w.channels.button(2).isChecked() and not w.channels.button(0).isChecked()


def test_clicking_a_channel_while_running_switches_once_and_marks_the_running_text(make, qapp):
    w, orch = make()
    run(w, orch)
    w.on_event(Event(RESULT, "", 1, 1, data={"source_text": "Tôi sẽ gửi báo cáo.", "text": "I'll send a report.",
                                             "latency": 2.9, "source_lang": "vi", "target_lang": "en"}))
    w.channels.button(2).click()  # Việt → Pháp
    for i in (3, 4, 0):  # clicking on at once: the column is locked, nothing more happens
        w.channels.button(i).click()
    _wait(qapp, lambda: orch.switch_calls)
    qapp.processEvents()
    assert orch.switch_calls == [("vi", "fr")]
    assert not w.channels.isEnabled() and not w.button.isEnabled()
    assert w.status_label.isVisible() or not w.isVisible()
    assert w.status_label.text() == "Đang chuyển sang Tiếng Việt → Tiếng Pháp…"
    for ev in (Event(STATUS, "Stopped", 1, data={"state": STOPPED}),
               Event(INFO, "switched", data={"pair_switched": "vi-fr", "previous_pair": "vi-en", "restart": True}),
               Event(STATUS, "Starting", 2, data={"state": STARTING}),
               Event(STATUS, "Listening", 2, data={"state": RUNNING})):
        w.on_event(ev)
    assert w.channels.isEnabled() and w.selected_pair() == ("vi", "fr")
    divider = w.transcript.block(1)
    assert divider.label.text() == "Đổi sang Việt → Pháp"
    assert w.transcript.text_all().endswith("— Việt → Pháp —\n\n")  # copied text keeps its old form


def test_a_refused_switch_goes_back_to_the_running_channel(make, qapp):
    w, orch = make(switch_result=False)
    run(w, orch)
    w.channels.button(3).click()
    _wait(qapp, lambda: w.channels.isEnabled())
    assert orch.switch_calls == [("vi", "zh")] and w.selected_pair() == ("vi", "en")
    assert w.channels.button(0).isChecked()


@pytest.mark.parametrize("level", ["green", "yellow", "red"])
def test_strip_and_disc_take_the_light_colour_with_a_short_fade(make, qapp, level):
    w, orch = make()
    run(w, orch)
    health(w, level, "Câu dài, hãy ngắt nghỉ (câu 9,1 s)")
    want = SIGNAL[level]
    lights = (w.strip, w.light_widget, w.compact.strip, w.compact.dot)  # both windows, one update path
    for wdg in lights:
        assert wdg.level == level and wdg.target_color().name().upper() == want  # the target at once
    _wait(qapp, lambda: all(x.color().name().upper() == want for x in lights), 2.0)
    w.on_event(Event(STATUS, "Stopped", 1, data={"state": STOPPED}))
    assert {x.target_color().name().upper() for x in lights} == {SIGNAL["off"]}


def test_no_effect_runs_by_itself(make, qapp):
    from PySide6.QtCore import QAbstractAnimation

    w, orch = make()
    w.show()
    run(w, orch)
    health(w, "red", "Dừng lại một chút (câu 12,4 s)")
    anims = w.findChildren(QAbstractAnimation)

    def running():
        return [a for a in anims if a.state() == QAbstractAnimation.State.Running]

    assert running()  # the change fades in…
    _wait(qapp, lambda: not running(), 2.0)  # …and stops by itself
    end = time.monotonic() + 0.4
    while time.monotonic() < end:  # nothing starts again on its own
        qapp.processEvents()
        assert not running()
        time.sleep(0.02)
    health(w, "red", "Dừng lại một chút (câu 13,4 s)")  # the same level, new numbers: no effect
    assert not running()
    for wdg in w.findChildren(type(w.light_widget).__mro__[1]):
        assert wdg.graphicsEffect() is None  # no shadows, no effects


def test_light_words_and_the_line_under_them(make):
    w, orch = make()
    assert w.light_text.text() == "Chưa chạy" and not w.status_label.isHidden() and w.light_others.isHidden()
    assert w.status_label.text() == "Đã dừng"
    run(w, orch)
    health(w, "red", "Dừng lại một chút (câu 12,4 s)", ["Đang xử lý, nói chậm lại"])
    assert w.light_text.text() == "Dừng lại một chút (câu 12,4 s)"
    assert not w.light_others.isHidden() and w.status_label.isHidden()
    assert w.light_others.text() == "Cũng: Đang xử lý, nói chậm lại"
    health(w, "green", "Đang nghe, nói bình thường")
    assert w.light_others.isHidden() and w.status_label.isHidden()  # nothing else to say
    w.on_event(Event(STATUS, "Stopped", 1, data={"state": STOPPED}))
    assert w.light_text.text() == "Chưa chạy" and not w.status_label.isHidden()


def test_running_text_rows(make):
    from audio_translator import gui_theme as gt
    from audio_translator.gui_widgets import SentenceRow

    w, orch = make()
    run(w, orch)
    w.on_event(Event(RESULT, "", 1, 1, data={"source_text": "Xin chào mọi người.", "text": "你好。很高兴见到你们。",
                                             "latency": 3.04, "source_lang": "vi", "target_lang": "zh"}))
    row = w.transcript.block(0)
    assert isinstance(row, SentenceRow)
    assert (row.en.text(), row.vi.text(), row.latency.text()) == ("你好。很高兴见到你们。", "Xin chào mọi người.", "3,0 s")
    assert row.en.font().pointSizeF() == 20 and row.vi.font().pointSizeF() == 13
    assert row.latency.font().pointSizeF() == 12 and row.latency.font().families() == [gt.system_family()]
    assert row.en.font().families()[0] == "PingFang SC"  # the Chinese translation: its system font first
    assert row.vi.font().families()[0] == "Be Vietnam Pro"
    assert row.latency.alignment() & Qt.AlignmentFlag.AlignRight
    assert w.transcript.copy_button.objectName() == w.transcript.clear_button.objectName() == "flat"
    assert w.transcript.stats.values() == ("3,0 s", "3,0 s", "1")


def test_devices_in_use_are_shown_under_the_channels(make):
    w, _ = make()
    assert w.device_mic.full_text() == "(Mặc định của hệ thống)" and w.device_out.full_text() == "BlackHole 2ch"
    w.input_combo.setCurrentIndex(w.input_combo.findText("AirPods Pro"))
    assert w.device_mic.full_text() == "AirPods Pro" and w.device_mic.toolTip() == "AirPods Pro"


def test_technical_log_is_a_window_of_its_own(make, qapp):
    w, orch = make()
    w.show()
    log = w.log_window
    assert log.isWindow() and not log.isVisible() and log.windowTitle() == "Nhật ký kỹ thuật"
    assert not (log.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
    assert not w.isAncestorOf(log.log) or log.isWindow()  # not inside the main window's layout
    w.on_event(Event(INFO, "Latency log: /tmp/x.csv"))
    w.log_button.click()
    assert log.isVisible() and "Latency log" in w.log.toPlainText()
    log.close()  # closing only hides it
    assert not log.isVisible() and w.isVisible()
    w.on_event(Event(ERROR, "Something odd happened"))
    w.to_compact()
    w.error_label.details_button.click()  # "Chi tiết": back to the full window, log open
    assert w.isVisible() and log.isVisible() and not w.compact.isVisible()
    w.shutdown()
    assert not log.isVisible()


def test_message_bands_sit_under_the_strip_with_icon_only_close(make):
    w, _ = make(outs=("Speakers",))  # no BlackHole: red band
    layout = w.centralWidget().layout()
    assert [layout.itemAt(i).widget() for i in range(3)] == [w.strip, w.error_label, w.warn_banner]
    assert w.error_label.property("kind") == "error" and w.warn_banner.property("kind") == "warn"
    assert "brew install blackhole-2ch" in w.error_label.text()
    for band in (w.error_label, w.warn_banner):
        assert band.close_button.text() == "" and band.close_button.accessibleName() == "Ẩn thông báo"
    w.error_label.close_button.click()
    assert w.error_label.text() == ""


def test_keyboard_tab_goes_through_channels_and_buttons(make, qapp):
    w, _ = make()
    w.show()
    chain = [*w.channels.buttons, w.settings_button, w.log_button, w.button, w.compact_button,
             w.transcript.copy_button, w.transcript.clear_button]
    for b in chain:
        assert b.focusPolicy() & Qt.FocusPolicy.TabFocus
    seen, wdg = [], chain[0]
    for _ in range(len(chain) - 1):  # the configured tab order, skipping what Tab cannot reach
        wdg = wdg.nextInFocusChain()
        while not (wdg.isVisible() and wdg.isEnabled() and wdg.focusPolicy() & Qt.FocusPolicy.TabFocus):
            wdg = wdg.nextInFocusChain()
        seen.append(wdg)
    assert seen == chain[1:]
    assert qapp.styleHints().tabFocusBehavior() == Qt.TabFocusBehavior.TabFocusAllControls  # macOS: not only fields


def test_minimum_size_keeps_the_layout_whole(make, qapp):
    from PySide6.QtCore import QRect

    w, orch = make()
    w.show()
    run(w, orch)
    health(w, "yellow", "Đang phát bản dịch, chờ một chút (chờ 4,2 s)", ["Câu dài, hãy ngắt nghỉ"])
    w.resize(w.minimumSize())
    qapp.processEvents()
    assert (w.width(), w.height()) == (760, 560)

    def box(x):
        return QRect(x.mapTo(w, x.rect().topLeft()), x.size())

    head = [w.light_widget, w.light_text, w.button, w.compact_button]
    for a, b in zip(head, head[1:]):
        assert box(a).right() < box(b).left(), (a, b)  # side by side, no overlap
    for b in (w.button, w.compact_button):
        assert b.width() >= b.sizeHint().width()  # not cut
    last = box(w.channels.button(5))
    assert last.bottom() < box(w.device_mic).top() and last.height() >= w.channels.button(5).sizeHint().height()
    assert box(w.log_button).bottom() <= w.height()
    for cap in w.transcript.stats.captions:
        assert cap.width() >= cap.sizeHint().width()
    assert box(w.transcript.list).height() > 150  # room for the running text


def test_gui_sets_no_stylesheet_of_its_own():
    for name in ("gui.py", "gui_widgets.py"):  # every colour comes from gui_theme's application stylesheet
        text = (SRC / name).read_text()
        assert ".setStyleSheet(" not in text and "QGraphicsEffect" not in text, name


# ------------------------------------------------------------ settings drawer
def _box(w, x):
    from PySide6.QtCore import QRect

    return QRect(x.mapTo(w, x.rect().topLeft()), x.size())


def _key(qapp, widget, key):
    from PySide6.QtTest import QTest

    QTest.keyClick(widget, key)
    qapp.processEvents()


def test_settings_drawer_slides_in_over_the_desk_and_closes_three_ways(make, qapp):
    from PySide6.QtTest import QTest

    w, _ = make()
    w.show()
    assert QTest.qWaitForWindowActive(w)
    d = w.drawer
    assert d.parentWidget() is w.desk and d.isHidden() and not d.is_open
    assert not w.esc_shortcut.isEnabled()
    w.settings_button.click()  # opens: the button shows pressed (D6) while it is open
    assert d.is_open and w.settings_button.isChecked() and w.settings_button.text() == "Cài đặt"
    assert d.slide.state() == d.slide.State.Running and d.slide.duration() == 180
    assert d.slide.easingCurve().type() == d.slide.easingCurve().Type.OutCubic
    _wait(qapp, lambda: d.slide.state() == d.slide.State.Stopped)
    assert (d.width(), d.x(), d.y(), d.height()) == (344, w.desk.width() - 344, 0, w.desk.height())
    assert d.title.text() == "Cài đặt" and d.close_button.accessibleName() == "Đóng cài đặt"
    w.resize(900, 600)  # a new size: the drawer stays against the right edge at once
    qapp.processEvents()
    assert (d.x(), d.height()) == (w.desk.width() - 344, w.desk.height())

    d.close_button.click()  # 1: the close button; slides out, then hides
    assert not d.is_open and not w.settings_button.isChecked() and not d.isHidden()
    _wait(qapp, d.isHidden)
    w.settings_button.click()
    _wait(qapp, lambda: d.slide.state() == d.slide.State.Stopped)
    assert w.esc_shortcut.isEnabled()
    _key(qapp, w, Qt.Key.Key_Escape)  # 2: Esc
    assert not d.is_open and not w.esc_shortcut.isEnabled()
    _wait(qapp, d.isHidden)
    w.settings_button.click()
    w.settings_button.click()  # 3: the button again, even mid-slide
    assert not d.is_open
    _wait(qapp, d.isHidden)
    assert d.x() >= w.desk.width()  # slid out of sight before hiding


def test_drawer_items_in_order_and_the_lock_while_running(make, qapp, monkeypatch):
    from PySide6.QtWidgets import QLabel

    monkeypatch.setattr(gui_theme, "DRAWER_SLIDE_MS", 0)
    w, orch = make()
    w.show()
    w.open_settings()
    qapp.processEvents()
    captions = [lb.text() for lb in sorted(
        (lb for lb in w.drawer.body.findChildren(QLabel) if lb.property("role") == "sub" and lb.isVisible()
         and lb not in (w.output_help, w.channel_uses)), key=lambda lb: (_box(w, lb).y(), _box(w, lb).x()))]
    assert captions == ["Micro", "Đầu ra (micro ảo)", "Model nhận dạng", "Bộ dịch", "Giọng đọc", "Lọc nhiễu",
                        "Giao diện"]
    assert _box(w, w.translator_combo).y() == _box(w, w.voice_combo).y()  # side by side
    assert _box(w, w.translator_combo).right() < _box(w, w.voice_combo).left()
    assert _box(w, w.channel_uses).y() > _box(w, w.voice_combo).bottom()
    assert _box(w, w.anti_stall_check).y() > _box(w, w.theme_control).bottom()
    assert w.output_help.text() == "Trong Zoom hoặc Meet, chọn micro là BlackHole 2ch."
    for x in (w.input_combo, w.voice_combo, w.theme_control, w.anti_stall_check):
        assert _box(w, x).right() <= _box(w, w.drawer).right() - 16  # inside the drawer, nothing cut
    note = w.settings_note
    assert note.isHidden() and note.text() == "Đang chạy: thay đổi áp dụng từ lần Bắt đầu sau."

    processing = [w.input_combo, w.output_combo, w.model_combo, w.translator_combo, w.voice_combo,
                  w.noise_combo, w.anti_stall_check]
    run(w, orch)
    assert not note.isHidden() and not any(x.isEnabled() for x in processing)
    assert all(b.isEnabled() for b in w.theme_control.buttons)  # Giao diện is never locked
    w.theme_control.button("dark").click()  # and applies at once, while running
    assert w.theme.name == "dark" and gui_theme.active["desk"] == "#232D39"
    assert qapp.palette().window().color().name().upper() == "#1A222C"
    w.on_event(Event(STATUS, "Stopped", 1, data={"state": STOPPED}))
    assert note.isHidden() and all(x.isEnabled() for x in processing if x is not w.model_combo)


def test_theme_segments_and_the_choice_saved_for_the_next_window(make, qapp):
    w, _ = make()
    tc = w.theme_control
    assert [b.text() for b in tc.buttons] == ["Theo hệ thống", "Sáng", "Tối"]
    assert [b.property("segment") for b in tc.buttons] == ["first", "mid", "last"]
    assert tc.value() == "system" and tc.buttons[0].isChecked()
    assert all(b.focusPolicy() == Qt.FocusPolicy.TabFocus for b in tc.buttons)
    tc.button("light").click()
    assert tc.value() == "light" and not tc.buttons[0].isChecked()  # one at a time
    tc.button("dark").click()
    assert gui_theme.open_prefs().value("ui/theme") == "dark"
    w.show()
    w.open_settings()
    qapp.processEvents()
    b = tc.button("dark")  # the chosen segment has the accent background
    assert b.grab().toImage().pixelColor(b.width() // 2, 3).name().upper() == THEMES["dark"]["accent"]
    w2, _ = make()  # the next launch opens dark
    assert (w2.theme_control.value(), w2.theme.name) == ("dark", "dark")


def test_system_choice_in_the_window_follows_macos(make, qapp):
    w, _ = make()
    hints = qapp.styleHints()
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert w.theme.name == "dark" and qapp.palette().window().color().name().upper() == "#1A222C"
    assert w.theme_control.value() == "system"
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert w.theme.name == "light" and qapp.palette().window().color().name().upper() == "#EEF1F3"


def test_by_channel_is_the_default_and_the_line_says_what_the_channel_uses(make):
    w, orch = make()
    for combo in (w.translator_combo, w.voice_combo):
        assert (combo.itemText(0), combo.itemData(0), combo.currentIndex()) == ("Theo kênh", "", 0)
    assert w.channel_uses.text() == "Việt → Anh: Argos, giọng cloud"
    w.channels.button(2).click()
    assert w.channel_uses.text() == "Việt → Pháp: NLLB-600M, giọng máy tính"
    i = w.translator_combo.findData("google")  # a pick holds for every channel
    w.translator_combo.setCurrentIndex(i)
    w.translator_combo.activated.emit(i)
    w.channels.button(3).click()
    assert w.channel_uses.text() == "Việt → Trung: Google, giọng cloud"
    assert w.translator_combo.currentText() == "Google (cần mạng)"
    run(w, orch)
    assert orch.settings.translator == "google"
    w.on_event(Event(STATUS, "Stopped", 1, data={"state": STOPPED}))
    w.translator_combo.setCurrentIndex(0)  # "Theo kênh" again: back to each channel's own
    w.translator_combo.activated.emit(0)
    assert w.channel_uses.text() == "Việt → Trung: M2M100-418M, giọng cloud"
    run(w, orch, sid=2)
    assert orch.settings.translator is None
    # the Google band names the translator really used, never the dropdown's "Theo kênh"
    w.on_event(Event(WARNING, "Offline translation failed (x); using Google Translate for this segment", 2))
    assert "M2M100-418M chưa sẵn sàng" in w.warn_banner.text() and "Theo kênh" not in w.warn_banner.text()


def test_tab_goes_into_the_open_drawer_and_esc_gives_the_focus_back(make, qapp, monkeypatch):
    from PySide6.QtTest import QTest

    monkeypatch.setattr(gui_theme, "DRAWER_SLIDE_MS", 0)
    w, _ = make()
    w.show()
    assert QTest.qWaitForWindowActive(w)
    w.settings_button.setFocus(Qt.FocusReason.TabFocusReason)
    _key(qapp, w.settings_button, Qt.Key.Key_Space)  # Space presses the button
    assert w.drawer.is_open and w.settings_button.hasFocus()
    chain = [w.transcript.clear_button, w.drawer.close_button, w.input_combo, w.output_combo, w.translator_combo,
             w.voice_combo, w.noise_combo, *w.theme_control.buttons, w.anti_stall_check]  # model: fixed, skipped
    seen, wdg = [], chain[0]
    for _ in range(len(chain) - 1):
        wdg = wdg.nextInFocusChain()
        while not (wdg.isVisible() and wdg.isEnabled() and wdg.focusPolicy() & Qt.FocusPolicy.TabFocus):
            wdg = wdg.nextInFocusChain()
        seen.append(wdg)
    assert seen == chain[1:]
    w.noise_combo.setFocus(Qt.FocusReason.TabFocusReason)
    _key(qapp, w.noise_combo, Qt.Key.Key_Escape)
    assert not w.drawer.is_open and w.settings_button.hasFocus()


def test_no_output_opens_the_drawer_with_the_red_band(make):
    w, orch = make(outs=("Speakers",))
    w.button.click()
    assert not orch.starts and w.drawer.is_open and w.settings_button.isChecked()
    assert w.error_label.text().startswith("Chưa chọn đầu ra")


# ------------------------------------------------------------ compact bar
def test_short_status_drops_the_numbers_and_keeps_the_phrase_that_fits(qapp):
    from audio_translator.gui_widgets import CompactWindow, short_status
    from audio_translator.health import MESSAGES, OK_MESSAGE

    font = gui_theme.font("label_strong")
    width = CompactWindow.STATUS_WIDTH
    assert short_status("Dừng lại một chút (câu 12,4 s)", font, width) == "Dừng lại một chút"
    assert short_status(OK_MESSAGE, font, width) == "Đang nghe"  # green: as in the design
    metrics = QFontMetricsF(font)
    for message in {*MESSAGES.values(), OK_MESSAGE}:
        short = short_status(f"{message} (chờ 4,2 s)", font, width)
        assert "(" not in short and message.startswith(short)
        assert metrics.horizontalAdvance(short) <= width or "," not in short  # fits, or one phrase cut with …


def test_compact_bar_strip_dot_short_status_sentence_and_icon_buttons(make, qapp):
    w, orch = make()
    c = w.compact
    assert c.windowFlags() & Qt.WindowType.WindowStaysOnTopHint and c.windowType() == Qt.WindowType.Window
    assert c.strip.height() == 4 and (c.dot.width(), c.dot.height()) == (12, 12)
    assert c.status.full_text() == "Chưa chạy" and c.dot.accessibleName() == "Đèn tắt"
    assert c.en.full_text() == "Chưa có câu nào" and c.en.property("role") == "sub" and c.en.toolTip() == ""
    for b, name in ((c.button, "Bắt đầu"), (c.expand_button, "Mở rộng")):
        assert b.text() == "" and not b.icon().isNull() and b.accessibleName() == b.toolTip() == name
    w.to_compact()
    qapp.processEvents()
    assert c.width() <= 420 and c.height() <= 60
    assert not c.button.hasFocus() and not c.expand_button.hasFocus()  # no focus ring until Tab
    c.button.click()  # start from the bar
    assert orch.starts and c.button.accessibleName() == "Dừng"
    orch.current_session = 1
    w.on_event(Event(STATUS, "Listening", 1, data={"state": RUNNING}))
    health(w, "green", "Đang nghe, nói bình thường")
    assert c.status.full_text() == "Đang nghe" and c.status.toolTip() == "Đang nghe, nói bình thường"
    assert c.status.width() <= c.STATUS_WIDTH
    zh = "我明天早上会把报告发给你，请你在会议之前看一下并告诉我你的意见。"
    w.on_event(Event(RESULT, "", 1, 1, data={"source_text": "Tôi sẽ gửi báo cáo cho bạn vào sáng mai.", "text": zh,
                                             "latency": 2.9, "source_lang": "vi", "target_lang": "zh"}))
    qapp.processEvents()
    assert c.full_en == zh and c.en.toolTip() == zh and c.en.text().endswith("…") and c.en.property("role") == ""
    if sys.platform == "darwin":
        assert c.en.font().families()[0] == "PingFang SC"  # the language's own font first
    left = [c.dot, c.status, c.en, c.button, c.expand_button]  # in a row, nothing on top of another
    for a, b in zip(left, left[1:]):
        assert a.geometry().right() < b.geometry().left(), (a, b)
    assert c.expand_button.geometry().right() <= c.width()
    w.theme_control.button("dark").click()  # the bar follows the theme too
    assert gui_theme.active["desk"] == "#232D39"


def test_compact_bar_keeps_its_place_and_closing_it_expands(make, qapp):
    w, _ = make()
    w.to_compact()
    c = w.compact
    g = (c.screen() or QApplication.primaryScreen()).availableGeometry()
    assert (c.x() + c.width(), c.y()) == (g.x() + g.width() - 16, g.y() + 80)
    c.move(g.x() + 40, g.y() + 300)
    c.expand_button.click()
    assert w.isVisible() and not c.isVisible()
    w.to_compact()
    assert c.pos().y() == g.y() + 300  # remembered
    c.close()
    assert w.isVisible() and not c.isVisible()


# ------------------------------------------------------------ screenshots
SHOTS = [*(f"full-{t}-{lv}" for t in ("light", "dark") for lv in ("off", "green", "yellow", "red")),
         "settings-light", "settings-dark", "error-light", "error-dark", "switched-light", "switched-dark",
         *(f"compact-{t}-{lv}" for t in ("light", "dark") for lv in ("green", "yellow", "red")), "wide-light"]


def test_screenshot_script_writes_the_pictures(tmp_path, qapp):
    import subprocess

    from PySide6.QtGui import QImage

    script = ROOT / "scripts" / "ui_screenshots.py"
    done = subprocess.run([sys.executable, str(script), "--out", str(tmp_path)], capture_output=True, text=True,
                          timeout=180)
    assert done.returncode == 0, done.stderr[-2000:]
    assert sorted(p.stem for p in tmp_path.glob("*.png")) == sorted(SHOTS) and len(SHOTS) == 21
    for name in SHOTS:
        img = QImage(str(tmp_path / f"{name}.png"))
        if name.startswith("compact"):
            assert img.width() == 840 and img.height() <= 120, name  # 420 px wide, at 2x
        elif name.startswith("wide"):
            assert (img.width(), img.height()) == (3200, 1800), name  # 1600 x 900 at 2x: the 960 px column
        else:
            assert (img.width(), img.height()) == (1920, 1280), name  # 960 x 640 at 2x
    assert sorted(p.stem for p in (ROOT / "docs" / "ui").glob("*.png")) == sorted(SHOTS)  # the committed set


# ------------------------------------------------------------ running text width
LONG_EN = ("I would like to introduce our group's project: an application that listens to a Vietnamese speaker, "
           "translates into another language, and reads the translation aloud to the person at the other end of the "
           "call, almost instantly.")


def _running_text(w, qapp):
    """A short sentence, a long one and a divider; returns (short row, long row, divider row)."""
    t = w.transcript
    t.add("Cuộc họp sẽ bắt đầu lúc ba giờ chiều nay.", "The meeting will begin at three o'clock.", 2.8, "vi", "en")
    t.add("Tôi xin giới thiệu đồ án của nhóm.", LONG_EN, 4.2, "vi", "en")
    t.add_divider("Việt → Pháp")
    qapp.processEvents()
    return t.block(0), t.block(1), t.block(2)


def _item_height(w, row):
    return w.transcript.list.item(row).sizeHint().height()


def test_running_text_keeps_a_960_px_column_left_aligned_on_a_wide_window(make, qapp):
    w, _ = make()
    w.resize(1600, 900)
    w.show()
    short, long_, divider = _running_text(w, qapp)
    view = w.transcript.list.viewport().width()
    assert view > 960 + 48 + 200  # really wide
    for row in (short, long_, divider):
        col = row.content_rect()
        assert row.width() == view and (col.left(), col.width()) == (24, 960)  # left-aligned, capped
    for row in (short, long_):
        col = row.content_rect()
        assert row.en.geometry().left() == row.vi.geometry().left() == 24
        assert abs(row.latency.geometry().right() - col.right()) <= 1  # latency on the column's right edge
        assert row.en.geometry().right() < row.latency.geometry().left()
    assert long_.en.width() < 960 and long_.en.height() >= 2 * long_.en.fontMetrics().lineSpacing()  # wraps at 960
    assert long_.en.height() >= long_.en.heightForWidth(long_.en.width())  # nothing cut
    assert _item_height(w, 1) == long_.height()
    col = divider.content_rect()  # the divider: centred in the column, its lines inside it
    assert abs(divider.label.geometry().center().x() - col.center().x()) <= 1
    from audio_translator.gui_widgets import Rule

    rules = divider.findChildren(Rule)
    assert len(rules) == 2 and all(col.left() <= r.geometry().left() and r.geometry().right() <= col.right()
                                   for r in rules)
    img = short.grab().toImage()  # the line under a sentence ends with the column
    line = gui_theme.active["line"]
    y = short.height() - 1
    assert img.pixelColor(col.right(), y).name().upper() == line
    assert img.pixelColor(col.right() + 8, y).name().upper() != line


def test_running_text_still_follows_a_narrower_window(make, qapp):
    w, _ = make()  # 960 x 640: the area is narrower than the cap
    w.show()
    short, long_, divider = _running_text(w, qapp)
    view = w.transcript.list.viewport().width()
    assert view < 960 + 48
    for row in (short, long_, divider):
        assert row.content_rect().width() == view - 48  # the column follows the window, as before
    assert abs(short.latency.geometry().right() - (view - 24 - 1)) <= 1
    narrow = _item_height(w, 1)
    w.resize(1600, 900)  # wider: the long sentence needs fewer lines, up to the cap
    qapp.processEvents()
    wide = _item_height(w, 1)
    assert wide < narrow and long_.content_rect().width() == 960
    w.resize(2400, 900)  # wider still: nothing changes inside the column
    qapp.processEvents()
    assert _item_height(w, 1) == wide and long_.content_rect().width() == 960
    w.resize(960, 640)  # and back
    qapp.processEvents()
    assert _item_height(w, 1) == narrow and long_.content_rect().width() == view - 48


def _right(widget, to, inset=0):
    """x of the widget's last pixel column (less ``inset``), in ``to``'s coordinates."""
    from PySide6.QtCore import QPoint

    return widget.mapTo(to, QPoint(widget.width() - 1 - inset, 0)).x()


def _left(widget, to):
    from PySide6.QtCore import QPoint

    return widget.mapTo(to, QPoint(0, 0)).x()


def test_corner_buttons_and_figures_line_up_with_the_column_on_a_wide_window(make, qapp):
    w, _ = make()
    w.resize(1600, 900)
    w.show()
    short, _, _ = _running_text(w, qapp)
    t = w.transcript
    left, width, capped = t.column()
    assert (left, width, capped) == (24, 960, True)
    col_right = left + width - 1
    assert _right(short.latency, t) == col_right  # the latency ends on the column's right edge…
    assert _right(t.clear_button, t, inset=t.FLAT_PAD_X) == col_right  # …and so do the words of "Xóa"
    assert left <= _left(t.copy_button, t) and _right(t.copy_button, t) < _left(t.clear_button, t)
    assert t.width() - _right(t.clear_button, t) > 300  # far from the edge now (1600 px window: 376 px)
    cells = [(_left(c, t), _right(c, t)) for c in t.stats.captions]  # the three figures share the column
    assert cells[0][0] == left and abs(cells[-1][1] - col_right) <= 1
    widths = [r - l + 1 for l, r in cells]
    assert max(widths) - min(widths) <= 1
    for cap, val in zip(t.stats.captions, (t.stats.last, t.stats.median, t.stats.count)):
        assert _left(val, t) == _left(cap, t)  # each value under its caption


def test_corner_buttons_and_figures_stay_as_before_on_a_narrower_window(make, qapp):
    w, _ = make()  # 960 x 640
    w.show()
    _running_text(w, qapp)
    t = w.transcript
    assert t.column()[2] is False
    assert t.bar.contentsMargins().right() == 16 and _right(t.clear_button, t) == t.width() - 17
    m = t.stats.layout().contentsMargins()
    assert (m.left(), m.right()) == (24, 24)
    assert abs(_right(t.stats.captions[-1], t) - (t.width() - 25)) <= 1  # the figures span the whole bar
    w.resize(1600, 900)  # wide, then back: the margins follow
    qapp.processEvents()
    assert t.column()[2] is True and t.bar.contentsMargins().right() > 16
    w.resize(960, 640)
    qapp.processEvents()
    assert t.bar.contentsMargins().right() == 16 and (t.stats.layout().contentsMargins().right()) == 24


# ------------------------------------------------------------ figures: the run from "Bắt đầu"
FIGURES_TIP = "Tính từ lúc bấm Bắt đầu, gồm mọi kênh"


def said(w, text, latency, pair=("vi", "en"), sid=1, seg=1):
    w.on_event(Event(RESULT, "", sid, seg, data={"source_text": f"câu {seg}", "text": text, "latency": latency,
                                                 "source_lang": pair[0], "target_lang": pair[1]}))


def switch_to(w, orch, qapp, button, pair, sid):
    """A pair switch while running, with the events the orchestrator sends (its session restarts)."""
    w.channels.button(button).click()
    _wait(qapp, lambda: orch.switch_calls)
    orch.current_session = sid
    for ev in (Event(STATUS, "Stopped", sid - 1, data={"state": STOPPED}),
               Event(INFO, "switched", data={"pair_switched": "-".join(pair), "previous_pair": "vi-en",
                                             "restart": True}),
               Event(STATUS, "Starting", sid, data={"state": STARTING}),
               Event(STATUS, "Listening", sid, data={"state": RUNNING})):
        w.on_event(ev)


def test_the_median_is_called_trung_vi_and_says_what_it_counts(make):
    w, _ = make()
    stats = w.transcript.stats
    assert [c.text() for c in stats.captions] == ["Câu gần nhất", "Trung vị", "Số câu đã dịch"]
    assert stats.captions[1].toolTip() == stats.median.toolTip() == FIGURES_TIP


def test_a_pair_switch_does_not_restart_the_figures(make, qapp):
    w, orch = make()
    run(w, orch)
    t = w.transcript
    for seg, lat in enumerate((2.0, 3.0, 4.0), 1):
        said(w, f"Sentence {seg}.", lat, seg=seg)
    assert t.stats.values() == ("4,0 s", "3,0 s", "3")
    switch_to(w, orch, qapp, 2, ("vi", "fr"), sid=2)
    assert orch.switch_calls == [("vi", "fr")] and w.selected_pair() == ("vi", "fr")
    assert t.stats.values() == ("4,0 s", "3,0 s", "3")  # was ("–", "–", "0"): the switch restarted them
    said(w, "Phrase 1.", 6.0, ("vi", "fr"), sid=2, seg=1)
    assert len(t.sentences) == 4 and t.list.count() == 5  # four sentences and the divider
    assert t.stats.values() == ("6,0 s", "3,5 s", "4")  # median of 2, 3, 4 and 6: both channels


def test_clear_restarts_the_figures(make, qapp):
    w, orch = make()
    run(w, orch)
    t = w.transcript
    said(w, "One.", 2.0, seg=1)
    switch_to(w, orch, qapp, 2, ("vi", "fr"), sid=2)
    said(w, "Un.", 3.0, ("vi", "fr"), sid=2, seg=1)
    assert t.stats.values() == ("3,0 s", "2,5 s", "2")
    t.clear_button.click()  # "Xóa", while running
    assert t.list.count() == 0 and t.stats.values() == ("–", "–", "0")
    said(w, "Deux.", 5.0, ("vi", "fr"), sid=2, seg=2)
    assert t.stats.values() == ("5,0 s", "5,0 s", "1")  # counting again from "Xóa"


def test_start_restarts_the_figures_and_keeps_the_sentences(make, qapp):
    w, orch = make()
    run(w, orch)
    t = w.transcript
    said(w, "One.", 2.0, seg=1)
    switch_to(w, orch, qapp, 2, ("vi", "fr"), sid=2)
    said(w, "Un.", 4.0, ("vi", "fr"), sid=2, seg=1)
    w.on_event(Event(STATUS, "Stopped", 2, data={"state": STOPPED}))
    assert t.stats.values() == ("4,0 s", "3,0 s", "2")  # "Dừng" keeps them on screen
    run(w, orch, sid=3)  # "Bắt đầu"
    assert len(orch.starts) == 2
    assert t.stats.values() == ("–", "–", "0") and len(t.sentences) == 2 and t.list.count() == 3
    said(w, "Deux.", 1.5, ("vi", "fr"), sid=3, seg=1)
    assert t.stats.values() == ("1,5 s", "1,5 s", "1")
