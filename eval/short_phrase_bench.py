"""Short phrases people really say ("Thank you.", "Okay.") must survive the ghost-sentence filter.

The "must keep" set of plan-pair-en-vi.md §2.3: ``--phrases`` x ``--voices`` (Edge TTS, synthesised
once into ``--cache-dir``, then offline), each phrase alone in a clip built like the ASR bench's
(warm-up, lead, tail; DEMAND noise at ``--snrs``), through the app's front end: Silero VAD +
Segmenter + Whisper (``--model``, ``--language``). Every Whisper segment that overlaps the phrase is
checked against two filters:

* ``nolist``: the confidence thresholds only (no ghost-sentence list);
* ``list``: the language's list (``hallucinations_<lang>.txt``: text-only phrases and the
  conditional ``no_speech>=`` entries), as a session of that source language.

A phrase is **lost** under a filter when no segment that keeps text after the filter holds a word
of the phrase (normalised). Synthesised speech, not a meeting: ``docs/manual_test.md`` scenario (i)
checks the same phrases with a real voice. ``--skip-noise`` leaves out noise files that hold real
speech (DEMAND ``OMEETING``: people talking English in a meeting room), which would otherwise be
counted as the phrase.

One CSV row per (voice, phrase, SNR): what Whisper wrote, each segment's ``no_speech_prob``
(``seg_no_speech``, aligned with ``text``), the highest one of the phrase's own segments, and lost
or kept under each filter (with the reason). The summary prints the highest ``no_speech_prob`` of a
phrase segment overall and, per conditional entry, of the must-keep segments with that text: a
threshold must be above them.

    uv run --group eval python eval/short_phrase_bench.py --noise-dir ~/data/demand_ch01 \\
        --cache-dir ~/data/short_phrases_en --model small --out results/short_phrases_en.csv

``--hint-modes off,hotwords,prompt`` (plan-en-asr-hotwords.md) runs every clip once per name hint of
the pair's glossary, as a session would set it: column ``hint``, and ``hint_words`` = name words of
the hint terms in what Whisper wrote (a short phrase turned into a name).
"""

from __future__ import annotations

import argparse
import csv
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import asr_bench as ab  # noqa: E402
import denoise_bench as db  # noqa: E402

PHRASES = ["Thank you.", "Okay.", "Yes.", "No.", "Bye.", "Sorry?", "Really?", "Good morning."]
VOICES = ["en-US-AriaNeural", "en-US-GuyNeural"]
COLUMNS = ["voice", "phrase", "snr_db", "text", "max_no_speech_prob", "segments", "lost_nolist", "lost_list",
           "list_reason", "seg_no_speech", "phrase_no_speech", "hint", "hint_words"]


def cache_name(voice: str, phrase: str) -> str:
    slug = "".join(c if c.isalnum() else "_" for c in phrase.lower()).strip("_")
    return f"{voice}__{slug}.wav"


def synthesize(cache: Path, voice: str, phrase: str) -> np.ndarray:
    """16 kHz int16 speech of ``phrase``, from the cache or Edge TTS (network) the first time."""
    path = cache / cache_name(voice, phrase)
    if not path.is_file():
        from audio_translator.tts import EdgeTTS

        pcm, _rate = EdgeTTS(voice, sample_rate=db.RATE).synthesize(phrase)
        x = np.clip(np.rint(pcm * 32767.0), -32768, 32767).astype(np.int16)
        cache.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(db.RATE)
            w.writeframes(x.tobytes())
    return db.read_wav(path)


def load_noises(root: Path, max_files: int, seed: int, skip: list[str]) -> list[np.ndarray]:
    """``denoise_bench.load_noises`` without the files whose name holds one of ``skip``."""
    files = [f for f in sorted(root.rglob("*.wav")) if not any(x in f.name for x in skip)]
    if not files:
        raise FileNotFoundError(f"no .wav noise files under {root}")
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(files), size=min(max_files, len(files)), replace=False)
    return [db.read_wav(files[i]) for i in sorted(pick)]


