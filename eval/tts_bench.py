"""Edge TTS latency bench: is the first call of a session slower, and how often are later calls slow?

Each session runs in a **fresh Python process**, like starting the app: nothing imported, no
connection. A session makes ``--calls`` calls of the app's own ``EdgeTTS`` with ``--gap-s`` seconds
between them (real sentences come ~5 s apart); sessions are ``--session-gap-s`` apart.

Per call (one CSV row): ``total_ms`` = what the app's ``tts_ms`` measures (on the first call it
includes the lazy ``import edge_tts``, as in the app), split into ``import_ms`` (first call only),
``connect_ms`` (``ws_connect``: DNS + TCP + TLS + WebSocket upgrade; edge-tts opens a **new**
connection for every call), ``dns_ms`` (the part of ``connect_ms`` spent resolving the host),
``first_audio_ms`` (connected -> first audio chunk: server synthesis), ``stream_ms`` (first -> last
chunk) and ``decode_ms`` (MP3 -> PCM).

Network service: numbers depend on the network, its DNS servers and the TTS server at the time.

``--voice`` takes several voices separated by commas: sessions alternate between them, so they
share the network conditions (``voice`` column; the summary is per voice). ``--sentences-tsv``
reads the sentences from a FLEURS ``test.tsv`` (raw column, one per id, at most 25 words) instead
of the built-in English ones, e.g. Vietnamese sentences for a ``vi-VN`` voice (plan-pair-en-vi.md §5).

    uv run python eval/tts_bench.py --sessions 5 --calls 6 --gap-s 5 --session-gap-s 75 --out results/tts_edge_m6.csv
    uv run python eval/tts_bench.py --voice vi-VN-HoaiMyNeural,vi-VN-NamMinhNeural --sessions 10 \\
        --sentences-tsv ~/data/fleurs_vi/test.tsv --out results/tts_edge_vi_m6.csv
    uv run python eval/tts_bench.py --summary results/tts_edge_m6.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# Short English sentences of the kind the app speaks (translations of spoken Vietnamese).
SENTENCES = [
    "Hello everyone, thank you for joining the meeting today.",
    "My project is a voice translation tool.",
    "Although it was raining, I still came to class on time.",
    "It should not be based solely on one source of information.",
    "We will review the results of the last experiment next week.",
    "Please send me the report before Friday afternoon.",
    "The weather in Hanoi is quite cold this month.",
    "Thank you for your attention.",
    "I would like to ask a question about the second chart.",
    "Let's take a short break and continue in ten minutes.",
]
COLUMNS = ["wall_time", "session", "call", "first", "chars", "total_ms", "import_ms", "connect_ms", "dns_ms",
           "first_audio_ms", "stream_ms", "decode_ms", "audio_s", "error", "voice"]


def fleurs_sentences(tsv: Path, max_words: int = 25, limit: int = 60) -> list[str]:
    """Raw sentences of a FLEURS ``test.tsv``, one per sentence id (id order), short enough to speak."""
    seen, out = set(), []
    for line in tsv.read_text(encoding="utf-8").splitlines():
        cols = line.split("\t")
        if len(cols) >= 3 and cols[0] not in seen and len(cols[2].split()) <= max_words:
            seen.add(cols[0])
            out.append(cols[2])
            if len(out) >= limit:
                break
    if not out:
        raise ValueError(f"no sentence in {tsv}")
    return out


def vivos_sentences(prompts: Path, min_words: int = 6, max_words: int = 25) -> list[str]:
    """VIVOS prompts (``ID TEXT``, upper case, no punctuation) as sentences the service has never
    been sent: lower case, first letter capital, final period; file order, duplicates dropped."""
    seen, out = set(), []
    for line in prompts.read_text(encoding="utf-8").splitlines():
        text = line.split(" ", 1)[1].strip().lower() if " " in line else ""
        if min_words <= len(text.split()) <= max_words and text not in seen:
            seen.add(text)
            out.append(text[0].upper() + text[1:] + ".")
    if not out:
        raise ValueError(f"no sentence in {prompts}")
    return out


SLOW_MS = 3000.0  # a call this slow shows in e2e (normal calls ~0.7-1.6 s in the real logs)


# ------------------------------------------------------------------ one session
class _Probe:
    """Times aiohttp's DNS lookup and ``ws_connect`` of the calls of this process (bench only)."""

    def __init__(self) -> None:
        self.dns: list[float] = []
        self.connect: list[float] = []
        self.connected_at: float | None = None

    def install(self) -> None:
        import aiohttp
        from aiohttp import connector

        probe = self
        orig_ws, orig_resolve = aiohttp.ClientSession._ws_connect, connector.TCPConnector._resolve_host

        async def ws_connect(self, *a, **kw):
            t = time.perf_counter()
            try:
                return await orig_ws(self, *a, **kw)
            finally:
                probe.connect.append((time.perf_counter() - t) * 1000.0)
                probe.connected_at = time.perf_counter()

        async def resolve(self, *a, **kw):
            t = time.perf_counter()
            try:
                return await orig_resolve(self, *a, **kw)
            finally:
                probe.dns.append((time.perf_counter() - t) * 1000.0)

        aiohttp.ClientSession._ws_connect = ws_connect
        connector.TCPConnector._resolve_host = resolve


