"""Compare translation backends sentence by sentence (plan-pairs-vi-x.md §2).

Reads samples files of ``eval/mt_bench.py`` made with ``--n-samples`` = every sentence, and for one
condition (default: the app's path, ``asr_seg`` restored with vibert-capu) prints per target:

* corpus chrF of each backend and, against the best one, the paired bootstrap of the difference:
  the sentences are drawn again ``--resamples`` times (seed 0); ``[low, high]`` is the 95 % interval.
  When it contains 0 the two backends are not told apart by these sentences;
* ``unk``: outputs with an unknown-token mark; ``placeholder``: with anything like ZQX;
* ``short`` / ``long``: output length under half / over twice the length the reference suggests (cut
  or run-on translations), length in characters without spaces;
* ``trad`` (Chinese): outputs with at least one traditional-only character (in Big5, not in GB 2312);
* ``latin`` (Chinese, Japanese, Korean): outputs with no character of the target script at all.

    uv run --group eval python eval/mt_compare.py results/mt_vi_*_samples.tsv --out results/mt_vi_x_compare.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

import numpy as np

SCRIPT = {"zh": r"[一-鿿]", "ja": r"[぀-ヿ一-鿿]", "ko": r"[가-힯]"}
COLUMNS = ["target", "backend", "n", "chrf", "diff_to_best", "ci_low", "ci_high", "same_as_best", "unk", "placeholder",
           "short", "long", "trad", "latin"]


def encodable(ch: str, codec: str) -> bool:
    try:
        ch.encode(codec)
        return True
    except UnicodeEncodeError:
        return False


def traditional(text: str) -> bool:
    return any("一" <= c <= "鿿" and encodable(c, "big5") and not encodable(c, "gb2312") for c in text)


def chrf_stats(hyps: list[str], refs: list[str]) -> np.ndarray:
    """Per-sentence n-gram counts of sacrebleu's chrF2; their sum gives the corpus score."""
    from sacrebleu.metrics import CHRF

    m = CHRF()
    return np.array([m._extract_corpus_statistics([h], [[r]])[0] for h, r in zip(hyps, refs)], dtype=np.int64)


def chrf_of(stats: np.ndarray) -> float:
    from sacrebleu.metrics import CHRF

    return CHRF()._compute_f_score(stats.sum(axis=0).tolist())


def flags(target: str, hyps: list[str], refs: list[str]) -> dict[str, int | str]:
    size = lambda s: len("".join(s.split()))  # noqa: E731
    ratio = np.array([size(h) / max(1, size(r)) for h, r in zip(hyps, refs)])
    mid = float(np.median(ratio))
    return {"unk": sum("<unk>" in h or "⁇" in h for h in hyps),
            "placeholder": sum(bool(re.search(r"ZQ|QX|ＺＱ", h)) for h in hyps),
            "short": int((ratio < 0.5 * mid).sum()), "long": int((ratio > 2 * mid).sum()),
            "trad": sum(map(traditional, hyps)) if target == "zh" else "",
            "latin": sum(not re.search(SCRIPT[target], h) for h in hyps) if target in SCRIPT else ""}


def compare(target: str, rows: list[dict], resamples: int, seed: int = 0) -> list[dict]:
    by = {}
    for r in rows:
        by.setdefault(r["backend"], {})[r["id"]] = r
    ids = sorted(set.intersection(*(set(v) for v in by.values())))
    refs = [next(iter(by.values()))[i]["reference"] for i in ids]
    hyps = {b: [v[i]["hypothesis"] for i in ids] for b, v in by.items()}
    stats = {b: chrf_stats(h, refs) for b, h in hyps.items()}
    score = {b: chrf_of(s) for b, s in stats.items()}
    best = max(score, key=score.get)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(ids), size=(resamples, len(ids)))
    boot = {b: np.array([chrf_of(s[d]) for d in draws]) for b, s in stats.items()}
    out = []
    for b in sorted(score, key=score.get, reverse=True):
        diff = boot[b] - boot[best]
        low, high = np.percentile(diff, [2.5, 97.5])
        out.append({"target": target, "backend": b, "n": len(ids), "chrf": f"{score[b]:.2f}",
                    "diff_to_best": f"{score[b] - score[best]:.2f}", "ci_low": f"{low:.2f}", "ci_high": f"{high:.2f}",
                    "same_as_best": "yes" if b == best or low <= 0 <= high else "no", **flags(target, hyps[b], refs)})
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("samples", type=Path, nargs="+")
    p.add_argument("--condition", default="asr_seg")
    p.add_argument("--restore", default="vibert-capu")
    p.add_argument("--resamples", type=int, default=1000)
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args(argv)
    result = []
    for path in args.samples:
        target = re.search(r"mt_vi_([a-z]{2})", path.name).group(1)
        with open(path, newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f, delimiter="\t")
                    if r["condition"] == args.condition and r["restore"] == args.restore and r["hypothesis"] != "<FAILED>"]
        if rows:
            result += compare(target, rows, args.resamples)
    w = csv.DictWriter(sys.stdout, fieldnames=COLUMNS, delimiter="\t")
    w.writeheader()
    w.writerows(result)
    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
