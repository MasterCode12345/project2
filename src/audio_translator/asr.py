"""M4: faster-whisper ASR, loaded once; language and lists from the session's language pair."""

from __future__ import annotations

import copy
import math
import re
import threading
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

import numpy as np

# Models that are not on the Hugging Face hub in CTranslate2 format: converted
# once with scripts/convert_phowhisper.py into LOCAL_MODELS_DIR/<name>-ct2/.
# name -> (source repo, pinned revision). PhoWhisper (VinAI, BSD-3-Clause) is
# Whisper fine-tuned on 844 h of Vietnamese, *including the VIVOS train set*.
LOCAL_MODELS: dict[str, tuple[str, str]] = {
    "phowhisper-small": ("vinai/PhoWhisper-small", "a86b604c346caf7148c37512eafe783a16420adb"),
    "phowhisper-medium": ("vinai/PhoWhisper-medium", "55a7e3eb6c906de891f8f06a107754427dd3be79"),
}
LOCAL_MODELS_DIR = Path("~/.cache/audio-translator/models")


def local_model_dir(name: str, root: Path | None = None) -> Path:
    return (root or LOCAL_MODELS_DIR).expanduser() / f"{name}-ct2"


def convert_command(name: str) -> str:
    size = name.removeprefix("phowhisper-")
    return f"uv run --with transformers --with torch python scripts/convert_phowhisper.py {size}"


def resolve_model(name: str, root: Path | None = None) -> str:
    """faster-whisper model argument: a hub name, or the local CT2 dir of a converted model."""
    if name not in LOCAL_MODELS:
        return name
    path = local_model_dir(name, root)
    if not (path / "model.bin").is_file():
        raise RuntimeError(f"Model '{name}' is not converted yet (expected {path}/model.bin). "
                           f"Run: {convert_command(name)}")
    return str(path)


# ------------------------------------------------------------------ CPU threads
# CTranslate2 threads of the Whisper model (WhisperModel cpu_threads = CTranslate2 intra_threads; on
# Apple silicon the int8 matrix products run on Ruy's thread pool of that size). 0 = CTranslate2's
# own choice: 4, or OMP_NUM_THREADS when that is set (checked on M6 by counting threads). The app
# always runs with 0 unless --asr-threads says otherwise. num_workers stays 1: one transcribe call
# at a time. perf/m6 bench (50 VIVOS clips, phowhisper-small, M6): 6 threads -12 %, 8 threads -13 %
# ASR P50, identical text; below the 15 % asked for a change of default, so the default stays.
CT2_DEFAULT_THREADS = 4


def ct2_default_threads(environ=None) -> int:
    """Threads CTranslate2 uses when given 0: OMP_NUM_THREADS if it is a positive integer, else 4."""
    import os

    env = (os.environ if environ is None else environ).get("OMP_NUM_THREADS", "")
    return int(env) if env.strip().isdigit() and int(env) > 0 else CT2_DEFAULT_THREADS


def parse_asr_threads(text: str) -> int:
    """``--asr-threads`` value: an integer >= 0 (0 = CTranslate2's default)."""
    try:
        v = int(str(text).strip())
    except ValueError:
        raise ValueError(f"expected an integer >= 0, got {text!r}") from None
    if v < 0:
        raise ValueError(f"must be >= 0, got {v}")
    return v


# ------------------------------------------------------------- hallucination filter
BLACKLIST_PATH = Path(__file__).with_name("hallucinations_vi.txt")
MIN_BLACKLIST_WORDS = 4  # shorter phrases would also hit real sentences


def normalize_text(text: str) -> str:
    """Lowercase, NFC, punctuation/symbols to spaces, collapsed (tone marks kept)."""
    text = unicodedata.normalize("NFC", text).lower()
    text = "".join(ch if unicodedata.category(ch)[0] not in "PS" else " " for ch in text)
    return " ".join(text.split())


JUNK_TOKENS_PATH = Path(__file__).with_name("junk_tokens_vi.txt")


def load_junk_tokens(path: Path = JUNK_TOKENS_PATH) -> tuple[str, ...]:
    """Tokens, one per line (``token<TAB># evidence``); ``#`` lines are comments."""
    tokens = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        tok = line.split("\t", 1)[0].split("#", 1)[0].strip().lower()
        if not tok:
            continue
        if not re.fullmatch(r"\w+", tok):
            raise ValueError(f"{path}:{n}: a junk token is one word: {tok!r}")
        tokens.append(tok)
    return tuple(tokens)


JUNK_TOKENS = load_junk_tokens()


def strip_junk(text: str, tokens: tuple[str, ...] = JUNK_TOKENS) -> str:
    """Drop junk tokens (``junk_tokens_vi.txt``: "unk", "ofc", …) that stand alone as a word, in any
    case and position; "" when no word is left. Words containing one ("junk", "unknown") stay."""
    if not tokens:
        return text
    pat = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, tokens)) + r")(?!\w)", re.IGNORECASE)
    out = pat.sub(" ", text)
    if out == text:
        return text
    out = re.sub(r"\s+", " ", out).strip()
    out = re.sub(r"\s+([.,!?;:])", r"\1", out)
    return out if re.search(r"\w", out) else ""


def _min_repeats(n: int) -> int:
    """Consecutive copies of an n-word unit that count as a decoding loop."""
    return 4 if n == 1 else 3 if n <= 4 else 2


