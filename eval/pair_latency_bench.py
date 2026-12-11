"""Processing latency of the two pairs, interleaved, through one real session (plan-pair-en-vi.md §9).

One ``Orchestrator`` with the app's real parts (Silero, ModelManager + the pairs' models, filter,
restorer, glossary, Argos, **Edge TTS over the network**); only the devices are fakes. Each round
plays ``--clips`` FLEURS recordings of each pair, switching with ``switch_pair`` (the live switch of
the GUI): vi->en on FLEURS vi, en->vi on FLEURS en. Rounds interleave the pairs so that both see the
same network for TTS. Frames are fed in real time; the next recording starts once every segment of
the previous one is played or dropped.

Processing latency per played segment = ``e2e_ms - playout_wait_ms`` (the time spent waiting for
the previous sentence to finish playing is left out). The report gives p50/p95/mean per pair and per
round, the stage p50s, the drops per reason, and the peak RSS of the process (both pairs' models
loaded). The latency log is kept in ``--out-dir``.

``--en-vi-tts`` (asked 2026-12-06) runs the en->vi recordings once per speech configuration, one
session each, right after the round's vi->en session and on the same recordings (only the speech
differs): ``edge`` = Edge HoaiMy as the app does today (one plain request); ``d`` = hedge (first
audio 2.5 s, cap 5 s per request) + the macOS backup voice (Linh); ``e`` = the macOS voice Linh as
the engine (``--tts-engine macos``, no request to Edge). vi->en always runs as today (Edge Aria,
one plain request). The report keys en->vi by configuration (``en-vi/d``, ``en-vi/e``).

``--pairs vi-en,en-vi,vi-fr,…`` (plan-pairs-vi-x.md §6) runs these pairs instead, each exactly as the app
would (every translator and speech setting left to the pair, ``languages.PAIRS``), one session per pair
and round, the order rotating from round to round; every Vietnamese-source pair plays the same
recordings. The report adds each pair's p50 against vi->en's and anything like a placeholder in a
translation. ``vi-zh:offline`` or ``vi-zh:offline+edge`` runs the pair with another translator and/or
speech engine (a user choice in Settings), as a session of its own, reported as ``vi-zh/offline+edge``.

**Take recordings no earlier bench sent to Edge** (``--offset``): Edge answers a sentence it has read before
about 0.3 s sooner (2026-12-10: the same 99 Chinese sentences, p50 1172 ms the first time, 843 ms the second,
vi->en level in both benches), so a pair on old sentences looks faster than one on new ones.
``sent_before`` counts, per pair, the sentences found in the earlier results of this repository.

    caffeinate -i uv run --group eval python eval/pair_latency_bench.py --rounds 4 --clips 10 \\
        --out-dir results/pair_latency_m6
    caffeinate -i uv run --group eval python eval/pair_latency_bench.py --rounds 4 --clips 10 \\
        --pairs vi-en,en-vi,vi-fr,vi-zh,vi-ja,vi-ko --out-dir results/pair_latency_six_m6
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import resource
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import asr_bench as ab  # noqa: E402
import denoise_bench as db  # noqa: E402
import session_replay as sr  # noqa: E402


def rss_mb() -> float:
    """Peak resident set size of this process so far (macOS reports bytes, Linux KiB)."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024


def clips_of(fleurs: Path, n: int, offset: int) -> list[tuple[str, list[np.ndarray]]]:
    rows = ab.fleurs_rows(fleurs, offset + n)[offset:offset + n]
    out = []
    for cols in rows:
        pcm = np.clip(np.rint(db.read_wav(fleurs / "test" / cols[1])), -32768, 32767).astype(np.int16)
        out.append((cols[1], sr.frames_of(pcm)))
    return out


# Speech configurations of the en->vi sessions (Settings fields, all set: never the pair's default);
# vi->en always runs as "edge", as measured at stop 2. A cap of 0 = no cap.
TTS_CONFIGS = {
    "edge": {"tts_engine": "edge", "tts_policy": "off", "tts_call_timeout_s": 0.0, "tts_fallback": "off",
             "tts_sentence_timeout_s": 0.0},
    "d": {"tts_engine": "edge", "tts_policy": "hedge", "tts_first_audio_timeout_s": 2.5, "tts_call_timeout_s": 5.0,
          "tts_fallback": "macos", "tts_sentence_timeout_s": 0.0},  # as approved 2026-12-06
    "e": {"tts_engine": "macos", "tts_policy": "off", "tts_call_timeout_s": 0.0, "tts_fallback": "off",
             "tts_sentence_timeout_s": 0.0},
}


