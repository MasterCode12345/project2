"""Edge TTS: four ways to handle a slow or failing service, side by side (plan-pair-en-vi.md §5.1).

The app's own ``tts.synthesize_with_policy`` around the app's ``EdgeTTS``, for each voice:

* ``a`` (``off``): one plain request, as the app does today;
* ``b`` (``retry``): no first audio within ``--first-audio-s`` -> cancelled and one more request
  (also after ``NoAudioReceived`` or the cap);
* ``c`` (``hedge``): at ``--first-audio-s`` without audio a second request goes next to the first,
  which keeps running; the first to finish with audio wins;
* ``d`` (``hedge`` + macOS backup): as ``c``; a segment whose requests all fail is read by the built-in
  macOS voice of its language (``tts.MacSayTTS``: Linh for Vietnamese, Samantha for English)
  instead of being lost (asked 2026-12-06);
* ``e`` (engine ``macos``): no request to Edge at all, the macOS voice reads every segment (the app's
  ``--tts-engine macos``; asked 2026-12-06). It says **the sentences of ``d``** (the ones ``d`` has
  in a run of the arms ``a,b,c,d``; ``--arms e`` alone with the same ``--offset``/``--sentences``
  gives exactly ``d``'s sentences of such a run), so ``d`` and ``e`` compare on the same texts;
  ``say`` is local, a sentence said before is no easier.

``b``, ``c`` and ``d`` cap **every request** at ``--cap-s``, counted from that request's own start (audio
started or not); there is no cap for the segment as a whole. Worst case per segment, from the
start of its TTS: ``b`` 2 x ``--cap-s`` (two requests whose audio started then stalled; 2 x
``--first-audio-s`` when neither sends audio); ``c`` ``--first-audio-s`` + ``--cap-s`` (the hedge
is sent at ``--first-audio-s`` and keeps its whole cap: with 2.5 / 5 s it may run to 7.5 s).
``d``: ``c``'s worst case + the macOS voice's own time. ``a`` has no cap, as today. A segment whose
requests all fail is lost (``d``: only if the macOS voice fails too). The arms take turns (the order rotates segment by
segment) and the voices alternate, so they share the network and the service's state; ``--gap-s``
between segments. The service appears to keep what it synthesised (a sentence said once comes back
fast), so **every segment says a sentence never sent before**: each arm has sentences of its own,
``--offset`` skips the FLEURS ones earlier benches used and ``--vivos-prompts`` /
``--vivos-offset`` give fresh Vietnamese ones (VIVOS train). ``--vi-argos`` instead gives the
Vietnamese voice what the app would say in en->vi: the app's Argos en->vi translation of the
English sentences (FLEURS en, from ``--offset``), made before the first request (2026-12-06:
HoaiMy failed most VIVOS sentences, whose text is rebuilt from upper case without punctuation, but
2/30 FLEURS vi sentences the day before; app-like text is the fair test).

Per segment (one CSV row): voice, sentence, arm, outcome (``played``/``lost``), ``tts_ms`` (the
whole TTS stage, what the app's ``tts_ms`` column measures), the extra requests sent and every
request (``attempts``). The summary gives, per voice and arm: segments lost, of those lost
because a request reached the cap (``lost_cap``), segments the service failed (``failed``: lost, or
for ``d`` read by the backup voice), segments read by the backup voice (``backup``), ``tts_ms``
p50/p95/max of the played ones, played segments longer than the cap (for ``a``: what a cap would have
cut), extra requests to the service.

    uv run python eval/tts_retry_bench.py --offset 30 --sentences 55 \\
        --vivos-prompts ~/data/vivos/train/prompts.txt --vivos-offset 6000 --out results/tts_policies_m6.csv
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

import tts_bench as tb  # noqa: E402

VOICES = {"en-US-AriaNeural": "~/data/fleurs_en/test.tsv", "vi-VN-HoaiMyNeural": "~/data/fleurs_vi/test.tsv"}
ARMS = {"a": "off", "b": "retry", "c": "hedge", "d": "hedge", "e": "macos"}
BACKUP_ARMS = {"d"}  # arms whose failed segments are read by the macOS voice
MACOS_ARMS = {"e"}  # arms read by the macOS voice only (no request to Edge)
EDGE_ARMS = [a for a in ARMS if a not in MACOS_ARMS]


def sentence_of(arms: list[str], arm: str, i: int) -> int:
    """Index of the sentence ``arm`` says in round ``i``: no two Edge arms say the same sentence;
    ``e`` says ``d``'s (``d`` as placed in a run of every Edge arm when the run has no Edge arm)."""
    layout = [a for a in arms if a not in MACOS_ARMS] or EDGE_ARMS
    if arm in MACOS_ARMS:
        arm = "d" if "d" in layout else layout[-1]
    return len(layout) * i + layout.index(arm)
