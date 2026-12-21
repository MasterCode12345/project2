"""M1 core: GUI-independent session control and stage workers.

Threads + bounded ``queue.Queue`` (see plan Design Notes). Workers live for the
lifetime of the orchestrator; every item carries its ``session_id`` and any
item from a session that is no longer current is dropped and counted.

Audio callbacks (M2 capture, M8 output) never call into this class beyond a
``put_nowait`` on the monitor queue; events reach the user via ``on_event`` from
worker threads only.
"""

from __future__ import annotations

import queue
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, NamedTuple

from .capture import AudioCapture
from .config import Settings
from .denoise import NoiseSuppressor, from_settings as noise_suppressor_from_settings
from .devices import DeviceInfo, resolve_device
from .devices import refresh as pa_refresh
from .health import GREEN, HealthTracker, Metrics, backlog_level, format_reasons, unclear_reason
from .languages import ASR_MODEL_LANGUAGES, PairProfile, asr_model_supports, mt_code, pair_profile
from .latency_log import DROPPED, PLAYED, LatencyLog
from .model_manager import ModelInfo, ModelManager
from .models import (
    ERROR,
    HEALTH,
    IDLE,
    INFO,
    MODEL,
    RESULT,
    RUNNING,
    STARTING,
    STATUS,
    STOPPED,
    STOPPING,
    WARNING,
    Event,
    Segment,
    SpeechClip,
    Transcript,
    Translation,
)
from .playout import Playout
from .segmenter import Segmenter, VadFn, vad_from_settings
from .tts import (TTS_ENGINES, TTS_FALLBACKS, TTS_POLICIES, TTSFailed, failure_label, format_attempts,
                  synthesize_with_policy, used_fallback)
from .virtual_out import VirtualOutput

EventFn = Callable[[Event], None]
_POLL = 0.05
OFFLINE_ROUTES_KEPT = 3  # loaded Argos routes kept (≈150 MB each): both directions of a pair + one more


class SpeechPlan(NamedTuple):
    """How a session speaks, resolved once per start (``Orchestrator._components``): each field is the
    user's choice (Settings) or else the pair's (languages.PAIRS), after the voices this Mac has."""
    engine: str  # what reads: "edge" (Edge TTS, network) or "macos" (the `say` voice, offline)
    voice: str  # the voice that reads
    policy: str  # tts.run_policy; "off" for the macos engine (one call)
    first_audio_s: float
    cap_s: float | None  # per request; None = no cap (the macos engine: none)
    backup: str | None  # the macOS backup voice, None = no backup
    sentence_s: float | None = None  # no audio this long after the first request: the backup reads (needs one)

    def describe(self) -> str:
        if self.engine == "macos":
            return f"{self.voice} (macOS, offline)"
        how = "one request" if self.policy == "off" else f"{self.policy} at {self.first_audio_s:g} s"
        cap = f", cap {self.cap_s:g} s per request" if self.cap_s is not None else ""
        backup = f", backup: {self.backup} (macOS)" if self.backup else ", no backup"
        if self.backup and self.sentence_s is not None:
            backup += f" after {self.sentence_s:g} s without audio"
        return f"{self.voice} (Edge TTS, network; {how}{cap}{backup})"


def _chosen(user: str | None, pair: str, allowed: tuple[str, ...], what: str) -> str:
    value = pair if user is None else user
    if value not in allowed:
        raise ValueError(f"unknown {what} {value!r} (choose from {', '.join(allowed)})")
    return value