class Recorder:
    """Stands in for the recognizer in ``run_pipeline``: keeps the raw Whisper segments per call."""

    def __init__(self, asr) -> None:
        self.asr, self.calls = asr, []

    def transcribe(self, audio, rate):
        segs = self.asr.transcribe_segments(audio, rate)
        self.calls.append(segs)
        return " ".join(s.text.strip() for s in segs)


def phrase_words(phrase: str) -> set[str]:
    from audio_translator.asr import normalize_text

    return set(normalize_text(phrase).split())


def is_phrase_segment(text: str, phrase: str) -> bool:
    from audio_translator.asr import normalize_text

    return bool(set(normalize_text(text).split()) & phrase_words(phrase))


def judge(raw_calls: list[list], filt, phrase: str) -> tuple[bool, str]:
    """(lost, reasons) of the phrase under ``filt``: lost when no kept segment holds a word of it."""
    kept, reasons = [], []
    for segs in raw_calls:
        for s in segs:
            r = filt.reason(s)
            if r is None and filt.clean(s.text).strip() and is_phrase_segment(filt.clean(s.text), phrase):
                kept.append(s.text)
            elif r is not None:
                reasons.append(r)
    return not kept, ";".join(reasons)


def run(asr, make_vad, noises, phrases, voices, snrs, cache: Path, filters: dict, seed: int, emit,
        hints: tuple[str, ...] = (), language: str = "en") -> list[dict]:
    """Every clip once per hint mode of ``hints`` (none: no hint set, as before). The name check
    (``verify``) is not measured here: a short phrase holds no name (names_bench / asr_bench do)."""
    if any(h in ab.VERIFY_BENCH_MODES for h in hints):
        raise ValueError("the name check (verify) is measured by names_bench.py and asr_bench.py")
    rows = []
    terms = ab.hint_glossary(language).terms() if hints else None
    words = ab.hint_words(terms) if terms else frozenset()
    for hint in hints or (None,):
        if hint is not None:
            ab.apply_hint(asr, hint, terms)
        rows += _run_once(asr, make_vad, noises, phrases, voices, snrs, cache, filters, seed, emit,
                          {} if hint is None else {"hint": hint}, words)
    return rows


def _run_once(asr, make_vad, noises, phrases, voices, snrs, cache, filters, seed, emit, extra, words) -> list[dict]:
    rows = []
    for voice in voices:
        for k, phrase in enumerate(phrases):
            speech = synthesize(cache, voice, phrase)
            for snr in snrs:
                rng = np.random.default_rng(seed + k)
                clip = db.build_clip(speech, noises[k % len(noises)] if noises else np.zeros(1), snr, rng)
                rec = Recorder(asr)
                ab.seed_decoder(seed + k)
                r = db.run_pipeline(clip.noisy, None, make_vad(), rec)
                mine = [c for (a, b, _t), c in zip(r.segments, rec.calls) if db.overlaps((a, b), clip.speech_s)]
                segs = [s for c in mine for s in c]
                lost_n, _ = judge(mine, filters["nolist"], phrase)
                lost_l, why = judge(mine, filters["list"], phrase)
                own = [s.no_speech_prob for s in segs if is_phrase_segment(s.text, phrase)]
                row = {"voice": voice, "phrase": phrase, "snr_db": "clean" if snr is None else f"{snr:g}",
                       "text": " | ".join(s.text.strip() for s in segs),
                       "max_no_speech_prob": f"{max((s.no_speech_prob for s in segs), default=0.0):.3f}",
                       "segments": len(segs), "lost_nolist": int(lost_n), "lost_list": int(lost_l),
                       "list_reason": why, "seg_no_speech": " | ".join(f"{s.no_speech_prob:.3f}" for s in segs),
                       "phrase_no_speech": f"{max(own):.3f}" if own else "", **extra}
                if extra:
                    row["hint_words"] = ";".join(sorted(ab._words(row["text"]) & words))
                emit(row)
                rows.append(row)
    return rows


def summary(rows: list[dict], rules: tuple) -> str:
    hints = list(dict.fromkeys(r.get("hint", "") for r in rows))
    if hints != [""]:
        return "\n".join(f"hint {h}: " + _summary([r for r in rows if r.get("hint", "") == h], rules)
                         + f"\n  clips with a name word of the hint: "
                           f"{sum(bool(r.get('hint_words')) for r in rows if r.get('hint', '') == h)}"
                         for h in hints)
    return _summary(rows, rules)


