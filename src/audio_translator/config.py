"""Single source of configuration."""

from __future__ import annotations

import re

from dataclasses import dataclass


@dataclass
class Settings:
    # Devices: substrings matched case-insensitively against device names.
    # input_device=None means the system default input. The output device has
    # no "default" fallback on purpose: translated audio must never go to the
    # user's speakers.
    input_device: str | None = None
    output_device: str = "BlackHole"

    # Language pair (languages.PAIRS; --source/--target, the GUI pair dropdown). The pair's profile
    # (languages.pair_profile, read once per session start) supplies what no user control sets: the
    # default ASR model and fallback, restore auto on/off, the ghost-sentence and junk-token lists,
    # the shipped glossary, the Argos route, the backend codes and the voice. Precedence: a user
    # choice (any field below set by a CLI flag or a GUI control) > the pair profile > the default;
    # the profile is never written into Settings. The defaults below are the vi->en values
    # (tests/test_languages.py checks they match the vi->en profile).
    source_lang: str = "vi"
    target_lang: str = "en"

    # M5 MT: "offline" (Argos vi->en model via CTranslate2, Google as fallback)
    # or "google" (Google Translate only, network).
    translator: str = "offline"  # offline (Argos) | google | a translate.MT_MODELS name (nllb-600m, m2m100-418m)
    # M4b casing/punctuation restoration of the transcript before MT (restore.APP_RESTORERS):
    # auto (a converted model for the source language if there is one, else nothing) | off |
    # sent (capital + final period) | vibert-capu (converted once, Vietnamese only).
    restore: str = "auto"
    translation_cache_dir: str = "~/.cache/audio-translator/argos"
    # Glossary of proper names (glossary.py, glossary_<src>_<tgt>.tsv; plan-glossary.md): terms are
    # protected with placeholders during MT and replaced by the official English names; a sentence
    # whose placeholders do not survive is translated again without it. glossary_path adds user
    # files (one path or several; they override identical terms). A file whose first line is
    # "# pair: en-vi" is used for that pair only; without it, for the pair the app was launched with
    # (plan-pair-en-vi.md §6.3). glossary_placeholder: x | zqx | bracket | under | inline (a pair may
    # set its own, languages.Pair.glossary_placeholder).
    # On by default since the glossary bench (results/mt_glossary_vi_en.csv): Argos term accuracy
    # 0 -> 100 % with "zqx", no placeholder ever leaked, sentences without a term unchanged,
    # BLEU/chrF not worse, matching costs about 0.004 ms per sentence. --no-glossary turns it off.
    glossary: bool = True
    glossary_path: str | tuple[str, ...] | None = None
    glossary_placeholder: str = "zqx"
    # The Argos package of each direction (URL, pinned version) is in languages.ARGOS_PACKAGES; the
    # package is installed in translation_cache_dir/<URL stem> (e.g. .../argos/translate-vi_en-1_9).

    # M2 capture
    capture_rate: int = 16000
    frame_ms: int = 30

    # M3 segmentation
    # Silero is the default since the guard bench (results/guard_vivos_*.csv): 75-100% fewer
    # false triggers on noise than webrtcvad. "webrtc" | "silero" (v6 ONNX shipped with faster-whisper)
    vad_backend: str = "silero"
    vad_aggressiveness: int = 2  # 0..3, webrtc only
    silero_threshold: float = 0.5  # speech probability to start; ends below threshold - 0.15
    # audio kept before the start vote (always >= 5 voiced of the last 300 ms): 600 since the pre-roll
    # bench (results/preroll_*.csv): first word lost VIVOS 9.5 -> 7.0 %, FLEURS 27 -> 13 % (clean);
    # WER better in every cell (seed 0); ASR p95 in noise 5-7.5 s -> 1.4-2.4 s. plan-first-word-preroll.md
    pre_roll_ms: int = 600
    silence_ms: int = 600
    max_segment_s: float = 15.0
    # M3a noise suppression (experimental, off by default: naive enhancement
    # tends to raise Whisper WER; measure with eval/denoise_bench.py first).
    ns_mode: str = "off"  # "off" | "logmmse"
    ns_mix: float = 0.4  # observation adding ω: 0 = fully denoised, 1 = raw
    ns_gate_snr_db: float | None = 20.0  # bypass above this SNR (+3 dB hysteresis); None = always enhance
    ns_vad_input: str = "denoised"  # "denoised" | "raw": what webrtcvad sees

    # M4 ASR
    # PhoWhisper-small: FLEURS WER 16.7% vs 27.3% for Whisper small (results/asr_fleurs_demand.csv).
    # Converted once locally (scripts/convert_phowhisper.py); when it is missing the
    # session warns and runs asr_fallback_model instead. PhoWhisper only knows Vietnamese: with
    # another source language a model chosen explicitly (--model, the model dropdown) that cannot
    # recognise it is refused; a default or leftover one is replaced by the pair's model with a
    # WARNING (plan-lang-pairs.md §2). asr_fallback_model is likewise replaced by the pair's fallback
    # when it cannot recognise the source; None = no fallback.
    model_size: str = "phowhisper-small"
    asr_fallback_model: str | None = "small"
    asr_device: str = "cpu"
    compute_type: str = "int8"
    # CTranslate2 CPU threads of the Whisper model (--asr-threads): 0 = CTranslate2's own default (4,
    # or OMP_NUM_THREADS), as always; N = N. Kept at 0 after the perf/m6 bench (M6: 6-8 threads only
    # 12-13 % faster). The restoration and MT models keep CTranslate2's default too. The count
    # really used goes to the latency log (asr_threads).
    asr_threads: int = 0
    beam_size: int = 5
    # Whisper initial_prompt (decoder priming text), e.g. a Vietnamese sentence
    # with full diacritics. None = no prompt; measure with eval/asr_bench.py.
    asr_initial_prompt: str | None = None
    # Hallucination filter per Whisper segment (on by default since the guard bench):
    # drop it when no_speech_prob > max, OR avg_logprob < min, OR
    # compression_ratio > max (Whisper's own defaults; faster-whisper itself
    # only drops when no_speech AND logprob both fail), or when it matches the
    # Vietnamese blacklist (hallucinations_vi.txt). Decoding loops in kept
    # segments are written once (asr.collapse_repeats).
    asr_filter: bool = True
    asr_max_no_speech_prob: float = 0.6
    asr_min_avg_logprob: float = -1.0
    asr_max_compression_ratio: float = 2.4
    # Drop junk tokens PhoWhisper sometimes writes ("unk", "ofc"; list and evidence in
    # junk_tokens_vi.txt) when they stand alone: never in the references; WER never worse.
    asr_drop_junk: bool = True
    # Bounded decoding against stalls (opt-in; None = faster-whisper's own decoding, unchanged).
    # A rejected attempt on unclear audio runs to 224 tokens (~6-7 s) and up to 6 temperatures
    # are tried: one 3 s music clip took 22 s (plan-speaker-indicator.md). Being measured with
    # eval/asr_bench.py (--max-tokens-per-s, --temperatures); default stays off until decided.
    asr_max_tokens_per_s: float | None = None  # max_new_tokens = ceil(audio_s x this) + base (<= 224)
    asr_max_tokens_base: int = 32  # bench choice with 15 tok/s (plan-speaker-indicator.md)
    asr_temperatures: tuple[float, ...] | None = None  # e.g. (0.0, 0.2, 0.4); None = 0.0..1.0 step 0.2
    # Anti-stall per decoding attempt (asr.DecodeLimiter; plan-asr-anti-stall.md). All off until
    # the bench decides: cap only the fallback attempts (C), a wide limit for temperature 0 (C+),
    # a time budget per segment after which no more retries run (C2), tail strip for the cap (B).
    asr_fallback_max_tokens_per_s: float | None = None
    asr_first_min_tokens: int | None = None
    asr_decode_budget_s: float | None = None
    asr_cap_tail_strip: bool = False
    # C3: retry instead of accepting a temperature-0 attempt that stopped at its token limit (a)
    # or whose text loops (b: dot run or a repeated 4-word group). Off until the bench decides.
    asr_reject_truncated_t0: bool = False
    asr_reject_loop_t0: bool = False
    # C4: no attempt (any temperature) that stopped at its token limit is accepted while another
    # exists; limits are real tokens (asr.max_length_for). Off until the bench decides.
    asr_reject_truncated_all: bool = False
    # Whisper models kept resident (LRU). ~2 fit in 8 GB RAM with int8 CPU models.
    max_loaded_models: int = 2

    # M6 TTS: used when it speaks the target language; otherwise the pair's voice (--tts-voice, CLI
    # and GUI launch).
    tts_voice: str = "en-US-AriaNeural"
    # Edge TTS reliability (plan-pair-en-vi.md §5.1), tts.run_policy; at most two requests:
    # "off" = one request; "retry" = no first audio within tts_first_audio_timeout_s -> cancelled,
    # NoAudioReceived / the cap -> one more request; "hedge" = at tts_first_audio_timeout_s without
    # audio a second request goes next to the first, the first to finish with audio wins. A
    # segment whose requests all fail is dropped (reason tts_error, light yellow).
    # tts_call_timeout_s caps each request on its own, from that request's start, audio started or
    # not (None = edge-tts's own timeouts: connect 10 s, receive 60 s; a request was once held
    # 297 s). There is no cap for a sentence as a whole: worst case per sentence is 2 x cap for
    # "retry" and first_audio + cap for "hedge" (the second request keeps its whole cap).
    # Measured 2026-12-05 (Aria + HoaiMy): normal requests have their first audio 1.25 s (p99) /
    # 1.7 s (max) after they start and finish within 2.0 s; audio streams for at most 0.52 s
    # (1.85 s in slow requests). Everything off until the before/after measurement is approved:
    # "off" with no cap is exactly one plain call.
    tts_policy: str = "off"
    tts_first_audio_timeout_s: float = 2.5
    tts_call_timeout_s: float | None = None  # proposed: 5.0 (2.5 s to the first audio + 2.5 s of stream)
    # A segment whose requests all failed: "off" = dropped; "macos" = read by a built-in macOS voice
    # (tts.MacSayTTS through `say`, offline; tts_macos_voice or tts.MACOS_VOICES of the target
    # language: Linh for Vietnamese, Samantha for English). Logged (latency-log detail "fallback ok",
    # an INFO line naming the voice); no light, since the sentence is heard. Way (d) of
    # eval/tts_retry_bench.py = hedge + macos. Off until the measurement is approved.
    tts_fallback: str = "off"
    # Engine of the translation's speech: "edge" (Edge TTS, the voices above) or "macos" (the macOS
    # voice tts_macos_voice / tts.MACOS_VOICES of the target language, offline: no request to the
    # service; tts_policy and tts_fallback do nothing). Way (e) of the stop-2 measurement; "edge"
    # until it is approved (plan-pair-en-vi.md §5.1).
    tts_engine: str = "edge"
    tts_macos_voice: str | None = None  # the macOS voice of the "macos" engine and of the backup

    # Queues (every queue is bounded)
    frame_queue_size: int = 1000  # ~30 s of 30 ms frames
    segment_queue_size: int = 8
    transcript_queue_size: int = 8
    translation_queue_size: int = 8
    playout_max_pending: int = 8
    event_queue_size: int = 256

    # M7 playout
    gap_timeout_s: float = 5.0
    output_blocksize: int = 0  # 0 = let PortAudio choose

    # Device liveness: a stream silent for this long is treated as removed.
    device_watchdog_s: float = 2.0

    # Speaker indicator (health.py; observation only, the pipeline is unchanged).
    # Thresholds from the real logs and the stall probe (plan-speaker-indicator.md):
    # length: spoken sentences so far P90 6.6 s, max 7.4 s -> yellow at 8 s; red at 12 s
    #   leaves 3 s before the forced cut at max_segment_s (15 s), which can cut a word.
    indicator_long_warn_s: float = 8.0
    indicator_long_stop_s: float = 12.0
    # backlog: segments waiting for ASR, or ASR time of the current segment (real ASR P50
    # ~1.2 s, Meet P95 1.8 s; every decode > 5.7 s in the probe was a stall).
    indicator_queue_warn: int = 1
    indicator_queue_stop: int = 2
    indicator_asr_warn_s: float = 3.0
    indicator_asr_stop_s: float = 6.0
    # playout: how long the newest ready translation waits behind the one playing (real log
    # 2026-11-14 13:58: long sentences made the next ones wait 4.1, 6.4 and 7.8 s; 0 otherwise).
    indicator_playout_warn_s: float = 4.0
    indicator_playout_stop_s: float = 8.0
    # quality: last segment filtered, or ASR >= min_asr_s AND >= ratio x audio length
    # (normal real segments < 0.71), or a temperature fallback was needed; yellow for hold_s.
    indicator_unclear_min_asr_s: float = 1.5
    indicator_unclear_ratio: float = 1.5
    indicator_fallback: bool = True
    indicator_unclear_hold_s: float = 4.0
    indicator_tts_hold_s: float = 4.0  # tts: yellow this long after a segment's speech failed
    indicator_down_hold_s: float = 1.0  # a lower level shows only after holding this long
    indicator_rate_hz: float = 10.0  # max evaluations per second (monitor thread)

    # Per-segment latency CSV (latency_log.py), appended from worker threads;
    # None = off (nothing is opened or written).
    latency_log: str | None = None

    @property
    def frame_samples(self) -> int:
        return self.capture_rate * self.frame_ms // 1000


