"""macOS built-in voices as a TTS engine of their own (plan-pair-en-vi.md §5.1, asked 2026-12-06).

The app's ``tts.MacSayTTS`` (the ``say`` command, offline: the text in a file, 16-bit PCM WAV out,
read back with ``wave``), per voice, on short and long sentences in turn:

* ``synth_ms``: the whole call, as the app's TTS stage would see it (process start, synthesis,
  writing and reading the file); the voice's first call is marked ``cold`` and left out of the
  percentiles (reported on its own);
* ``audio_s`` and ``rtf`` (``synth_ms`` / audio length);
* failures (``SayError``: exit code, timeout, no audio);
* the format ``say`` writes (rate, channels, sample width, from the WAV header) and the voice's
  native format (``say`` without ``--data-format``, read with ``afinfo``);
* ``resample_ms``: ``playout.to_device_format`` to 48 kHz stereo (BlackHole), as the playout does
  for every clip, and whether the result has the expected length.

Sentences: Vietnamese from VIVOS train prompts, English from FLEURS en (``say`` is local, so a
sentence may be one the Edge benches used). ``short`` = the shortest ``--n`` sentences, ``long`` =
``--n`` sentences of at least ``--long-words`` words. The English voices macOS has are listed too
(``--list``), with the ones worth using for vi->en marked.

    uv run python eval/macos_tts_bench.py --vivos-prompts ~/data/vivos/train/prompts.txt \\
        --out results/tts_macos_m6.csv
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import tempfile
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import tts_bench as tb  # noqa: E402

VOICES = "Linh:vi,Samantha:en,Daniel:en"
FLEURS_EN = "~/data/fleurs_en/test.tsv"
COLUMNS = ["wall_time", "voice", "lang", "length", "words", "chars", "call", "cold", "outcome", "synth_ms", "audio_s",
           "rtf", "rate", "channels", "sample_bits", "resample_ms", "resampled_ok", "error"]
# Novelty and sound-effect voices (not speech for a call); the rest of the English list is usable.
NOVELTY = {"Albert", "Bad News", "Bahh", "Bells", "Boing", "Bubbles", "Cellos", "Good News", "Jester", "Organ",
           "Superstar", "Trinoids", "Whisper", "Wobble", "Zarvox"}


def sentences(lang: str, vivos: Path | None, n: int, long_words: int) -> dict[str, list[str]]:
    if lang == "vi":
        if vivos is None:
            raise SystemExit("--vivos-prompts is needed for a Vietnamese voice")
        pool = tb.vivos_sentences(vivos.expanduser(), min_words=1, max_words=100)
    else:
        pool = tb.fleurs_sentences(Path(FLEURS_EN).expanduser(), max_words=1000, limit=10_000)
    by_len = sorted(pool, key=lambda x: (len(x.split()), pool.index(x)))
    return {"short": by_len[:n], "long": [x for x in pool if len(x.split()) >= long_words][:n]}


class HeaderSay:
    """``subprocess.run`` that also keeps the header of the WAV ``say`` wrote."""

    def __init__(self):
        self.header = None

    def __call__(self, cmd, **kw):
        r = subprocess.run(cmd, **kw)
        if "-o" in cmd:
            out = Path(cmd[cmd.index("-o") + 1])
            if out.is_file() and out.stat().st_size:
                with wave.open(str(out), "rb") as w:
                    self.header = (w.getframerate(), w.getnchannels(), 8 * w.getsampwidth())
        return r


def native_format(voice: str, text: str) -> str:
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "native.aiff"
        subprocess.run(["say", "-v", voice, "-o", str(out), text], capture_output=True, timeout=30)
        r = subprocess.run(["afinfo", str(out)], capture_output=True, text=True, timeout=30)
    for line in r.stdout.splitlines():
        if "Data format" in line:
            return line.split(":", 1)[1].strip()
    return "?"


def summarize(rows: list[dict]) -> str:
    lines = [f"{'voice':10s} {'length':6s} {'words':>7s} {'n':>3s} {'fail':>4s} {'p50':>6s} {'p95':>6s} {'max':>6s} "
             f"{'audio_s':>7s} {'rtf':>5s} {'res_p50':>7s} {'res_p95':>7s} {'cold':>6s}  (synth/resample ms; warm "
             f"calls; cold = the voice's first call)"]
    for voice in dict.fromkeys(r["voice"] for r in rows):
        for length in ("short", "long"):
            mine = [r for r in rows if r["voice"] == voice and r["length"] == length]
            if not mine:
                continue
            ok = [r for r in mine if r["outcome"] == "ok" and r["cold"] == "0"]
            cold = [r for r in rows if r["voice"] == voice and r["cold"] == "1"]
            ms = np.array([float(r["synth_ms"]) for r in ok]) if ok else np.zeros(1)
            res = np.array([float(r["resample_ms"]) for r in ok]) if ok else np.zeros(1)
            words = [int(r["words"]) for r in mine]
            cold_s = f"{float(cold[0]['synth_ms']):6.0f}" if cold and cold[0]["length"] == length else "     -"
            lines.append(
                f"{voice:10s} {length:6s} {min(words):3d}-{max(words):<3d} {len(mine):3d} "
                f"{sum(r['outcome'] != 'ok' for r in mine):4d} {np.percentile(ms, 50):6.0f} {np.percentile(ms, 95):6.0f} "
                f"{ms.max():6.0f} {np.median([float(r['audio_s']) for r in ok] or [0]):7.2f} "
                f"{np.median([float(r['rtf']) for r in ok] or [0]):5.2f} {np.percentile(res, 50):7.1f} "
                f"{np.percentile(res, 95):7.1f} {cold_s}")
    return "\n".join(lines)


def list_english(listing: list[tuple[str, str]]) -> str:
    out = ["English voices (`say -v '?'`); usable for vi->en = not a novelty / sound-effect voice:"]
    for name, locale in listing:
        if locale.startswith("en_"):
            base = name.split(" (")[0]
            out.append(f"  {name:45s} {locale:6s} {'novelty' if base in NOVELTY else 'usable'}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--voices", default=VOICES, help="comma list of VOICE:LANG")
    p.add_argument("--n", type=int, default=30, help="sentences per voice and length")
    p.add_argument("--long-words", type=int, default=22)
    p.add_argument("--vivos-prompts", type=Path, default=None)
    p.add_argument("--rate", type=int, default=48000, help="device rate of the resampling check")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--summary", action="store_true", help="only summarise --out")
    args = p.parse_args(argv)

    if args.summary:
        with open(args.out, newline="", encoding="utf-8") as f:
            print(summarize(list(csv.DictReader(f))))
        return 0

    from audio_translator.playout import to_device_format
    from audio_translator.tts import MacSayTTS, SayError

    listing = MacSayTTS().voices()
    print(list_english(listing), flush=True)
    voices = [tuple(v.split(":")) for v in args.voices.split(",") if v.strip()]
    rows = []
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for voice, lang in voices:
            spy = HeaderSay()
            synth = MacSayTTS(voice, lang, run=spy)
            why = synth.check()
            if why:
                print(f"{voice}: {why}; skipped", flush=True)
                continue
            texts = sentences(lang, args.vivos_prompts, args.n, args.long_words)
            print(f"{voice} ({lang}): native format {native_format(voice, texts['short'][0])}", flush=True)
            order = [(length, t) for pair in zip(texts["short"], texts["long"]) for length, t in zip(("short", "long"), pair)]
            for k, (length, text) in enumerate(order):
                row = {"wall_time": datetime.now().isoformat(timespec="milliseconds"), "voice": voice, "lang": lang,
                       "length": length, "words": len(text.split()), "chars": len(text), "call": k,
                       "cold": int(k == 0), "error": ""}
                spy.header = None
                t0 = time.perf_counter()
                try:
                    pcm, rate = synth.synthesize(text)
                except SayError as exc:
                    row.update(outcome="error", synth_ms=round((time.perf_counter() - t0) * 1000, 1), error=str(exc)[:160])
                else:
                    ms = (time.perf_counter() - t0) * 1000
                    t1 = time.perf_counter()
                    out = to_device_format(pcm, rate, args.rate, 2)
                    res_ms = (time.perf_counter() - t1) * 1000
                    expect = round(pcm.size * args.rate / rate)
                    audio_s = pcm.size / rate
                    rate_h, ch, bits = spy.header or ("", "", "")
                    row.update(outcome="ok", synth_ms=round(ms, 1), audio_s=round(audio_s, 3),
                               rtf=round(ms / 1000 / audio_s, 3) if audio_s else "", rate=rate_h, channels=ch,
                               sample_bits=bits, resample_ms=round(res_ms, 2),
                               resampled_ok=int(out.shape[1] == 2 and abs(out.shape[0] - expect) <= 2
                                                and out.dtype == np.float32))
                w.writerow(row)
                f.flush()
                rows.append({k2: str(v) for k2, v in row.items()})
                print(f"{voice:9s} {length:5s} {row['words']:3d} w  {row['outcome']:5s} {row['synth_ms']:>8} ms  "
                      f"audio {row.get('audio_s', '')} s", flush=True)
    print()
    print(summarize(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