def _timed_tts(voice: str):
    """The app's EdgeTTS with the stream timed (same ``edge_tts.Communicate(...).stream()`` path)."""
    from audio_translator.tts import EdgeTTS, decode_mp3

    class TimedTTS(EdgeTTS):
        def __init__(self, *a, **kw) -> None:
            super().__init__(*a, **kw)
            self.first_chunk = self.last_chunk = None

        async def _fetch(self, text: str) -> bytes:
            import edge_tts

            self.first_chunk = self.last_chunk = None
            buf = bytearray()
            async for chunk in edge_tts.Communicate(text, self.voice).stream():
                if chunk.get("type") == "audio":
                    now = time.perf_counter()
                    self.first_chunk = self.first_chunk or now
                    self.last_chunk = now
                    buf += chunk["data"]
            return bytes(buf)

    return TimedTTS(voice), decode_mp3


def run_session(*, session: int, calls: int, gap_s: float, voice: str, offset: int = 0,
                probe: _Probe | None = None, sentences: list[str] | None = None) -> list[dict]:
    """``calls`` synthesize calls as ``EdgeTTS.synthesize`` makes them; one dict per call (``COLUMNS``)."""
    first_in_process = "edge_tts" not in sys.modules
    t_imp = time.perf_counter()
    import edge_tts  # noqa: F401  (EdgeTTS imports these lazily on its first call: timed as part of call 0)
    import miniaudio  # noqa: F401

    import_ms = (time.perf_counter() - t_imp) * 1000.0 if first_in_process else 0.0
    if probe is None:
        probe = _Probe()
        probe.install()
    tts, decode = _timed_tts(voice)
    sentences = sentences or SENTENCES
    rows = []
    for k in range(calls):
        if k:
            time.sleep(gap_s)
        text = sentences[(offset + k) % len(sentences)]
        n_dns, n_conn = len(probe.dns), len(probe.connect)
        err, audio_s = "", 0.0
        t0 = time.perf_counter()
        try:
            data = asyncio.run(tts._fetch(text))
            t_fetch = time.perf_counter()
            if not data:
                raise RuntimeError("edge-tts returned no audio")
            audio_s = decode(data, tts.sample_rate).size / tts.sample_rate
        except Exception as exc:  # noqa: BLE001
            t_fetch = time.perf_counter()
            err = f"{type(exc).__name__}: {exc}"[:200]
        t1 = time.perf_counter()
        imp = import_ms if k == 0 else 0.0
        rows.append({
            "wall_time": datetime.now().isoformat(timespec="milliseconds"), "session": session, "call": k,
            "first": int(k == 0), "chars": len(text), "total_ms": round((t1 - t0) * 1000.0 + imp, 1),
            "import_ms": round(imp, 1), "connect_ms": round(sum(probe.connect[n_conn:]), 1),
            "dns_ms": round(sum(probe.dns[n_dns:]), 1),
            "first_audio_ms": round((tts.first_chunk - probe.connected_at) * 1000.0, 1)
            if tts.first_chunk and probe.connected_at else "",
            "stream_ms": round((tts.last_chunk - tts.first_chunk) * 1000.0, 1) if tts.first_chunk else "",
            "decode_ms": round((t1 - t_fetch) * 1000.0, 1) if not err else "",
            "audio_s": round(audio_s, 2), "error": err, "voice": voice,
        })
    return rows


# ------------------------------------------------------------------ summary
def _stats(v: list[float]) -> str:
    if not v:
        return "n=0"
    a = np.array(v)
    return (f"n={a.size:<3} p50 {np.percentile(a, 50):6.0f}  mean {a.mean():6.0f}  p95 {np.percentile(a, 95):6.0f}"
            f"  max {a.max():6.0f}")


