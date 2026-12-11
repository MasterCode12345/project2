"""PySide6 GUI for real calls: a full window and an always-on-top compact window.

Talks only to the orchestrator API and its events. Orchestrator events arrive on
worker threads; they are marshalled to the Qt thread through a ``Signal``
(queued connection) before touching any widget. Every visible string comes from
``gui_strings``; the orchestrator's English texts go to the technical log.
"""

from __future__ import annotations

import argparse
import sys
import threading

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .asr import LOCAL_MODELS
from .config import ANTI_STALL_PRESETS, Settings, anti_stall_preset, apply_anti_stall_preset, glossary_settings
from .gui_strings import (MODEL_NOT_CONVERTED, MODEL_NOT_DOWNLOADED, MODEL_STATUS, NOISE, TRANSLATOR_SHORT,
                          TRANSLATORS, VI, VOICES, error_headline, is_google_fallback, lang_name, model_event_text,
                          pair_label, pair_short, status_text, translator_tip, voice_tip)
from .languages import asr_model_supports, pair_profile, ready_pairs
from .gui_widgets import Banner, CollapsibleSection, CompactWindow, LightWidget, TranscriptView
from .models import (ERROR, HEALTH, IDLE, INFO, MODEL, RESULT, RUNNING, STARTING, STATUS, STOPPED, STOPPING,
                     WARNING, Event)

DEFAULT_INPUT = VI["default_input"]
NO_OUTPUT = VI["no_output"]
FIXED_MODEL = VI["fixed_model"]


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


