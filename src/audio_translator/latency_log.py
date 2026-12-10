"""Per-segment latency CSV of a real session (``--latency-log PATH``, off by default).

One row per segment: ``played`` when its first audio reached the output, or
``dropped`` with the reason it never did. Rows are written by orchestrator
worker threads only (the audio callbacks just stamp ``first_audio_out`` and
post to the monitor queue). Times are ``time.monotonic()`` seconds of the
pipeline timestamps; durations are milliseconds. ``eval/latency_report.py``
summarises the file.
"""

from __future__ import annotations

import csv
import threading
from datetime import datetime
from pathlib import Path

from .script_text import count_units

PLAYED = "played"
DROPPED = "dropped"

STAMPS = ["speech_start", "speech_end", "segmented", "asr_start", "asr_end", "mt_start", "restored",
          "mt_end", "tts_start", "tts_end", "first_audio_out"]
SESSION_FIELDS = ["asr_model", "asr_decode", "asr_anti_stall", "vad", "asr_filter", "restore", "translator"]
# Session fields added later go after every other column, so rows appended to an older log keep its
# columns in place. asr_threads: CPU threads of the Whisper model (WhisperASR.threads); pair: the
# session's language pair ("vi-en", languages.PairProfile.key); asr_hint: the Whisper name hint of
# the session (off / hotwords / prompt; plan-en-asr-hotwords.md).
LATE_SESSION_FIELDS = ["asr_threads", "pair", "asr_hint"]
# Per-segment fields added later, after every other column. The name check of ``--asr-hints verify``
# (name_verify.py, plan-en-asr-hotwords.md §16): asr_verify = accepted / rejected / skipped, or empty
# when pass 1 held nothing near a term; asr_verify_reason = why rejected or skipped; asr_verify_terms
# = the triggers ("term<-phrase"); asr_verify_ms = pass 2's ASR time (also inside asr_ms);
# asr_verify_other = the text of the pass not used.
VERIFY_FIELDS = ["asr_verify", "asr_verify_reason", "asr_verify_terms", "asr_verify_ms", "asr_verify_other"]
# (column, end stamp, start stamps: the first present one is used)
DURATIONS = [
    ("segment_ms", "segmented", ("speech_end",)),
    ("asr_wait_ms", "asr_start", ("segmented",)),
    ("asr_ms", "asr_end", ("asr_start",)),
    ("mt_wait_ms", "mt_start", ("asr_end",)),
    ("restore_ms", "restored", ("mt_start",)),
    ("mt_ms", "mt_end", ("restored", "mt_start")),
    ("tts_wait_ms", "tts_start", ("mt_end",)),
    ("tts_ms", "tts_end", ("tts_start",)),
    ("playout_wait_ms", "first_audio_out", ("tts_end",)),
    ("e2e_ms", "first_audio_out", ("speech_end",)),
]
# health_max / health_reason: highest speaker-indicator level shown between the segment's
# speech_start and its outcome (health.py), and that level's reason; health_reasons: every reason
# the light showed in that time, in order, each once ("vàng: … | vàng: …"); glossary: the glossary
# terms used for that segment (";"-joined), "fallback" (placeholders lost: translated without it), or "".
# text_vi / text_en / n_words_vi / n_words_en keep their names for older logs and reports: they hold
# the source and target text of the session's pair (the "pair" column). Words are split on spaces; for a
# Chinese or Japanese target n_words_en counts characters (script_text.count_units): compare it between
# rows of one pair only.
COLUMNS = (["wall_time", "session_id", "segment_id", "status", "reason", "detail", "health_max", "health_reason",
            "health_reasons", "glossary",
            *SESSION_FIELDS,
            "forced_cut", "audio_s", "n_words_vi", "n_words_en", *STAMPS, *(d[0] for d in DURATIONS),
            "text_vi", "text_en", *LATE_SESSION_FIELDS, *VERIFY_FIELDS])


def durations(ts: dict[str, float]) -> dict[str, float]:
    """Stage durations (ms) that both of their timestamps allow."""
    out = {}
    for col, end, starts in DURATIONS:
        start = next((ts[k] for k in starts if k in ts), None)
        if end in ts and start is not None:
            out[col] = (ts[end] - start) * 1000.0
    return out


class LatencyLog:
    """Appends rows to ``path`` (header written when the file is new or empty)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists() or self.path.stat().st_size == 0
        self._f = open(self.path, "a", newline="", encoding="utf-8")
        self._w = csv.writer(self._f)
        self._lock = threading.Lock()
        if new:
            self._w.writerow(COLUMNS)
            self._f.flush()

    def write(self, *, session_id: int, segment_id: int, status: str, timestamps: dict[str, float],
              session: dict, reason: str = "", detail: str = "", text_vi: str = "", text_en: str = "",
              audio_s: float | None = None, forced_cut: bool | None = None, health_max: str = "",
              health_reason: str = "", health_reasons: str = "", glossary: str = "",
              verify: dict | None = None) -> None:
        ts = timestamps or {}
        row = {"wall_time": datetime.now().isoformat(timespec="milliseconds"), "session_id": session_id,
               "segment_id": segment_id, "status": status, "reason": reason, "detail": detail,
               "health_max": health_max, "health_reason": health_reason, "health_reasons": health_reasons, "glossary": glossary,
               **{k: session.get(k, "") for k in (*SESSION_FIELDS, *LATE_SESSION_FIELDS)},
               "forced_cut": "" if forced_cut is None else int(bool(forced_cut)),
               "audio_s": "" if audio_s is None else f"{audio_s:.3f}",
               "n_words_vi": len(text_vi.split()) if text_vi else 0,
               "n_words_en": count_units(text_en, str(session.get("pair", "")).rpartition("-")[2]) if text_en else 0,
               **{k: f"{ts[k]:.6f}" for k in STAMPS if k in ts},
               **{k: f"{v:.1f}" for k, v in durations(ts).items()},
               "text_vi": text_vi, "text_en": text_en,
               **{k: v for k, v in (verify or {}).items() if k in VERIFY_FIELDS}}
        with self._lock:
            if self._f.closed:
                return
            self._w.writerow([row.get(c, "") for c in COLUMNS])
            self._f.flush()

    def close(self) -> None:
        with self._lock:
            if not self._f.closed:
                self._f.close()
