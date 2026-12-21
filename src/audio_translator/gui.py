"""PySide6 GUI for real calls ("cabin console", plan-ui-console.md): a full window and an always-on-top
compact window.

Talks only to the orchestrator API and its events. Orchestrator events arrive on
worker threads; they are marshalled to the Qt thread through a ``Signal``
(queued connection) before touching any widget. Every visible string comes from
``gui_strings``; the orchestrator's English texts go to the technical log. Colours,
type and sizes come from ``gui_theme``.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import gui_theme
from .asr import LOCAL_MODELS
from .config import ANTI_STALL_PRESETS, Settings, anti_stall_preset, apply_anti_stall_preset, glossary_settings
from .gui_strings import (MODEL_NOT_CONVERTED, MODEL_NOT_DOWNLOADED, MODEL_STATUS, NOISE, TRANSLATOR_SHORT,
                          TRANSLATORS, VI, VOICES, error_headline, is_google_fallback, lang_name, model_event_text,
                          pair_label, pair_short, status_text, translator_tip, voice_tip)
from .gui_theme import ThemeController
from .gui_widgets import (Banner, ChannelList, CompactWindow, ElidedLabel, LogWindow, Rule, SegmentedControl,
                          SettingsDrawer, SignalStrip, StatusLight, TranscriptView, label, role)
from .languages import asr_model_supports, pair_profile, ready_pairs
from .models import (ERROR, HEALTH, IDLE, INFO, MODEL, RESULT, RUNNING, STARTING, STATUS, STOPPED, STOPPING,
                     WARNING, Event)

DEFAULT_INPUT = VI["default_input"]
NO_OUTPUT = VI["no_output"]
FIXED_MODEL = VI["fixed_model"]
DEFAULT_SIZE = (960, 640)
MINIMUM_SIZE = (760, 560)


def model_item_text(info) -> str:
    """Dropdown text for a ``ModelInfo``: name, status and ``✓`` when selected."""
    if info.status == "not-downloaded" and info.name in LOCAL_MODELS:
        status = MODEL_NOT_CONVERTED  # converted once locally, never downloaded
    elif info.status == "not-downloaded":
        status = MODEL_NOT_DOWNLOADED.format(size=info.size_label)
    else:
        status = MODEL_STATUS.get(info.status, info.status)
    return f"{info.name} — {status}" + (" ✓" if info.selected else "")


class EventBridge(QObject):
    event = Signal(object)


def _device_names(kind: str) -> list[str]:
    try:
        from .devices import list_devices

        return [d.name for d in list_devices(kind)]
    except Exception:
        return []


def _restart_portaudio() -> None:
    from .devices import refresh

    refresh()


def _button(text: str, name: str | None = None, font_role: str = "button") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    b.setFont(gui_theme.font(font_role))
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # Tab reaches it; a mouse click leaves no focus ring
    return b


class MainWindow(QMainWindow):
    """Light strip on top; language channels on the left; the status row, the running text of translations
    and the session figures on the desk; settings in a drawer over the desk; the technical log in a window
    of its own."""

    def __init__(self, orchestrator=None, settings: Settings | None = None,
                 input_devices: list[str] | None = None,
                 output_devices: list[str] | None = None,
                 device_lister: Callable[[str], list[str]] | None = None,
                 device_refresher: Callable[[], None] | None = None) -> None:
        """``input_devices`` / ``output_devices``: fixed lists (tests), never read again. Otherwise the lists
        come from ``device_lister`` (default: PortAudio) and are read again when the drawer opens while stopped
        (``device_refresher`` restarts PortAudio first) and once a session runs."""
        super().__init__()
        live = input_devices is None and output_devices is None
        self._device_lister = device_lister or (_device_names if live else None)
        self._device_refresher = device_refresher or (_restart_portaudio if live and device_lister is None else None)
        self.setWindowTitle(VI["window_title"])
        self.settings = settings or Settings()
        self.bridge = EventBridge()
        self.bridge.event.connect(self.on_event, Qt.ConnectionType.QueuedConnection)
        app = QApplication.instance()
        gui_theme.prepare_app(app)
        self.theme = ThemeController(app, parent=self)

        if orchestrator is None:
            from .orchestrator import Orchestrator

            orchestrator = Orchestrator(self.settings)
        self.orch = orchestrator
        self.orch.on_event = self.bridge.event.emit  # thread-safe signal emit
        self._shut = False
        if app is not None:  # Cmd+Q while compact (main window hidden) must still shut down
            app.aboutToQuit.connect(self.shutdown)

        # ---- light strip and message bands (top, full width)
        self.strip = SignalStrip()
        self.error_label = Banner("error", details=True)
        self.error_label.details_clicked.connect(self.show_details)
        self.warn_banner = Banner("warn")

        # ---- language channels: only ready pairs (languages.ready_pairs, never source == target). Stopped: the
        # next session uses it. Running: Orchestrator.switch_pair stops the session and starts one with the new
        # pair on the same devices; the column stays locked until that is done (and while starting/stopping).
        self._switching = False  # a live pair switch is in progress
        self._switch_restarted = False  # its new session is starting (after the old one stopped)
        pairs = ready_pairs()
        self.channels = ChannelList(
            pairs, [pair_short(*p) for p in pairs],
            [VI["pair_tip"].format(source=lang_name(s), target=lang_name(t)) for s, t in pairs])
        self.channels.pair_clicked.connect(self.on_channel_clicked)

        # ---- status row: light, its words, Start/Stop, Compact
        self.light_widget = StatusLight()
        self.light = self.light_widget
        self.light_text = label(VI["light_off"], "status", wrap=True)
        self.light_others = label("", "label", "sub", wrap=True)
        self.status_label = label(VI["light_off"], "label", "sub", wrap=True)
        self.button = _button(VI["start"], "primary", "channel")
        self.button.setMinimumHeight(40)
        self.button.clicked.connect(self.on_button)
        self.compact_button = _button(VI["compact"])
        self.compact_button.setMinimumHeight(40)
        self.compact_button.clicked.connect(self.to_compact)

        # ---- running text of translations, with the session figures
        self.transcript = TranscriptView()

        # ---- settings (in the drawer)
        self.input_combo = QComboBox()
        self.output_combo = QComboBox()
        lister = self._device_lister or _device_names
        outs = output_devices if output_devices is not None else lister("output")
        self._fill_device_combos(input_devices if input_devices is not None else lister("input"), outs)
        blackhole = [n for n in outs if "blackhole" in n.lower()]
        self.output_help = label(VI["output_help"], "label", "sub", wrap=True)
        self.model_combo = QComboBox()
        models = self._list_models()
        self._has_models = bool(models)
        if self._has_models:
            self._fill_model_combo(models)
            # ``activated`` fires only on user interaction, never on programmatic changes.
            self.model_combo.activated.connect(self.on_model_activated)
        else:
            self.model_combo.addItem(FIXED_MODEL, "")
        # Translator and speech: "Theo kênh" (data "", Settings value None: each pair's own, languages.PAIRS)
        # until the user picks one (``activated`` fires only on user interaction); a pick, or --translator /
        # --tts-engine, then holds for every pair; picking "Theo kênh" again goes back to each pair's own.
        self.translator_combo = QComboBox()
        self.translator_combo.addItem(VI["by_channel"], "")
        for value, text in TRANSLATORS:
            self.translator_combo.addItem(text, value)
        self.translator_combo.setToolTip(translator_tip([pair_profile(*p) for p in ready_pairs()]))
        self.translator_combo.activated.connect(self._on_translator_activated)
        self._translator_choice: str | None = None
        self.noise_combo = QComboBox()
        for value, text in NOISE:
            self.noise_combo.addItem(text, value)
        self.voice_combo = QComboBox()
        self.voice_combo.addItem(VI["by_channel"], "")
        for value, text in VOICES:
            self.voice_combo.addItem(text, value)
        self.voice_combo.setToolTip(voice_tip([pair_profile(*p) for p in ready_pairs()]))
        self.voice_combo.activated.connect(self._on_voice_activated)
        self._voice_choice: str | None = None
        # Anti-stall (experimental, off by default): checked = preset c4b. ``clicked`` fires only on
        # user interaction, so a preset opened from the command line (c4a) is kept until clicked.
        self.anti_stall_check = QCheckBox(VI["anti_stall"])
        self.anti_stall_check.setToolTip(VI["anti_stall_tip"])
        self.anti_stall_check.clicked.connect(self._on_anti_stall_clicked)
        for w in (self.input_combo, self.output_combo, self.model_combo, self.translator_combo, self.noise_combo,
                  self.voice_combo, self.anti_stall_check):
            w.setFont(gui_theme.font("body"))
            if isinstance(w, QComboBox):  # as wide as the drawer, not as the longest item (device names…)
                w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                w.setMinimumContentsLength(8)
        self.channel_uses = label("", "label", "sub", wrap=True)  # what the selected channel uses
        self.settings_note = label(VI["settings_locked"], "body", wrap=True)
        self.settings_note.setObjectName("lockNote")
        # Appearance: applies at once and is never locked (it is not a processing setting); saved by the controller.
        self.theme_control = SegmentedControl([(c, VI["theme_names"][c]) for c in gui_theme.CHOICES])
        self.theme_control.set_value(self.theme.choice)
        self.theme_control.changed.connect(self.theme.set_choice)

        # ---- technical log: a window of its own
        self.log_window = LogWindow(self)
        self.log = self.log_window.log

        # ---- layout
        central = QWidget()
        central.setObjectName("cabin")
        # Keyboard focus starts here, not on the first channel: no focus ring until the user presses Tab.
        central.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.strip)
        root.addWidget(self.error_label)
        root.addWidget(self.warn_banner)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_sidebar())
        body.addWidget(self._build_desk(), 1)
        root.addLayout(body, 1)
        self.setCentralWidget(central)
        central.setFocus()
        self.resize(*DEFAULT_SIZE)
        self.setMinimumSize(*MINIMUM_SIZE)
        self._build_drawer()
        self._init_from_settings()
        self._update_devices()
        self.input_combo.currentIndexChanged.connect(self._update_devices)
        self.output_combo.currentIndexChanged.connect(self._update_devices)
        self._tab_order()

        # ---- compact window (same state, one update path)
        self.compact = CompactWindow(self.on_button, self.to_full)

        self.theme.changed.connect(self._retheme)
        self._retheme()
        if not blackhole:
            self.error_label.show_message(VI["no_blackhole"])
        self._apply_state(STOPPED)

    # ------------------------------------------------------------- layout
    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(gui_theme.SIDEBAR_WIDTH)
        self.channels_title = label(VI["channels_title"], "label_strong", "sub")
        self.device_mic = ElidedLabel()
        self.device_out = ElidedLabel()
        devices = QGridLayout()
        devices.setContentsMargins(4, 0, 4, 0)
        devices.setHorizontalSpacing(12)
        devices.setVerticalSpacing(4)
        for row, (key, value) in enumerate((("device_mic", self.device_mic), ("device_out", self.device_out))):
            value.setFont(gui_theme.font("label_strong"))
            devices.addWidget(label(VI[key], "label", "sub"), row, 0)
            devices.addWidget(value, row, 1)
        devices.setColumnStretch(1, 1)
        self.settings_button = _button(VI["settings"], "side")
        self.settings_button.setCheckable(True)  # checked (pressed look) while the drawer is open
        self.settings_button.toggled.connect(self._on_settings_toggled)
        self.log_button = _button(VI["tech_log"], "side")
        self.log_button.clicked.connect(self.open_log)
        col = QVBoxLayout(side)
        col.setContentsMargins(12, 16, 12, 16)
        col.setSpacing(8)
        col.addWidget(self.channels_title)
        col.addWidget(self.channels)
        col.addStretch(1)
        col.addLayout(devices)
        col.addSpacing(4)
        col.addWidget(self.settings_button)
        col.addWidget(self.log_button)
        return side

    def _build_desk(self) -> QWidget:
        self.desk = QWidget()
        self.desk.setObjectName("desk")
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(2)
        texts.addWidget(self.light_text)
        texts.addWidget(self.status_label)
        texts.addWidget(self.light_others)
        head = QHBoxLayout()
        head.setContentsMargins(24, 16, 24, 16)
        head.setSpacing(16)
        head.addWidget(self.light_widget, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addLayout(texts, 1)
        head.addWidget(self.button, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.compact_button, 0, Qt.AlignmentFlag.AlignVCenter)
        col = QVBoxLayout(self.desk)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addLayout(head)
        col.addWidget(Rule())
        col.addWidget(self.transcript, 1)
        return self.desk

    def _build_drawer(self) -> None:
        d = self.drawer = SettingsDrawer(self.desk)
        d.add_row(None, self.settings_note)
        d.add_row(VI["mic"], self.input_combo)
        d.add_row(VI["output"], self.output_combo, self.output_help)
        d.add_row(VI["model"], self.model_combo)
        pair = QWidget()  # Bộ dịch and Giọng đọc side by side, what the channel uses under both
        grid = QGridLayout(pair)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        grid.addWidget(label(VI["translator"], "label", "sub"), 0, 0)
        grid.addWidget(label(VI["voice"], "label", "sub"), 0, 1)
        grid.addWidget(self.translator_combo, 1, 0)
        grid.addWidget(self.voice_combo, 1, 1)
        grid.addWidget(self.channel_uses, 2, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        d.add_row(None, pair)
        d.add_row(VI["noise"], self.noise_combo)
        d.add_row(VI["theme"], self.theme_control)
        d.add_row(None, self.anti_stall_check, gap=16)
        d.rows.addStretch(1)
        d.toggled.connect(self._on_drawer_toggled)
        # Esc closes the drawer (an open dropdown list takes the first Esc itself); on only while it is open.
        self.esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self.esc_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self.esc_shortcut.setEnabled(False)
        self.esc_shortcut.activated.connect(d.close_drawer)

    def _tab_order(self) -> None:
        chain = [*self.channels.buttons, self.settings_button, self.log_button, self.button, self.compact_button,
                 self.transcript.copy_button, self.transcript.clear_button, self.drawer.close_button,
                 self.input_combo, self.output_combo, self.model_combo, self.translator_combo, self.voice_combo,
                 self.noise_combo, *self.theme_control.buttons, self.anti_stall_check]
        for a, b in zip(chain, chain[1:]):
            QWidget.setTabOrder(a, b)

    @Slot(str)
    def _retheme(self, _name: str = "") -> None:
        """Icons follow the theme's colours; painted widgets repaint."""
        t = gui_theme.active
        self.settings_button.setIcon(gui_theme.icon("gear", t["text"]))
        self.log_button.setIcon(gui_theme.icon("list", t["text"]))
        self._set_button_icon()
        for w in (self.error_label, self.warn_banner, self.drawer, self.compact):
            w.retheme()
        for root in (self, self.compact, self.log_window):
            for w in root.findChildren(QWidget):
                w.update()

    def _set_button_icon(self) -> None:
        running_like = getattr(self, "_state", STOPPED) in (STARTING, RUNNING)
        self.button.setIcon(gui_theme.icon("stop" if running_like else "play", gui_theme.active["on_accent"]))

    # ------------------------------------------------------------- drawer and log
    @Slot()
    def open_settings(self) -> None:
        self.drawer.open_drawer()

    @Slot(bool)
    def _on_settings_toggled(self, on: bool) -> None:
        self.drawer.set_open(on)

    @Slot(bool)
    def _on_drawer_toggled(self, on: bool) -> None:
        """The "Cài đặt" button shows pressed while the drawer is open (D6); Esc works only then. Closed with
        the keyboard inside it, the focus goes back to the button that opens it."""
        self.settings_button.blockSignals(True)
        self.settings_button.setChecked(on)
        self.settings_button.blockSignals(False)
        self.esc_shortcut.setEnabled(on)
        if on:
            self._reload_devices(restart_portaudio=True)
        focus = QApplication.focusWidget()
        if not on and focus is not None and self.drawer.isAncestorOf(focus):
            self.settings_button.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def open_log(self) -> None:
        self.log_window.open()

    def _update_devices(self, *_args) -> None:
        self.device_mic.set_full_text(self.input_combo.currentText())
        self.device_out.set_full_text(self.output_combo.currentText())

    def _fill_device_combos(self, inputs: list[str], outputs: list[str], keep_input: str | None = None,
                            keep_output: str | None = None) -> None:
        """(Re)build the Micro and Đầu ra lists. Each item's data is the device name (None: the system's
        default input; "": no output chosen). ``keep_*``: the name chosen before; a chosen device that is not
        in the list stays chosen, marked "(không thấy)" (Start then reports it)."""
        ic, oc = self.input_combo, self.output_combo
        for c in (ic, oc):
            c.blockSignals(True)
        try:
            ic.clear()
            ic.addItem(DEFAULT_INPUT)
            for name in inputs:
                ic.addItem(name, name)
            if keep_input:
                idx = ic.findData(keep_input)
                if idx < 0:
                    ic.addItem(VI["device_missing"].format(name=keep_input), keep_input)
                    idx = ic.count() - 1
                ic.setCurrentIndex(idx)
            oc.clear()
            blackhole = [n for n in outputs if "blackhole" in n.lower()]
            if not blackhole:
                # Never default to real speakers: the user must choose explicitly.
                oc.addItem(NO_OUTPUT, "")
            for name in outputs:
                oc.addItem(name, name)
            idx = oc.findData(keep_output) if keep_output else -1
            if keep_output and idx < 0:
                oc.addItem(VI["device_missing"].format(name=keep_output), keep_output)
                idx = oc.count() - 1
            if idx < 0 and blackhole:
                idx = oc.findData(blackhole[0])
            oc.setCurrentIndex(max(idx, 0))
        finally:
            for c in (ic, oc):
                c.blockSignals(False)
        if hasattr(self, "device_mic"):
            self._update_devices()

    def _reload_devices(self, restart_portaudio: bool) -> None:
        """Read the device lists again, keeping the choices: when the drawer opens while stopped (PortAudio
        restarted first, so a headset paired since appears) and once a session runs (the orchestrator
        restarted it at Start). Fixed lists (tests) are never read again."""
        if self._device_lister is None:
            return
        if restart_portaudio:
            if self._state not in (STOPPED, IDLE) or self._device_refresher is None:
                return
            t0 = time.monotonic()
            try:
                self._device_refresher()
            except Exception as exc:
                self.log.appendPlainText(f"{WARNING}: {exc}")
                return
            self.log.appendPlainText(f"{INFO}: Audio device lists read again "
                                     f"({(time.monotonic() - t0) * 1000.0:.0f} ms)")
        try:
            inputs, outputs = self._device_lister("input"), self._device_lister("output")
        except Exception as exc:
            self.log.appendPlainText(f"{WARNING}: Audio devices could not be listed: {exc}")
            return
        self._fill_device_combos(inputs, outputs, self.input_combo.currentData(), self.output_combo.currentData())

    # ------------------------------------------------------------- settings
    def _orch_settings(self):
        return getattr(self.orch, "settings", None) or self.settings

    def _init_from_settings(self) -> None:
        """Dropdowns, the channel and the anti-stall box start from the orchestrator's settings (e.g.
        ``--translator nllb-600m``, ``--asr-anti-stall c4b``)."""
        s = self._orch_settings()
        self.channels.set_current((getattr(s, "source_lang", ""), getattr(s, "target_lang", "")))
        idx = self.noise_combo.findData(getattr(s, "ns_mode", None))
        if idx >= 0:
            self.noise_combo.setCurrentIndex(idx)
        # off: unchecked; c4b, c4a or other non-default decoding fields: checked, and kept as they
        # are until the user clicks the box (then c4b or off).
        self.anti_stall_check.setChecked(anti_stall_preset(s) != "off")
        self._anti_stall_clicked = False
        self._voice_choice = getattr(s, "tts_engine", None)  # --tts-engine counts as a pick
        self._translator_choice = getattr(s, "translator", None)  # and so does --translator
        self._pair_views()

    @Slot()
    def _on_anti_stall_clicked(self) -> None:
        self._anti_stall_clicked = True

    def selected_pair(self) -> tuple[str, str] | None:
        return self.channels.current_pair()

    @Slot(int)
    def _on_voice_activated(self, index: int) -> None:
        self._voice_choice = self.voice_combo.itemData(index) or None  # "Theo kênh": None
        self._pair_views()

    @Slot(int)
    def _on_translator_activated(self, index: int) -> None:
        self._translator_choice = self.translator_combo.itemData(index) or None
        self._pair_views()

    def effective_voice(self, pair: tuple[str, str] | None = None) -> str | None:
        """The speech engine a session of ``pair`` (default: the selected one) gets: the pick, else the pair's."""
        pair = pair or self.selected_pair()
        return self._voice_choice or (pair_profile(*pair).tts_engine if pair else None)

    def effective_translator(self, pair: tuple[str, str] | None = None) -> str | None:
        pair = pair or self.selected_pair()
        return self._translator_choice or (pair_profile(*pair).translator if pair else None)

    def _pair_views(self) -> None:
        """What depends on the selected pair and the picks: the dropdowns and each channel's voice."""
        self._sync_pair_defaults()
        self.channels.set_subtitles(lambda pair: VI["voice_short"].get(self.effective_voice(pair) or "", ""))

    def _sync_pair_defaults(self) -> None:
        """Speech and translator dropdowns: the user's pick, else "Theo kênh"; under them, what the selected
        channel uses ("Việt → Pháp: NLLB-600M, giọng máy tính")."""
        for combo, value in ((self.voice_combo, self._voice_choice),
                             (self.translator_combo, self._translator_choice)):
            idx = combo.findData(value or "")
            if idx >= 0:
                combo.setCurrentIndex(idx)
        pair = self.selected_pair()
        if not pair:
            self.channel_uses.clear()
            return
        translator, voice = self.effective_translator(), self.effective_voice()
        self.channel_uses.setText(VI["channel_uses"].format(
            pair=pair_short(*pair), translator=TRANSLATOR_SHORT.get(translator, translator),
            voice=VI["voice_short"].get(voice, voice or "").lower()))

    def _write_pair(self, s) -> None:
        pair = self.selected_pair()
        if s is not None and pair:
            s.source_lang, s.target_lang = pair

    def _orch_pair(self) -> tuple[str, str] | None:
        s = getattr(self.orch, "settings", None)
        return (s.source_lang, s.target_lang) if s is not None else None

    def _show_pair(self, pair: tuple[str, str] | None) -> None:
        if pair:
            self.channels.set_current(pair)
        self._pair_views()

    @Slot(object)
    def on_channel_clicked(self, pair) -> None:
        """User clicked a channel. Stopped: the orchestrator's settings get it at once (the next session and a
        model selection see it). Running: a live switch (``Orchestrator.switch_pair``, off the Qt thread: it
        closes and opens audio streams); the column is locked until it is done, so a second click is lost."""
        pair = tuple(pair)
        if self._state == RUNNING and not self._switching and hasattr(self.orch, "switch_pair"):
            if pair == self._orch_pair():
                return
            self._switching, self._switch_restarted = True, False
            self._apply_state(self._state)  # locks the channels and the button
            self.status_label.setText(VI["pair_switching"].format(pair=pair_label(*pair)))

            def run(_pair=pair):
                try:
                    ok = self.orch.switch_pair(*_pair)
                except Exception as exc:  # unknown language…: reported like a refusal
                    ok = False
                    self.bridge.event.emit(Event(ERROR, f"Could not switch the language pair: {exc}"))
                if not ok:
                    self.bridge.event.emit(Event(INFO, "Language pair switch refused",
                                                 data={"pair_switch_failed": True}))

            threading.Thread(target=run, name="at-gui-switch", daemon=True).start()
            return
        if self._state not in (STOPPED, IDLE):  # not reachable (locked): keep the running pair
            self._show_pair(self._orch_pair())
            return
        self._write_pair(getattr(self.orch, "settings", None))
        self._pair_views()
        self._fill_model_combo()

    def _end_switch(self) -> None:
        self._switching = self._switch_restarted = False
        self._apply_state(self._state)

    def _apply_settings(self) -> None:
        """Only while stopped, right before start(): the orchestrator reads both at session start."""
        s = getattr(self.orch, "settings", None)
        if s is None:
            return
        self._write_pair(s)
        s.translator = self._translator_choice  # None: the pair's translator
        s.ns_mode = self.noise_combo.currentData()
        s.tts_engine = self._voice_choice  # None: the pair's engine
        if self._anti_stall_clicked:  # untouched: whatever the settings had (e.g. c4a) stays
            apply_anti_stall_preset(s, "c4b" if self.anti_stall_check.isChecked() else "off")

    # ------------------------------------------------------------- actions
    @Slot()
    def on_button(self) -> None:
        if self._state in (STOPPED, IDLE):
            out = self.output_combo.currentData()
            if not out:
                self.error_label.show_message(VI["choose_output"])
                self.open_settings()
                return
            inp = self.input_combo.currentData()  # None: the system's default input
            self.error_label.clear()
            self.warn_banner.clear()
            self._apply_settings()
            self.transcript.new_run()  # the figures count from here, across pair switches
            self._apply_state(STARTING)
            # start() is asynchronous: model loading happens off the UI thread.
            if not self.orch.start(inp, out):
                self._apply_state(self.orch.state)
        else:
            self.button.setEnabled(False)
            self.compact.button.setEnabled(False)
            self.status_label.setText(status_text(STOPPING, ""))
            # stop() closes PortAudio streams (may block); keep the Qt thread free.
            threading.Thread(target=self.orch.stop, name="at-gui-stop", daemon=True).start()

    @Slot()
    def show_details(self) -> None:
        if self.compact.isVisible():
            self.to_full()
        self.open_log()

    @Slot()
    def to_compact(self) -> None:
        self.compact.show()
        self.compact.place_top_right()
        self.compact.raise_()
        self.hide()

    @Slot()
    def to_full(self) -> None:
        self.compact.hide()
        self.show()
        self.raise_()
        self.activateWindow()

    @Slot(int)
    def on_model_activated(self, index: int) -> None:
        name = self.model_combo.itemData(index)
        if not name:
            return
        self.error_label.clear()
        if not self.orch.select_model(name):
            self._reset_model_combo()  # refused: the orchestrator already logged why

    # ------------------------------------------------------------- models
    def _list_models(self) -> list:
        lister = getattr(self.orch, "list_models", None)
        if lister is None:
            return []
        try:
            return list(lister())
        except Exception:
            return []

    def _selected_model_name(self) -> str:
        return getattr(self.orch, "selected_model", "") or ""

    def _fill_model_combo(self, models: list | None = None) -> None:
        """Only the models that can recognise the source language of the pair (an English-only model
        is not offered for Vietnamese); called again when the pair changes."""
        if not self._has_models:
            return
        pair = self._orch_pair() or self.selected_pair()
        source = pair[0] if pair else None
        self.model_combo.clear()
        for info in (models if models is not None else self._list_models()):
            if source is None or asr_model_supports(info.name, source):
                self.model_combo.addItem(model_item_text(info), info.name)
        self._reset_model_combo()

    def _reset_model_combo(self) -> None:
        """Point the dropdown back at the orchestrator's selected model."""
        idx = self.model_combo.findData(self._selected_model_name())
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)

    def _refresh_model_items(self) -> None:
        for info in self._list_models():
            idx = self.model_combo.findData(info.name)
            if idx >= 0:
                self.model_combo.setItemText(idx, model_item_text(info))

    # ------------------------------------------------------------- events
    @Slot(object)
    def on_event(self, ev: Event) -> None:
        if ev.kind == STATUS:
            state = ev.data.get("state")
            self.log.appendPlainText(f"{ev.kind}: {ev.message}")
            if state:
                self._apply_state(state)
                if state == RUNNING:
                    self._reload_devices(restart_portaudio=False)  # Start read PortAudio again
                if self._switching and (state == RUNNING or (state == STOPPED and self._switch_restarted)):
                    self._end_switch()  # the new session runs, or its start failed (error banner)
            self.status_label.setText(status_text(state or self._state, ev.message))
        elif ev.kind == HEALTH:
            if ev.session_id is not None and ev.session_id == getattr(self.orch, "current_session", ev.session_id):
                self.set_light(ev.data.get("level", "off"), ev.data.get("reason", ""), ev.data.get("others") or [])
        elif ev.kind == RESULT:
            vi, en = ev.data.get("source_text", ""), ev.data.get("text", "")
            src, tgt = ev.data.get("source_lang"), ev.data.get("target_lang")
            self.transcript.add(vi, en, ev.data.get("latency"), src, tgt)
            self.compact.set_sentence(en, tgt)
        elif ev.kind == MODEL:
            self.log.appendPlainText(f"{ev.kind}: {ev.message}")
            if not self._has_models:
                return
            self._refresh_model_items()
            if ev.data.get("detail") == "selected":
                self._reset_model_combo()
            if self._state in (STOPPED, IDLE) and (
                    ev.data.get("status") == "loading" or ev.data.get("detail") == "selected"):
                text = model_event_text(ev.data.get("model", ""), ev.data.get("detail", ""))
                if text:
                    self.status_label.setText(text)
        elif ev.kind == ERROR:
            self.log.appendPlainText(f"ERROR: {ev.message}")
            # Vietnamese headline + hint; the English original stays in the tooltip and the log.
            self.error_label.show_message(error_headline(ev.message), ev.message)
            if ev.data.get("model") and self._has_models:
                self._refresh_model_items()
                self._reset_model_combo()
        elif ev.kind in (WARNING, INFO):
            self.log.appendPlainText(f"{ev.kind}: {ev.message}")
            if ev.data.get("pair_switched"):
                # emitted after the old session stopped: every sentence of it is already above the line.
                # The figures go on: they count the run from "Bắt đầu", every channel.
                pair = tuple(ev.data["pair_switched"].split("-", 1))
                self._show_pair(pair)
                self.transcript.add_divider(pair_short(*pair))
                self._fill_model_combo()
                if ev.data.get("restart"):
                    self._switch_restarted = True
                elif self._switching:
                    self._end_switch()
            elif ev.data.get("pair_switch_failed"):
                self._show_pair(self._orch_pair())
                self._end_switch()
            elif ev.data.get("model_language_fallback"):
                # The selected model cannot recognise the pair's source language: the pair's model runs.
                self.error_label.show_message(VI["model_language"].format(
                    model=ev.data.get("model"), fallback=ev.data.get("fallback"),
                    language=lang_name(ev.data.get("source_lang", ""))), ev.message)
            elif ev.data.get("model_fallback"):
                # The selected model is missing: say so where errors show, not only in the log.
                self.error_label.show_message(VI["model_fallback"].format(
                    model=ev.data.get("model"), fallback=ev.data.get("fallback"), command=ev.data.get("command")),
                    ev.message)
            elif ev.kind == WARNING and ev.data.get("glossary_problem"):
                where = ev.data["glossary_problem"].split(": ", 1)[0]
                prev = self.warn_banner.text()
                text = VI["glossary_problem"].format(where=where)
                self.warn_banner.show_message(f"{prev}; {where}" if prev.startswith(text.split(":")[0]) else text,
                                              ev.message)
            elif ev.kind == WARNING and "tts_voice_missing" in ev.data:
                key = "voice_missing" if "tts_engine_unavailable" in ev.data else "backup_missing"
                self.warn_banner.show_message(VI[key].format(voice=ev.data.get("voice") or "?",
                                                             instead=ev.data.get("instead", "")), ev.message)
            elif ev.kind == WARNING and ev.data.get("translator_fallback"):
                name = ev.data["translator_fallback"]
                self.warn_banner.show_message(VI["mt_argos"].format(translator=TRANSLATOR_SHORT.get(name, name)),
                                              ev.message)
            elif ev.kind == WARNING and is_google_fallback(ev.message):
                # the translator the running session uses (the pick, else its pair's), not the dropdown's text
                value = self.effective_translator(self._orch_pair())
                self.warn_banner.show_message(VI["mt_google"].format(translator=TRANSLATOR_SHORT.get(value, value)),
                                              ev.message)

    def set_light(self, level: str, reason: str = "", others: list[str] | None = None) -> None:
        """One update path for both windows: the light and its reason are always the same."""
        others = others or []
        self.strip.set_level(level)
        self.light_widget.set_level(level)
        self.light_text.setText(reason or VI["light_off"])
        self.light_others.setText(VI["light_others"].format("; ".join(others)) if others else "")
        tip = "\n".join([reason, *others]) if reason else ""
        for w in (self.light_widget, self.light_text, self.light_others):
            w.setToolTip(tip)
        self.compact.set_light(level, reason, others)
        self._update_subline()

    def _update_subline(self) -> None:
        """Under the light's words: the other reasons while it is lit, else the state (Đã dừng, Đang tải…)."""
        show_state = self.light_widget.level == "off" or getattr(self, "_switching", False)
        self.status_label.setVisible(show_state)
        self.light_others.setVisible(not show_state and bool(self.light_others.text()))

    @property
    def light_level(self) -> str:
        return self.light_widget.level

    def _apply_state(self, state: str) -> None:
        if state != RUNNING:
            self.set_light("off")
        self._state = state
        running_like = state in (STARTING, RUNNING)
        switching = getattr(self, "_switching", False)
        self.button.setText(VI["stop"] if running_like else VI["start"])
        self._set_button_icon()
        for b in (self.button, self.compact.button):
            b.setEnabled(state != STOPPING and not switching)
        self.compact.set_running(running_like)
        stopped = state in (STOPPED, IDLE)
        # the pair can also change while running (a live switch), never while starting/stopping
        self.channels.setEnabled(state in (STOPPED, IDLE, RUNNING) and not switching)
        for w in (self.input_combo, self.output_combo, self.translator_combo, self.noise_combo,
                  self.voice_combo, self.anti_stall_check):
            w.setEnabled(stopped)
        self.model_combo.setEnabled(self._has_models and stopped)
        self.settings_note.setVisible(not stopped)
        self.status_label.setText(status_text(state, ""))
        self._update_subline()

    # ------------------------------------------------------------- shutdown
    @Slot()
    def shutdown(self) -> None:
        """Idempotent: from closeEvent and from QApplication.aboutToQuit (Cmd+Q while compact)."""
        if self._shut:
            return
        self._shut = True
        self.orch.on_event = None
        self.orch.shutdown()
        self.compact.hide()
        self.log_window.hide()
        self.theme.close()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.shutdown()
        super().closeEvent(event)