COLUMNS = ["wall_time", "voice", "sentence", "chars", "arm", "policy", "order", "outcome", "tts_ms", "extra_requests",
           "attempts", "error", "text"]


def one(synth, text: str, policy: str, first_audio_s: float, cap_s: float | None, fallback=None) -> dict:
    from audio_translator.tts import TTSFailed, extra_requests, format_attempts, synthesize_with_policy, used_fallback

    t0 = time.monotonic()
    try:
        _out, attempts = synthesize_with_policy(synth, text, policy=policy, first_audio_timeout_s=first_audio_s,
                                                call_timeout_s=cap_s, fallback=fallback)
        outcome, err = ("backup" if used_fallback(attempts) else "played"), ""
    except TTSFailed as fail:
        attempts, outcome, err = fail.attempts, "lost", f"{type(fail.last).__name__}: {fail.last}"[:160]
    return {"outcome": outcome, "tts_ms": round((time.monotonic() - t0) * 1000.0, 1),
            "extra_requests": extra_requests(attempts), "attempts": format_attempts(attempts), "error": err}


def summarize(rows: list[dict], cap_s: float = 5.0) -> str:
    lines = [f"{'voice':20s} {'arm':13s} {'n':>4s} {'lost':>5s} {'lost%':>6s} {'lost_cap':>8s} {'failed':>7s} "
             f"{'failed%':>7s} {'backup':>6s} {'p50':>6s} {'p95':>6s} {'max':>7s} {'>cap':>5s} {'extra':>6s} {'saved':>6s}"
             f"  (ms of played segments, backup voice included; failed = every request to the service failed; "
             f">cap = played in more than {cap_s:g} s; extra = requests sent after the first; saved = played "
             f"thanks to the extra one)"]
    for voice in sorted({r["voice"] for r in rows}):
        for arm, policy in ARMS.items():
            mine = [r for r in rows if r["voice"] == voice and r["arm"] == arm]
            if not mine:
                continue
            played = np.array([float(r["tts_ms"]) for r in mine if r["outcome"] in ("played", "backup")])
            lost = len(mine) - played.size
            backup = sum(1 for r in mine if r["outcome"] == "backup")
            failed = lost + backup
            extra = sum(int(r["extra_requests"]) for r in mine)
            saved = sum(1 for r in mine if int(r["extra_requests"]) and r["outcome"] == "played"
                        and not r["attempts"].split("; ")[0].startswith("ok"))
            lost_cap = sum(1 for r in mine if r["outcome"] in ("lost", "backup") and " cap " in f" {r['attempts']}")
            over = int((played > cap_s * 1000.0).sum())
            pct = (lambda q: f"{np.percentile(played, q):6.0f}") if played.size else (lambda q: "     -")
            kind = "macos-only" if arm in MACOS_ARMS else policy + ("+macos" if arm in BACKUP_ARMS else "")
            name = f"{arm} {kind}"
            lines.append(f"{voice:20s} {name:13s} {len(mine):4d} {lost:5d} {100 * lost / len(mine):5.1f}% "
                         f"{lost_cap:8d} {failed:7d} {100 * failed / len(mine):6.1f}% {backup:6d} {pct(50)} {pct(95)} "
                         f"{played.max() if played.size else 0:7.0f} {over:5d} {extra:6d} {saved:6d}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--voices", default=",".join(VOICES))
    p.add_argument("--sentences", type=int, default=70, help="segments per voice and arm")
    p.add_argument("--first-audio-s", type=float, default=2.5, help="b/c/d: first-audio deadline")
    p.add_argument("--cap-s", type=float, default=5.0, help="b/c/d: cap of every request")
    p.add_argument("--arms", default=",".join(EDGE_ARMS), help="comma list of a, b, c, d, e")
    p.add_argument("--gap-s", type=float, default=3.0)
    p.add_argument("--offset", type=int, default=0, help="skip the first FLEURS sentences (already sent)")
    p.add_argument("--vivos-prompts", type=Path, default=None,
                   help="Vietnamese sentences from VIVOS prompts.txt instead of FLEURS vi")
    p.add_argument("--vivos-offset", type=int, default=0, help="skip the first VIVOS sentences")
    p.add_argument("--vi-argos", action="store_true",
                   help="Vietnamese sentences = the app's Argos en->vi translation of the FLEURS en ones")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--summary", action="store_true", help="only summarise --out")
    args = p.parse_args(argv)

    if args.summary:
        with open(args.out, newline="", encoding="utf-8") as f:
            print(summarize(list(csv.DictReader(f)), args.cap_s))
        return 0

    from audio_translator.languages import get_language
    from audio_translator.tts import EdgeTTS, MacSayTTS

    voices = [v.strip() for v in args.voices.split(",") if v.strip()]
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    if not set(arms) <= set(ARMS):
        raise SystemExit(f"--arms: choose from {', '.join(ARMS)}")
    backups = {}
    if set(arms) & (BACKUP_ARMS | MACOS_ARMS):
        for v in voices:
            backups[v] = MacSayTTS(get_language(v[:2]).macos_voice, v[:2])
            why = backups[v].check()
            if why:
                raise SystemExit(f"arms d/e: {why}")

    english = tb.fleurs_sentences(Path(VOICES["en-US-AriaNeural"]).expanduser(), limit=10_000)[args.offset:]

    def argos_vi(texts):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from mt_bench import default_argos_package

        from audio_translator.translate import OfflineTranslator

        tr = OfflineTranslator(default_argos_package("en", "vi"))
        tr.load()
        t0 = time.monotonic()
        out = [tr.translate(t).strip() for t in texts]
        print(f"Argos en->vi: {len(out)} sentences in {time.monotonic() - t0:.1f} s (before any request)", flush=True)
        return out

    def source(v):
        if v.startswith("vi-") and args.vi_argos:
            return argos_vi(english[:need])
        if v.startswith("vi-") and args.vivos_prompts is not None:
            return tb.vivos_sentences(args.vivos_prompts.expanduser())[args.vivos_offset:]
        return tb.fleurs_sentences(Path(VOICES[v]).expanduser(), limit=10_000)[args.offset:]

    need = max(sentence_of(arms, a, args.sentences - 1) for a in arms) + 1
    texts = {v: source(v) for v in voices}
    for v in voices:
        if len(texts[v]) < need:
            raise SystemExit(f"{v}: {len(texts[v])} fresh sentences, {need} needed")
    synths = {v: EdgeTTS(v) for v in voices}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    rows, first = [], True
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for i in range(args.sentences):
            order = arms[i % len(arms):] + arms[:i % len(arms)]
            for v in voices:
                for k, arm in enumerate(order):
                    if not first:
                        time.sleep(args.gap_s)
                    first = False
                    j = sentence_of(arms, arm, i)
                    policy = ARMS[arm]
                    backup = backups[v] if arm in BACKUP_ARMS else None
                    if arm in MACOS_ARMS:  # one plain call of the macOS voice, as the app's engine macos
                        result = one(backups[v], texts[v][j], "off", args.first_audio_s, None)
                    else:
                        result = one(synths[v], texts[v][j], policy, args.first_audio_s,
                                     None if policy == "off" else args.cap_s, backup)
                    row = {"wall_time": datetime.now().isoformat(timespec="milliseconds"), "voice": v,
                           "sentence": j, "chars": len(texts[v][j]), "text": texts[v][j], "arm": arm,
                           "policy": policy, "order": k, **result}
                    w.writerow(row)
                    f.flush()
                    rows.append(row)
                    print(f"{v:20s} {i:3d} {arm} {policy:5s} {row['outcome']:6s} {row['tts_ms']:>8} ms  "
                          f"{row['attempts']}", flush=True)
    print()
    print(summarize(rows, args.cap_s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