def _summary(rows: list[dict], rules: tuple) -> str:
    from audio_translator.asr import normalize_text

    lines = [f"{len(rows)} phrase clips: lost with the thresholds only {sum(int(r['lost_nolist']) for r in rows)}, "
             f"with the list {sum(int(r['lost_list']) for r in rows)}"]
    for r in rows:
        if int(r["lost_list"]) and not int(r["lost_nolist"]):
            lines.append(f"  LOST BY THE LIST: {r['voice']} {r['phrase']!r} {r['snr_db']}: {r['text']!r} ({r['list_reason']})")
    own = [float(r["phrase_no_speech"]) for r in rows if r.get("phrase_no_speech")]
    lines.append(f"  phrase segments: {len(own)}, highest no_speech_prob {max(own, default=0.0):.3f}")
    for phrase, th in rules:
        hits = [float(nsp) for r in rows
                for t, nsp in zip(r["text"].split(" | "), r["seg_no_speech"].split(" | "))
                if nsp and normalize_text(t) == phrase]
        lines.append(f"  rule {phrase!r} no_speech>={th:g}: {len(hits)} must-keep segment(s) say it, highest "
                     f"no_speech_prob {max(hits, default=0.0):.3f}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--noise-dir", type=Path, required=True, help="noise .wav files (e.g. DEMAND ch01)")
    p.add_argument("--noise-files", type=int, default=20)
    p.add_argument("--skip-noise", default="OMEETING",
                   help="comma-separated parts of noise file names to leave out (real speech in them)")
    p.add_argument("--cache-dir", type=Path, required=True, help="synthesised phrases (written once)")
    p.add_argument("--model", default="small")
    p.add_argument("--language", default="en")
    p.add_argument("--phrases", default="|".join(PHRASES), help="phrases separated by |")
    p.add_argument("--voices", default=",".join(VOICES))
    p.add_argument("--snrs", type=ab._snrs, default=[None, 10.0, 5.0])
    p.add_argument("--hallucinations", type=Path, default=None,
                   help="ghost-sentence list to test (default: the language's)")
    p.add_argument("--silero-threshold", type=float, default=0.5)
    p.add_argument("--asr-threads", type=int, default=0)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--hint-modes", default=None,
                   help="name hints of the pair's glossary, comma-separated subset of off,hotwords,prompt")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)

    from audio_translator.asr import SegmentFilter, WhisperASR, parse_blacklist
    from audio_translator.languages import pair_profile
    from audio_translator.segmenter import silero_vad

    target = "vi" if args.language != "vi" else "en"
    ghosts = args.hallucinations or pair_profile(args.language, target).hallucinations
    phrases_a, rules = parse_blacklist(ghosts) if ghosts else ((), ())
    filters = {"nolist": SegmentFilter(blacklist=(), junk_tokens=()),
               "list": SegmentFilter(blacklist=phrases_a, short_rules=rules, junk_tokens=())}
    skip = [x for x in args.skip_noise.split(",") if x]
    noises = load_noises(args.noise_dir.expanduser(), args.noise_files, args.seed, skip)
    asr = WhisperASR(args.model, language=args.language, cpu_threads=args.asr_threads)
    asr.load()
    phrases = [x for x in args.phrases.split("|") if x.strip()]
    voices = [v for v in args.voices.split(",") if v.strip()]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()

        def emit(row):
            w.writerow(row)
            f.flush()
            print("  ".join(f"{k}={row.get(k, '')}" for k in COLUMNS), flush=True)

        hints = tuple(m.strip() for m in args.hint_modes.split(",") if m.strip()) if args.hint_modes else ()
        rows = run(asr, lambda: silero_vad(args.silero_threshold), noises, phrases, voices, args.snrs,
                   args.cache_dir.expanduser(), filters, args.seed, emit, hints=hints, language=args.language)
    print(f"list: {ghosts}")
    print(summary(rows, rules))
    return 0


if __name__ == "__main__":
    sys.exit(main())