def plan_round(configs: list[str]) -> list[tuple[tuple[str, str], str]]:
    """The sessions of one round: vi->en as today, then en->vi once per speech configuration."""
    return [(("vi", "en"), "edge")] + [(("en", "vi"), c) for c in configs]


# The speech settings as the app starts them: everything decided by the pair.
TTS_CONFIGS["pair"] = {k: None for k in ("tts_engine", "tts_policy", "tts_call_timeout_s", "tts_fallback",
                                           "tts_sentence_timeout_s")}
PLACEHOLDER = re.compile(r"ZQ|QX|ＺＱ|<unk>|\[\d+\]|__T?\d*|(?<![A-Za-z0-9-])X\d+(?![A-Za-z0-9])", re.IGNORECASE)


def parse_pair(text: str) -> tuple[tuple[str, str], str]:
    """``vi-fr`` -> (("vi", "fr"), "pair"); ``vi-zh:offline+edge`` -> (("vi", "zh"), "offline+edge")."""
    from audio_translator.translate import MT_MODELS

    pair, _, config = text.strip().partition(":")
    source, _, target = pair.partition("-")
    known = {"edge", "macos", "offline", *MT_MODELS}
    if not source or not target or (config and not set(config.split("+")) <= known):
        raise SystemExit(f"--pairs: '{text}' (use vi-fr, or vi-zh:X+Y with X, Y from {', '.join(sorted(known))})")
    return (source, target), config or "pair"


def plan_pairs(pairs: list[tuple[tuple[str, str], str]], round_no: int) -> list[tuple[tuple[str, str], str]]:
    """One session per pair and configuration; each round starts one session later."""
    k = round_no % len(pairs)
    return pairs[k:] + pairs[:k]


def against_vi_en(summary: dict) -> dict:
    """p50 of the processing latency / vi->en's p50, per pair (the limit is 1.2)."""
    base = summary.get("vi-en", {}).get("processing_ms", {}).get("p50")
    return {p: round(v["processing_ms"]["p50"] / base, 3) for p, v in summary.items() if base and v["processing_ms"]}


def sentences_sent(results: Path, skip: Path) -> set[str]:
    """Every sentence spoken by an earlier bench: the latency logs and the TTS benches under ``results``."""
    out = set()
    for path in [*results.glob("pair_latency*/latency.csv"), *results.glob("tts_*.csv")]:
        if path.resolve() == skip.resolve():
            continue
        with open(path, newline="", encoding="utf-8") as f:
            out.update(t.strip() for r in csv.DictReader(f) if (t := r.get("text_en") or r.get("text")))
    return out


def apply_tts(settings, config: str) -> None:
    for k, v in TTS_CONFIGS[config].items():
        setattr(settings, k, v)


def apply_pair(settings, config: str) -> None:
    """The pair's own configuration, with the translator and speech engine that ``config`` names."""
    apply_tts(settings, "pair")
    parts = set() if config == "pair" else set(config.split("+"))
    engine = parts & {"edge", "macos"}
    settings.tts_engine = engine.pop() if engine else None
    translator = parts - {"edge", "macos"}
    settings.translator = translator.pop() if translator else None


def summarize(rows: list[dict]) -> dict:
    def num(r, k):
        v = r.get(k, "")
        return float(v) if v not in ("", None) else None

    out = {}
    for pair in sorted({r["pair"] for r in rows}):
        mine = [r for r in rows if r["pair"] == pair]
        played = [r for r in mine if r["status"] == "played" and num(r, "e2e_ms") is not None]
        proc = np.array([num(r, "e2e_ms") - (num(r, "playout_wait_ms") or 0.0) for r in played])
        stages = {}
        for col in ("segment_ms", "asr_wait_ms", "asr_ms", "restore_ms", "mt_ms", "tts_ms", "playout_wait_ms", "e2e_ms"):
            vals = [x for x in (num(r, col) for r in played) if x is not None]
            if vals:
                stages[col] = round(float(np.percentile(vals, 50)))
        drops = collections.Counter(r.get("reason", "") for r in mine if r["status"] != "played")
        tts = np.array([x for x in (num(r, "tts_ms") for r in played) if x is not None])
        out[pair] = {
            "played": len(played), "dropped": dict(drops),
            "backup_voice": sum("backup voice" in (r.get("detail") or "") for r in played),
            "tts_ms": {"p50": round(float(np.percentile(tts, 50))), "p95": round(float(np.percentile(tts, 95))),
                       "max": round(float(tts.max()))} if tts.size else {},
            "processing_ms": {"p50": round(float(np.percentile(proc, 50))), "p95": round(float(np.percentile(proc, 95))),
                              "mean": round(float(proc.mean()))} if proc.size else {},
            "stage_p50_ms": stages,
        }
    return out


