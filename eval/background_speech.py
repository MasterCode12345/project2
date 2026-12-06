"""Split the DEMAND "ghost texts" of the ASR bench into real background speech and ghosts.

Some DEMAND recordings (meeting room, office, cafeteria…) hold people speaking English. In the
ASR bench's noise-only clips, an English Whisper writes that speech down: it is a transcript of
someone in the room, not a ghost sentence. This script reads the bench's segment log
(``asr_bench.py --segments-out``) and, for every noise-only segment with text, decides which of the
two it is.

* The noise excerpt of each clip is rebuilt exactly as the bench drew it (same noise files, same
  seed, same utterance lengths: ``denoise_bench.build_clip`` draws one start per clip, the same for
  every SNR).
* Reference: every excerpt, without the SNR scaling, is transcribed once by ``--ref-model``
  (default ``medium``: not one of the candidates, so no model judges its own output) with
  faster-whisper's own decoding and silence thresholds. Cached in ``--ref-cache``.
* A segment is **background speech** when the excerpt's reference has at least ``--min-ref-words``
  words and at least half of the segment's words (Whisper's English normaliser) are among them;
  otherwise it stays a **ghost**.

Output: one TSV row per noise-only segment with text (model, filter, SNR, clip, noise file, the
segment, the reference, the verdict) and a summary per model x filter x SNR, checked against the
bench CSV's ``ghost_texts``.

    uv run --group eval python eval/background_speech.py --noise-dir ~/data/demand_ch01 \\
        --fleurs-dir ~/data/fleurs_en --segments results/asr_fleurs_en_demand_segments.tsv \\
        --bench-csv results/asr_fleurs_en_demand.csv --out results/asr_fleurs_en_demand_background.tsv
"""

from __future__ import annotations

import argparse
import collections
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import asr_bench as ab  # noqa: E402
import denoise_bench as db  # noqa: E402

COLUMNS = ["model", "filter", "snr_db", "clip", "noise_file", "excerpt_s", "text", "reference", "matched",
           "verdict"]


def noise_files(root: Path, max_files: int, seed: int) -> list[Path]:
    """The files ``denoise_bench.load_noises`` picks, in the same order."""
    files = sorted(root.rglob("*.wav"))
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(files), size=min(max_files, len(files)), replace=False)
    return [files[i] for i in sorted(pick)]