class MainWindow(QMainWindow):
    def __init__(self, orchestrator=None, settings: Settings | None = None,
                 input_devices: list[str] | None = None,
                 output_devices: list[str] | None = None) -> None:
        super().__init__()
        self.setWindowTitle(VI["window_title"])
        self.settings = settings or Settings()
        self.bridge = EventBridge()
        self.bridge.event.connect(self.on_event, Qt.ConnectionType.QueuedConnection)

        if orchestrator is None:
            from .orchestrator import Orchestrator

            orchestrator = Orchestrator(self.settings)
        self.orch = orchestrator
        self.orch.on_event = self.bridge.event.emit  # thread-safe signal emit
        self._shut = False
        app = QApplication.instance()
        if app is not None:  # Cmd+Q while compact (main window hidden) must still shut down
            app.aboutToQuit.connect(self.shutdown)

        # ---- banners
        self.error_label = Banner("#c62828", details=True)
        self.error_label.details_clicked.connect(self.show_details)
        self.warn_banner = Banner("#f9a825", color="#212121")

        # ---- control row
        # Language pair: only ready pairs (languages.ready_pairs, never source == target). Stopped: the
        # next session uses it. Running: Orchestrator.switch_pair stops the session and starts one with
        # the new pair on the same devices; the dropdown stays locked until that is done (and while
        # starting/stopping).
        self._switching = False  # a live pair switch is in progress
        self._switch_restarted = False  # its new session is starting (after the old one stopped)
        self.pair_combo = QComboBox()
        self.pair_combo.setStyleSheet("font-size: 13pt;")
        for src, tgt in ready_pairs():
            self.pair_combo.addItem(pair_label(src, tgt), f"{src}-{tgt}")
        self.pair_combo.activated.connect(self.on_pair_activated)
        self.button = QPushButton(VI["start"])
        self.button.setMinimumHeight(44)
        self.button.setMinimumWidth(150)
        self.button.setStyleSheet("font-size: 15pt; font-weight: bold;")
        self.button.clicked.connect(self.on_button)
        self.status_label = QLabel(VI["light_off"])
        self.compact_button = QPushButton(VI["compact"])
        self.compact_button.clicked.connect(self.to_compact)

        # ---- light
        self.light_widget = LightWidget(72)
        self.light = self.light_widget.disc
        self.light_text = self.light_widget.text
        self.light_others = self.light_widget.others

        # ---- translation pane
        self.transcript = TranscriptView()

        # ---- settings (collapsed)
        self.input_combo = QComboBox()
        self.input_combo.addItem(DEFAULT_INPUT)
        self.input_combo.addItems(input_devices if input_devices is not None else _device_names("input"))
        self.output_combo = QComboBox()
        outs = output_devices if output_devices is not None else _device_names("output")
        blackhole = [n for n in outs if "blackhole" in n.lower()]
        if not blackhole:
            # Never default to real speakers: the user must choose explicitly.
            self.output_combo.addItem(NO_OUTPUT, "")
        for name in outs:
            self.output_combo.addItem(name, name)
        if blackhole:
            self.output_combo.setCurrentIndex(outs.index(blackhole[0]))
        self.output_help = QLabel(VI["output_help"])
        self.output_help.setStyleSheet("color: #8a8a8a;")
        self.model_combo = QComboBox()
        models = self._list_models()
        self._has_models = bool(models)
        if self._has_models:
            self._fill_model_combo(models)
            # ``activated`` fires only on user interaction, never on programmatic changes.
            self.model_combo.activated.connect(self.on_model_activated)
        else:
            self.model_combo.addItem(FIXED_MODEL, "")
        self.translator_combo = QComboBox()
        for value, label in TRANSLATORS:
            self.translator_combo.addItem(label, value)
        # like the speech below: the selected pair's translator until the user picks one
        self.translator_combo.setToolTip(translator_tip([pair_profile(*p) for p in ready_pairs()]))
        self.translator_combo.activated.connect(self._on_translator_activated)
        self._translator_choice: str | None = None
        self.noise_combo = QComboBox()
        for value, label in NOISE:
            self.noise_combo.addItem(label, value)
        # Speech: the selected pair's default (languages.PAIRS) until the user picks one (``activated``
        # fires only on user interaction); a pick, or --tts-engine, then holds for every pair.
        self.voice_combo = QComboBox()
        for value, label in VOICES:
            self.voice_combo.addItem(label, value)
        self.voice_combo.setToolTip(voice_tip([pair_profile(*p) for p in ready_pairs()]))
        self.voice_combo.activated.connect(self._on_voice_activated)
        self._voice_choice: str | None = None
        # Anti-stall (experimental, off by default): checked = preset c4b. ``clicked`` fires only on
        # user interaction, so a preset opened from the command line (c4a) is kept until clicked.
        self.anti_stall_check = QCheckBox(VI["anti_stall"])
        self.anti_stall_check.setToolTip(VI["anti_stall_tip"])
        self.anti_stall_check.clicked.connect(self._on_anti_stall_clicked)
        self._init_from_settings()
        self.settings_note = QLabel(VI["settings_locked"])
        self.settings_note.setStyleSheet("color: #8a8a8a;")
        self.settings_note.setWordWrap(True)
        form = QFormLayout()
        form.addRow(VI["mic"], self.input_combo)
        form.addRow(VI["output"], self.output_combo)
        form.addRow("", self.output_help)
        form.addRow(VI["model"], self.model_combo)
        form.addRow(VI["translator"], self.translator_combo)
        form.addRow(VI["noise"], self.noise_combo)
        form.addRow(VI["voice"], self.voice_combo)
        form.addRow("", self.anti_stall_check)
        settings_box = QWidget()
        settings_col = QVBoxLayout(settings_box)
        settings_col.setContentsMargins(12, 0, 0, 0)
        settings_col.addLayout(form)
        settings_col.addWidget(self.settings_note)
        self.settings_section = CollapsibleSection(VI["settings"], settings_box)

        # ---- technical log (hidden)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.log.setMinimumHeight(120)
        self.tech_section = CollapsibleSection(VI["tech_log"], self.log)

        # ---- layout
        controls = QHBoxLayout()
        controls.addWidget(self.pair_combo)
        controls.addWidget(self.button)
        controls.addWidget(self.status_label, 1)
        controls.addWidget(self.compact_button)
        layout = QVBoxLayout()
        layout.addWidget(self.error_label)
        layout.addWidget(self.warn_banner)
        layout.addLayout(controls)
        layout.addWidget(self.light_widget)
        layout.addWidget(self.transcript, 1)
        layout.addWidget(self.settings_section)
        layout.addWidget(self.tech_section)
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)
        self.resize(640, 720)

        # ---- compact window (same state, one update path)
        self.compact = CompactWindow(self.on_button, self.to_full)

        if not blackhole:
            self.error_label.show_message(VI["no_blackhole"])
        self._apply_state(STOPPED)

    # ------------------------------------------------------------- settings
    def _orch_settings(self):
        return getattr(self.orch, "settings", None) or self.settings

    def _init_from_settings(self) -> None:
        """Dropdowns and the anti-stall box start from the orchestrator's settings (e.g.
        ``--translator nllb-600m``, ``--asr-anti-stall c4b``)."""
        s = self._orch_settings()
        pair = f"{getattr(s, 'source_lang', '')}-{getattr(s, 'target_lang', '')}"
        for combo, value in ((self.noise_combo, getattr(s, "ns_mode", None)),
                             (self.pair_combo, pair)):
            idx = combo.findData(value)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        # off: unchecked; c4b, c4a or other non-default decoding fields: checked, and kept as they
        # are until the user clicks the box (then c4b or off).
        self.anti_stall_check.setChecked(anti_stall_preset(s) != "off")
        self._anti_stall_clicked = False
        self._voice_choice = getattr(s, "tts_engine", None)  # --tts-engine counts as a pick
        self._translator_choice = getattr(s, "translator", None)  # and so does --translator
        self._update_pair_tip()

    @Slot()
    def _on_anti_stall_clicked(self) -> None:
        self._anti_stall_clicked = True

    def selected_pair(self) -> tuple[str, str] | None:
        data = self.pair_combo.currentData()
        return tuple(data.split("-", 1)) if data else None

    @Slot(int)
    def _on_voice_activated(self, index: int) -> None:
        self._voice_choice = self.voice_combo.itemData(index)

    @Slot(int)
    def _on_translator_activated(self, index: int) -> None:
        self._translator_choice = self.translator_combo.itemData(index)

    def _update_pair_tip(self) -> None:
        pair = self.selected_pair()
        if pair:
            self.pair_combo.setToolTip(VI["pair_tip"].format(source=lang_name(pair[0]), target=lang_name(pair[1])))
        self._sync_pair_defaults()

    def _sync_pair_defaults(self) -> None:
        """Speech and translator dropdowns: the user's pick, else the selected pair's default."""
        pair = self.selected_pair()
        prof = pair_profile(*pair) if pair else None
        for combo, value in ((self.voice_combo, self._voice_choice or (prof.tts_engine if prof else None)),
                             (self.translator_combo, self._translator_choice or (prof.translator if prof else None))):
            idx = combo.findData(value)
            if idx >= 0:
                combo.setCurrentIndex(idx)

    def _write_pair(self, s) -> None:
        pair = self.selected_pair()
        if s is not None and pair:
            s.source_lang, s.target_lang = pair

    def _orch_pair(self) -> tuple[str, str] | None:
        s = getattr(self.orch, "settings", None)
        return (s.source_lang, s.target_lang) if s is not None else None

    def _show_pair(self, pair: tuple[str, str] | None) -> None:
        idx = self.pair_combo.findData(f"{pair[0]}-{pair[1]}") if pair else -1
        if idx >= 0:
            self.pair_combo.setCurrentIndex(idx)
        self._update_pair_tip()

    @Slot(int)
    def on_pair_activated(self, index: int) -> None:
        """User picked a pair. Stopped: the orchestrator's settings get it at once (the next session and
        a model selection see it). Running: a live switch (``Orchestrator.switch_pair``, off the Qt
        thread: it closes and opens audio streams)."""
        pair = self.selected_pair()
        if pair is None:
            return
        if self._state == RUNNING and not self._switching and hasattr(self.orch, "switch_pair"):
            if pair == self._orch_pair():
                return
            self._switching, self._switch_restarted = True, False
            self._apply_state(self._state)  # locks the dropdown and the button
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
        self._update_pair_tip()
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
                self.settings_section.set_expanded(True)
                return
            inp = self.input_combo.currentText()
            self.error_label.clear()
            self.warn_banner.clear()
            self._apply_settings()
            self.transcript.new_session()
            self._apply_state(STARTING)
            # start() is asynchronous: model loading happens off the UI thread.
            if not self.orch.start(None if inp == DEFAULT_INPUT else inp, out):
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
        self.tech_section.set_expanded(True)
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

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
                if self._switching and (state == RUNNING or (state == STOPPED and self._switch_restarted)):
                    self._end_switch()  # the new session runs, or its start failed (error banner)
            self.status_label.setText(status_text(state or self._state, ev.message))
        elif ev.kind == HEALTH:
            if ev.session_id is not None and ev.session_id == getattr(self.orch, "current_session", ev.session_id):
                self.set_light(ev.data.get("level", "off"), ev.data.get("reason", ""), ev.data.get("others") or [])
        elif ev.kind == RESULT:
            vi, en = ev.data.get("source_text", ""), ev.data.get("text", "")
            self.transcript.add(vi, en, ev.data.get("latency"))
            self.compact.set_sentence(en)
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
                # emitted after the old session stopped: every sentence of it is already above the line
                pair = tuple(ev.data["pair_switched"].split("-", 1))
                self._show_pair(pair)
                self.transcript.add_divider(pair_short(*pair))
                self.transcript.new_session()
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
                value = self.translator_combo.currentData()
                label = TRANSLATOR_SHORT.get(value, self.translator_combo.currentText())
                self.warn_banner.show_message(VI["mt_google"].format(translator=label), ev.message)

    def set_light(self, level: str, reason: str = "", others: list[str] | None = None) -> None:
        """One update path for both windows: the light and its reason are always the same."""
        self.light_widget.set_light(level, reason, others)
        self.compact.light.set_light(level, reason, others)

    @property
    def light_level(self) -> str:
        return self.light_widget.level

    def _apply_state(self, state: str) -> None:
        if state != RUNNING:
            self.set_light("off")
        self._state = state
        running_like = state in (STARTING, RUNNING)
        label = VI["stop"] if running_like else VI["start"]
        switching = getattr(self, "_switching", False)
        for b in (self.button, self.compact.button):
            b.setText(label)
            b.setEnabled(state != STOPPING and not switching)
        stopped = state in (STOPPED, IDLE)
        # the pair can also change while running (a live switch), never while starting/stopping
        self.pair_combo.setEnabled(state in (STOPPED, IDLE, RUNNING) and not switching)
        for w in (self.input_combo, self.output_combo, self.translator_combo, self.noise_combo,
                  self.voice_combo, self.anti_stall_check):
            w.setEnabled(stopped)
        self.model_combo.setEnabled(self._has_models and stopped)
        self.settings_note.setVisible(not stopped)
        self.status_label.setText(status_text(state, ""))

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