def per_round(rows: list[dict], rounds: dict[str, int]) -> list[tuple[int, str, int, float]]:
    out = collections.defaultdict(list)
    for r in rows:
        if r["status"] == "played" and r.get("e2e_ms"):
            key = (rounds.get(r["session_id"], -1), r["pair"])
            out[key].append(float(r["e2e_ms"]) - float(r.get("playout_wait_ms") or 0.0))
    return [(k[0], k[1], len(v), float(np.percentile(v, 50))) for k, v in sorted(out.items())]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--fleurs-vi", type=Path, default=Path("~/data/fleurs_vi"))
    p.add_argument("--fleurs-en", type=Path, default=Path("~/data/fleurs_en"))
    p.add_argument("--rounds", type=int, default=4)
    p.add_argument("--clips", type=int, default=10, help="recordings per pair per round")
    p.add_argument("--offset", type=int, default=100, help="skip the recordings the ASR bench used")
    p.add_argument("--feed-period", type=float, default=0.03, help="seconds per 30 ms frame (0.03 = real time)")
    p.add_argument("--en-model", default="small.en",
                   help="ASR model of the en->vi sessions (default: small.en, the en row's model since stop 2)")
    p.add_argument("--en-vi-tts", default="edge",
                   help="comma list of the en->vi speech configurations: edge (today), d (hedge + macOS backup), "
                        "e (macOS engine); each is a session of its own on the same recordings")
    p.add_argument("--pairs", default="", help="comma list of pairs (vi-en,en-vi,vi-fr…), each with its own "
                   "defaults; replaces --en-vi-tts")
    p.add_argument("--out-dir", type=Path, required=True)
    args = p.parse_args(argv)
    pairs = [parse_pair(x) for x in args.pairs.split(",") if x.strip()]
    configs = [c.strip() for c in args.en_vi_tts.split(",") if c.strip()]
    if not configs or not set(configs) <= set(TTS_CONFIGS):
        raise SystemExit(f"--en-vi-tts: choose from {', '.join(TTS_CONFIGS)}")

    from audio_translator.config import Settings
    from audio_translator.devices import DeviceInfo
    from audio_translator.models import ERROR, INFO, RESULT, RUNNING, WARNING
    from audio_translator.orchestrator import Orchestrator

    sr.FEED_PERIOD = args.feed_period
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "latency.csv"
    n = args.rounds * args.clips
    speech = {"vi": clips_of(args.fleurs_vi.expanduser(), n, args.offset),
              "en": clips_of(args.fleurs_en.expanduser(), n, args.offset)}
    data = {p: speech[p[0]] for p in {("vi", "en"), ("en", "vi"), *(p for p, _ in pairs)}}

    q = collections.deque()
    lock = threading.Lock()
    outcomes: dict[tuple[int, int], list] = {}
    events = []

    def on_event(ev):
        with lock:
            events.append(ev)
            if ev.segment_id is not None and ev.kind in (RESULT, INFO, WARNING, ERROR):
                outcomes.setdefault((ev.session_id, ev.segment_id), []).append(ev)
        if ev.kind in (ERROR, WARNING):
            print(f"  {ev.kind}: {ev.message[:160]}", flush=True)

    def resolver(name, kind):
        return DeviceInfo(0, "Fake Mic", 16000.0, 1) if kind == "input" else DeviceInfo(1, "BlackHole 2ch", 48000.0, 2)

    s = Settings(latency_log=str(log_path), device_watchdog_s=1e6)
    orch = Orchestrator(s, input_stream_factory=lambda **k: sr.InStream(q, **k),
                        output_stream_factory=lambda **k: sr.OutStream(**k), device_resolver=resolver,
                        on_event=on_event)
    orch._select_for("en", args.en_model)  # what the model dropdown does for the English source

    def wait_running(after: int, what: str) -> None:
        t0 = time.monotonic()
        while True:
            with lock:
                ok = any(e.kind == "status" and e.data.get("state") == RUNNING for e in events[after:])
            if ok and orch.state == RUNNING:
                return
            if orch.state == "stopped" and time.monotonic() - t0 > 1 or time.monotonic() - t0 > 600:
                raise SystemExit(f"{what}: the session did not start")
            time.sleep(0.05)

    rounds_of_session: dict[str, int] = {}
    label_of_session: dict[str, str] = {}
    rss = []
    t_start = time.monotonic()
    first = True
    for r in range(args.rounds):
        for pair, config in plan_pairs(pairs, r) if pairs else plan_round(configs):
            several = config != "pair" if pairs else pair == ("en", "vi") and len(configs) > 1
            label = f"{pair[0]}-{pair[1]}" + (f"/{config}" if several else "")
            mark = len(events)
            t_sw = time.monotonic()
            (apply_pair if pairs else apply_tts)(s, config)  # read when the session starts (switch_pair restarts it)
            if first:
                s.source_lang, s.target_lang = pair
                assert orch.start(None, "BlackHole")
                first = False
            else:
                assert orch.switch_pair(*pair)
            wait_running(mark, f"round {r} {label}")
            sid = orch.current_session
            rounds_of_session[str(sid)] = r
            label_of_session[str(sid)] = label
            rss.append((r, label, round(time.monotonic() - t_sw, 2), round(rss_mb())))
            print(f"round {r} {label}: session {sid} running after {time.monotonic() - t_sw:.2f} s, "
                  f"peak RSS {rss_mb():.0f} MB", flush=True)
            for name, frames in data[pair][r * args.clips:(r + 1) * args.clips]:
                start_seg = orch._seg_counter
                q.extend(sr.silence(1.0) + frames + sr.silence(1.5))
                t0 = time.monotonic()
                while True:
                    time.sleep(0.05)
                    if q or orch._frames_q.qsize():
                        continue
                    time.sleep(0.3)
                    with lock:
                        pending = [k for k in range(start_seg + 1, orch._seg_counter + 1) if (sid, k) not in outcomes]
                    if not pending:
                        break
                    if time.monotonic() - t0 > 120:
                        print(f"  {name}: timeout waiting for segments {pending}", flush=True)
                        break
    orch.stop()
    orch.wait_until_stopped(10)
    orch.shutdown()
    with open(log_path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("session_id") in rounds_of_session]
    for row in rows:  # en->vi keyed by speech configuration when there are several
        row["pair"] = label_of_session[row["session_id"]]
    report = {"rounds": args.rounds, "clips_per_pair_per_round": args.clips, "en_model": args.en_model,
              "en_vi_tts": {c: TTS_CONFIGS[c] for c in configs}, "wall_s": round(time.monotonic() - t_start),
              "peak_rss_mb": round(rss_mb()), "switches": rss, "pairs": summarize(rows),
              "per_round_p50_ms": per_round(rows, rounds_of_session)}
    sent = sentences_sent(Path(__file__).resolve().parents[1] / "results", log_path)
    report["offset"] = args.offset
    report["sent_before"] = {p: sum(x["pair"] == p and (x.get("text_en") or "").strip() in sent for x in rows)
                             for p in report["pairs"]}
    if pairs:
        from audio_translator.languages import pair_profile

        report["en_vi_tts"] = None
        report["processing_p50_vs_vi_en"] = against_vi_en(report["pairs"])
        report["configurations"] = {}
        for (a, b), config in pairs:
            apply_pair(s, config)
            pr = pair_profile(a, b)
            engine = s.tts_engine or pr.tts_engine
            report["configurations"][f"{a}-{b}" + ("" if config == "pair" else f"/{config}")] = {
                "translator": s.translator or pr.translator, "engine": engine,
                "voice": pr.macos_voice if engine == "macos" else pr.tts_voice}
        report["placeholders_seen"] = [[x["pair"], x["text_en"]] for x in rows if PLACEHOLDER.search(x.get("text_en") or "")]
        report["glossary"] = {p: dict(collections.Counter(x["glossary"] for x in rows if x["pair"] == p))
                              for p in report["configurations"]}
        report["translators_used"] = {p: dict(collections.Counter(x["translator"] for x in rows if x["pair"] == p))
                                      for p in report["configurations"]}
        report["google_fallbacks"] = sum("using Google" in e.message for e in events)
    (out_dir / "summary.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