def summarize(rows: list[dict], slow_ms: float = SLOW_MS) -> str:
    """First call of each session vs the later calls: every stage, and how many reach ``slow_ms``."""
    def num(r, k):
        v = r.get(k, "")
        return float(v) if v not in ("", None) else None

    ok = [r for r in rows if not r.get("error")]
    first = [r for r in ok if str(r["first"]) == "1"]
    later = [r for r in ok if str(r["first"]) != "1"]
    lines = [f"{len({r['session'] for r in ok})} session(s), {len(ok)} call(s) ok"]
    for name, part in (("first call ", first), ("later calls", later)):
        lines.append(f"  {name}  total_ms   {_stats([num(r, 'total_ms') for r in part])}")
        for col in ("import_ms", "connect_ms", "dns_ms", "first_audio_ms", "stream_ms", "decode_ms"):
            vals = [x for x in (num(r, col) for r in part) if x is not None]
            if vals and max(vals) > 0:
                lines.append(f"      {col:<15}{_stats(vals)}")
    slow = [r for r in ok if num(r, "total_ms") >= slow_ms]
    lines.append(f"  >= {slow_ms:.0f} ms: first {sum(r in first for r in slow)}/{len(first)}, "
                 f"later {sum(r in later for r in slow)}/{len(later)}")
    if slow:
        dns = [num(r, "dns_ms") or 0.0 for r in slow]
        extra = [num(r, "total_ms") - np.median([num(x, "total_ms") for x in ok]) for r in slow]
        lines.append(f"  slow calls: dns_ms {min(dns):.0f}-{max(dns):.0f}, time above the median "
                     f"{min(extra):.0f}-{max(extra):.0f} ms")
    lines.append("  per session (ms, call order):")
    for s in sorted({r["session"] for r in ok}, key=lambda x: int(x)):
        ss = sorted((r for r in ok if r["session"] == s), key=lambda r: int(r["call"]))
        lines.append(f"    session {s}: " + " ".join(f"{num(r, 'total_ms'):.0f}" for r in ss))
    errors = [r for r in rows if r.get("error")]
    if errors:
        lines.append(f"errors: {len(errors)}: " + "; ".join(sorted({str(r['error'])[:60] for r in errors})))
    return "\n".join(lines)


# ------------------------------------------------------------------ main
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--sessions", type=int, default=5)
    p.add_argument("--calls", type=int, default=6, help="calls per session (default 6)")
    p.add_argument("--gap-s", type=float, default=5.0, help="pause between calls of a session")
    p.add_argument("--session-gap-s", type=float, default=75.0,
                   help="pause between sessions (default 75 s: longer than the 60 s TTL of the TTS host's address)")
    p.add_argument("--voice", default="en-US-AriaNeural", help="voice, or voices separated by commas (alternated)")
    p.add_argument("--sentences-tsv", type=Path, default=None,
                   help="FLEURS test.tsv to take the sentences from (default: built-in English sentences)")
    p.add_argument("--out", type=Path, default=None, help="CSV (rows appended)")
    p.add_argument("--summary", type=Path, nargs="*", default=None, help="only summarise these CSVs")
    p.add_argument("--worker", type=int, default=None, help=argparse.SUPPRESS)  # one session, JSON rows on stdout
    return p


def _append(path: Path, rows: list[dict]) -> None:
    new = not path.exists() or path.stat().st_size == 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.summary is not None:
        rows = [r for p in args.summary for r in csv.DictReader(open(p, newline="", encoding="utf-8"))]
        print(summarize_voices(rows))
        return 0
    sentences = fleurs_sentences(args.sentences_tsv.expanduser()) if args.sentences_tsv else None
    if args.worker is not None:
        for r in run_session(session=args.worker, calls=args.calls, gap_s=args.gap_s, voice=args.voice,
                             offset=args.worker * args.calls, sentences=sentences):
            print(json.dumps(r), flush=True)
        return 0
    voices = [v.strip() for v in args.voice.split(",") if v.strip()]
    rows: list[dict] = []
    for s in range(args.sessions):
        if s:
            time.sleep(args.session_gap_s)
        voice = voices[s % len(voices)]
        cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", str(s), "--calls", str(args.calls),
               "--gap-s", str(args.gap_s), "--voice", voice]
        if args.sentences_tsv:
            cmd += ["--sentences-tsv", str(args.sentences_tsv.expanduser())]
        out = subprocess.run(cmd, capture_output=True, text=True, check=False)
        got = [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")]
        if out.returncode or not got:
            print(out.stderr[-2000:], file=sys.stderr)
        for r in got:
            print(f"session {r['session']} call {r['call']}: {r['total_ms']:>7} ms (import {r['import_ms']}, "
                  f"connect {r['connect_ms']}, dns {r['dns_ms']}, first audio {r['first_audio_ms']}) {r['error']}",
                  flush=True)
        if args.out:
            _append(args.out, got)
        rows += got
    print()
    print(summarize_voices(rows))
    return 0


def summarize_voices(rows: list[dict]) -> str:
    """``summarize`` per voice (rows written before the voice column count as one unnamed voice)."""
    voices = sorted({r.get("voice") or "" for r in rows})
    if len(voices) == 1:
        return summarize(rows)
    return "\n".join(f"== {v or '(no voice column)'}\n" + summarize([r for r in rows if (r.get("voice") or "") == v])
                     for v in voices)


if __name__ == "__main__":
    sys.exit(main())
