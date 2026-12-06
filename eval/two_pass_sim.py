"""Estimate, without running Whisper, a verified two-pass name hint (plan-en-asr-hotwords.md §15).

The idea (not built in the app):

1. pass 1: recognise without a hint (as now);
2. only when pass 1 holds a phrase **near** a glossary term (same sound key, or letters nearly the
   same; strict) that the glossary does not already find, recognise that segment again with the
   hint (pass 2);
3. keep pass 2 only when it holds exactly that term, no other new term, and the rest of the text
   (the words outside every term) is nearly unchanged; otherwise keep pass 1.

The two passes already exist in the bench outputs: for the same audio segment and seed, the
``off`` transcript is pass 1 and the hint mode's transcript (``prompt`` or ``hotwords``, with the
224-token cap) is pass 2. So this reads:

* the user's recordings: ``<names dir>/results_off.tsv`` and ``results_<pass2>.tsv``
  (``eval/names_bench.py``), clean and 10 dB;
* FLEURS en + DEMAND: the ``--segments-out`` TSV of ``eval/asr_bench.py --hint-modes`` (filter on),
  speech and noise-only segments, aligned by (SNR, clip, kind, order).

Limits: pass 2 here used the whole hint (all 7 terms); a real pass 2 could give only the near
term. Extra time = the pass-2 segment's own ASR time (no model reload).

    uv run --group eval python eval/two_pass_sim.py --segments results/asr_fleurs_en_demand_hints_segments.tsv \\
        --out results/asr_names_two_pass_sim.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import asr_bench as ab  # noqa: E402
import names_bench as nb  # noqa: E402
import record_names as rn  # noqa: E402

# Strict thresholds, fixed before looking at the outcome.
MIN_KEY = 4  # a sound key shorter than this ("CVn" = "Tran", "John", "chain") never triggers
LETTER_RATIO = 0.85  # letters of the phrase vs the term (difflib), when the keys differ
REST_RATIO = 0.80  # words outside the term, pass 1 vs pass 2: "nearly unchanged"
COLUMNS = ["data", "condition", "pass2", "units", "triggered", "accepted", "names_expected", "names_pass1",
           "names_two_pass", "names_pass2_alone", "false_pass1", "false_two_pass", "traps_triggered",
           "traps_accepted", "wrong_accepted", "wer_pass1", "wer_two_pass", "extra_ms_total", "extra_ms_per_trigger",
           "ms_p50_pass1", "ms_p50_two_pass", "noise_triggered", "noise_accepted"]

_DIGRAPHS = (("ngh", "n"), ("ng", "n"), ("gh", "g"), ("ph", "f"), ("th", "t"), ("tr", "C"), ("ch", "C"),
             ("zh", "C"), ("sh", "s"), ("ck", "k"))
_ONE = str.maketrans({"j": "C", "c": "k", "q": "k", "z": "s", "x": "s", "d": "t", "b": "p", "g": "k", "v": "f"})


def sound_key(word: str) -> str:
    """A rough sound key for English letters spelling Vietnamese names and abbreviations: vowels -> V,
    "tr"/"ch"/"j" -> C, voiced -> voiceless, h silent after the first letter, repeats collapsed.
    "Tran" and "Chan" -> CVn, "Nghia" and "nia" -> nV, "HUST" and "host" -> hVst, "SoICT" and "SOICD" -> sVkt."""
    w = re.sub(r"[^a-z]", "", word.lower())
    for a, b in _DIGRAPHS:
        w = w.replace(a, b)
    w = w.translate(_ONE)
    out: list[str] = []
    for i, ch in enumerate(w):
        c = "V" if ch in "aeiouy" else ch
        if c == "h" and i > 0:
            continue
        if c == "w" and i > 0:
            c = "V"
        if not out or out[-1] != c:
            out.append(c)
    return "".join(out)


def phrase_key(words: list[str]) -> str:
    """Sound key of the words written together ("Tran Hai Anh" = "Chanhayang" = CVnVn)."""
    return sound_key("".join(words))


def tokens(text: str) -> list[str]:
    """Words of ``text``, spelled-out capitals joined ("S.O.I.C.T" -> "SOICT")."""
    out: list[str] = []
    run: list[str] = []
    for w in re.findall(r"[A-Za-z0-9']+", text.replace(".", " ")) + [""]:
        if len(w) == 1 and w.isalpha() and w.isupper():
            run.append(w)
            continue
        if run:
            out.append("".join(run))
            run = []
        if w:
            out.append(w)
    return out


def near_terms(text: str, glossary) -> list[tuple[object, tuple[int, int]]]:
    """(entry, word span) of each glossary term that ``text`` holds a near form of but not the term
    itself (pass 1 already right: no trigger)."""
    have = {e.target for _a, _b, e in glossary.find(text)}
    words = tokens(text)
    out = []
    for e in glossary.entries:
        if e.target in have:
            continue
        tw = e.source.split()
        tkey, tletters = phrase_key(tw), "".join(tw).lower()
        best = None
        for n in range(1, len(tw) + 2):  # Whisper may write a name in fewer words ("Chanchungia")
            for i in range(0, len(words) - n + 1):
                span = words[i:i + n]
                key = phrase_key(span)
                letters = "".join(span).lower()
                if (len(tkey) >= MIN_KEY and key == tkey) or (
                        len(tletters) >= 4 and SequenceMatcher(None, letters, tletters).ratio() >= LETTER_RATIO):
                    best = (i, i + n)
                    break
            if best:
                break
        if best:
            out.append((e, best))
    return out


def _rest(words: list[str], spans: list[tuple[int, int]]) -> list[str]:
    drop = {i for a, b in spans for i in range(a, b)}
    return [w.lower() for i, w in enumerate(words) if i not in drop]


def _term_spans(text: str, found) -> list[tuple[int, int]]:
    """Word spans (in ``tokens(text)``) of the glossary matches ``found`` in ``text``."""
    spans = []
    for a, b, _e in found:
        before = len(tokens(text[:a]))
        spans.append((before, before + len(tokens(text[a:b]))))
    return spans


def accept(pass1: str, pass2: str, triggers, glossary) -> bool:
    """Pass 2 holds every triggered term, no other new term, and the rest is nearly unchanged."""
    p1_terms = {e.target for _a, _b, e in glossary.find(pass1)}
    found2 = glossary.find(pass2)
    p2_terms = {e.target for _a, _b, e in found2}
    want = {e.target for e, _span in triggers}
    if not want <= p2_terms or p2_terms - p1_terms - want:
        return False
    w1 = tokens(pass1)
    w2 = tokens(pass2)
    # The rest = the words outside every term, on both sides: in pass 1 the near phrases and the terms
    # it already holds, in pass 2 every term found.
    spans1 = [s for _e, s in triggers] + _term_spans(pass1, glossary.find(pass1))
    r1, r2 = _rest(w1, spans1), _rest(w2, _term_spans(pass2, found2))
    return SequenceMatcher(None, r1, r2).ratio() >= REST_RATIO if (r1 or r2) else True


# ------------------------------------------------------------------ recordings
def read_clips(path: Path) -> dict:
    with open(path, newline="", encoding="utf-8") as f:
        return {(r["condition"], r["clip"]): r for r in csv.DictReader(f, delimiter="\t")}


def sim_recordings(names_dir: Path, pass2: str, glossary, wnorm, texts: dict) -> list[dict]:
    p1s, p2s = read_clips(names_dir / "results_off.tsv"), read_clips(names_dir / f"results_{pass2}.tsv")
    rows = []
    for cond in dict.fromkeys(c for c, _k in p1s):
        keys = [k for k in p1s if k[0] == cond and k in p2s]
        trig = acc = traps_t = traps_a = wrong = 0
        exp = n1 = n2 = n2alone = f1 = f2 = 0
        extra, ms1, ms2, refs, h1, h2 = [], [], [], [], [], []
        for k in keys:
            a, b = p1s[k], p2s[k]
            names = [n for n in a["names"].split(";") if n]
            sentence = k[1].split("-")[0]
            t = near_terms(a["text"], glossary)
            ok = bool(t) and accept(a["text"], b["text"], t, glossary)
            final = b["text"] if ok else a["text"]
            fo, mi, fa = nb.score(final, names, glossary)
            fo1, mi1, fa1 = nb.score(a["text"], names, glossary)
            fo2, _mi2, _fa2 = nb.score(b["text"], names, glossary)
            exp += len(fo1) + len(mi1)
            n1, n2, n2alone = n1 + len(fo1), n2 + len(fo), n2alone + len(fo2)
            f1, f2 = f1 + len(fa1), f2 + len(fa)
            wrong += ok and bool(set(fa) - set(fa1))
            trig, acc = trig + bool(t), acc + ok
            if sentence.startswith("t"):
                traps_t, traps_a = traps_t + bool(t), traps_a + ok
            extra.append(float(b["asr_ms"]) if t else 0.0)
            ms1.append(float(a["asr_ms"]))
            ms2.append(float(a["asr_ms"]) + extra[-1])
            refs.append(texts.get(k[1], ""))
            h1.append(a["text"])
            h2.append(final)
        w1 = nb.db.error_rates([wnorm(x) for x in refs], [wnorm(x) for x in h1])[0]
        w2 = nb.db.error_rates([wnorm(x) for x in refs], [wnorm(x) for x in h2])[0]
        rows.append({"data": "recordings", "condition": cond, "pass2": pass2, "units": len(keys), "triggered": trig,
                     "accepted": acc, "names_expected": exp, "names_pass1": n1, "names_two_pass": n2,
                     "names_pass2_alone": n2alone, "false_pass1": f1, "false_two_pass": f2,
                     "traps_triggered": traps_t, "traps_accepted": traps_a, "wrong_accepted": wrong,
                     "wer_pass1": f"{w1:.4f}", "wer_two_pass": f"{w2:.4f}", "extra_ms_total": f"{sum(extra):.0f}",
                     "extra_ms_per_trigger": f"{sum(extra) / trig:.0f}" if trig else "0",
                     "ms_p50_pass1": f"{np.percentile(ms1, 50):.0f}", "ms_p50_two_pass": f"{np.percentile(ms2, 50):.0f}",
                     "noise_triggered": "", "noise_accepted": ""})
    return rows


# ------------------------------------------------------------------ FLEURS segments
def read_segments(paths: list[Path]) -> dict:
    """(hint, snr, clip, kind) -> [row, ...] in order, filter on only."""
    out: dict = {}
    for p in paths:
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("filter") == "on":
                    out.setdefault((r["hint"], r["snr_db"], r["clip"], r["kind"]), []).append(r)
    return out


def sim_fleurs(segs: dict, pass2: str, glossary, wnorm) -> list[dict]:
    rows = []
    for snr in dict.fromkeys(k[1] for k in segs if k[0] == "off"):
        trig = acc = wrong = noise_t = noise_a = 0
        extra, ms1, ms2 = [], [], []
        hyp1: dict = {}
        hyp2: dict = {}
        refs: dict = {}
        for (hint, s, clip, kind), r1s in segs.items():
            if hint != "off" or s != snr:
                continue
            r2s = segs.get((pass2, s, clip, kind), [])
            if len(r2s) != len(r1s):
                continue  # segmentation differs: not comparable (does not happen with the same VAD)
            for a, b in zip(r1s, r2s):
                t = near_terms(a["text"], glossary)
                ok = bool(t) and accept(a["text"], b["text"], t, glossary)
                final = b["text"] if ok else a["text"]
                if kind == "noise":
                    noise_t, noise_a = noise_t + bool(t), noise_a + ok
                    continue
                trig, acc = trig + bool(t), acc + ok
                if ok and {e.target for _x, _y, e in glossary.find(final)} - {
                        e.target for _x, _y, e in glossary.find(a["ref"])}:
                    wrong += 1
                extra.append(float(b["asr_ms"]) if t else 0.0)
                ms1.append(float(a["asr_ms"]))
                ms2.append(float(a["asr_ms"]) + extra[-1])
                if kind == "speech":
                    hyp1.setdefault(clip, []).append(a["text"])
                    hyp2.setdefault(clip, []).append(final)
                    refs[clip] = a["ref"]
        clips = sorted(refs, key=int)
        w1 = nb.db.error_rates([wnorm(refs[c]) for c in clips], [wnorm(" ".join(hyp1[c])) for c in clips])[0]
        w2 = nb.db.error_rates([wnorm(refs[c]) for c in clips], [wnorm(" ".join(hyp2[c])) for c in clips])[0]
        rows.append({"data": "fleurs+demand", "condition": snr, "pass2": pass2, "units": len(ms1), "triggered": trig,
                     "accepted": acc, "names_expected": "", "names_pass1": "", "names_two_pass": "",
                     "names_pass2_alone": "", "false_pass1": "", "false_two_pass": "", "traps_triggered": "",
                     "traps_accepted": "", "wrong_accepted": wrong, "wer_pass1": f"{w1:.4f}",
                     "wer_two_pass": f"{w2:.4f}", "extra_ms_total": f"{sum(extra):.0f}",
                     "extra_ms_per_trigger": f"{sum(extra) / trig:.0f}" if trig else "0",
                     "ms_p50_pass1": f"{np.percentile(ms1, 50):.0f}" if ms1 else "",
                     "ms_p50_two_pass": f"{np.percentile(ms2, 50):.0f}" if ms2 else "",
                     "noise_triggered": noise_t, "noise_accepted": noise_a})
    return rows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--names-dir", type=Path, default=rn.DEFAULT_OUT)
    p.add_argument("--segments", type=Path, action="append", default=[], help="asr_bench --segments-out TSV")
    p.add_argument("--pass2", default="prompt,hotwords", help="hint modes used as pass 2")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    glossary = ab.hint_glossary("en", "vi")
    wnorm = ab.whisper_normalizer("en")
    names_dir = args.names_dir.expanduser()
    sentences = {c["clip"]: c["text"] for c in rn.read_manifest(names_dir).values()} if names_dir.is_dir() else {}
    segs = read_segments(args.segments) if args.segments else {}
    rows = []
    for mode in [m.strip() for m in args.pass2.split(",") if m.strip()]:
        if (names_dir / f"results_{mode}.tsv").is_file():
            rows += sim_recordings(names_dir, mode, glossary, wnorm, sentences)
        if any(k[0] == mode for k in segs):
            rows += sim_fleurs(segs, mode, glossary, wnorm)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print("  ".join(f"{c}={r[c]}" for c in COLUMNS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