# Anti-stall presets for the app (--asr-anti-stall; plan-asr-anti-stall.md). Only the C3 family is
# offered in the app; the rejected configurations (B, C, C2 alone) stay reachable through the
# Settings fields and eval/asr_bench.py flags so the bench can be reproduced.
ANTI_STALL_PRESETS: dict[str, dict] = {
    "off": {},
    # every attempt capped at 20 real tokens/s + 32 (no normal (A) segment of VIVOS/FLEURS clean
    # reaches it, >= 25 % headroom), a truncated attempt is never accepted, 4 s budget.
    "c4a": dict(asr_max_tokens_per_s=20.0, asr_max_tokens_base=32, asr_decode_budget_s=4.0,
                asr_reject_truncated_all=True),
    "c4b": dict(asr_max_tokens_per_s=20.0, asr_max_tokens_base=32, asr_decode_budget_s=4.0,
                asr_reject_truncated_all=True, asr_reject_loop_t0=True),
}


# The Settings fields of the decoding options (asr.DECODING_OPTIONS = these without "asr_"). A model
# that is already loaded gets them again at every session start (WhisperASR.set_decoding).
ANTI_STALL_FIELDS = ("asr_max_tokens_per_s", "asr_max_tokens_base", "asr_temperatures",
                     "asr_fallback_max_tokens_per_s", "asr_first_min_tokens", "asr_decode_budget_s",
                     "asr_cap_tail_strip", "asr_reject_truncated_t0", "asr_reject_loop_t0",
                     "asr_reject_truncated_all")


