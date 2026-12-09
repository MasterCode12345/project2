"""Proper names on the user's own recordings (plan-en-asr-hotwords.md §4.1): does a name hint help
Whisper write the glossary's names so the glossary finds them?

Reads the clips ``eval/record_names.py`` made (``~/gr2_manual/names_en``: ``manifest.tsv`` + 16 kHz
wav, 22 sentences x 2 takes). Each clip runs through the app's front end (Silero VAD, Segmenter with
the app's pre-roll and silence, ``WhisperASR`` with the English ASR filter) once per condition:

* ``clean``: as recorded;
* an SNR (e.g. ``10``): mixed with ``--noise-dir`` (DEMAND) at that SNR over the spoken part (the
  clip's leading and trailing silence does not count), with the ASR bench's mixing.

and once per hint mode (``asr_bench.HINT_BENCH_MODES``; ``_nocap`` = the same hint without the
224-token cap). Per (condition, hint), one row of totals in ``--out`` (no transcript):

* ``names_found`` / ``names_expected``: glossary names said in a clip that ``Glossary.find`` (the
  English glossary, possessive form included) finds in what Whisper wrote: the name reaches the
  glossary. Counted by the Vietnamese name, so "HUST" for the full name also counts.
* ``false_names``: glossary names found that were not said (``false_names_traps``: in the 5 trap
  sentences t01-t05 alone); ``hint_words_traps``: trap clips whose transcript holds a name word of
  the hint that the sentence does not ("train" written "Tran"): not a glossary term, but a name
  where none was said.
* ``vi_right``: names whose Vietnamese form is in the translation (Argos en->vi + the glossary, the
  pair's placeholder form), as the listener hears it; ``hanoi_vi``: sentences with "Hanoi" (n17)
  whose translation holds "Hà Nội".
* ``ha_noi_split``: clips where Whisper wrote "Ha Noi" in two words (plan §6).
* ``wer_wn``: WER after Whisper's English normaliser; ``asr_ms_p50`` / ``asr_ms_max``: ASR time per
  clip; ``cap_hits``: clips with an attempt that reached its token limit; ``cap_same`` (``_nocap``
  rows): transcripts identical to the capped mode's.
* The name check (``verify`` = pass 2 hints the near terms, the app's; ``verify_all`` = every term;
  plan §16): ``verify_triggered`` / ``verify_accepted`` = segments that ran pass 2 / kept it
  (``verify_traps_*``: in the trap clips); ``verify_ms`` = pass 2's mean ASR time (inside
  ``asr_ms_*``).
* ``filter_clips``: clips where the ASR filter dropped a segment of the pass used (no_speech,
  avg_logprob, …; plan §16.1 item 6); ``filter_empty``: of those, clips left with no text at all.

The transcripts of every clip go to ``<clips dir>/results_<hint>.tsv`` (outside the repo), with the
name check's decisions and the filter's drops. ``--clips-dir`` reads either set of
``record_names.py`` (``--set design``: ``~/gr2_manual/names_en``; ``--set verify``:
``~/gr2_manual/names_en_verify``); trap clips are the sentences whose id starts with "t".

    caffeinate -i uv run --group eval python eval/names_bench.py --noise-dir ~/data/demand_ch01 \\
        --snrs clean,10 --hint-modes off,hotwords,hotwords_nocap,prompt,prompt_nocap \\
        --out results/asr_names_en.csv
    caffeinate -i uv run --group eval python eval/names_bench.py --noise-dir ~/data/demand_ch01 \\
        --clips-dir ~/gr2_manual/names_en_verify --hint-modes off,verify,verify_all \\
        --out results/asr_names_en_verify_set.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import asr_bench as ab  # noqa: E402
import denoise_bench as db  # noqa: E402
import record_names as rn  # noqa: E402

COLUMNS = ["condition", "hint", "model", "n_clips", "names_expected", "names_found", "found_rate", "false_names",
           "false_names_traps", "hint_words_traps", "vi_right", "vi_rate", "hanoi_vi", "ha_noi_split", "wer_wn", "asr_ms_p50",
           "asr_ms_max", "cap_hits", "cap_same", "verify_triggered", "verify_accepted", "verify_traps_triggered",
           "verify_traps_accepted", "verify_ms", "filter_clips", "filter_empty"]
CLIP_COLUMNS = ["condition", "hint", "clip", "names", "text", "found", "missed", "false", "translation",
                "vi_missed", "asr_ms", "segments", "cap_hit", "hint_words", "verify", "dropped"]
# ASR filter reasons that drop a whole segment (repetition / junk only clean a text)
FILTER_DROPS = ("repetition", "junk")
_HA_NOI = re.compile(r"\bha\s+noi\b", re.IGNORECASE)
HANOI_VI = "Hà Nội"


# ------------------------------------------------------------------ clips
def load_clips(root: Path) -> list[dict]:
    """Manifest rows (clip, sentence, text, names) with their audio, in clip order."""
    rows = rn.read_manifest(root)
    if not rows:
        raise FileNotFoundError(f"no recordings in {root} (manifest.tsv missing or empty)")
    out = []
    for clip in sorted(rows):
        wav = root / f"{clip}.wav"
        if not wav.is_file():
            raise FileNotFoundError(f"recording missing: {wav}")
        r = rows[clip]
        out.append({"clip": clip, "sentence": r["sentence"], "text": r["text"],
                    "names": [n for n in r["names"].split(";") if n], "audio": rn.read_wav(wav)})
    return out


def speech_span(pcm: np.ndarray, frame: int = db.FRAME, rel_db: float = -30.0) -> tuple[int, int]:
    """(first, last sample) of the frames within ``rel_db`` of the loudest one: the spoken part."""
    n = pcm.size // frame
    if n == 0:
        return 0, pcm.size
    x = pcm[:n * frame].astype(np.float64).reshape(n, frame)
    level = np.sqrt((x * x).mean(axis=1))
    on = np.flatnonzero(level >= level.max() * 10 ** (rel_db / 20.0))
    return int(on[0] * frame), int((on[-1] + 1) * frame)


def condition_audio(pcm: np.ndarray, snr: float | None, noise: np.ndarray, rng) -> np.ndarray:
    """The clip of a condition: ``db.build_clip`` (silent warm-up and tail around it), the noise at
    ``snr`` dB over the spoken part (the SNR is corrected for the recording's own silence)."""
    if snr is None:
        return db.build_clip(pcm, noise, None, rng).noisy
    a, b = speech_span(pcm)
    gain_db = 20.0 * np.log10(max(db.rms(pcm[a:b]), 1e-9) / max(db.rms(pcm), 1e-9))
    return db.build_clip(pcm, noise, snr - gain_db, rng).noisy


# ------------------------------------------------------------------ scoring
def expected(names: list[str], glossary) -> list[str]:
    """Vietnamese forms of the glossary names said (one per occurrence); other names are skipped."""
    out = []
    for name in names:
        found = glossary.find(name)
        if found:
            out.append(found[0][2].target)
    return out


def score(text: str, names: list[str], glossary) -> tuple[list[str], list[str], list[str]]:
    """(found, missed, false): Vietnamese forms of the said names found / not found in ``text``, and
    of the names found that were not said."""
    want = expected(names, glossary)
    got = [e.target for _a, _b, e in glossary.find(text)]
    found, missed, rest = [], [], list(got)
    for t in want:
        if t in rest:
            rest.remove(t)
            found.append(t)
        else:
            missed.append(t)
    false = [t for t in rest if t not in want]  # a name said once and written twice is not "false"
    return found, missed, false


def vi_missed(translation: str, names: list[str], glossary) -> list[str]:
    return [t for t in expected(names, glossary) if t.casefold() not in translation.casefold()]


# ------------------------------------------------------------------ bench
def transcribe_clip(asr, audio: np.ndarray, make_vad, seed: int, segment, verifier=None) -> dict:
    """One clip through the app's front end: ``text``, ASR ``secs`` (both passes of the name check),
    kept ``segments``, ``capped`` (an attempt reached its token limit), ``verify`` (the name check's
    ``VerifyResult`` of each segment that triggered it), ``dropped`` ((reason, text) the ASR filter
    removed from the pass used; pass 1 when the check kept it)."""
    rec = ab.VerifyASR(asr, verifier) if verifier is not None else asr
    texts, secs, capped, verified, dropped = [], 0.0, False, [], []
    ab.seed_decoder(seed)
    for _a, _b, utt in segment(audio, make_vad()):
        for who in {id(rec): rec, id(asr): asr}.values():
            if hasattr(who, "last_decode"):
                who.last_decode = None
        t0 = time.perf_counter()
        text = rec.transcribe(utt, db.RATE)
        secs += time.perf_counter() - t0
        capped |= any(n >= lim for _s, _t, n, lim in (getattr(rec, "last_decode", None) or []))
        res = getattr(rec, "last_verify", None)
        if res is not None and res.outcome:
            verified.append(res)
        if rec is asr or (res is not None and res.outcome == "accepted"):
            drops = getattr(asr, "dropped", None)  # the last pass is the one used
        else:
            drops = rec.dropped1  # pass 1 (pass 2, if it ran, was not kept)
        dropped += [(why, t) for why, t in drops or [] if why not in FILTER_DROPS]
        if text.strip():
            texts.append(text.strip())
    return {"text": " ".join(texts), "secs": secs, "segments": len(texts), "capped": capped, "verify": verified,
            "dropped": dropped}


def _is_trap(clip: dict) -> bool:
    return clip["sentence"].startswith("t")


def run(clips, asr, make_vad, segment, noises, snrs, hints, glossary, translate, *, model: str, seed: int,
        emit, emit_clip, wnorm) -> list[dict]:
    terms = glossary.terms()
    words = ab.hint_words(terms)
    texts: dict = {}
    rows = []
    for hint in hints:
        ab.apply_hint(asr, hint, terms)
        verifier = ab.make_verifier(asr, hint) if hint in ab.VERIFY_BENCH_MODES else None
        for snr in snrs:
            cond = "clean" if snr is None else f"{snr:g}"
            rng = np.random.default_rng(seed)
            per = []
            for k, c in enumerate(clips):
                audio = condition_audio(c["audio"], snr, noises[k % len(noises)] if noises else np.zeros(1), rng)
                got = transcribe_clip(asr, audio, make_vad, seed + k, segment, verifier)
                text, secs = got["text"], got["secs"]
                found, missed, false = score(text, c["names"], glossary)
                tr = translate(text) if translate is not None and text else ""
                vmiss = vi_missed(tr, c["names"], glossary) if translate is not None else []
                extra_words = sorted((ab._words(text) & words) - ab._words(c["text"]))
                per.append({"clip": c, "text": text, "secs": secs, "found": found, "missed": missed, "false": false,
                            "translation": tr, "vi_missed": vmiss, "capped": got["capped"], "hint_words": extra_words,
                            "verify": got["verify"], "dropped": got["dropped"], "segments": got["segments"]})
                emit_clip(hint, {"condition": cond, "hint": hint, "clip": c["clip"], "names": ";".join(c["names"]),
                                 "text": text, "found": ";".join(found), "missed": ";".join(missed),
                                 "false": ";".join(false), "translation": tr, "vi_missed": ";".join(vmiss),
                                 "asr_ms": f"{secs * 1000:.0f}", "segments": got["segments"],
                                 "cap_hit": int(got["capped"]), "hint_words": ";".join(extra_words),
                                 "verify": " | ".join(f"{v.outcome}: {v.reason or '-'}; {v.terms}; other: {v.other}"
                                                      for v in got["verify"]),
                                 "dropped": " | ".join(f"{why}: {t}" for why, t in got["dropped"])})
            texts[(hint, cond)] = [p["text"] for p in per]
            capped_texts = texts.get((hint.removesuffix("_nocap"), cond)) if hint.endswith("_nocap") else None
            n_exp = sum(len(p["found"]) + len(p["missed"]) for p in per)
            n_found = sum(len(p["found"]) for p in per)
            wer = db.error_rates([wnorm(p["clip"]["text"]) for p in per], [wnorm(p["text"]) for p in per])[0]
            ms = [p["secs"] * 1000 for p in per]
            hanoi = [p for p in per if "Hanoi" in p["clip"]["names"]]
            vi_right = n_exp - sum(len(p["vi_missed"]) for p in per) if translate is not None else ""
            row = {"condition": cond, "hint": hint, "model": model, "n_clips": len(per), "names_expected": n_exp,
                   "names_found": n_found, "found_rate": f"{n_found / n_exp:.3f}" if n_exp else "",
                   "false_names": sum(len(p["false"]) for p in per),
                   "false_names_traps": sum(len(p["false"]) for p in per if _is_trap(p["clip"])),
                   "hint_words_traps": sum(bool(p["hint_words"]) for p in per if _is_trap(p["clip"])),
                   "vi_right": vi_right,
                   "vi_rate": f"{vi_right / n_exp:.3f}" if translate is not None and n_exp else "",
                   "hanoi_vi": (f"{sum(HANOI_VI.casefold() in p['translation'].casefold() for p in hanoi)}/{len(hanoi)}"
                                if translate is not None else ""),
                   "ha_noi_split": sum(bool(_HA_NOI.search(p["text"])) for p in per),
                   "wer_wn": f"{wer:.4f}", "asr_ms_p50": f"{np.percentile(ms, 50):.0f}",
                   "asr_ms_max": f"{max(ms):.0f}", "cap_hits": sum(p["capped"] for p in per),
                   "cap_same": (f"{sum(x == y for x, y in zip(capped_texts, texts[(hint, cond)]))}/{len(per)}"
                                if capped_texts is not None else ""),
                   "filter_clips": sum(bool(p["dropped"]) for p in per),
                   "filter_empty": sum(bool(p["dropped"]) and not p["text"] for p in per)}
            if verifier is not None:
                ran = [v for p in per for v in p["verify"] if v.outcome in ("accepted", "rejected")]
                row.update({
                    "verify_triggered": sum(len(p["verify"]) for p in per),
                    "verify_accepted": sum(v.outcome == "accepted" for p in per for v in p["verify"]),
                    "verify_traps_triggered": sum(len(p["verify"]) for p in per if _is_trap(p["clip"])),
                    "verify_traps_accepted": sum(v.outcome == "accepted" for p in per if _is_trap(p["clip"])
                                                 for v in p["verify"]),
                    "verify_ms": f"{np.mean([v.ms for v in ran]):.0f}" if ran else ""})
            emit(row)
            rows.append(row)
    return rows


# ------------------------------------------------------------------ main
def format_row(row: dict) -> str:
    """One row of totals for the console; a column the row does not have (the name check's columns
    of a row without it) is shown empty."""
    return "  ".join(f"{c}={row.get(c, '')}" for c in COLUMNS)


def make_translator(glossary, form: str):
    """Argos en->vi from the app's cache wrapped with the glossary (None when it is not installed)."""
    from mt_bench import default_argos_package

    from audio_translator.glossary import GlossaryTranslator
    from audio_translator.translate import OfflineTranslator

    pkg = default_argos_package("en", "vi")
    if not pkg.is_dir():
        return None
    tr = OfflineTranslator(pkg)
    tr.load()
    return GlossaryTranslator(tr, glossary, form).translate


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--clips-dir", type=Path, default=rn.DEFAULT_OUT, help=f"recordings (default {rn.DEFAULT_OUT})")
    p.add_argument("--noise-dir", type=Path, default=None, help="noise .wav files for the SNR conditions (DEMAND)")
    p.add_argument("--noise-files", type=int, default=20)
    p.add_argument("--snrs", type=ab._snrs, default=[None, 10.0], help="conditions: clean and/or SNRs (default clean,10)")
    p.add_argument("--hint-modes", default="off,hotwords,prompt",
                   help=f"comma-separated subset of {','.join(ab.HINT_BENCH_MODES)}")
    p.add_argument("--model", default=None, help="Whisper model (default: the en->vi pair's)")
    p.add_argument("--no-mt", action="store_true", help="skip the translation check")
    p.add_argument("--asr-threads", type=int, default=0)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, required=True, help="CSV of totals (no transcript)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    hints = tuple(m.strip() for m in args.hint_modes.split(",") if m.strip())
    if not hints or any(m not in ab.HINT_BENCH_MODES for m in hints):
        print(f"error: --hint-modes must be a subset of {','.join(ab.HINT_BENCH_MODES)}", file=sys.stderr)
        return 2
    clips_dir = rn.check_out_dir(args.clips_dir)  # per-clip transcripts go there: never inside the repo
    try:
        clips = load_clips(clips_dir)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if any(s is not None for s in args.snrs) and (args.noise_dir is None or not args.noise_dir.expanduser().is_dir()):
        print("error: an SNR condition needs --noise-dir", file=sys.stderr)
        return 2
    noises = db.load_noises(args.noise_dir.expanduser(), args.noise_files, args.seed) if args.noise_dir else []

    import preroll_bench as pb

    from audio_translator.asr import WhisperASR, filter_from_settings
    from audio_translator.config import Settings
    from audio_translator.languages import pair_profile
    from audio_translator.segmenter import silero_vad

    s, prof = Settings(), pair_profile("en", "vi")
    model = args.model or prof.asr_model
    glossary = ab.hint_glossary("en", "vi")
    translate = None if args.no_mt else make_translator(glossary, prof.glossary_placeholder or s.glossary_placeholder)
    if translate is None and not args.no_mt:
        print("warning: Argos en->vi is not installed: no translation check", file=sys.stderr)
    asr = WhisperASR(model, language=prof.whisper_language, beam_size=s.beam_size, cpu_threads=args.asr_threads,
                     segment_filter=filter_from_settings(s, prof))
    asr.load()
    ab.install_decode_probe(asr)

    def segment(audio, vad):
        return pb.segment_stream(audio, vad, s.pre_roll_ms, s.silence_ms, s.max_segment_s)

    print(f"{len(clips)} clip(s) from {clips_dir}, model {model}, hints {list(hints)}, "
          f"conditions {['clean' if x is None else x for x in args.snrs]}", flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    clip_files: dict = {}
    try:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()

            def emit(row):
                w.writerow(row)
                f.flush()
                print(format_row(row), flush=True)

            def emit_clip(hint, row):
                if hint not in clip_files:
                    cf = open(clips_dir / f"results_{hint}.tsv", "w", newline="", encoding="utf-8")
                    cw = csv.DictWriter(cf, fieldnames=CLIP_COLUMNS, delimiter="\t")
                    cw.writeheader()
                    clip_files[hint] = (cf, cw)
                cf, cw = clip_files[hint]
                cw.writerow(row)
                cf.flush()

            run(clips, asr, lambda: silero_vad(s.silero_threshold), segment, noises, args.snrs, hints, glossary,
                translate, model=model, seed=args.seed, emit=emit, emit_clip=emit_clip,
                wnorm=ab.whisper_normalizer("en"))
    finally:
        for cf, _ in clip_files.values():
            cf.close()
    print(f"wrote {args.out}; per-clip transcripts in {clips_dir}/results_<hint>.tsv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