class Orchestrator:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        asr=None,
        model_manager: ModelManager | None = None,
        translator=None,
        synthesizer=None,
        fallback_synthesizer=None,
        vad_factory: Callable[[int], VadFn] | None = None,
        input_stream_factory: Callable[..., Any] | None = None,
        output_stream_factory: Callable[..., Any] | None = None,
        device_resolver: Callable[[str | None, str], DeviceInfo] = resolve_device,
        device_refresher: Callable[[], None] | None = None,
        on_event: EventFn | None = None,
        clock: Callable[[], float] = time.monotonic,
        package_preparer: Callable[..., Any] | None = None,
        offline_translator_factory: Callable[[Any], Any] | None = None,
        google_translator_factory: Callable[[str, str], Any] | None = None,
        mt_model_factory: Callable[[str, str, str], Any] | None = None,
        restorer_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self.settings = settings or Settings()
        self._asr = asr
        # MT: an injected translator is used as-is; otherwise the backend is
        # chosen from settings at each session start (see _prepare_translator).
        self._translator = translator
        self._translator_fixed = translator is not None
        self._offline_tr = None  # (route URLs, loaded Argos translator) of the current session
        # Loaded Argos routes, most recent last: switching pairs back and forth reloads nothing.
        self._offline_cache: OrderedDict[tuple, Any] = OrderedDict()
        # package URL -> loaded Argos leg of a kept route: vi->en is the first leg of several pairs
        self._argos_legs: dict[str, Any] = {}
        self._mt_name = ""  # the session's translation backend: the user's, else the pair's
        self._package_preparer = package_preparer
        self._offline_factory = offline_translator_factory
        self._google_factory = google_translator_factory
        self._mt_model_factory = mt_model_factory  # (name, source, target) -> translator; None: CT2 model
        self._mt_model = None  # ((name, source, target), translator) of the current session
        # The loaded multilingual model per name (one name kept): every pair gets a view of the same
        # weights (CT2MultilingualTranslator.for_pair) instead of a reload of ~1 GB.
        self._mt_models: dict[str, Any] = {}
        self._restorer_factory = restorer_factory  # name -> object with restore(text, lang); None: restore.py
        self._restorer_model = None  # (name, loaded restore model), reused across sessions
        self._restore = None  # (text) -> text for the current session, None = off
        self._synth = synthesizer
        self._synth_fixed = synthesizer is not None  # injected: used as-is; else EdgeTTS with the session's voice,
        # or the MacSayTTS of the target language (Settings.tts_engine = "macos")
        # Backup voice (Settings.tts_fallback): injected, or a MacSayTTS for the target language. A macOS
        # voice is checked once (_macos_checked: (voice, lang) -> None or why it cannot be used).
        self._fallback_fixed = fallback_synthesizer
        self._fallback_synth = None
        self._macos_checked: dict[tuple[str, str], str | None] = {}
        self._macos_names: dict[tuple[str, str], str | None] = {}  # its full listed name (MacSayTTS.say_name)
        self._macos_warned: set[tuple[str, str, str]] = set()  # (voice, lang, role): warned once per run
        self._speech: SpeechPlan | None = None  # how the current / last session speaks
        # Language pair of the current / last session (languages.pair_profile, read once per start).
        # Precedence: a user choice in Settings > this profile > the default; never written into Settings.
        self._profile: PairProfile | None = None
        self._vad_factory = vad_factory  # None: backend from settings (webrtc | silero), fresh per session
        self._in_factory = input_stream_factory
        self._out_factory = output_stream_factory
        self._resolve = device_resolver
        # PortAudio restarted at each Start (devices.refresh): by default only with the real resolver, so an
        # injected resolver (tests) never touches the machine's PortAudio.
        self._refresh = device_refresher if device_refresher is not None else (
            pa_refresh if device_resolver is resolve_device else None)
        self.on_event = on_event
        self.clock = clock

        s = self.settings
        # ASR: an injected recognizer is used as-is; otherwise a ModelManager
        # owns cached Whisper models and the selection API is available.
        self._models = model_manager
        if asr is None and model_manager is None:
            self._models = ModelManager(self._make_recognizer, max_loaded=s.max_loaded_models)
        if self._models is not None:
            self._models.on_change = self._on_model_change
        # ASR model chosen per source language (selected_model = the current source's): switching
        # vi→en → en→vi → vi→en gives back the Vietnamese model. A source never chosen uses
        # Settings.model_size when it can recognise it, else the pair's model.
        self._selected_by_lang: dict[str, str] = {s.source_lang: s.model_size}
        # A user glossary file without a "# pair:" header belongs to the pair the app was launched with.
        self._launch_pair = (s.source_lang, s.target_lang)
        self._start_args: tuple[str | None, str | None] = (None, None)  # devices of the last start()
        self._pending: str | None = None  # selection waiting for its background load
        self._select_token: object | None = None
        self._pinned: str | None = None  # model pinned by the current session
        self._frames_q: queue.Queue = queue.Queue(s.frame_queue_size)
        self._seg_q: queue.Queue = queue.Queue(s.segment_queue_size)
        self._tr_q: queue.Queue = queue.Queue(s.transcript_queue_size)
        self._tl_q: queue.Queue = queue.Queue(s.translation_queue_size)
        self._monitor_q: queue.Queue = queue.Queue(s.event_queue_size)

        self._lock = threading.RLock()
        self._state = IDLE
        self._session: int | None = None
        self._session_counter = 0
        self._seg_counter = 0
        self._abort_start = False
        self._fatal: tuple[int, str] | None = None
        self._capture: AudioCapture | None = None
        self._output: VirtualOutput | None = None
        self._playout: Playout | None = None
        self._segmenter: Segmenter | None = None
        self._ns: NoiseSuppressor | None = None  # M3a stage of the current session (None = off)
        self._in_dev: DeviceInfo | None = None
        self._out_dev: DeviceInfo | None = None
        # --latency-log: per-session CSV writer (None = off), the session's configuration
        # written on every row, per-segment audio facts, and segments already logged.
        self._latlog: LatencyLog | None = None
        self._lat_session: dict = {}
        self._lat_seg: dict[tuple[int, int], tuple[float, bool]] = {}
        self._lat_done: set[tuple[int, int]] = set()
        self._lat_lock = threading.Lock()
        self._lat_gloss: dict[tuple[int, int], str] = {}  # glossary terms used per segment (log column)
        self._lat_tts: dict[tuple[int, int], str] = {}  # TTS attempts of a segment that needed a retry (detail)
        self._mt = None  # the session's translator, wrapped by the glossary when it is on
        self._glossary = None  # the session's Glossary (None: off or empty): MT and the ASR name hint
        self._asr_hint = "off"  # the session's ASR name hint as applied (latency log)
        self._verifier = None  # the session's name check (--asr-hints verify), else None
        self._lat_verify: dict[tuple[int, int], dict] = {}  # name-check columns per segment (log)
        # Speaker indicator (health.py): the tracker lives on the monitor thread; the ASR
        # worker only stamps _asr_busy = (session, asr_start) and posts "unclear" notes.
        self._health = HealthTracker(s)
        self._health_sid: int | None = None  # session the tracker was reset for
        self._health_tick = float("-inf")
        self._health_emit_t = float("-inf")
        self._health_key: tuple | None = None
        self._asr_busy: tuple[int, float] | None = None

        self._shutdown = threading.Event()
        self._workers: list[threading.Thread] = []

        # counters (cumulative over the orchestrator lifetime)
        self.dropped_stale = 0
        self.dropped_overload = 0
        self.segments_skipped = 0

    # ------------------------------------------------------------------ API
    @property
    def state(self) -> str:
        return self._state

    @property
    def current_session(self) -> int | None:
        return self._session

    @property
    def selected_model(self) -> str:
        return self._selected

    @property
    def _selected(self) -> str:
        """The ASR model chosen for the current source language (see ``_selected_by_lang``)."""
        s = self.settings
        chosen = getattr(self, "_selected_by_lang", {}).get(s.source_lang)
        if chosen is not None:
            return chosen
        if asr_model_supports(s.model_size, s.source_lang):
            return s.model_size
        try:
            return pair_profile(s.source_lang, s.target_lang).asr_model
        except ValueError:
            return s.model_size

    @_selected.setter
    def _selected(self, name: str) -> None:
        self._select_for(self.settings.source_lang, name)

    def _select_for(self, source: str, name: str) -> None:
        if not hasattr(self, "_selected_by_lang"):
            self._selected_by_lang = {}
        self._selected_by_lang[source] = name

    @property
    def profile(self) -> PairProfile | None:
        """The language-pair profile of the current (or last) session; None before the first start."""
        return self._profile

    def list_models(self) -> list[ModelInfo]:
        """Catalog with status (not-downloaded/downloaded/loading/loaded/failed)."""
        if self._models is None:
            return []
        return [ModelInfo(m.name, m.size_mb, m.status, m.name == self._selected)
                for m in self._models.models()]

    def select_model(self, name: str) -> bool:
        """Choose the ASR model for the next session; never blocks on loading.

        A loaded model becomes selected at once; otherwise it is loaded in the
        background and selected when ready (latest call wins). Refused (False)
        while a session is starting/running or for an unknown model.
        """
        with self._lock:
            if self._models is None:
                self._emit(Event(WARNING, "Model selection is unavailable (fixed ASR injected)"))
                return False
            if self._state not in (IDLE, STOPPED):
                self._emit(Event(WARNING, f"Cannot change the model while a session is {self._state}; "
                                          "stop it first", data={"model": name}))
                return False
            if name not in self._models.names():
                self._emit(Event(ERROR, f"Unknown model '{name}'; keeping '{self._selected}'",
                                 data={"model": name}))
                return False
            src = self.settings.source_lang
            if not asr_model_supports(name, src):
                # An explicit choice that cannot work is refused, never silently replaced (plan-lang-pairs.md §2).
                self._emit(Event(ERROR, f"Model '{name}' cannot recognise '{src}' (it only knows "
                                        f"{', '.join(ASR_MODEL_LANGUAGES[name])}); keeping '{self._selected}'",
                                 data={"model": name, "source_lang": src}))
                return False
            token = self._select_token = object()
            self._pending = name
        self._models.request(name, on_done=lambda n, err, _t=token, _src=src: self._on_selected_loaded(
            _t, n, err, _src))
        return True

    def _on_selected_loaded(self, token: object, name: str, error: BaseException | None,
                            source: str | None = None) -> None:
        with self._lock:
            if self._select_token is not token:
                return  # superseded by a later selection: the model just stays cached
            self._pending = None
            if error is None:
                self._select_for(source or self.settings.source_lang, name)
        if error is None:
            self._emit(Event(MODEL, f"Model '{name}' selected", data={
                "model": name, "status": "loaded", "detail": "selected", "selected": True}))
        else:
            self._emit(Event(ERROR, f"Could not load model '{name}': {error}; keeping '{self._selected}'",
                             data={"model": name}))

    def _on_model_change(self, name: str, status: str, detail: str) -> None:
        self._emit(Event(MODEL, f"Model '{name}': {detail}", data={
            "model": name, "status": status, "detail": detail, "selected": name == self._selected}))

    def _current_profile(self) -> PairProfile:
        """The session's profile while starting/running; otherwise the one of the current settings
        (a model preloaded by select_model before the first start)."""
        s = self.settings
        prof = getattr(self, "_profile", None)  # None also for an object built without __init__ (tests)
        if prof is not None and (prof.source, prof.target) == (s.source_lang, s.target_lang):
            return prof
        return pair_profile(s.source_lang, s.target_lang)

    def _make_recognizer(self, name: str):
        from .asr import WhisperASR, decoding_from_settings, filter_from_settings

        s = self.settings
        prof = self._current_profile()
        return WhisperASR(name, language=prof.whisper_language, device=s.asr_device,
                          compute_type=s.compute_type, beam_size=s.beam_size,
                          cpu_threads=s.asr_threads,
                          initial_prompt=s.asr_initial_prompt, segment_filter=filter_from_settings(s, prof),
                          **decoding_from_settings(s))

    def _release_model(self) -> None:
        name, self._pinned = self._pinned, None
        if name is not None and self._models is not None:
            self._asr = None
            self._models.unpin(name)

    def start(self, input_device: str | None = None, output_device: str | None = None, *,
              refresh_devices: bool = True) -> bool:
        """Begin a session asynchronously (model load + device open off-thread).

        ``refresh_devices``: start PortAudio again first, so a headset paired again since the last session
        opens (``devices.refresh``); a language-pair switch restarts on the same devices without it.
        Returns False if a session is already starting or running.
        """
        with self._lock:
            if self._state not in (IDLE, STOPPED):
                return False
            self._abort_start = False
            self._start_args = (input_device, output_device)
            self._set_state(STARTING, "Starting…")
        self._ensure_workers()
        threading.Thread(
            target=self._start_session,
            args=(input_device if input_device is not None else self.settings.input_device,
                  output_device or self.settings.output_device, refresh_devices),
            name="at-start",
            daemon=True,
        ).start()
        return True

    def stop(self) -> None:
        """Stop the current session; nothing from it reaches the device afterwards."""
        with self._lock:
            if self._state == STARTING:
                self._abort_start = True
                return
        self._stop_session()

    def switch_pair(self, source: str, target: str) -> bool:
        """Change the language pair. Stopped: it applies to the next start. Running: the session is
        stopped (its playing translation is cut, every in-flight item of it is dropped by the session
        id) and a new one starts on the same devices with the new pair. Refused (False) while a
        session is starting or stopping, and for an unknown language (ValueError)."""
        pair_profile(source, target)  # ValueError for an unknown language
        with self._lock:
            if self._state not in (IDLE, STOPPED, RUNNING):
                self._emit(Event(WARNING, f"Cannot switch the language pair while a session is {self._state}",
                                 data={"pair": f"{source}-{target}"}))
                return False
            running = self._state == RUNNING
            devices = self._start_args
            old = (self.settings.source_lang, self.settings.target_lang)
        if running:
            self._stop_session()
        with self._lock:
            if self._state not in (IDLE, STOPPED):  # started again from elsewhere meanwhile
                return False
            self.settings.source_lang, self.settings.target_lang = source, target
        self._emit(Event(INFO, f"Language pair {old[0]}→{old[1]} switched to {source}→{target}",
                         data={"pair_switched": f"{source}-{target}", "previous_pair": f"{old[0]}-{old[1]}",
                               "restart": running}))
        if running:
            return self.start(*devices, refresh_devices=False)  # the devices that were running: no restart
        return True

    def shutdown(self) -> None:
        self.stop()
        self._shutdown.set()
        # Workers are daemons and may be mid ASR/MT/TTS call: share one short
        # deadline so closing the window never freezes the UI for long.
        deadline = time.monotonic() + 0.5
        for t in self._workers:
            t.join(timeout=max(0.0, deadline - time.monotonic()))

    def wait_until_stopped(self, timeout: float | None = None) -> bool:
        end = None if timeout is None else time.monotonic() + timeout
        while self._state not in (IDLE, STOPPED):
            if end is not None and time.monotonic() > end:
                return False
            time.sleep(_POLL)
        return True

    def stats(self) -> dict[str, int]:
        p = self._playout
        c = self._capture
        return {
            "dropped_stale": self.dropped_stale + (p.dropped_stale if p else 0),
            "dropped_overload": self.dropped_overload + (p.dropped_overload if p else 0),
            "segments_skipped": self.segments_skipped,
            "gaps_skipped": p.gaps_skipped if p else 0,
            "capture_overflows": c.overflows if c else 0,
        }

    # ------------------------------------------------------------- lifecycle
    def _session_voice(self, prof: PairProfile) -> str:
        """``Settings.tts_voice`` when it speaks the target language, else the pair's voice."""
        voice = self.settings.tts_voice
        return voice if voice and voice.lower().startswith(prof.target.lower() + "-") else prof.tts_voice

    def _components(self, prof: PairProfile):
        """The session's synthesizer, backup voice and ``SpeechPlan``. Each speech setting is the
        user's (Settings, not None) or else the pair's (approved 2026-12-06: en->vi the macOS voice
        Linh, vi->en Edge Aria with way (d) and Samantha as the backup). A macOS voice this Mac does
        not have is warned once per run: as the engine, the session speaks with the pair's Edge voice
        instead (the same policy and cap, no backup); as the backup, Edge runs without one."""
        s = self.settings
        engine = _chosen(s.tts_engine, prof.tts_engine, TTS_ENGINES, "TTS engine")
        policy = _chosen(s.tts_policy, prof.tts_policy, TTS_POLICIES, "TTS policy")
        fallback = _chosen(s.tts_fallback, prof.tts_fallback, TTS_FALLBACKS, "TTS fallback")
        cap = s.tts_call_timeout_s if s.tts_call_timeout_s is not None else prof.tts_call_timeout_s
        if cap is not None and cap < 0:
            raise ValueError(f"TTS call timeout must be >= 0 (0 = no cap), got {cap}")
        cap = cap or None  # 0 = no cap
        limit = s.tts_sentence_timeout_s if s.tts_sentence_timeout_s is not None else prof.tts_sentence_timeout_s
        if limit is not None and limit < 0:
            raise ValueError(f"TTS sentence timeout must be >= 0 (0 = none), got {limit}")
        self._fallback_synth = None
        if engine == "macos":
            if self._synth_fixed:  # injected: it reads as the macOS voice would, one call
                self._speech = SpeechPlan("macos", str(getattr(self._synth, "voice", "?")), "off",
                                          s.tts_first_audio_timeout_s, None, None)
                return
            synth, why = self._macos_voice(prof)
            if synth is not None:
                if (getattr(self._synth, "voice", None), getattr(self._synth, "lang", None)) != (synth.voice,
                                                                                               synth.lang):
                    self._synth = synth
                self._speech = SpeechPlan("macos", synth.voice, "off", s.tts_first_audio_timeout_s, None, None)
                return
            # this Mac lacks the voice: the pair's Edge voice reads, with the same policy and cap; the
            # same missing voice cannot be its backup
            voice = self._macos_voice_name(prof)
            self._warn_voice_missing("engine", voice, prof.target, why, f"{why}; speaking with {self._session_voice(prof)} "
                                     "(Edge TTS, needs the network) instead, without a backup voice",
                                     {"tts_engine_unavailable": why, "voice": voice,
                                      "instead": self._session_voice(prof)})
            engine, fallback = "edge", "off"
        if fallback == "macos":
            self._prepare_fallback(prof)
        if not self._synth_fixed:
            voice = self._session_voice(prof)
            if self._synth is None or getattr(self._synth, "voice", None) != voice:  # macOS voices: no "-"
                from .tts import EdgeTTS

                self._synth = EdgeTTS(voice)
        backup = None
        if self._fallback_synth is not None:
            backup = str(getattr(self._fallback_synth, "voice", "?"))
        self._speech = SpeechPlan("edge", str(getattr(self._synth, "voice", "?")), policy,
                                  s.tts_first_audio_timeout_s, cap, backup,
                                  (limit or None) if backup is not None else None)

    def _macos_voice_name(self, prof: PairProfile) -> str | None:
        return self.settings.tts_macos_voice or prof.macos_voice

    def _macos_voice(self, prof: PairProfile):
        """``(MacSayTTS, None)`` for the target language (``Settings.tts_macos_voice`` or the
        language's ``macos_voice``), or ``(None, why)``. ``say -v ?`` runs once per voice and language."""
        from .tts import MacSayTTS

        voice = self._macos_voice_name(prof)
        if voice is None:
            return None, f"no macOS voice is set for '{prof.target}'"
        key = (voice, prof.target)
        synth = MacSayTTS(voice, prof.target, locale=prof.macos_locale, say_name=self._macos_names.get(key))
        if key not in self._macos_checked:
            self._macos_checked[key] = synth.check()
            self._macos_names[key] = synth.say_name
        why = self._macos_checked[key]
        return (None, why) if why else (synth, None)

    def _warn_voice_missing(self, role: str, voice: str | None, lang: str, why: str, message: str,
                            data: dict) -> None:
        """One WARNING per missing macOS voice, language and role (``engine``: Edge reads instead;
        ``backup``: Edge runs without one) in a run: every session start would otherwise repeat it.
        The session's INFO line ``Speech: …`` still says how it speaks."""
        key = (voice or "", lang, role)
        if key in self._macos_warned:
            return
        self._macos_warned.add(key)
        self._emit(Event(WARNING, message, data={**data, "tts_voice_missing": voice or "", "lang": lang}))

    def _prepare_fallback(self, prof: PairProfile) -> None:
        """The session's backup voice: injected, or the target language's macOS voice. A voice macOS
        does not have is warned once and the session runs without it: failed segments are dropped."""
        self._fallback_synth = None
        if self._fallback_fixed is not None:
            self._fallback_synth = self._fallback_fixed
            return
        synth, why = self._macos_voice(prof)
        if synth is not None:
            self._fallback_synth = synth
            return
        voice = self._macos_voice_name(prof)
        self._warn_voice_missing("backup", voice, prof.target, why,
                                 f"Backup voice unavailable: {why}; a sentence whose speech fails is dropped",
                                 {"tts_fallback_unavailable": why, "voice": voice})

    def _start_session(self, input_name: str | None, output_name: str, refresh_devices: bool = True) -> None:
        s = self.settings
        try:
            # Everything the language pair decides, read once (ValueError for an unknown language).
            prof = self._profile = pair_profile(s.source_lang, s.target_lang)
            if not prof.ready:
                self._emit(Event(WARNING, f"Language pair {prof.source}→{prof.target} is not ready ({prof.not_ready}); "
                                          "running it for measurement only", data={"pair_not_ready": prof.key}))
            self._components(prof)
            if not self._synth.supports(s.target_lang):
                raise RuntimeError(f"TTS voice does not support target language '{s.target_lang}'")
            self._emit(Event(INFO, f"Speech: {self._speech.describe()}", data={"speech": self._speech._asdict()}))
            if refresh_devices:
                self._refresh_portaudio()
            # Resolve devices first: a missing BlackHole must not wait for a model download.
            in_dev = self._resolve(input_name, "input")
            out_dev = self._resolve(output_name, "output")
            # Fresh M3a stage per session (validates the ns_* settings early):
            # no enhancer/gate/delay-line state leaks from a previous session.
            ns = noise_suppressor_from_settings(s)
            vad = self._vad_factory(s.vad_aggressiveness) if self._vad_factory else vad_from_settings(s)
            self._prepare_translator(prof)
            self._prepare_glossary(prof)
            self._prepare_restorer(prof)
            with self._lock:
                if self._abort_start:  # Stop during the translation-model download
                    self._set_state(STOPPED, "Stopped")
                    return
            if self._models is None:
                self._emit(Event(STATUS, "Loading ASR model…", data={"state": STARTING}))
                self._asr.load()
            else:
                # A selection still loading in the background is waited for (same load).
                # (a selection made for another source language, before a pair switch, waits for its pair)
                pending = self._pending if self._pending and asr_model_supports(self._pending, prof.source) else None
                requested = pending or self._selected
                name = self._usable_model(self._fit_language(requested, prof), prof)
                fell_back = name != requested
                if not self._models.is_loaded(name):
                    self._emit(Event(STATUS, f"Loading ASR model '{name}'…", data={"state": STARTING}))
                try:
                    rec = self._models.get(name, pin=True)
                except Exception:
                    if name == self._selected or fell_back:
                        raise
                    # Failed pending selection (its callback reports the error):
                    # fall back to the previous, still-selected model.
                    with self._lock:
                        if self._pending == name:
                            self._pending = None
                    name = self._usable_model(self._fit_language(self._selected, prof), prof)
                    rec = self._models.get(name, pin=True)
                # A cached model keeps the options it was loaded with: give the model this session
                # really uses (also a fallback) the current decoding settings (anti-stall, GUI checkbox),
                # and the language and lists of this session's source language.
                set_decoding = getattr(rec, "set_decoding", None)
                if set_decoding is not None:
                    from .asr import decoding_from_settings

                    set_decoding(**decoding_from_settings(s))
                set_language = getattr(rec, "set_language", None)
                if set_language is not None:
                    from .asr import filter_from_settings

                    set_language(prof.whisper_language, filter_from_settings(s, prof))
                with self._lock:
                    self._pinned = name
                    self._asr = rec
                    if self._pending == name:
                        self._pending = None
                        self._selected = name
            self._prepare_hints(prof, self._asr)
        except Exception as exc:
            with self._lock:
                self._release_model()
            self._fail_start(f"Could not start: {exc}")
            return

        with self._lock:
            if self._abort_start:
                self._release_model()
                self._set_state(STOPPED, "Stopped")
                return
            self._session_counter += 1
            sid = self._session_counter
            self._seg_counter = 0
            self._fatal = None
            self._in_dev, self._out_dev = in_dev, out_dev
            self._segmenter = Segmenter(
                vad,
                sample_rate=s.capture_rate,
                frame_ms=s.frame_ms,
                pre_roll_ms=s.pre_roll_ms,
                silence_ms=s.silence_ms,
                max_segment_s=s.max_segment_s,
            )
            self._ns = ns
            self._playout = Playout(
                int(out_dev.samplerate),
                min(2, max(1, out_dev.max_channels)),
                max_pending=s.playout_max_pending,
                gap_timeout_s=s.gap_timeout_s,
                clock=self.clock,
                on_notice=lambda kind, ssid, seg, msg: self._post(("notice", kind, ssid, seg, msg)),
            )
            self._playout.start_session(sid, first_id=1)
            self._output = VirtualOutput(
                self._playout,
                device=out_dev.index,
                device_name=out_dev.name,
                blocksize=s.output_blocksize,
                on_clip_started=lambda clip: self._post(("started", clip)),
                on_error=lambda msg, _sid=sid: self._post_fatal(_sid, msg),
                stream_factory=self._out_factory,
                clock=self.clock,
            )
            self._capture = AudioCapture(
                sid,
                self._frames_q,
                device=in_dev.index,
                device_name=in_dev.name,
                samplerate=s.capture_rate,
                blocksize=s.frame_samples,
                on_error=lambda msg, _sid=sid: self._post_fatal(_sid, msg),
                stream_factory=self._in_factory,
                clock=self.clock,
            )
            self._open_latency_log()
            self._session = sid
            try:
                self._output.start()
            except Exception as exc:
                self._abort_session(f"Cannot open output device '{out_dev.name}': {exc}")
                return
            try:
                self._capture.start()
            except Exception as exc:
                self._abort_session(f"Cannot open input device '{in_dev.name}': {exc}")
                return
            self._set_state(
                RUNNING,
                f"Listening on '{in_dev.name}' → speaking into '{out_dev.name}'",
                session_id=sid,
            )

    def _fit_language(self, name: str, prof: PairProfile) -> str:
        """``name``, or the pair's model with a warning when ``name`` cannot recognise the source
        language. Only a default or leftover model gets here: an explicit choice that cannot work is
        refused before (``select_model``, the CLI). ``_selected`` is not changed."""
        if asr_model_supports(name, prof.source):
            return name
        self._emit(Event(WARNING, f"Model '{name}' cannot recognise '{prof.source}' (it only knows "
                                  f"{', '.join(ASR_MODEL_LANGUAGES[name])}); using the pair's model "
                                  f"'{prof.asr_model}' for this session",
                         data={"model_language_fallback": True, "model": name, "fallback": prof.asr_model,
                               "source_lang": prof.source}))
        return prof.asr_model

    def _usable_model(self, name: str, prof: PairProfile) -> str:
        """``name``, or the fallback model with a warning when ``name`` is a local model
        (PhoWhisper) that was never converted: the session runs instead of failing. The fallback is
        ``Settings.asr_fallback_model`` (None = none) when it can recognise the source language,
        else the pair's."""
        from .asr import LOCAL_MODELS, convert_command, local_model_dir
        from .model_manager import NOT_DOWNLOADED

        fallback = self.settings.asr_fallback_model
        if fallback is not None and not asr_model_supports(fallback, prof.source):
            fallback = prof.asr_fallback
        if (name not in LOCAL_MODELS or not fallback or fallback == name
                or self._models.status(name) != NOT_DOWNLOADED):
            return name
        self._emit(Event(WARNING, f"Model '{name}' is not converted ({local_model_dir(name)}); "
                                  f"using '{fallback}' for this session. Convert it once with: "
                                  f"{convert_command(name)}",
                         data={"model_fallback": True, "model": name, "fallback": fallback,
                               "command": convert_command(name)}))
        return fallback

    def _prepare_translator(self, prof: PairProfile | None = None) -> None:
        """Pick the MT backend for this session (runs in the session-start thread).

        The backend is the user's (``Settings.translator``) or else the pair's (``Pair.translator``); the
        pair also gives the Argos route.
        Offline mode downloads/loads the pair's Argos package(s) once (one = direct, two = through
        English with ``PivotTranslator``) and wraps them with a per-segment Google fallback; if a
        package cannot be obtained or loaded, or the pair has none, the session uses Google with a
        warning (and offline is retried next start). A multilingual model (``translate.MT_MODELS``,
        converted once by ``scripts/convert_mt_model.py``) is loaded the same way, never downloaded;
        when it is the pair's choice, not the user's, and cannot be loaded, the pair's Argos route is
        used instead of Google, so the session stays offline (plan-pairs-vi-x.md §1).
        """
        prof = prof or self._current_profile()
        if self._translator_fixed:
            return
        s = self.settings
        from .translate import MT_MODELS

        choices = ("offline", "google", *MT_MODELS)
        name = self._mt_name = prof.translator if s.translator is None else s.translator
        if name not in choices:
            raise ValueError(f"Unknown translator '{name}' (use one of {', '.join(choices)})")

        def google():
            if self._google_factory is not None:
                return self._google_factory(s.source_lang, s.target_lang)
            from .translate import GoogleTranslator

            return GoogleTranslator(s.source_lang, s.target_lang)

        if name == "google":
            self._translator = google()
            return

        from .translate import (CT2MultilingualTranslator, FallbackTranslator, OfflineTranslator, PivotTranslator,
                                ensure_argos_package)

        def on_fallback(exc: BaseException) -> None:
            self._emit(Event(WARNING, f"Offline translation failed ({exc}); "
                                      "using Google Translate for this segment"))

        if name in MT_MODELS:
            key = (name, s.source_lang, s.target_lang)
            if self._mt_model is None or self._mt_model[0] != key:
                try:
                    base = self._mt_models.get(name)
                    if base is not None and hasattr(base, "for_pair"):
                        model = base.for_pair(s.source_lang, s.target_lang)  # same weights, no reload
                    else:
                        model = (self._mt_model_factory or CT2MultilingualTranslator)(*key)
                        load = getattr(model, "load", None)
                        if load is not None:
                            load()
                        self._mt_models = {name: model}  # one model name kept loaded
                    self._mt_model = (key, model)
                except Exception as exc:
                    if s.translator is not None or not prof.argos_route:
                        self._emit(Event(WARNING, f"Offline translation model {name} unavailable ({exc}); "
                                                  "using Google Translate"))
                        self._translator = google()
                        return
                    self._emit(Event(WARNING, f"Offline translation model {name} unavailable ({exc}); using Argos "
                                              "(offline) instead", data={"translator_fallback": name}))
                    name = self._mt_name = "offline"
            if name in MT_MODELS:
                self._translator = FallbackTranslator(self._mt_model[1], google, on_fallback)
                return

        route = prof.argos_route
        if not route:
            self._emit(Event(WARNING, f"Offline translation unavailable (no Argos package for "
                                      f"{prof.source}→{prof.target}); using Google Translate"))
            self._translator = google()
            return
        key = tuple(pkg.url for pkg in route)
        if key in self._offline_cache:
            self._offline_cache.move_to_end(key)
            self._offline_tr = (key, self._offline_cache[key])
        if self._offline_tr is None or self._offline_tr[0] != key:
            try:
                prepare = self._package_preparer or ensure_argos_package
                legs = []
                for pkg in route:
                    if pkg.url in self._argos_legs:
                        legs.append(self._argos_legs[pkg.url])
                        continue

                    def on_download(_pkg=pkg):
                        self._emit(Event(STATUS, f"Downloading translation model (~{_pkg.size_mb} MB)…",
                                         data={"state": STARTING}))

                    path = prepare(s.translation_cache_dir, pkg.url, on_download=on_download,
                                   source=mt_code(pkg.source, "argos"), target=mt_code(pkg.target, "argos"))
                    leg = (self._offline_factory or OfflineTranslator)(path)
                    load = getattr(leg, "load", None)
                    if load is not None:
                        load()
                    legs.append(leg)
                offline = legs[0] if len(legs) == 1 else PivotTranslator(legs[0], legs[1], pivot=route[0].target)
                self._offline_tr = (key, offline)
                self._offline_cache[key] = offline  # reused whenever this route comes back
                self._argos_legs.update({pkg.url: leg for pkg, leg in zip(route, legs)})
                while len(self._offline_cache) > OFFLINE_ROUTES_KEPT:
                    self._offline_cache.popitem(last=False)
                kept = {url for urls in self._offline_cache for url in urls}
                self._argos_legs = {url: leg for url, leg in self._argos_legs.items() if url in kept}
            except Exception as exc:
                self._emit(Event(WARNING, f"Offline translation unavailable ({exc}); "
                                          "using Google Translate"))
                self._translator = google()
                return

        self._translator = FallbackTranslator(self._offline_tr[1], google, on_fallback)

    def _prepare_glossary(self, prof: PairProfile | None = None) -> None:
        """Wrap the session's translator with the glossary (``Settings.glossary``: the user's on/off;
        the pair gives the shipped file). A missing user file stops the start (likely a typo); bad
        lines in it are skipped with a WARNING each."""
        prof = prof or self._current_profile()
        from .glossary import Glossary, GlossaryError, GlossaryTranslator, read_pair_header

        s = self.settings
        self._mt = None
        self._glossary = None
        if not s.glossary:
            return
        paths = s.glossary_path
        paths = [paths] if isinstance(paths, (str, Path)) else list(paths or ())
        pair = (prof.source, prof.target)
        used, problems = [], []
        for raw in paths:
            path = Path(raw).expanduser()
            if not path.is_file():
                raise FileNotFoundError(f"Glossary file not found: '{path}'")
            try:
                # "# pair: en-vi" ties the file to that pair; no header: the pair the app was launched with
                header = read_pair_header(path)
            except GlossaryError as exc:
                problems.append(str(exc))
                continue
            owner = header or getattr(self, "_launch_pair", pair)
            if tuple(owner) != pair:
                self._emit(Event(INFO, f"Glossary file '{path}' is for {owner[0]}→{owner[1]}; "
                                       f"not used for {pair[0]}→{pair[1]}",
                                 data={"glossary_skipped": str(path), "glossary_pair": f"{owner[0]}-{owner[1]}"}))
                continue
            used.append(path)
        gl, line_problems = Glossary.load(prof.source, prof.target, used, shipped=prof.glossary)
        for p in problems + line_problems:
            self._emit(Event(WARNING, f"Glossary line skipped: {p}", data={"glossary_problem": p}))
        if len(gl):
            self._glossary = gl
            # the pair's placeholder form when it has one (plan-pair-en-vi.md §4), else the global one
            form = prof.glossary_placeholder or s.glossary_placeholder
            self._mt = GlossaryTranslator(self._translator, gl, form, latin_target=prof.target_script == "latin")
            self._emit(Event(INFO, f"Glossary: {len(gl)} term(s)", data={"glossary_terms": len(gl)}))

    def _prepare_hints(self, prof: PairProfile, rec) -> None:
        """The Whisper name hint of this session (plan-en-asr-hotwords.md) on the recognizer it really
        uses, also a cached one: the glossary's source terms, for an English source, when the user
        (``--asr-hints``) or the pair asks for it. ``--asr-prompt`` takes the same way. Set at every
        session start, so a model never keeps the hint of an earlier session (a vi→en session after an
        en→vi one gets none). With a hint, every decoding attempt keeps 224 real tokens. ``verify`` /
        ``verify_all`` (``asr.VERIFY_MODES``; ``verify`` is en→vi's default): no hint; a second pass with
        one only for a segment whose text is near a term (name_verify.py). ``--asr-prompt`` replaces a
        prompt the user chose with a WARNING, the pair's default with an INFO."""
        from .asr import HINT_MAX_TOKENS, HINT_TOKEN_CAP, VERIFY_MODES, fit_hint
        from .languages import HINT_SOURCES
        from .name_verify import NameVerifier

        s = self.settings
        self._verifier = None
        mode = s.asr_hints or prof.asr_hints
        user_prompt = s.asr_initial_prompt or None
        english = prof.source in HINT_SOURCES
        hotwords = prompt = None
        used = 0
        if mode != "off" and not english:
            self._emit(Event(INFO, f"ASR hint: off ({prof.source}→{prof.target}: name hints are for English "
                                   "sources only)", data={"asr_hint": "off"}))
            mode = "off"
        gl = getattr(self, "_glossary", None)
        terms = gl.terms() if mode != "off" and gl is not None else []
        if mode != "off" and not terms:
            self._emit(Event(INFO, "ASR hint: off (no glossary terms)", data={"asr_hint": "off"}))
            mode = "off"
        if (mode == "prompt" or mode in VERIFY_MODES) and user_prompt:
            self._emit(Event(WARNING if s.asr_hints else INFO,
                             f"ASR hint '{mode}' not used: --asr-prompt gives Whisper its own prompt",
                             data={"asr_hint": "off", "asr_hint_skipped": mode}))
            mode = "off"
        set_hints = getattr(rec, "set_hints", None)
        if mode != "off" and set_hints is None:
            mode = "off"  # a recognizer that takes no hint (an injected one)
        count = getattr(rec, "count_tokens", None) or (lambda text: -(-len(text or "") // 3))
        if mode in VERIFY_MODES:
            self._verifier = NameVerifier(gl, scope=VERIFY_MODES[mode], count_tokens=count)
            used = len(terms)
        elif mode != "off":
            text, used = fit_hint(terms, mode, count)
            if used < len(terms):
                self._emit(Event(INFO, f"ASR hint: first {used} of {len(terms)} terms (at most {HINT_MAX_TOKENS} "
                                       "tokens)", data={"asr_hint_terms": used, "asr_hint_terms_all": len(terms)}))
            if text is None:
                mode = "off"
            elif mode == "hotwords":
                hotwords = text
            else:
                prompt = text
        if mode != "prompt":
            prompt = user_prompt
        if set_hints is not None:  # verify: pass 1 has no hint (pass 2 brings its own, with the cap)
            set_hints(hotwords, prompt, HINT_TOKEN_CAP if mode in ("hotwords", "prompt") else None)
        self._asr_hint = mode
        if english:
            self._emit(Event(INFO, f"ASR hint: {mode}" + (f", {used} terms" if mode != "off" else ""),
                             data={"asr_hint": mode, "asr_hint_terms": used,
                                   "asr_hint_text": hotwords or (prompt if mode == "prompt" else "")}))

    def _prepare_restorer(self, prof: PairProfile | None = None) -> None:
        """Casing/punctuation restoration for this session (``Settings.restore``), never downloaded.

        ``auto`` (the default) follows the pair (``PairProfile.restore``): when on, it uses a
        converted model for the source language and silently does nothing when there is none;
        when off, nothing. Any other value is the user's and is kept. A model named explicitly that
        is not converted, or does not support the source language, leaves the
        session without restoration with a warning; it is retried next session.
        """
        prof = prof or self._current_profile()
        s = self.settings
        from .restore import APP_RESTORERS, RESTORE_MODELS, auto_restorer_name, make_restorer

        if s.restore not in APP_RESTORERS:
            raise ValueError(f"Unknown restorer '{s.restore}' (use one of {', '.join(APP_RESTORERS)})")
        self._restore = None
        lang = s.source_lang
        if s.restore == "auto":
            name = auto_restorer_name(lang) if prof.restore else None
        else:
            name = s.restore
        if name is None or name == "off":
            return
        if name not in RESTORE_MODELS:
            fn = make_restorer(name)
            self._restore = lambda text: fn(text, lang)
            return
        if self._restorer_model is None or self._restorer_model[0] != name:
            try:
                if self._restorer_factory is not None:
                    model = self._restorer_factory(name)
                else:
                    from .restore import CapuRestorer

                    model = CapuRestorer(name)
                if not model.supports(lang):
                    self._emit(Event(WARNING, f"Restorer {name} does not support '{lang}'; "
                                              "translating the transcript as recognised"))
                    return
                load = getattr(model, "load", None)
                if load is not None:
                    load()
                self._restorer_model = (name, model)
            except Exception as exc:
                self._emit(Event(WARNING, f"Restorer {name} unavailable ({exc}); "
                                          "translating the transcript as recognised"))
                return
        model = self._restorer_model[1]
        self._restore = lambda text: model.restore(text, lang)

    def _fail_start(self, msg: str) -> None:
        with self._lock:
            self._emit(Event(ERROR, msg))
            self._set_state(STOPPED, "Stopped")

    def _abort_session(self, msg: str) -> None:
        # lock held by caller
        self._teardown_streams()
        self._session = None
        if self._playout:
            self._playout.clear()
        self._release_model()
        self._close_latency_log()
        self._emit(Event(ERROR, msg))
        self._set_state(STOPPED, "Stopped")

    def _streams_open(self) -> bool:
        return any(getattr(x, "is_open", False) for x in (self._capture, self._output))

    def _refresh_portaudio(self) -> None:
        """Restart PortAudio before the devices are looked up (raises DeviceError). Never with a stream
        open: closing PortAudio under it can bring the process down, so that case only warns."""
        if self._refresh is None:
            return
        if self._streams_open():
            self._emit(Event(WARNING, "Audio devices not refreshed: a stream of the last session is still open",
                             data={"devices_refreshed": False}))
            return
        t0 = time.monotonic()
        self._refresh()
        ms = (time.monotonic() - t0) * 1000.0
        self._emit(Event(INFO, f"Audio devices refreshed ({ms:.0f} ms)", data={"devices_refreshed_ms": round(ms, 1)}))

    def _teardown_streams(self) -> None:
        cap, out = self._capture, self._output
        if cap:
            cap.stop()
        if out:
            out.stop()

    def _stop_session(self, error: str | None = None, expected_sid: int | None = None) -> None:
        with self._lock:
            sid = self._session
            if sid is None or (expected_sid is not None and sid != expected_sid):
                return
            self._set_state(STOPPING, "Stopping…", session_id=sid)
            self._session = None  # from here on every in-flight item is stale
            self._teardown_streams()
            discarded = self._playout.clear() if self._playout else 0
            discarded += self._drain_stale()
            self._segmenter = None
            self._ns = None
            self._release_model()
            self._close_latency_log()
            if error:
                self._emit(Event(ERROR, error, session_id=sid))
            stats = self.stats()
            self._set_state(
                STOPPED,
                f"Stopped (discarded {discarded} in-flight item(s))",
                session_id=sid,
                extra={"discarded": discarded, **stats},
            )

    def _drain_stale(self) -> int:
        n = 0
        for q in (self._frames_q, self._seg_q, self._tr_q, self._tl_q):
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
                if q is not self._frames_q:
                    n += 1
                    self.dropped_stale += 1
        return n

    # ----------------------------------------------------------- latency log
    def _open_latency_log(self) -> None:
        """Open ``Settings.latency_log`` for this session (lock held); a file error only warns."""
        self._close_latency_log()
        s = self.settings
        if not s.latency_log:
            return
        asr = self._asr
        model = self._pinned or getattr(asr, "model_size", None) or type(asr).__name__
        filt = getattr(asr, "segment_filter", None)
        restore = "off" if self._restore is None else (
            self._restorer_model[0] if self._restorer_model else s.restore)
        self._lat_session = {
            "asr_model": model,  # the model that really runs (a fallback, not the selection)
            "asr_decode": getattr(asr, "decode", ""),  # bounded decoding in use (base = off)
            # off / c4a / c4b / custom from the model's real state (a preset only with its limiter attached)
            "asr_anti_stall": getattr(asr, "anti_stall", ""),
            "asr_threads": getattr(asr, "threads", ""),  # CPU threads the loaded model decodes with
            "vad": s.vad_backend if self._vad_factory is None else "injected",
            "asr_filter": "on" if filt is not None else ("off" if hasattr(asr, "segment_filter") else ""),
            "restore": restore,
            "translator": self._mt_name if not self._translator_fixed else type(self._translator).__name__,
            "pair": self._profile.key if self._profile is not None else "",
            "asr_hint": getattr(self, "_asr_hint", "off"),  # name hint really set (off/hotwords/prompt)
        }
        self._lat_seg.clear()
        self._lat_done.clear()
        try:
            self._latlog = LatencyLog(s.latency_log)
        except OSError as exc:
            self._emit(Event(WARNING, f"Latency log disabled: cannot open {s.latency_log}: {exc}"))
            return
        self._emit(Event(INFO, f"Latency log: {self._latlog.path}", data={"latency_log": str(self._latlog.path)}))

    def _close_latency_log(self) -> None:
        log, self._latlog = self._latlog, None
        if log is not None:
            log.close()

    def _log_latency(self, sid: int, seg_id: int, status: str, ts: dict, *, reason: str = "",
                     detail: str = "", text_vi: str = "", text_en: str = "") -> None:
        """One row per segment (first outcome wins); called from worker threads only."""
        log = self._latlog
        if log is None or sid != self._session:
            return
        with self._lat_lock:
            if (sid, seg_id) in self._lat_done:
                return
            self._lat_done.add((sid, seg_id))
            audio_s, forced = self._lat_seg.pop((sid, seg_id), (None, None))
            gloss = self._lat_gloss.pop((sid, seg_id), "")
            verify = self._lat_verify.pop((sid, seg_id), None)
            detail = detail or self._lat_tts.pop((sid, seg_id), "")
        start = ts.get("speech_start", ts.get("segmented"))
        if start is None or sid != self._health_sid:
            hmax, hwhy, hall = "", "", ""
        else:
            now = self.clock()
            hmax, hwhy = self._health.max_between(start, now)
            hall = format_reasons(self._health.reasons_between(start, now))
        try:
            log.write(session_id=sid, segment_id=seg_id, status=status, timestamps=ts,
                      session=self._lat_session, reason=reason, detail=detail, text_vi=text_vi,
                      text_en=text_en, audio_s=audio_s, forced_cut=forced, health_max=hmax,
                      health_reason=hwhy, health_reasons=hall, glossary=gloss, verify=verify)
        except (OSError, ValueError) as exc:  # disk full, closed file: never stop the session
            self._latlog = None
            log.close()
            self._emit(Event(WARNING, f"Latency log disabled: write failed: {exc}"))

    def _log_drop(self, item, reason: str, detail: str = "") -> None:
        text_vi = getattr(item, "source_text", None) or getattr(item, "text", "") or ""
        text_en = getattr(item, "text", "") if hasattr(item, "source_text") else ""
        self._log_latency(item.session_id, item.segment_id, DROPPED, dict(getattr(item, "timestamps", {})),
                          reason=reason, detail=detail, text_vi=text_vi if isinstance(text_vi, str) else "",
                          text_en=text_en if isinstance(text_en, str) else "")

    # --------------------------------------------------------------- helpers
    def _set_state(self, state: str, message: str, session_id: int | None = None,
                   extra: dict | None = None) -> None:
        self._state = state
        self._emit(Event(STATUS, message, session_id=session_id, data={"state": state, **(extra or {})}))

    def _emit(self, ev: Event) -> None:
        cb = self.on_event
        if cb is None:
            return
        try:
            cb(ev)
        except Exception:
            pass  # a broken listener must not take the pipeline down

    def _post(self, item: tuple) -> None:
        """Called from audio callbacks: never blocks."""
        try:
            self._monitor_q.put_nowait(item)
        except queue.Full:
            pass

    def _post_fatal(self, sid: int, msg: str) -> None:
        if self._fatal is None:
            self._fatal = (sid, msg)

    def _is_current(self, item) -> bool:
        if item.session_id != self._session:
            self.dropped_stale += 1
            return False
        return True

    def _skip_report(self, item, kind: str, message: str, data: dict | None = None, *,
                     reason: str = "", detail: str = "") -> None:
        """Skip a failed/empty segment and report it — only if its session is current."""
        if not self._is_current(item):
            return
        self._skip(item.session_id, item.segment_id)
        if reason:
            self._log_drop(item, reason, detail)
        self._emit(Event(kind, message, item.session_id, item.segment_id, data=data or {}))

    def _skip(self, sid: int, seg_id: int) -> None:
        self.segments_skipped += 1
        p = self._playout
        if p is not None:
            p.skip(sid, seg_id)

    def _put(self, q: queue.Queue, item) -> None:
        """Bounded put; on overload drop the oldest pending item and warn."""
        while True:
            try:
                q.put_nowait(item)
                return
            except queue.Full:
                try:
                    old = q.get_nowait()
                except queue.Empty:
                    continue
                if old.session_id != self._session:
                    self.dropped_stale += 1
                    continue
                self.dropped_overload += 1
                self._skip(old.session_id, old.segment_id)
                self._log_drop(old, "overload", "pipeline queue full; oldest pending segment dropped")
                self._emit(Event(WARNING, f"Overload: dropped oldest pending segment {old.segment_id}",
                                 session_id=old.session_id, segment_id=old.segment_id))

    # --------------------------------------------------------------- workers
    def _ensure_workers(self) -> None:
        with self._lock:
            if self._workers:
                return
            for name, fn in (
                ("at-m3-segment", self._segment_worker),
                ("at-m4-asr", self._asr_worker),
                ("at-m5-translate", self._mt_worker),
                ("at-m6-tts", self._tts_worker),
                ("at-monitor", self._monitor_worker),
            ):
                t = threading.Thread(target=self._guard(fn), name=name, daemon=True)
                t.start()
                self._workers.append(t)

    def _guard(self, fn):
        def run():
            while not self._shutdown.is_set():
                try:
                    fn()
                    return
                except Exception as exc:  # keep the worker alive, report it
                    self._emit(Event(WARNING, f"{threading.current_thread().name} error: {exc}"))
        return run

    def _get(self, q: queue.Queue):
        try:
            return q.get(timeout=_POLL)
        except queue.Empty:
            return None

    def _segment_worker(self) -> None:
        while not self._shutdown.is_set():
            item = self._get(self._frames_q)
            if item is None:
                continue
            sid, frame, t = item
            seg = self._segmenter
            ns = self._ns
            if sid != self._session or seg is None:
                continue  # stale raw frames are discarded silently
            vad_frame, lat = None, 0.0
            if ns is not None:
                # M3a: VAD sees the denoised signal, ASR the OA mix; both lag
                # the capture time by the enhancer delay, so timestamps are
                # shifted back to when the sound was actually captured.
                vad_frame, frame = ns.process(frame)
                lat = ns.latency_s
            for utt in seg.feed(frame, t, vad_frame=vad_frame):
                with self._lock:
                    if sid != self._session:
                        break
                    self._seg_counter += 1
                    seg_id = self._seg_counter
                segment = Segment(
                    sid, seg_id, utt.audio, self.settings.capture_rate, forced_cut=utt.forced_cut,
                    timestamps={"speech_start": utt.speech_start - lat, "speech_end": utt.speech_end - lat,
                                "segmented": self.clock()},
                )
                if self._latlog is not None:
                    self._lat_seg[(sid, seg_id)] = (len(utt.audio) / self.settings.capture_rate, utt.forced_cut)
                self._put(self._seg_q, segment)

    def _asr_worker(self) -> None:
        while not self._shutdown.is_set():
            seg: Segment | None = self._get(self._seg_q)
            if seg is None or not self._is_current(seg):
                continue
            ts = dict(seg.timestamps)
            ts["asr_start"] = self.clock()
            asr = self._asr
            if asr is None:
                continue  # session ended; the segment is stale
            self._asr_busy = (seg.session_id, ts["asr_start"])
            try:
                text = asr.transcribe(seg.audio, seg.sample_rate).strip()
            except Exception as exc:
                self._asr_busy = None
                self._skip_report(seg, WARNING, f"Segment {seg.segment_id}: ASR failed: {exc}",
                                  reason="asr_error", detail=str(exc))
                continue
            pass1_s = self.clock() - ts["asr_start"]
            verifier = self._verifier
            if verifier is not None and text and self._is_current(seg):
                text = self._verify(seg, asr, text, verifier, pass1_s).text.strip()
            ts["asr_end"] = self.clock()
            self._asr_busy = None
            # ASR filter reasons (one ASR worker: read right after transcribe), e.g. a ghost sentence.
            # The "unclear" check times pass 1 only: the name check never makes the light yellow by itself.
            filtered = [d for d in getattr(asr, "dropped", None) or [] if d[0] not in ("repetition", "junk")]
            why = unclear_reason(self.settings, filtered=bool(filtered), asr_s=pass1_s,
                                 audio_s=len(seg.audio) / seg.sample_rate if seg.sample_rate else 0.0,
                                 fallback=(getattr(asr, "last_temperature", 0.0) or 0.0) > 0)
            if why:
                self._post(("unclear", seg.session_id, seg.segment_id, why))
            if not text:
                seg.timestamps.update(ts)
                self._skip_report(seg, INFO, f"Segment {seg.segment_id}: no speech recognised; skipped",
                                  reason="no_speech",
                                  detail="; ".join(f"{why}: {txt}" for why, txt in filtered))
                continue
            if not self._is_current(seg):
                continue
            self._put(self._tr_q, Transcript(seg.session_id, seg.segment_id, text, ts))

    def _verify(self, seg: Segment, asr, text1: str, verifier, pass1_s: float):
        """ASR worker: the name check of one segment (``--asr-hints verify``, name_verify.py). Pass 2 is
        skipped while the backlog light would be yellow or red (another segment waits, or pass 1 took
        long); the recognizer keeps the filter notes and temperature of the pass that is used."""
        from .name_verify import VerifyResult

        s = self.settings
        dropped, temperature = getattr(asr, "dropped", None), getattr(asr, "last_temperature", None)

        def busy() -> str:
            waiting = self._seg_q.qsize()
            if backlog_level(waiting, pass1_s, s) == GREEN:
                return ""
            parts = [f"{waiting} queued"] if waiting else []
            if pass1_s > s.indicator_asr_warn_s:
                parts.append(f"pass 1 {pass1_s:.1f} s")
            return ", ".join(parts) or "backlog"

        def recognize(prompting) -> str:
            return asr.transcribe(seg.audio, seg.sample_rate, prompting=prompting)

        try:
            res = verifier.run(text1, recognize, busy)
        except Exception as exc:  # never lose a segment to the check: pass 1 stays
            res = VerifyResult(text1, "rejected", f"error: {exc}")
        if res.outcome != "accepted" and dropped is not None:
            try:
                asr.dropped, asr.last_temperature = dropped, temperature
            except AttributeError:
                pass
        if not res.outcome:
            return res
        if self._latlog is not None:
            self._lat_verify[(seg.session_id, seg.segment_id)] = {
                "asr_verify": res.outcome, "asr_verify_reason": res.reason, "asr_verify_terms": res.terms,
                "asr_verify_ms": f"{res.ms:.1f}" if res.outcome != "skipped" else "", "asr_verify_other": res.other}
        if self._is_current(seg):
            self._emit(Event(INFO, f"Segment {seg.segment_id}: name check {res.outcome}"
                                   + (f" ({res.reason})" if res.reason else "") + f": {res.terms}",
                             seg.session_id, seg.segment_id,
                             data={"asr_verify": res.outcome, "asr_verify_reason": res.reason,
                                   "asr_verify_terms": res.terms}))
        return res

    def _mt_worker(self) -> None:
        while not self._shutdown.is_set():
            tr: Transcript | None = self._get(self._tr_q)
            if tr is None or not self._is_current(tr):
                continue
            ts = dict(tr.timestamps)
            ts["mt_start"] = self.clock()
            text = tr.text
            restore = self._restore
            if restore is not None:
                try:
                    text = restore(text) or text
                except Exception as exc:  # never lose a segment to restoration
                    self._emit(Event(WARNING, f"Segment {tr.segment_id}: restoration failed ({exc}); "
                                              "translating as recognised"))
                ts["restored"] = self.clock()
            try:
                mt = self._mt or self._translator
                en = (mt.translate(text) or "").strip()
                if self._latlog is not None and mt is not self._translator:
                    self._lat_gloss[(tr.session_id, tr.segment_id)] = getattr(mt, "last", "")
            except Exception as exc:
                tr.timestamps.update(ts)
                self._skip_report(tr, WARNING, f"Segment {tr.segment_id}: translation failed: {exc}",
                                  {"source_text": tr.text}, reason="mt_error", detail=str(exc))
                continue
            ts["mt_end"] = self.clock()
            if not en:
                tr.timestamps.update(ts)
                self._skip_report(tr, INFO, f"Segment {tr.segment_id}: empty translation; skipped",
                                  reason="empty_translation")
                continue
            if not self._is_current(tr):
                continue
            self._put(self._tl_q, Translation(tr.session_id, tr.segment_id, tr.text, en, ts))

    def _tts_worker(self) -> None:
        while not self._shutdown.is_set():
            tl: Translation | None = self._get(self._tl_q)
            if tl is None or not self._is_current(tl):
                continue
            ts = dict(tl.timestamps)
            ts["tts_start"] = self.clock()
            plan = self._speech  # the macos engine: one call, no policy, no backup
            policy, cap = (plan.policy, plan.cap_s) if plan is not None else ("off", None)
            fallback = self._fallback_synth if plan is not None and plan.backup is not None else None
            # one plain call, as before
            plain = policy == "off" and cap is None and fallback is None
            try:
                (audio, rate), attempts = synthesize_with_policy(
                    self._synth, tl.text, policy=policy,
                    first_audio_timeout_s=plan.first_audio_s if plan is not None else 2.5,
                    call_timeout_s=cap, keep_going=lambda tl=tl: self._is_current(tl),
                    clock=self.clock, fallback=fallback,
                    sentence_timeout_s=plan.sentence_s if plan is not None else None)
            except TTSFailed as fail:
                tl.timestamps.update(ts)
                many = len(fail.attempts) > 1
                self._skip_report(tl, WARNING, f"Segment {tl.segment_id}: speech synthesis failed"
                                  f"{f' after {len(fail.attempts)} attempts' if many else ''}: {fail.last}",
                                  {"source_text": tl.source_text, "text": tl.text, "tts_failed": True},
                                  reason="tts_error",
                                  detail=str(fail.last) if plain else format_attempts(fail.attempts))
                if self._is_current(tl):
                    self._post(("tts_failed", tl.session_id, tl.segment_id, failure_label(fail.last)))
                continue
            ts["tts_end"] = self.clock()
            if len(attempts) > 1:
                detail = "tts " + format_attempts(attempts)
                if used_fallback(attempts):
                    name = f"{getattr(fallback, 'voice', '?')} (macOS)"
                    detail += f"; backup voice {name}"
                    if self._is_current(tl):
                        self._emit(Event(INFO, f"Segment {tl.segment_id}: read with the backup voice {name}; "
                                               f"the speech service failed: {format_attempts(attempts[:-1])}",
                                         tl.session_id, tl.segment_id, data={"tts_fallback": name}))
                self._lat_tts[(tl.session_id, tl.segment_id)] = detail
            clip = SpeechClip(tl.session_id, tl.segment_id, audio, rate, tl.source_text, tl.text, ts)
            playout = self._playout
            if not self._is_current(clip) or playout is None:
                continue
            playout.submit(clip)  # stale clips are rejected (and counted) inside

    def _monitor_worker(self) -> None:
        while not self._shutdown.is_set():
            item = self._get(self._monitor_q)
            if item is not None:
                self._handle_monitor(item)
            self._tick_health()
            fatal = self._fatal
            if fatal is not None:
                self._fatal = None
                self._stop_session(error=fatal[1], expected_sid=fatal[0])
                continue
            self._watchdog()

    def _handle_monitor(self, item: tuple) -> None:
        kind = item[0]
        if kind == "started":
            clip: SpeechClip = item[1]
            if clip.session_id != self._session:
                return
            lat = clip.latency
            self._log_latency(clip.session_id, clip.segment_id, PLAYED, dict(clip.timestamps),
                              text_vi=clip.source_text, text_en=clip.text)
            lat_s = f"{lat:.2f}s" if lat is not None else "n/a"
            prof = self._profile
            src, tgt = (prof.source, prof.target) if prof is not None else (self.settings.source_lang,
                                                                            self.settings.target_lang)
            self._emit(Event(
                RESULT,
                f"[{clip.segment_id}] {src.upper()}: {clip.source_text} | {tgt.upper()}: {clip.text} | latency {lat_s}",
                clip.session_id, clip.segment_id,
                data={"source_text": clip.source_text, "text": clip.text, "latency": lat,
                      "timestamps": dict(clip.timestamps), "source_lang": src, "target_lang": tgt},
            ))
        elif kind == "unclear":
            _, sid, _seg_id, why = item
            if sid == self._session:
                now = self.clock()
                self._health_session(sid, now)
                self._health.note_unclear(now, why)
        elif kind == "tts_failed":
            _, sid, seg_id, why = item
            if sid == self._session:
                now = self.clock()
                self._health_session(sid, now)
                self._health.note_tts_failed(now, f"câu {seg_id}: {why}")
        elif kind == "notice":
            _, nkind, sid, seg_id, msg = item
            if sid == self._session:
                self._log_latency(sid, seg_id, DROPPED, {}, reason=f"playout_{nkind}", detail=msg)
                self._emit(Event(WARNING, msg, sid, seg_id, data={"notice": nkind}))

    # ------------------------------------------------------ speaker indicator
    def _health_session(self, sid: int, now: float) -> None:
        """Monitor thread: a new session starts from green, nothing carried over."""
        if sid != self._health_sid:
            self._health_sid = sid
            self._health_key = None
            self._health.reset(now)

    def _tick_health(self) -> None:
        """Monitor thread: evaluate the indicator (at most indicator_rate_hz) and emit HEALTH
        when the light changes, or once a second while it is not green (live numbers)."""
        now = self.clock()
        if now - self._health_tick < 1.0 / max(self.settings.indicator_rate_hz, 0.1):
            return
        self._health_tick = now
        sid = self._session
        if sid is None or self._state != RUNNING:
            return
        self._health_session(sid, now)
        seg = self._segmenter
        busy = self._asr_busy
        playout = self._playout
        busy_now = busy is not None and busy[0] == sid
        queued = self._seg_q.qsize()
        # A segment queued while the ASR worker is idle is picked up at once: it does not wait.
        waiting = queued if busy_now else max(0, queued - 1)
        m = Metrics(open_s=seg.open_s if seg is not None else 0.0, asr_waiting=waiting,
                    asr_busy_s=now - busy[1] if busy_now else 0.0,
                    playout_wait_s=playout.wait_s if playout is not None else 0.0)
        h = self._health.update(now, m)
        key = h.key
        if key == self._health_key and (h.level == GREEN or now - self._health_emit_t < 1.0):
            return
        with self._lock:  # short: never emit for a session that has just stopped
            if self._session != sid:
                return
            data = {**h.event_data(), "changed": key != self._health_key}  # False: numbers refresh only
            self._health_key, self._health_emit_t = key, now
            self._emit(Event(HEALTH, f"{data['level']}: {data['reason']}", session_id=sid, data=data))

    def _watchdog(self) -> None:
        with self._lock:
            sid = self._session
            if sid is None or self._state != RUNNING:
                return
            now = self.clock()
            limit = self.settings.device_watchdog_s
            for stream, dev, label in ((self._capture, self._in_dev, "Input"),
                                       (self._output, self._out_dev, "Output")):
                if stream is None:
                    continue
                silent = stream.last_callback is not None and now - stream.last_callback > limit
                if silent or not stream.active:
                    name = dev.name if dev else "?"
                    self._post_fatal(sid, f"{label} device '{name}' stopped responding (removed?)")
                    return