def _preset_values(name: str) -> dict:
    base, over = Settings(), ANTI_STALL_PRESETS[name]
    return {f: over.get(f, getattr(base, f)) for f in ANTI_STALL_FIELDS}


def anti_stall_preset(settings) -> str:
    """The ``ANTI_STALL_PRESETS`` entry the decoding fields of ``settings`` match ("off", "c4a",
    "c4b"), or "custom" (other values, only reachable from code or the bench)."""
    have = {f: getattr(settings, f) for f in ANTI_STALL_FIELDS}
    for name in ANTI_STALL_PRESETS:
        if have == _preset_values(name):
            return name
    return "custom"


def apply_anti_stall_preset(settings, name: str) -> None:
    """Set every decoding field of ``settings`` to the preset ``name`` (fields it does not name go
    back to their defaults)."""
    for f, v in _preset_values(name).items():
        setattr(settings, f, v)


def glossary_settings(args) -> dict:
    """Settings fields from the --glossary [PATH] (repeatable) / --no-glossary flags (CLI and GUI):
    one PATH gives ``glossary_path=PATH``, several a tuple of them."""
    out: dict = {}
    given = getattr(args, "glossary", None)
    if given is not None:  # --glossary (with or without PATH): on
        out["glossary"] = True
        paths = [x for x in ([given] if isinstance(given, str) else given) if x]
        if len(paths) == 1:
            out["glossary_path"] = paths[0]
        elif paths:
            out["glossary_path"] = tuple(paths)
    if getattr(args, "glossary_off", False):
        out["glossary"] = False
    return out


_EDGE_VOICE = re.compile(r"[a-z]{2,3}-[A-Z]{2}-[A-Za-z]+Neural")


def tts_voice_arg(text: str) -> str:
    """argparse type of ``--tts-voice``: an Edge voice name such as ``vi-VN-NamMinhNeural``. It is
    used for a pair whose target language it speaks; another pair keeps its own voice."""
    if not _EDGE_VOICE.fullmatch(text.strip()):
        import argparse

        raise argparse.ArgumentTypeError(f"'{text}' is not an Edge voice name like vi-VN-HoaiMyNeural "
                                         "(language-REGION-NameNeural)")
    return text.strip()
