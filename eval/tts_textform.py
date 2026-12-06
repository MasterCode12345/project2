"""Does the form of a Vietnamese text make HoaiMy fail? (plan-pair-en-vi.md §5.1, asked 2026-12-06)

The spacing probe sent VIVOS train prompts rebuilt from upper case without punctuation (lower case,
first letter capital, a final period: ``tts_bench.vivos_sentences``), and HoaiMy sent no audio for
most of them, while 28/30 FLEURS vi sentences (written with casing and punctuation) worked the day
before. ``build`` writes a ``tts_probe.py texts`` TSV of four groups, interleaved so that the
service's state drifts over all of them alike:

* ``A`` *failed, restored*: ``--n`` sentences HoaiMy failed in the probe (``--probe-csv``), with
  casing and punctuation predicted again by the app's restorer (``vibert-capu``, as the app does
  for Vietnamese ASR text);
* ``B`` *new, probe form*: ``--n`` VIVOS sentences never sent, in the probe's form;
* ``C`` *failed, unchanged* (control): the same sentences as ``A``, sent again as in the probe;
* ``D`` *new, restored* (control): ``--n`` other VIVOS sentences never sent, restored.

``A`` vs ``C`` holds the sentence fixed and changes the form; ``D`` vs ``B`` does the same on
sentences never sent. ``summary`` counts failures per group from the probe CSV.

    uv run python eval/tts_textform.py build --probe-csv results/tts_probe_spacing_fresh.csv \\
        --vivos-prompts ~/data/vivos/train/prompts.txt --out results/tts_textform_texts.tsv
    uv run python eval/tts_probe.py texts --voice vi-VN-HoaiMyNeural --texts results/tts_textform_texts.tsv \\
        --tries 1 --gap-s 5 --out results/tts_textform.csv
    uv run python eval/tts_textform.py summary --csv results/tts_textform.csv
"""

from __future__ import annotations

import argparse
import collections
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import tts_bench as tb  # noqa: E402

GROUPS = {"A": "failed, restored", "B": "new, probe form", "C": "failed, unchanged", "D": "new, restored"}


def build(args) -> int:
    from audio_translator.restore import make_restorer

    vivos = tb.vivos_sentences(args.vivos_prompts.expanduser())
    with open(args.probe_csv, newline="", encoding="utf-8") as f:
        failed_ids = [int(r["text_id"]) for r in csv.DictReader(f)
                      if r["voice"] == "vi-VN-HoaiMyNeural" and r["outcome"] != "ok"]
    failed = [vivos[args.probe_offset + i] for i in failed_ids][:args.n]
    if len(failed) < args.n:
        print(f"only {len(failed)} failed sentences in {args.probe_csv}", flush=True)
    new_b = vivos[args.new_offset:args.new_offset + args.n]
    new_d = vivos[args.new_offset + args.n:args.new_offset + 2 * args.n]
    restore = make_restorer("vibert-capu")

    def restored(text: str) -> str:  # the app restores ASR text: lower case, no punctuation
        return restore(text.rstrip(".").lower(), "vi")

    groups = {"A": [restored(t) for t in failed], "B": new_b, "C": failed, "D": [restored(t) for t in new_d]}
    rows = []
    for k in range(max(len(v) for v in groups.values())):
        for g, texts in groups.items():
            if k < len(texts):
                rows.append((f"{g}{k:02d}", texts[k]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("# id<TAB>text: A failed+restored, B new probe form, C failed unchanged, D new+restored "
                "(eval/tts_textform.py)\n")
        for tid, text in rows:
            f.write(f"{tid}\t{text}\n")
    for k in range(min(3, len(failed))):
        print(f"C: {failed[k]}\nA: {groups['A'][k]}\n", flush=True)
    print(f"wrote {len(rows)} texts to {args.out}")
    return 0


def summary(args) -> int:
    with open(args.csv, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    by = collections.defaultdict(collections.Counter)
    for r in rows:
        by[r["text_id"][0]][r["outcome"]] += 1
    print(f"{'group':28s} {'n':>3s} {'failed':>6s} {'failed%':>7s}")
    for g, name in GROUPS.items():
        c = by.get(g, collections.Counter())
        n = sum(c.values())
        bad = n - c.get("ok", 0)
        print(f"{g} {name:26s} {n:3d} {bad:6d} {100 * bad / n if n else 0:6.1f}%")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--probe-csv", type=Path, required=True)
    b.add_argument("--probe-offset", type=int, default=5100, help="the probe's --vivos-offset")
    b.add_argument("--vivos-prompts", type=Path, required=True)
    b.add_argument("--new-offset", type=int, default=7000, help="first VIVOS sentence never sent")
    b.add_argument("--n", type=int, default=20)
    b.add_argument("--out", type=Path, required=True)
    s = sub.add_parser("summary")
    s.add_argument("--csv", type=Path, required=True)
    args = p.parse_args(argv)
    return build(args) if args.cmd == "build" else summary(args)


if __name__ == "__main__":
    sys.exit(main())