def collapse_repeats(text: str, max_unit: int = 8) -> str:
    """Keep one copy of a word sequence Whisper repeated in a loop.

    A unit of n words (compared normalised) repeated consecutively at least
    ``_min_repeats(n)`` times (4 for one word, 3 for 2-4 words, 2 for 5 or
    more) is written once: "cạo a a a a a" -> "cạo a". Shorter repetitions
    ("rất rất rất", "bác sĩ phẫu thuật bác sĩ phẫu thuật") are speech and are kept. The longest
    span covered wins; text without a loop is returned unchanged.
    """
    words = text.split()
    keys = [normalize_text(w) for w in words]
    out, i = [], 0
    while i < len(words):
        best_n, best_len = 0, 0
        for n in range(1, max_unit + 1):
            unit = keys[i:i + n]
            if len(unit) < n or not all(unit):
                break
            r = 1
            while keys[i + r * n:i + (r + 1) * n] == unit:
                r += 1
            if r >= _min_repeats(n) and r * n > best_len:
                best_n, best_len = n, r * n
        if best_n:
            out.extend(words[i + best_len - best_n:i + best_len])  # last copy: keeps its punctuation
            i += best_len
        else:
            out.append(words[i])
            i += 1
    return " ".join(out) if len(out) < len(words) else text


_NO_SPEECH_RULE = re.compile(r"no_speech>=([0-9]*\.?[0-9]+)")


def parse_blacklist(path: Path = BLACKLIST_PATH) -> tuple[tuple[str, ...], tuple[tuple[str, float], ...]]:
    """(phrases, short rules) of a ghost-sentence file; ``#`` starts a comment.

    * ``phrase<TAB># source``: a phrase of >= 4 words, dropped wherever it appears in a segment
      (whole words): video-channel formulas nobody says in a call.
    * ``phrase<TAB>no_speech>=0.NN<TAB># source``: a short phrase people really say ("thank you"):
      dropped only when it is the **whole** segment **and** Whisper's ``no_speech_prob`` is at least
      the threshold (plan-pair-en-vi.md §2.3); any length.
    """
    phrases, rules = [], []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        cols = line.split("#", 1)[0].split("\t")
        phrase = normalize_text(cols[0])
        if not phrase:
            continue
        cond = cols[1].strip() if len(cols) > 1 else ""
        if cond:
            m = _NO_SPEECH_RULE.fullmatch(cond)
            if m is None or not 0.0 <= float(m.group(1)) <= 1.0:
                raise ValueError(f"{path}:{n}: unknown condition {cond!r} (expected no_speech>=0.NN)")
            rules.append((phrase, float(m.group(1))))
            continue
        if len(phrase.split()) < MIN_BLACKLIST_WORDS:
            raise ValueError(f"{path}:{n}: blacklist phrase needs >= {MIN_BLACKLIST_WORDS} words: {phrase!r}")
        phrases.append(phrase)
    return tuple(phrases), tuple(rules)


def load_blacklist(path: Path = BLACKLIST_PATH) -> tuple[str, ...]:
    """The phrases of a ghost-sentence file (``parse_blacklist``; the short rules are left out)."""
    return parse_blacklist(path)[0]


@dataclass
class SegmentFilter:
    """Drops a Whisper segment that is probably not speech, or a known hallucination.

    A segment is dropped when ``no_speech_prob > max_no_speech_prob``, OR
    ``avg_logprob < min_avg_logprob``, OR ``compression_ratio >
    max_compression_ratio``, OR its normalised text contains a blacklisted
    phrase as whole words. Other segments of the same utterance are kept.
    A kept segment's text goes through ``collapse_repeats`` (``collapse_loops``):
    PhoWhisper sometimes loops on noisy audio ("cạo a a a a …").
    """

    max_no_speech_prob: float = 0.6
    min_avg_logprob: float = -1.0
    max_compression_ratio: float = 2.4
    blacklist: tuple[str, ...] = field(default_factory=load_blacklist)
    # (phrase, min no_speech_prob): dropped only as the whole segment, at or above the threshold
    short_rules: tuple[tuple[str, float], ...] = ()
    collapse_loops: bool = True
    drop_junk: bool = True  # strip_junk: junk_tokens_vi.txt, never in the references; WER never worse
    junk_tokens: tuple[str, ...] = field(default_factory=lambda: JUNK_TOKENS)

    def reason(self, seg) -> str | None:
        """Why ``seg`` would be dropped, or None to keep it."""
        if seg.no_speech_prob > self.max_no_speech_prob:
            return "no_speech_prob"
        if seg.avg_logprob < self.min_avg_logprob:
            return "avg_logprob"
        if seg.compression_ratio > self.max_compression_ratio:
            return "compression_ratio"
        norm = normalize_text(seg.text)
        padded = f" {norm} "
        if any(f" {phrase} " in padded for phrase in self.blacklist):
            return "blacklist"
        if any(norm == phrase and seg.no_speech_prob >= th for phrase, th in self.short_rules):
            return "blacklist_short"
        return None

    def keep(self, seg) -> bool:
        return self.reason(seg) is None

    def clean(self, text: str) -> str:
        """Text of a kept segment, with decoding loops written once."""
        return self.cleaned(text)[0]

    def cleaned(self, text: str) -> tuple[str, list[str]]:
        """``clean`` plus what changed: "junk" (junk token removed), "repetition" (loop written once)."""
        why = []
        if self.drop_junk:
            t = strip_junk(text, self.junk_tokens)
            if t != text:
                why.append("junk")
                text = t
        if self.collapse_loops:
            t = collapse_repeats(text)
            if t != text:
                why.append("repetition")
                text = t
        return text, why


def filter_from_settings(settings, profile=None) -> SegmentFilter | None:
    """The app's segment filter (None when ``asr_filter`` is off). ``profile`` (a
    ``languages.PairProfile``) gives the ghost-sentence and junk-token lists of the source language
    (None = no list); without one the Vietnamese lists are used, as the benches always did."""
    s = settings
    if not s.asr_filter:
        return None
    lists = {}
    if profile is not None:
        phrases, rules = parse_blacklist(profile.hallucinations) if profile.hallucinations else ((), ())
        lists = dict(blacklist=phrases, short_rules=rules,
                     junk_tokens=load_junk_tokens(profile.junk_tokens) if profile.junk_tokens else ())
    return SegmentFilter(s.asr_max_no_speech_prob, s.asr_min_avg_logprob, s.asr_max_compression_ratio,
                         drop_junk=s.asr_drop_junk, **lists)