def excerpts(utt_sizes: list[int], noise_sizes: list[int], seed: int) -> list[tuple[int, int, int]]:
    """(noise index, start sample, length) of each clip's noise, as ``build_clip`` draws them."""
    head = int((db.WARMUP_S + db.LEAD_S) * db.RATE)
    tail = int(db.TAIL_S * db.RATE)
    rng = np.random.default_rng(seed)
    out = []
    for k, size in enumerate(utt_sizes):
        j = k % len(noise_sizes)
        n = head + size + tail
        total = noise_sizes[j] if noise_sizes[j] >= n else (n // max(1, noise_sizes[j]) + 1) * noise_sizes[j]
        out.append((j, int(rng.integers(0, total - n + 1)), n))
    return out


def words(text: str, wnorm) -> list[str]:
    return wnorm(text).split()


def verdict(text: str, ref: str, wnorm, min_ref_words: int) -> tuple[float, str]:
    hyp, ref_words = words(text, wnorm), set(words(ref, wnorm))
    if not hyp:
        return 0.0, "empty"
    matched = sum(w in ref_words for w in hyp) / len(hyp)
    background = len(words(ref, wnorm)) >= min_ref_words and matched >= 0.5
    return matched, "background_speech" if background else "ghost"


def reference_transcripts(files: list[Path], noises: list[np.ndarray], cuts: list[tuple[int, int, int]],
                          model_name: str, cache: Path, language: str) -> dict[int, str]:
    """Clip index -> reference transcript of its (unscaled) noise excerpt; cached."""
    done: dict[int, str] = {}
    if cache.is_file():
        with open(cache, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r["model"] == model_name:
                    done[int(r["clip"])] = r["reference"]
    todo = [k for k in range(len(cuts)) if k not in done]
    if todo:
        from faster_whisper import WhisperModel

        from audio_translator.asr import resolve_model

        model = WhisperModel(resolve_model(model_name), device="cpu", compute_type="int8")
        new = not cache.is_file()
        cache.parent.mkdir(parents=True, exist_ok=True)
        with open(cache, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["model", "clip", "noise_file", "start_s", "end_s", "reference"],
                               delimiter="\t")
            if new:
                w.writeheader()
            for k in todo:
                j, start, n = cuts[k]
                src = noises[j] if noises[j].size >= n else np.tile(noises[j], n // max(1, noises[j].size) + 1)
                x = src[start:start + n]
                audio = (x / 32768.0).astype(np.float32)
                segs, _info = model.transcribe(audio, language=language, beam_size=5,
                                               condition_on_previous_text=False)
                text = " ".join(s.text.strip() for s in segs).strip()
                done[k] = text
                w.writerow({"model": model_name, "clip": k, "noise_file": files[j].name,
                            "start_s": f"{start / db.RATE:.2f}", "end_s": f"{(start + n) / db.RATE:.2f}",
                            "reference": text})
                f.flush()
                print(f"  ref clip {k:3d} {files[j].name:12s} {start / db.RATE:7.2f}s: {text[:100]!r}", flush=True)
    return done


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--noise-dir", type=Path, required=True)
    p.add_argument("--noise-files", type=int, default=20)
    p.add_argument("--fleurs-dir", type=Path, required=True)
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--language", default="en")
    p.add_argument("--segments", type=Path, required=True, help="asr_bench --segments-out TSV")
    p.add_argument("--bench-csv", type=Path, default=None, help="asr_bench CSV, to check the ghost counts")
    p.add_argument("--ref-model", default="medium")
    p.add_argument("--ref-cache", type=Path, default=None,
                   help="reference transcripts (default: <out stem>_reference.tsv)")
    p.add_argument("--min-ref-words", type=int, default=4)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)

    wnorm = ab.whisper_normalizer(args.language)
    if wnorm is None:
        raise SystemExit("needs Whisper's English normaliser (--language en)")
    files = noise_files(args.noise_dir.expanduser(), args.noise_files, args.seed)
    noises = [db.read_wav(f) for f in files]
    utts = ab.load_fleurs(args.fleurs_dir.expanduser(), args.limit)
    cuts = excerpts([u[0].size for u in utts], [x.size for x in noises], args.seed)
    cache = args.ref_cache or args.out.with_name(args.out.stem + "_reference.tsv")
    refs = reference_transcripts(files, noises, cuts, args.ref_model, cache, args.language)

    with open(args.segments, newline="", encoding="utf-8") as f:
        seg_rows = [r for r in csv.DictReader(f, delimiter="\t") if r["kind"] == "noise" and r["text"].strip()]
    out_rows, counts = [], collections.defaultdict(collections.Counter)
    for r in seg_rows:
        k = int(r["clip"])
        j, start, n = cuts[k]
        matched, v = verdict(r["text"], refs[k], wnorm, args.min_ref_words)
        out_rows.append({"model": r["model"], "filter": r["filter"], "snr_db": r["snr_db"], "clip": k,
                         "noise_file": files[j].name, "excerpt_s": f"{start / db.RATE:.1f}-{(start + n) / db.RATE:.1f}",
                         "text": r["text"], "reference": refs[k], "matched": f"{matched:.2f}", "verdict": v})
        counts[(r["model"], r["filter"], r["snr_db"])][v] += 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, delimiter="\t")
        w.writeheader()
        w.writerows(out_rows)

    bench = {}
    if args.bench_csv and args.bench_csv.is_file():
        with open(args.bench_csv, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                bench[(r["model"], r["filter"], r["snr_db"])] = int(r["ghost_texts"])
    print(f"reference: {args.ref_model} on the unscaled noise excerpt; background speech = reference has "
          f">= {args.min_ref_words} words and >= 50% of the segment's words are in it")
    print(f"{'model':16s} {'filter':7s} {'snr':>4s} {'texts':>6s} {'background':>11s} {'ghosts':>7s} {'bench':>6s}")
    for key in sorted(counts):
        c = counts[key]
        total = sum(c.values())
        print(f"{key[0]:16s} {key[1]:7s} {key[2]:>4s} {total:6d} {c['background_speech']:11d} {c['ghost']:7d} "
              f"{bench.get(key, ''):>6}")
    by_file = collections.Counter(r["noise_file"] for r in out_rows if r["verdict"] == "background_speech")
    print("background speech per noise file:", dict(by_file.most_common()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