def parse_args(argv: list[str] | None) -> tuple[argparse.Namespace, list[str]]:
    """GUI options; anything else is left for Qt (CLI-only options are refused)."""
    from .denoise import NS_MODES
    from .translate import MT_MODELS

    d = Settings()
    p = argparse.ArgumentParser(prog="audio-translator", add_help=True,
                                description="Audio Translator GUI (use --cli for the command line)")
    p.add_argument("--latency-log", default=None, metavar="PATH",
                   help="append one CSV row per segment to PATH (see eval/latency_report.py)")
    p.add_argument("--translator", default=d.translator, choices=["offline", "google", *MT_MODELS],
                   help="initial translation backend (default: the pair's; can be changed in Cài đặt while stopped)")
    p.add_argument("--ns", default=d.ns_mode, choices=list(NS_MODES),
                   help="initial noise suppression (can be changed in Cài đặt while stopped)")
    from .asr import ASR_HINT_CHOICES
    from .cli import (ASR_HINTS_HELP, ASR_THREADS_HELP, GLOSSARY_HELP, TTS_CALL_TIMEOUT_HELP, TTS_ENGINE_HELP, TTS_FALLBACK_HELP,
                      TTS_POLICY_HELP, TTS_SENTENCE_TIMEOUT_HELP, TTS_VOICE_HELP, asr_threads_arg, build_parser, tts_call_timeout_arg)
    from .tts import TTS_ENGINES, TTS_FALLBACKS, TTS_POLICIES
    from .config import tts_voice_arg

    p.add_argument("--glossary", default=None, metavar="PATH", nargs="?", const="", action="append",
                   help=GLOSSARY_HELP)
    p.add_argument("--no-glossary", dest="glossary_off", action="store_true", help="do not use the glossary")
    p.add_argument("--tts-voice", type=tts_voice_arg, default=None, metavar="NAME", help=TTS_VOICE_HELP)
    p.add_argument("--tts-policy", choices=list(TTS_POLICIES), default=None, help=TTS_POLICY_HELP)
    p.add_argument("--tts-call-timeout", type=tts_call_timeout_arg, default=None, metavar="S",
                   help=TTS_CALL_TIMEOUT_HELP)
    p.add_argument("--tts-sentence-timeout", type=tts_call_timeout_arg, default=None, metavar="S",
                   help=TTS_SENTENCE_TIMEOUT_HELP)
    p.add_argument("--tts-fallback", choices=list(TTS_FALLBACKS), default=None, help=TTS_FALLBACK_HELP)
    p.add_argument("--tts-engine", choices=list(TTS_ENGINES), default=None, help=TTS_ENGINE_HELP)
    p.add_argument("--asr-anti-stall", default="off", choices=list(ANTI_STALL_PRESETS),
                   help="experimental, default off: bounded decoding against ASR stalls (c4a: real-token cap, a "
                        "truncated attempt is retried; c4b: also a looping temperature-0 one); see plan-asr-anti-stall.md")

    p.add_argument("--asr-threads", type=asr_threads_arg, default=d.asr_threads, metavar="N",
                   help=ASR_THREADS_HELP)
    p.add_argument("--asr-hints", default=None, choices=list(ASR_HINT_CHOICES), help=ASR_HINTS_HELP)
    args, rest = p.parse_known_args(list(argv or []))

    cli_opts = {o for a in build_parser()._actions for o in a.option_strings}
    cli_only = [a for a in rest if a.split("=", 1)[0] in cli_opts]
    if cli_only:  # an app option must not silently go to Qt and be ignored
        p.error(f"{' '.join(cli_only)}: only with --cli (the GUI accepts --latency-log, --translator, --ns, "
                "--asr-anti-stall, --asr-threads, --asr-hints, --glossary, --no-glossary, --tts-voice, --tts-policy, "
                "--tts-call-timeout, --tts-sentence-timeout, --tts-fallback, --tts-engine)")
    return args, rest


def main(argv: list[str] | None = None) -> int:
    from .cli import tts_settings

    args, qt_args = parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1] + qt_args)
    win = MainWindow(settings=Settings(latency_log=args.latency_log, translator=args.translator, ns_mode=args.ns,
                                       asr_threads=args.asr_threads, asr_hints=args.asr_hints,
                                       **ANTI_STALL_PRESETS[args.asr_anti_stall], **glossary_settings(args),
                                       **tts_settings(args)))
    win.show()
    return app.exec()