# Whisper's own decode limit per 30 s window (half the 448-token text context).
MAX_NEW_TOKENS = 224
_TAIL_DOTS = re.compile(r"\.{2,}\s*$")
_TAIL_A = re.compile(r"(?:\s+a\.?)+\s*$", re.IGNORECASE)


def strip_cap_tail(text: str) -> str:
    """Drop the junk tail a token-capped decode can leave: a trailing run of dots (-> one dot) and
    trailing stand-alone "a"/"a." tokens. Only used when the attempt reached its token limit."""
    out = _TAIL_DOTS.sub(".", text.rstrip())
    while True:
        new = _TAIL_A.sub("", out).rstrip()
        new = _TAIL_DOTS.sub(".", new)
        if new == out:
            break
        out = new
    return out if re.search(r"\w", out) else text


class DecodeLimiter:
    """Stands in for ``WhisperModel.model`` (CTranslate2) to bound each decoding attempt.

    faster-whisper decodes a segment with up to 6 attempts (temperature 0, then sampling at
    0.2 … 1.0) and has a single ``max_new_tokens`` for all of them; that single limit changes
    the temperature-0 beam result (plan-asr-anti-stall.md). Per call this wrapper can:

    * lower ``max_length`` of the temperature-0 attempt (``t0_tokens``) and of the fallback
      attempts (``fallback_tokens``) separately (None = untouched);
    * stop decoding once ``budget_s`` has passed since the segment's first attempt: a fallback
      call then returns the previous **real** result again, so faster-whisper sees it fail its
      checks, runs out of temperatures at no cost and picks the best real attempt. No synthetic
      or empty result is ever produced.

    Two optional rules for the temperature-0 attempt only (C3, plan-asr-anti-stall.md) make
    faster-whisper retry at the next temperature instead of accepting it:

    * ``reject_truncated_t0``: the attempt stopped at its token limit (no EOT);
    * ``reject_loop_t0``: its text has a run of >= 3 dots or a 4-word group repeated (a loop,
      also a partial one at the end).

    A rejected result keeps its tokens; only its score is set to -1e9, so its average log-prob
    fails the threshold (retry), and the "all attempts failed" choice (highest average log-prob)
    never picks it over a real retry. Nothing is deleted from the text.

    **Token limit.** Limits here are **real tokens** (what the model may generate). CTranslate2's
    Whisper does not generate ``max_length - prompt`` tokens: measured on phowhisper-small
    (plan-asr-anti-stall.md, C4), it generates at most ``max_length // 2`` with the plain 3-token
    prompt (the app's default) and ``max_length - prompt + 1`` with an initial-prompt context
    (28 tokens). ``max_length_for``/``real_token_limit`` apply that, so a limit of N gives N.
    ``calls`` records (seconds, temperature, generated tokens, real token limit) per real attempt.

    ``reject_truncated_all`` (C4): an attempt of any temperature that stopped at its limit (no
    EOT) is marked failed (see ``_mark_failed``); when every attempt was truncated,
    ``all_truncated`` is set and ``WhisperASR`` restores the chosen one (see there).
    """

    REJECT_OFFSET = 1000.0  # average log-prob drop of a marked attempt (C4)

    def __init__(self, inner, clock=None) -> None:
        import time

        self._inner = inner
        self._clock = clock or time.monotonic
        self.t0_tokens: int | None = None
        self.fallback_tokens: int | None = None
        self.budget_s: float | None = None
        self.calls: list[tuple[float, float, int, int]] = []
        self.budget_skips = 0
        self.reject_truncated_t0 = False
        self.reject_loop_t0 = False
        self.decode_text = None  # token ids -> text, for reject_loop_t0
        self.t0_rejected = ""  # why the temperature-0 attempt of this segment was rejected ("" = not)
        self.reject_truncated_all = False
        self.truncated: list[bool] = []  # per real attempt of this segment
        self.rejected = 0  # attempts of this segment marked failed
        self._start: float | None = None
        self._last = None

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def begin(self, t0_tokens: int | None, fallback_tokens: int | None, budget_s: float | None) -> None:
        """Before each segment."""
        self.t0_tokens, self.fallback_tokens, self.budget_s = t0_tokens, fallback_tokens, budget_s
        self.calls, self.budget_skips, self._start, self._last = [], 0, None, None
        self.t0_rejected, self.truncated, self.rejected = "", [], 0

    def generate(self, *args, **kw):
        temp = float(kw.get("sampling_temperature", 0.0) or 0.0)
        now = self._clock()
        if (temp > 0 and self.budget_s is not None and self._start is not None and self._last is not None
                and now - self._start > self.budget_s):
            self.budget_skips += 1
            return self._last
        if self._start is None:
            self._start = now
        prompts = args[1] if len(args) > 1 else kw.get("prompts", [[]])
        limit = self.fallback_tokens if temp > 0 else self.t0_tokens
        plen = len(prompts[0])
        if limit is not None:
            kw["max_length"] = min(kw.get("max_length", 448), max_length_for(limit, plen))
        out = self._inner.generate(*args, **kw)
        n = len(out[0].sequences_ids[0]) if out and out[0].sequences_ids else 0
        cap = real_token_limit(kw.get("max_length", 448), plen)
        self.calls.append((self._clock() - now, temp, n, cap))
        truncated = bool(out) and n >= cap
        self.truncated.append(truncated)
        why = ""
        if out and truncated and (self.reject_truncated_all or (temp == 0 and self.reject_truncated_t0)):
            why = "truncated"
        elif out and temp == 0 and self.reject_loop_t0 and self.decode_text is not None and has_loop_tail(
                self.decode_text(out[0].sequences_ids[0])):
            why = "loop"
        if why:
            if temp == 0:
                self.t0_rejected = why
            self.rejected += 1
            out = [_mark_failed(out[0], offset=self.REJECT_OFFSET if self.reject_truncated_all else None)] \
                + list(out[1:])
        self._last = out
        return out

    @property
    def all_truncated(self) -> bool:
        """Every real attempt of this segment stopped at its token limit."""
        return bool(self.truncated) and all(self.truncated)


