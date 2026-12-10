"""Speech of the vi->fr/zh/ja/ko pairs (plan-pairs-vi-x.md §3): Edge reliability and macOS voices.

``texts``: what the app would say. The FLEURS vi sentences (from ``--offset``, references) and the term
sentences of ``eval/data/mt_glossary_vi_en.tsv`` translated by each pair's translator with its
glossary -> ``--texts`` TSV (target, kind, id, text). English (vi->en) is made too, for Aria.

``edge``: one plain request per sentence (way (a): what the service itself does, no second request, no
backup), ``--sentences`` sentences per voice never sent before, ``--gap-s`` apart, the voices taking turns
with Aria as a control. One row per sentence: ok or the failure, ``tts_ms``. Nothing else runs
meanwhile.

``macos``: the app's ``MacSayTTS`` per voice on the shortest and the longest sentences (``--n`` each,
``--n-multi`` for the multilingual voices) and, for the standard voices, the term sentences. ``synth_ms``
as the app's TTS stage sees it (one untimed call first), failures, the length of the audio.

``readback``: every macOS sentence is then transcribed with Whisper
``small`` in its language and compared with the text (both normalised): character error rate, and
``cut`` = less than 70 % of the text came back. It measures whether the whole sentence is read and
understandable to a recogniser, not how natural the voice is; digits read out count as errors.

    uv run --group eval python eval/tts_pairs_bench.py texts --texts results/tts_pairs_texts.tsv
    uv run --group eval python eval/tts_pairs_bench.py edge --texts results/tts_pairs_texts.tsv --out results/tts_edge_pairs_m6.csv
    uv run --group eval python eval/tts_pairs_bench.py macos --texts results/tts_pairs_texts.tsv --out results/tts_macos_pairs_m6.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import mt_bench as mb  # noqa: E402

from audio_translator.languages import LANGUAGES, normalize, pair_profile  # noqa: E402
from audio_translator.script_text import count_units  # noqa: E402
from audio_translator.tts import EdgeTTS, MacSayTTS, TTSFailed, format_attempts, synthesize_with_policy  # noqa: E402

TARGETS = ("fr", "zh", "ja", "ko")
MULTI = ("Eddy", "Flo", "Reed", "Rocko", "Sandy", "Shelley", "Grandma", "Grandpa")
STANDARD = {"fr": ("Thomas", "Jacques"), "zh": ("Tingting",), "ja": ("Kyoko",), "ko": ("Yuna",)}
EDGE_COLUMNS = ["wall_time", "target", "voice", "id", "units", "outcome", "tts_ms", "attempts", "text"]
MAC_COLUMNS = ["wall_time", "target", "voice", "kind", "id", "units", "outcome", "synth_ms", "audio_s", "cer", "cut",
               "text", "readback"]


def read_texts(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def make_texts(args) -> int:
    from audio_translator.glossary import Glossary, GlossaryTranslator

    src = mb._read_fleurs_tsv(args.fleurs_vi.expanduser() / "test.tsv")
    # not the recordings of the latency bench: Edge must never have said these sentences
    import asr_bench as ab

    played = {cols[0] for cols in ab.fleurs_rows(args.fleurs_vi.expanduser(), 140)[100:]}
    ids = [i for i in sorted(src, key=mb._id_key) if i not in played][args.offset:args.offset + args.n_texts]
    rows = [line.split("\t") for line in (Path(__file__).parent / "data/mt_glossary_vi_en.tsv")
            .read_text(encoding="utf-8").splitlines() if line and not line.startswith("#") and not line.startswith("id\t")]
    terms = [(r[0], r[3]) for r in rows if len(r) > 5 and r[5]]
    chosen = dict(kv.split("=") for kv in args.translators.split(",") if kv)
    out = []
    for target in ("en", *TARGETS):
        prof = pair_profile("vi", target)
        name = chosen.get(target, prof.translator)
        backend = mb.argos_backend([mb.default_argos_package(a.source, a.target) for a in prof.argos_route]) \
            if name == "offline" else mb.ct2_model_backend(name)
        _, inner = mb.build_translator(backend, "vi", target)
        tr = GlossaryTranslator(inner, Glossary.load("vi", target)[0], prof.glossary_placeholder or "zqx",
                                latin_target=prof.target_script == "latin")
        for kind, items in (("sentence", [(i, src[i][0]) for i in ids]), ("term", terms)):
            out += [{"target": target, "kind": kind, "id": i, "text": tr.translate(s)} for i, s in items]
        print(f"vi->{target} ({name}): {len(ids)} sentences, {len(terms)} term sentences, {tr.stats}", flush=True)
    with open(args.texts, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["target", "kind", "id", "text"], delimiter="\t")
        w.writeheader()
        w.writerows(out)
    return 0


def pct(values, p) -> str:
    return f"{np.percentile(values, p):.0f}" if len(values) else "-"


def summarize_edge(path: Path) -> None:
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    print("voice | sentences | failed | % | tts_ms p50 | p95 | max")
    for v in dict.fromkeys(r["voice"] for r in rows):
        mine = [r for r in rows if r["voice"] == v]
        ok = [float(r["tts_ms"]) for r in mine if r["outcome"] == "ok"]
        bad = len(mine) - len(ok)
        print(f"{v} | {len(mine)} | {bad} | {100 * bad / len(mine):.1f} | {pct(ok, 50)} | {pct(ok, 95)} | {pct(ok, 100)}")


def edge(args) -> int:
    texts = read_texts(args.texts)
    targets = [t for t in args.targets.split(",") if t]
    voices = {t: (args.voice if args.voice and args.voice.startswith(t + "-") else LANGUAGES[t].edge_voice) for t in targets}
    sent = set()
    new = not args.out.exists()
    if not new:  # a second run adds sentences: never one sent before
        sent = {(r["voice"], r["id"]) for r in csv.DictReader(open(args.out, encoding="utf-8"))}
    queues = {t: [r for r in texts if r["target"] == t and r["kind"] == "sentence" and (voices[t], r["id"]) not in sent]
              [:args.sentences] for t in targets}
    synths = {t: EdgeTTS(voices[t]) for t in targets}
    synths["en"] = synths.get("en") or EdgeTTS(LANGUAGES["en"].edge_voice)
    import edge_tts  # noqa: F401 - the lazy import is not the service's time
    with open(args.out, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, EDGE_COLUMNS)
        if new:
            w.writeheader()
        for k in range(args.sentences):
            order = targets[k % len(targets):] + targets[:k % len(targets)]
            for t in order:
                if k >= len(queues[t]):
                    continue
                r = queues[t][k]
                t0 = time.perf_counter()
                try:
                    _, attempts = synthesize_with_policy(synths[t], r["text"], policy="off")
                    outcome = "ok"
                except TTSFailed as fail:
                    attempts, outcome = fail.attempts, fail.attempts[0].outcome
                ms = (time.perf_counter() - t0) * 1000
                w.writerow({"wall_time": datetime.now().isoformat(timespec="seconds"), "target": t, "voice": voices[t],
                            "id": r["id"], "units": count_units(r["text"], t), "outcome": outcome, "tts_ms": f"{ms:.0f}",
                            "attempts": format_attempts(attempts), "text": r["text"]})
                f.flush()
                if outcome != "ok":
                    print(f"{voices[t]} {r['id']}: {outcome} after {ms:.0f} ms", flush=True)
                time.sleep(args.gap_s)
    summarize_edge(args.out)
    return 0


def pick(rows: list[dict], target: str, n: int) -> dict[str, list[dict]]:
    """The ``n`` shortest and the ``n`` longest sentences of the target."""
    mine = sorted((r for r in rows if r["target"] == target and r["kind"] == "sentence" and r["text"].strip()),
                  key=lambda r: count_units(r["text"], target))
    return {"short": mine[:n], "long": mine[-n:]}


class Readback:
    def __init__(self) -> None:
        from faster_whisper import WhisperModel

        self.model = WhisperModel("small", device="cpu", compute_type="int8")

    def __call__(self, pcm: np.ndarray, rate: int, lang: str) -> str:
        import soxr

        x = soxr.resample(pcm, rate, 16000).astype(np.float32)
        segments, _ = self.model.transcribe(x, language=lang, beam_size=5, condition_on_previous_text=False)
        return "".join(s.text for s in segments).strip()

    def score(self, text: str, heard: str, lang: str) -> tuple[float, bool]:
        import jiwer

        ref, hyp = ("".join(normalize(x, lang).split()) for x in (text, heard))
        return float(jiwer.cer(ref, hyp)) if ref else 0.0, len(hyp) < 0.7 * len(ref)


def summarize_macos(path: Path) -> None:
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    print("target | voice | kind | n | failed | ms p50 | p95 | max | CER p50 | CER mean | cut")
    for key in dict.fromkeys((r["target"], r["voice"], r["kind"]) for r in rows):
        mine = [r for r in rows if (r["target"], r["voice"], r["kind"]) == key]
        ok = [r for r in mine if r["outcome"] == "ok"]
        ms, cer = [float(r["synth_ms"]) for r in ok], [float(r["cer"]) for r in ok if r["cer"]]
        print(" | ".join([*key, str(len(mine)), str(len(mine) - len(ok)), pct(ms, 50), pct(ms, 95), pct(ms, 100),
                          f"{np.median(cer):.3f}" if cer else "-", f"{np.mean(cer):.3f}" if cer else "-",
                          str(sum(r["cut"] == "1" for r in ok))]))


def macos(args) -> int:
    texts = read_texts(args.texts)
    back = None if args.no_readback else Readback()
    rows, audio = [], []
    for target in [t for t in args.targets.split(",") if t in STANDARD]:
        for voice in (*STANDARD[target], *MULTI):
            synth = MacSayTTS(voice, target, locale=LANGUAGES[target].macos_locale)
            why = synth.check()
            if why:
                print(f"{voice} {target}: left out: {why}", flush=True)
                continue
            standard = voice in STANDARD[target]
            sets = pick(texts, target, args.n if standard else args.n_multi)
            if standard:
                sets["term"] = [r for r in texts if r["target"] == target and r["kind"] == "term"]
            synth.synthesize(sets["short"][0]["text"])  # the voice's first call is slower
            for kind, items in sets.items():
                for r in items:
                    t0 = time.perf_counter()
                    try:
                        pcm, rate = synth.synthesize(r["text"])
                        outcome = "ok"
                    except Exception as exc:  # noqa: BLE001 - every failure is a row
                        pcm, rate, outcome = None, 0, str(exc)[:80]
                    ms = (time.perf_counter() - t0) * 1000
                    rows.append({"wall_time": datetime.now().isoformat(timespec="seconds"), "target": target, "voice": voice,
                                 "kind": kind, "id": r["id"], "units": count_units(r["text"], target), "outcome": outcome,
                                 "synth_ms": f"{ms:.0f}", "audio_s": f"{len(pcm) / rate:.2f}" if rate else "",
                                 "text": r["text"]})
                    audio.append((pcm, rate))
            print(f"{voice} {target}: done", flush=True)
    for row, (pcm, rate) in zip(rows, audio):  # afterwards: Whisper must not slow `say` down
        if back is not None and rate:
            row["readback"] = back(pcm, rate, row["target"])
            cer, cut = back.score(row["text"], row["readback"], row["target"])
            row["cer"], row["cut"] = f"{cer:.4f}", int(cut)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, MAC_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    summarize_macos(args.out)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("what", choices=["texts", "edge", "macos", "summary"])
    p.add_argument("--texts", type=Path, default=Path("results/tts_pairs_texts.tsv"))
    p.add_argument("--fleurs-vi", type=Path, default=Path("~/data/fleurs_vi"))
    p.add_argument("--offset", type=int, default=200, help="skip these FLEURS ids")
    p.add_argument("--n-texts", type=int, default=100)
    p.add_argument("--translators", default="", help="e.g. fr=offline,zh=nllb-600m (default: each pair's)")
    p.add_argument("--targets", default="fr,zh,ja,ko,en")
    p.add_argument("--voice", default=None, help="edge: this voice instead of its language's default")
    p.add_argument("--sentences", type=int, default=30, help="edge: sentences per voice")
    p.add_argument("--gap-s", type=float, default=3.0)
    p.add_argument("--n", type=int, default=30, help="macos: short and long sentences per standard voice")
    p.add_argument("--n-multi", type=int, default=10, help="the same for the multilingual voices")
    p.add_argument("--no-readback", action="store_true")
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args(argv)
    if args.what == "texts":
        return make_texts(args)
    if args.out is None:
        p.error("--out is needed")
    if args.what == "summary":
        head = open(args.out, encoding="utf-8").readline()
        (summarize_macos if "synth_ms" in head else summarize_edge)(args.out)
        return 0
    return edge(args) if args.what == "edge" else macos(args)


if __name__ == "__main__":
    sys.exit(main())