class _Rejected:
    """A real CTranslate2 result marked as failed: same tokens, lowered score (see DecodeLimiter)."""

    def __init__(self, result, scores) -> None:
        self.sequences_ids = result.sequences_ids
        self.no_speech_prob = result.no_speech_prob
        self.scores = scores
        self.rejected = True


def _mark_failed(result, offset: float | None = None) -> _Rejected:
    """Same tokens; the score makes faster-whisper's average log-prob fail its -1 threshold so the
    next temperature runs. ``offset`` None: score -1e9 (C3, never chosen over a real retry);
    a number: average log-prob lowered by ``offset`` (C4), which keeps the order between marked
    attempts (faster-whisper's "all failed" choice = best real attempt) and can be undone."""
    n = len(result.sequences_ids[0]) if result.sequences_ids else 0
    scores = list(getattr(result, "scores", None) or [0.0])
    if offset is None or n == 0:
        return _Rejected(result, [-1e9 for _ in scores])
    # faster-whisper (length_penalty 1): avg = score * n / (n + 1)
    return _Rejected(result, [s - offset * (n + 1) / n for s in scores])


def max_length_for(tokens: int, prompt_len: int = 3) -> int:
    """``max_length`` that lets CTranslate2's Whisper generate ``tokens`` tokens (measured rule)."""
    tokens = min(tokens, MAX_NEW_TOKENS)
    return min(448, 2 * tokens + 1 if prompt_len <= 4 else prompt_len + tokens - 1)


def real_token_limit(max_length: int, prompt_len: int = 3) -> int:
    """Tokens CTranslate2's Whisper really generates at most for ``max_length`` (measured: ``//2``
    with the plain 3-token prompt, ``max_length - prompt + 1`` with an initial-prompt context)."""
    real = max_length // 2 if prompt_len <= 4 else max_length - prompt_len + 1
    return min(real, MAX_NEW_TOKENS)


_DOT_RUN = re.compile(r"\.{3,}")


def trim_truncated_tail(text: str, n: int = 4) -> str:
    """Text of an attempt cut by its token limit: drop from the second copy of a repeated
    ``n``-word group on (a loop), then a trailing dot run / stray "a" (``strip_cap_tail``)."""
    spans = [(m.start(), m.group(0).lower()) for m in re.finditer(r"\w+", text)]
    words = [w for _, w in spans]
    first: dict[tuple[str, ...], int] = {}
    for i in range(len(words) - n + 1):
        j = first.setdefault(tuple(words[i:i + n]), i)
        if i - j >= n:
            text = text[:spans[i][0]].rstrip()
            break
    return strip_cap_tail(text) if text else text


def has_loop_tail(text: str, n: int = 4) -> bool:
    """A run of >= 3 dots, or a group of ``n`` words occurring twice without overlap (a decoding
    loop, also when the second copy is cut off right after those ``n`` words)."""
    if _DOT_RUN.search(text):
        return True
    words = re.findall(r"\w+", text.lower())
    first: dict[tuple[str, ...], int] = {}
    for i in range(len(words) - n + 1):
        gram = tuple(words[i:i + n])
        j = first.setdefault(gram, i)
        if i - j >= n:
            return True
    return False


def decode_label(per_s: float | None, base: int, temps: tuple[float, ...] | None, *,
                 fallback_per_s: float | None = None, first_min: int | None = None,
                 budget_s: float | None = None, tail: bool = False, reject: str = "") -> str:
    """``base`` (faster-whisper defaults), else the parts in use joined by ``,``: ``cap15+32``
    (every attempt), ``t0/0.2/0.4``, ``fb15+32`` (fallback attempts only), ``t0min100``,
    ``budget4s``, ``tail``."""
    parts = []
    if per_s:
        parts.append(f"cap{per_s:g}+{base}")
    if temps:
        parts.append("t" + "/".join(f"{t:g}" for t in temps))
    if fallback_per_s:
        parts.append(f"fb{fallback_per_s:g}+{base}")
    if first_min:
        parts.append(f"t0min{first_min}")
    if budget_s:
        parts.append(f"budget{budget_s:g}s")
    if tail:
        parts.append("tail")
    if reject:
        parts.append("reject:" + reject.lstrip("+"))
    return ",".join(parts) or "base"


# WhisperASR's decoding options; Settings holds them as "asr_" + name (config.ANTI_STALL_FIELDS).
DECODING_OPTIONS = ("max_tokens_per_s", "max_tokens_base", "temperatures", "fallback_max_tokens_per_s",
                    "first_min_tokens", "decode_budget_s", "cap_tail_strip", "reject_truncated_t0",
                    "reject_loop_t0", "reject_truncated_all")


def decoding_from_settings(settings) -> dict:
    """``WhisperASR`` decoding options from ``Settings`` (the ``asr_*`` fields): used when a recognizer
    is built and again at every session start (``WhisperASR.set_decoding``)."""
    return {o: getattr(settings, "asr_" + o) for o in DECODING_OPTIONS}


@dataclass(frozen=True)
class Decoding:
    """One immutable set of decoding options (bounded decoding and anti-stall; None/False = off).

    ``WhisperASR`` swaps it as a whole (``set_decoding``); a ``transcribe`` call reads it once at
    its start, so a change made meanwhile applies from the next call on, never halfway."""

    max_tokens_per_s: float | None = None  # real-token cap of every attempt per second of audio (+ base)
    max_tokens_base: int = 32
    temperatures: tuple[float, ...] | None = None  # None = faster-whisper's 0.0..1.0 step 0.2
    fallback_max_tokens_per_s: float | None = None  # cap of the fallback attempts only (C)
    first_min_tokens: int | None = None  # temperature-0 limit at least this (C+)
    decode_budget_s: float | None = None  # no more retries after this per segment (C2)
    cap_tail_strip: bool = False  # strip a junk tail when a capped attempt reached its limit (B)
    reject_truncated_t0: bool = False  # C3a
    reject_loop_t0: bool = False  # C3b / C4b
    reject_truncated_all: bool = False  # C4

    def __post_init__(self) -> None:
        object.__setattr__(self, "temperatures", tuple(self.temperatures) if self.temperatures else None)

    @property
    def uses_limiter(self) -> bool:
        return bool(self.max_tokens_per_s or self.fallback_max_tokens_per_s or self.first_min_tokens
                    or self.decode_budget_s or self.cap_tail_strip or self.reject_truncated_t0
                    or self.reject_loop_t0 or self.reject_truncated_all)

    @property
    def label(self) -> str:
        """``decode_label`` of these options (``base`` = faster-whisper defaults)."""
        return decode_label(self.max_tokens_per_s, self.max_tokens_base, self.temperatures,
                            fallback_per_s=self.fallback_max_tokens_per_s, first_min=self.first_min_tokens,
                            budget_s=self.decode_budget_s, tail=self.cap_tail_strip,
                            reject=("trunc" if self.reject_truncated_all else "t0trunc" if self.reject_truncated_t0
                                    else "") + ("+loop" if self.reject_loop_t0 else ""))

    def _cap(self, audio_s: float, per_s: float | None) -> int | None:
        return min(MAX_NEW_TOKENS, math.ceil(audio_s * per_s) + self.max_tokens_base) if per_s else None

    def attempt_limits(self, audio_s: float) -> tuple[int | None, int | None]:
        """(temperature-0 limit, fallback limit) in **real** tokens for ``audio_s`` of audio (None = none).

        ``max_tokens_per_s`` caps every attempt; ``fallback_max_tokens_per_s`` the retries only;
        ``first_min_tokens`` gives temperature 0 at least that many."""
        fb = self._cap(audio_s, self.fallback_max_tokens_per_s or self.max_tokens_per_s)
        t0 = self._cap(audio_s, self.max_tokens_per_s)
        if self.first_min_tokens:
            per_s = self.fallback_max_tokens_per_s or self.max_tokens_per_s or 0
            t0 = min(MAX_NEW_TOKENS, max(self.first_min_tokens, self._cap(audio_s, per_s) or 0))
        return t0, fb


def anti_stall_label(decoding: Decoding, limiter_attached: bool) -> str:
    """"off", "c4a", "c4b" or "custom" (latency log): what really decodes. A preset name only while
    its ``DecodeLimiter`` is attached; without one the decoding is faster-whisper's own ("off")."""
    from .config import Settings, anti_stall_preset

    name = anti_stall_preset(Settings(**{"asr_" + o: getattr(decoding, o) for o in DECODING_OPTIONS}))
    if name != "off" and decoding.uses_limiter and not limiter_attached:
        return "off" if decoding.temperatures is None else "custom"
    return name


# ------------------------------------------------------------------ name hints (plan-en-asr-hotwords.md)
# The source terms of the session's glossary given to Whisper as decoder context, for English
# sources: "hotwords" = the bare term list through faster-whisper's ``hotwords`` (every 30 s window),
# "prompt" = one sentence using the terms through ``initial_prompt`` (the first window). For a
# segment under 30 s both put ``<|startofprev|>`` + the text's tokens before the transcript.
HINT_MODES = ("off", "hotwords", "prompt")
# --asr-hints: the hint modes, and "verify" = no hint, then a second pass with one only when the text
# holds a phrase near a glossary term, kept only when it passes a check (name_verify.py, plan §16).
# The second pass's hint holds the near terms only ("verify", the en->vi default since 2026-12-09) or
# every term ("verify_all", to try): mode -> name_verify scope.
VERIFY = "verify"
VERIFY_ALL = "verify_all"
VERIFY_MODES = {VERIFY: "near", VERIFY_ALL: "all"}
ASR_HINT_CHOICES = (*HINT_MODES, *VERIFY_MODES)
HINT_MAX_TOKENS = 120  # longest hint; the terms after that are left out (one INFO line says so)
# A prompt raises CTranslate2's real-token limit of one attempt from 224 (448 // 2) to
# 448 - prompt + 1 (``real_token_limit``): a decoding looping on noise could then run about twice as
# long. With a name hint every attempt keeps the limit it has without one (plan §13.2).
HINT_TOKEN_CAP = MAX_NEW_TOKENS
_ORG_WORDS = frozenset({"university", "school", "college", "institute", "faculty", "department", "academy",
                        "center", "centre", "laboratory", "lab", "company", "corporation", "hospital",
                        "ministry", "national", "technology", "science", "group", "association"})


def _is_person(term: str) -> bool:
    """A name of a person for the ``prompt`` template: 2-4 capitalised words ("Tran Hai Anh"), none of
    them an organisation word; abbreviations ("HUST") and names with "of" are not."""
    words = term.split()
    return 2 <= len(words) <= 4 and not any(w.casefold() in _ORG_WORDS for w in words) and all(
        w.isalpha() and w[:1].isupper() and w[1:].islower() for w in words)


def _and_join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def hint_text(terms, mode: str) -> str | None:
    """The hint of ``mode`` for ``terms`` (None for ``off`` or no term): ``hotwords`` = "A, B, C";
    ``prompt`` = "A talk by <person> with <persons> about <the other terms>."."""
    if mode not in HINT_MODES:
        raise ValueError(f"unknown ASR hint mode {mode!r} (expected one of {', '.join(HINT_MODES)})")
    terms = [" ".join(t.split()) for t in terms if t and t.strip()]
    if mode == "off" or not terms:
        return None
    if mode == "hotwords":
        return ", ".join(terms)
    people = [t for t in terms if _is_person(t)]
    rest = [t for t in terms if not _is_person(t)]
    text = "A talk"
    if people:
        text += f" by {people[0]}" + (f" with {_and_join(people[1:])}" if len(people) > 1 else "")
    if rest:
        text += f" about {_and_join(rest)}"
    return text + "."


def fit_hint(terms, mode: str, count_tokens, limit: int = HINT_MAX_TOKENS) -> tuple[str | None, int]:
    """(hint text, number of terms in it): the first terms, as many as fit in ``limit`` tokens
    (``count_tokens(text)``); the order is the glossary's (shipped file first, then the user's)."""
    terms = list(terms)
    lo, hi = 0, len(terms)  # the longest prefix that fits (the length grows with every term)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if count_tokens(hint_text(terms[:mid], mode)) <= limit:
            lo = mid
        else:
            hi = mid - 1
    return hint_text(terms[:lo], mode), lo


@dataclass(frozen=True)
class Prompting:
    """What primes the decoder, swapped as a whole like ``Decoding`` (``WhisperASR.set_hints``)."""

    hotwords: str | None = None  # faster-whisper ``hotwords``
    initial_prompt: str | None = None  # faster-whisper ``initial_prompt`` (a name hint or --asr-prompt)
    token_cap: int | None = None  # real-token limit of every attempt (HINT_TOKEN_CAP with a name hint)


class Recognizer(Protocol):
    def load(self) -> None: ...

    def transcribe(self, audio: np.ndarray, sample_rate: int) -> str: ...


class WhisperASR:
    """faster-whisper recognizer. The decoding options (bounded decoding, anti-stall) live in one
    immutable ``Decoding`` that ``set_decoding`` can swap on a model that is already loaded: the
    orchestrator does so at every session start, so a cached model always decodes with the current
    settings (plan-gui-anti-stall.md). A ``transcribe`` call that is running keeps the options and
    the ``DecodeLimiter`` it started with (its own view of the model)."""

    def __init__(
        self,
        model_size: str = "medium",
        *,
        language: str = "vi",
        device: str = "cpu",
        compute_type: str = "int8",
        beam_size: int = 5,
        initial_prompt: str | None = None,
        segment_filter: SegmentFilter | None = None,
        max_tokens_per_s: float | None = None,
        max_tokens_base: int = 32,
        temperatures: tuple[float, ...] | None = None,
        fallback_max_tokens_per_s: float | None = None,
        first_min_tokens: int | None = None,
        decode_budget_s: float | None = None,
        cap_tail_strip: bool = False,
        reject_truncated_t0: bool = False,
        reject_loop_t0: bool = False,
        reject_truncated_all: bool = False,
        cpu_threads: int = 0,
    ) -> None:
        self.model_size = model_size
        self.language = language
        self.device = device
        self.compute_type = compute_type
        if cpu_threads < 0:
            raise ValueError(f"cpu_threads must be >= 0, got {cpu_threads}")
        self.cpu_threads = cpu_threads  # 0 = CTranslate2's default (see ct2_default_threads)
        self._threads_used: int | None = None  # set by load()
        self.beam_size = beam_size
        # decoder context (hotwords, initial prompt, token cap): set per session by set_hints
        self._prompting = Prompting(initial_prompt=initial_prompt or None)
        self.segment_filter = segment_filter  # None: keep every segment (previous behaviour)
        # Bounded decoding and anti-stall (None/False = faster-whisper's own decoding); readable and
        # settable one by one as attributes too (see the properties below the class).
        self._decoding = Decoding(
            max_tokens_per_s=max_tokens_per_s, max_tokens_base=max_tokens_base, temperatures=temperatures,
            fallback_max_tokens_per_s=fallback_max_tokens_per_s, first_min_tokens=first_min_tokens,
            decode_budget_s=decode_budget_s, cap_tail_strip=cap_tail_strip, reject_truncated_t0=reject_truncated_t0,
            reject_loop_t0=reject_loop_t0, reject_truncated_all=reject_truncated_all)
        self.last_all_truncated = False  # C4: every attempt of the last call stopped at its limit
        self.last_hit_limit = False  # the last real attempt of the last call reached its token limit
        self.dropped: list[tuple[str, str]] = []  # (reason, text) of the last call; "repetition": shortened, kept
        self.last_temperature = 0.0  # highest decoding temperature of the last call (> 0: fallback used)
        self.last_anti_stall = ""  # anti_stall_label of the last call: what really decoded it
        self._model = None
        self._raw = None  # the model's own CTranslate2 object (no DecodeLimiter around it)
        self._tokenizer = None
        self._lock = threading.Lock()  # load()
        # (_decoding, _model.model) change together under this lock; never held while decoding, so
        # set_decoding never waits for a running transcribe call.
        self._state_lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._model is not None

    @property
    def threads(self) -> int:
        """CPU threads the model decodes with: ``cpu_threads``, or what CTranslate2 chooses for 0
        (fixed when the model is loaded). Read at session start for the latency log."""
        if self._threads_used is not None:
            return self._threads_used
        return self.cpu_threads or ct2_default_threads()

    def load(self) -> None:
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                # cpu_threads only when set: with 0 the call is exactly the one before perf/m6.
                threads = {"cpu_threads": self.cpu_threads} if self.cpu_threads else {}
                model = WhisperModel(
                    resolve_model(self.model_size), device=self.device, compute_type=self.compute_type, **threads
                )
                self._threads_used = self.cpu_threads or ct2_default_threads()
                with self._state_lock:
                    self._raw = model.model
                    self._tokenizer = getattr(model, "hf_tokenizer", None)
                    model.model = self._attachment(self._decoding)
                    self._model = model

    def _base_model(self):
        """The CTranslate2 object without a limiter (also for a ``_model`` set from outside, in tests)."""
        if self._raw is None and self._model is not None:
            m = getattr(self._model, "model", None)
            self._raw = m._inner if isinstance(m, DecodeLimiter) else m
        return self._raw

    def _attachment(self, decoding: Decoding):
        """What ``WhisperModel.model`` must be for ``decoding``: a **new** ``DecodeLimiter`` around the
        CTranslate2 model, or the CTranslate2 model itself. A limiter in use is never changed."""
        raw = self._base_model()
        if not decoding.uses_limiter:
            return raw
        lim = DecodeLimiter(raw)
        lim.reject_truncated_t0, lim.reject_loop_t0 = decoding.reject_truncated_t0, decoding.reject_loop_t0
        lim.reject_truncated_all = decoding.reject_truncated_all
        tok = self._tokenizer
        if tok is not None:
            eot = tok.token_to_id("<|endoftext|>") or 50257
            lim.decode_text = lambda ids, _t=tok, _e=eot: _t.decode([i for i in ids if i < _e])
        return lim

    def set_decoding(self, **options) -> bool:
        """Change decoding options (``DECODING_OPTIONS``) on a loaded or not yet loaded model; False
        when nothing changed (the attached limiter is then kept as it is).

        The new options and a new limiter (or none) replace the old ones in one step. A ``transcribe``
        call that is running keeps what it started with, to its last attempt; the next call uses the
        new ones. Never waits for a running call."""
        unknown = sorted(set(options) - set(DECODING_OPTIONS))
        if unknown:
            raise TypeError(f"unknown decoding option(s): {', '.join(unknown)}")
        with self._state_lock:
            new = replace(self._decoding, **options)
            if new == self._decoding:
                return False
            if self._model is not None:
                self._model.model = self._attachment(new)
            self._decoding = new
        return True

    def set_language(self, language: str, segment_filter: SegmentFilter | None) -> None:
        """The session's source language and segment filter (its lists follow the language) on a
        model that may already be loaded: the orchestrator calls it at every session start, as it
        calls ``set_decoding``, so a cached model never keeps the language of an earlier session."""
        with self._state_lock:
            self.language = language
            self.segment_filter = segment_filter

    def set_hints(self, hotwords: str | None = None, initial_prompt: str | None = None,
                  token_cap: int | None = None) -> None:
        """The decoder context of the next calls (all three replaced): ``hotwords`` and
        ``initial_prompt`` as faster-whisper takes them, ``token_cap`` = real-token limit of every
        attempt (None = none; with the anti-stall limits the lower one applies). The orchestrator calls
        it at every session start, so a cached model never keeps the hint of an earlier session. A
        ``transcribe`` call that is running keeps the context it started with."""
        with self._state_lock:
            self._prompting = Prompting(hotwords or None, initial_prompt or None, token_cap)

    @property
    def prompting(self) -> Prompting:
        """The decoder context the next ``transcribe`` call uses."""
        return self._prompting

    @property
    def initial_prompt(self) -> str | None:
        return self._prompting.initial_prompt

    @initial_prompt.setter
    def initial_prompt(self, value: str | None) -> None:
        with self._state_lock:
            self._prompting = replace(self._prompting, initial_prompt=value or None)

    @property
    def hotwords(self) -> str | None:
        return self._prompting.hotwords

    def count_tokens(self, text: str | None) -> int:
        """Tokens ``text`` takes in the decoder context (as faster-whisper encodes a hint: with a leading
        space). Before the model is loaded (or without its tokenizer): an estimate of 1 per 3 characters."""
        if not text:
            return 0
        tok = self._tokenizer
        if tok is None:
            return -(-len(text) // 3)
        return len(tok.encode(" " + text.strip(), add_special_tokens=False).ids)

    @property
    def decoding(self) -> Decoding:
        """The options the next ``transcribe`` call uses."""
        return self._decoding

    @property
    def uses_limiter(self) -> bool:
        return self._decoding.uses_limiter

    @property
    def limiter(self) -> "DecodeLimiter | None":
        """The limiter attached for the next calls (None: faster-whisper decodes on its own)."""
        m = getattr(self._model, "model", None) if self._model is not None else None
        return m if isinstance(m, DecodeLimiter) else None

    @property
    def anti_stall(self) -> str:
        """"off", "c4a", "c4b" or "custom": the anti-stall the loaded model really runs now (a preset
        name only while its limiter is attached). Read at session start for the latency log."""
        with self._state_lock:
            decoding = self._decoding
            attached = self._model is not None and isinstance(getattr(self._model, "model", None), DecodeLimiter)
        return anti_stall_label(decoding, attached)

    def attempt_limits(self, audio_s: float, decoding: Decoding | None = None) -> tuple[int | None, int | None]:
        """(temperature-0 limit, fallback limit) in **real** tokens for ``audio_s`` of audio (None = none),
        for ``decoding`` (default: the current options). See ``Decoding.attempt_limits``."""
        return (decoding if decoding is not None else self._decoding).attempt_limits(audio_s)

    @property
    def decode(self) -> str:
        """Label of the decoding options in use (``base`` = faster-whisper defaults)."""
        return self._decoding.label

    def max_new_tokens(self, audio_s: float) -> int | None:
        """Real-token cap of every attempt for ``audio_s`` seconds of audio (None = no cap).
        Applied through ``DecodeLimiter`` (real tokens), not faster-whisper's ``max_new_tokens``,
        which CTranslate2 turns into about half as many tokens (plan-asr-anti-stall.md, C4)."""
        return self._decoding._cap(audio_s, self._decoding.max_tokens_per_s)

    def decode_options(self, audio_s: float, decoding: Decoding | None = None) -> dict:
        """Extra ``WhisperModel.transcribe`` options; empty when bounded decoding is off."""
        d = decoding if decoding is not None else self._decoding
        return {"temperature": list(d.temperatures)} if d.temperatures else {}

    def transcribe_segments(self, audio: np.ndarray, sample_rate: int, prompting: Prompting | None = None) -> list:
        """Raw faster-whisper segments (text, no_speech_prob, avg_logprob, compression_ratio, …).
        ``prompting``: this call's decoder context instead of the session's (the name check's pass 2)."""
        if sample_rate != 16000:
            raise ValueError("WhisperASR expects 16 kHz audio")
        self.load()
        with self._state_lock:
            decoding = self._decoding
            prompting = self._prompting if prompting is None else prompting
            # This call's own view of the model: faster-whisper reads ``.model`` again for every
            # attempt, so a limiter swapped by set_decoding meanwhile must not reach this call. The
            # copy is shallow (the weights are shared); WhisperModel keeps no state of its own per call.
            model = copy.copy(self._model)
        lim = model.model if isinstance(getattr(model, "model", None), DecodeLimiter) else None
        attached = lim is not None  # the anti-stall limiter (the latency log's anti-stall column)
        cap = prompting.token_cap
        if cap is not None and lim is None and getattr(model, "model", None) is not None:
            lim = DecodeLimiter(model.model)  # this call only, on its own copy: bounds the length, nothing else
            model.model = lim
        pcm = audio.astype(np.float32) / 32768.0 if audio.dtype == np.int16 else audio.astype(np.float32)
        audio_s = pcm.size / sample_rate
        if lim is not None:
            t0, fb = self.attempt_limits(audio_s, decoding)
            if cap is not None:
                t0, fb = (cap if x is None else min(x, cap) for x in (t0, fb))
            lim.begin(t0, fb, decoding.decode_budget_s)
        hint = {"hotwords": prompting.hotwords} if prompting.hotwords else {}  # absent when off (as before)
        segments, _info = model.transcribe(
            pcm,
            language=self.language,
            beam_size=self.beam_size,
            vad_filter=False,  # M3 already segmented
            condition_on_previous_text=False,
            initial_prompt=prompting.initial_prompt,
            **hint,
            **self.decode_options(audio_s, decoding),
        )
        segments = list(segments)
        # Everything below reads this call's own ``lim`` and ``decoding``, never ``self.limiter``:
        # a limiter removed or replaced meanwhile changes nothing here.
        self.last_temperature = max((getattr(x, "temperature", 0.0) or 0.0 for x in segments), default=0.0)
        self.last_hit_limit = bool(lim is not None and lim.calls and lim.calls[-1][2] >= lim.calls[-1][3])
        self.last_all_truncated = bool(lim is not None and decoding.reject_truncated_all and lim.all_truncated)
        self.last_anti_stall = anti_stall_label(decoding, attached)
        if self.last_all_truncated:
            # C4, every attempt stopped at its limit: faster-whisper chose the best of them (marking
            # keeps their order). Undo the marking so the ASR filter judges the real log-prob, and
            # cut the truncated tail (a repeated part, a dot run, stray "a").
            for seg in segments:
                try:
                    seg.avg_logprob = seg.avg_logprob + DecodeLimiter.REJECT_OFFSET
                    seg.text = trim_truncated_tail(seg.text)
                except AttributeError:
                    pass
        if decoding.cap_tail_strip and self.last_hit_limit:
            for seg in segments:  # B: only when the attempt really reached its limit
                try:
                    seg.text = strip_cap_tail(seg.text)
                except AttributeError:  # immutable segment tuple
                    pass
        return segments

    def transcribe(self, audio: np.ndarray, sample_rate: int, prompting: Prompting | None = None) -> str:
        """The kept text of ``audio`` (the ASR filter applied; ``dropped`` = what it removed and why).
        ``prompting``: this call's decoder context instead of the session's (the name check's pass 2)."""
        kept, self.dropped = [], []
        segs = (self.transcribe_segments(audio, sample_rate) if prompting is None
                else self.transcribe_segments(audio, sample_rate, prompting=prompting))
        for seg in segs:
            why = self.segment_filter.reason(seg) if self.segment_filter is not None else None
            text = seg.text.strip()
            if why is None:
                if self.segment_filter is not None:
                    clean, changed = self.segment_filter.cleaned(text)
                    self.dropped += [(why_c, text) for why_c in changed]
                    text = clean
                if text:
                    kept.append(text)
            else:
                self.dropped.append((why, text))
        return " ".join(kept).strip()


def _decoding_option(name: str) -> property:
    def get(self):
        return getattr(self._decoding, name)

    def set_(self, value):
        self.set_decoding(**{name: value})

    return property(get, set_, doc=f"Decoding option ``{name}`` (setting it is ``set_decoding({name}=…)``).")


for _name in DECODING_OPTIONS:  # wa.max_tokens_per_s, wa.reject_loop_t0, … read and set like plain attributes
    setattr(WhisperASR, _name, _decoding_option(_name))
del _name
