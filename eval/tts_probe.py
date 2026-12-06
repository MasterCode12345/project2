"""Edge TTS failures: where does a failed or very slow call lose its time, and does spacing matter?

Every call goes through ``edge_tts.Communicate(...).stream()`` as in the app, with aiohttp
instrumented (bench only): DNS lookup, ``ws_connect``, then every WebSocket message the server sends
(``turn.start``, ``response``, ``audio.metadata``, audio chunks, ``turn.end``, a close and its code),
timed from the moment the connection is open. A failed call is then classified:

* ``dns``/``connect``: the time went to resolving or opening the connection (``connect_slow`` when
  it succeeded after ``--slow-ms``);
* ``server_no_audio``: connected and answered (``turn.start``…), then ``turn.end`` without audio
  (edge-tts raises ``NoAudioReceived``);
* ``server_closed``: the server closed the socket (code kept);
* ``server_slow``: audio came, but the first chunk came ``--slow-ms`` or more after connecting.

Two modes:

* ``spacing``: three gaps between calls (``dense`` = back to back, ``app`` = 5 s like sentences in
  a call, ``sparse`` = 30 s), in blocks that rotate the order of the conditions, voices alternating
  call by call. By default every sentence is said once per condition (a failure that follows the
  text shows up); with ``--distinct`` each condition gets sentences of its own. **The service
  appears to keep what it synthesised: a sentence said once comes back fast** (probe 2026-12-05),
  so a rate test must use sentences never sent before: ``--distinct``, ``--offset`` past the ones
  already used, and ``--vivos-prompts`` for Vietnamese (VIVOS train, 11k sentences);
* ``texts``: given texts (TSV ``id<TAB>text``), ``--tries`` times each, ``--gap-s`` apart (a failing
  sentence and variants of it).

    uv run python eval/tts_probe.py spacing --out results/tts_probe_spacing.csv
    uv run python eval/tts_probe.py spacing --distinct --fleurs-words 26-40 \
        --vivos-prompts ~/data/vivos/train/prompts.txt --vivos-offset 5000 --out results/tts_probe_spacing_fresh.csv
    uv run python eval/tts_probe.py texts --voice vi-VN-HoaiMyNeural --texts /tmp/variants.tsv --tries 3 \\
        --out results/tts_probe_texts.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import tts_bench as tb  # noqa: E402

COLUMNS = ["wall_time", "mode", "condition", "block", "voice", "text_id", "try", "chars", "total_ms", "dns_ms",
           "connect_ms", "turn_start_ms", "first_audio_ms", "stream_ms", "end_ms", "messages", "close_code",
           "outcome", "cause", "error"]
CONDITIONS = {"dense": 0.2, "app": 5.0, "sparse": 30.0}
VOICE_SENTENCES = {"vi": "~/data/fleurs_vi/test.tsv", "en": "~/data/fleurs_en/test.tsv"}


class WireProbe(tb._Probe):
    """``tts_bench._Probe`` (DNS, ``ws_connect``) plus every message received on the WebSocket."""

    def __init__(self) -> None:
        super().__init__()
        self.msgs: list[tuple[float, str]] = []
        self.close_code: int | None = None

    def install(self) -> None:
        super().install()
        import aiohttp

        probe, orig = self, aiohttp.ClientWebSocketResponse.receive

        async def receive(ws, *a, **kw):
            msg = await orig(ws, *a, **kw)
            probe.on_message(msg, ws)
            return msg

        aiohttp.ClientWebSocketResponse.receive = receive

    def reset(self) -> None:
        self.msgs, self.close_code, self.connected_at = [], None, None

    def on_message(self, msg, ws) -> None:
        import aiohttp

        now = time.perf_counter()
        if msg.type == aiohttp.WSMsgType.TEXT:
            head = msg.data.split("\r\n\r\n", 1)[0]
            path = next((h[5:] for h in head.split("\r\n") if h.startswith("Path:")), "?")
        elif msg.type == aiohttp.WSMsgType.BINARY:
            n = int.from_bytes(msg.data[:2], "big") if len(msg.data) >= 2 else 0
            head = msg.data[2:2 + n].decode("utf-8", "replace")
            path = next((h[5:] for h in head.split("\r\n") if h.startswith("Path:")), "?")
            path = "audio" if path == "audio" and len(msg.data) > 2 + n else "audio_end" if path == "audio" else path
        else:
            path = msg.type.name
            self.close_code = ws.close_code if ws.close_code is not None else (msg.data if isinstance(msg.data, int)
                                                                                else None)
        self.msgs.append((now, path))

    def summary(self) -> str:
        """``turn.start@312 response@313 audio x14@420-1650 turn.end@1700`` (ms after connecting)."""
        if self.connected_at is None:
            return ""
        out, i = [], 0
        while i < len(self.msgs):
            t, p = self.msgs[i]
            j = i
            while j + 1 < len(self.msgs) and self.msgs[j + 1][1] == p:
                j += 1
            ms = lambda x: round((x - self.connected_at) * 1000)  # noqa: E731
            out.append(f"{p}@{ms(t)}" if j == i else f"{p} x{j - i + 1}@{ms(t)}-{ms(self.msgs[j][0])}")
            i = j + 1
        return " ".join(out)

    def first(self, path: str) -> float | None:
        return next((t for t, p in self.msgs if p == path), None)


def classify(row: dict, slow_ms: float) -> str:
    """Where the call lost its time (``""``: a normal call)."""
    def num(k):
        return float(row[k]) if row[k] not in ("", None) else None

    if row["outcome"] != "ok":
        msgs = row["messages"]
        if not msgs:  # nothing received: the connection failed, or the server never answered
            if "DNS" in row["outcome"] or (num("dns_ms") or 0) >= slow_ms:
                return "dns"
            connect_errors = ("ClientConnector", "WSServerHandshake", "ClientOS", "ServerDisconnected",
                              "ClientResponse")
            return "connect" if any(e in row["outcome"] for e in connect_errors) else "server_silent"
        if "turn.end" in msgs and not re.search(r"(^| )audio( x|@)", msgs):
            return "server_no_audio"
        if "CLOSE" in msgs and "turn.end" not in msgs:
            return "server_closed"
        return "server_other"
    if (num("dns_ms") or 0) >= slow_ms:
        return "dns_slow"
    if (num("connect_ms") or 0) >= slow_ms:
        return "connect_slow"
    if (num("first_audio_ms") or 0) >= slow_ms:
        return "server_slow"
    return ""


async def _fetch(text: str, voice: str) -> bytes:
    import edge_tts

    buf = bytearray()
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk.get("type") == "audio":
            buf += chunk["data"]
    return bytes(buf)


def one_call(probe: WireProbe, text: str, voice: str, slow_ms: float, **meta) -> dict:
    probe.reset()
    n_dns, n_conn = len(probe.dns), len(probe.connect)
    err, outcome = "", "ok"
    t0 = time.perf_counter()
    try:
        if not asyncio.run(_fetch(text, voice)):
            raise RuntimeError("edge-tts returned no audio")
    except Exception as exc:  # noqa: BLE001
        outcome, err = type(exc).__name__, f"{type(exc).__name__}: {exc}"[:160]
    t1 = time.perf_counter()
    c = probe.connected_at

    def rel(t):
        return round((t - c) * 1000.0, 1) if t is not None and c is not None else ""

    audio = [t for t, p in probe.msgs if p == "audio"]
    row = {"wall_time": datetime.now().isoformat(timespec="milliseconds"), **meta, "voice": voice,
           "chars": len(text), "total_ms": round((t1 - t0) * 1000.0, 1),
           "dns_ms": round(sum(probe.dns[n_dns:]), 1), "connect_ms": round(sum(probe.connect[n_conn:]), 1)
           if len(probe.connect) > n_conn else "",
           "turn_start_ms": rel(probe.first("turn.start")), "first_audio_ms": rel(audio[0] if audio else None),
           "stream_ms": round((audio[-1] - audio[0]) * 1000.0, 1) if audio else "",
           "end_ms": rel(probe.msgs[-1][0] if probe.msgs else None), "messages": probe.summary(),
           "close_code": probe.close_code if probe.close_code is not None else "", "outcome": outcome,
           "error": err}
    row["cause"] = classify(row, slow_ms)
    return row


def spacing_plan(sentences: dict[str, list[str]], voices: list[str], per_block: int, blocks: int,
                 distinct: bool = False, offset: int = 0):
    """(block, condition, text id, voice, text) in call order; the conditions' order rotates per block.
    ``distinct``: each condition says sentences of its own (none is said twice)."""
    names = list(CONDITIONS)
    for b in range(blocks):
        order = names[b % len(names):] + names[:b % len(names)]
        for cond in order:
            base = offset + (names.index(cond) * blocks * per_block if distinct else 0)
            for i in range(base + b * per_block, base + (b + 1) * per_block):
                for v in voices:
                    yield b, cond, i, v, sentences[v][i]


def sentences_for(voice: str, vivos_prompts: Path | None, offset: int = 0, vivos_offset: int = 0,
                  min_words: int = 1, max_words: int = 25) -> list[str]:
    """The voice's sentences: VIVOS (from ``vivos_offset``) for a vi voice when given, else FLEURS
    sentences of ``min_words``..``max_words`` words (from ``offset``)."""
    if voice.startswith("vi-") and vivos_prompts is not None:
        return tb.vivos_sentences(vivos_prompts.expanduser())[vivos_offset:]
    out = tb.fleurs_sentences(Path(VOICE_SENTENCES[voice[:2]]).expanduser(), max_words=max_words, limit=10_000)
    return [x for x in out if len(x.split()) >= min_words][offset:]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("mode", choices=["spacing", "texts"])
    p.add_argument("--voice", default="vi-VN-HoaiMyNeural,en-US-AriaNeural", help="comma-separated voices")
    p.add_argument("--per-block", type=int, default=10, help="spacing: sentences per block")
    p.add_argument("--blocks", type=int, default=3)
    p.add_argument("--distinct", action="store_true", help="spacing: each condition has sentences of its own")
    p.add_argument("--offset", type=int, default=0, help="spacing: skip the first FLEURS sentences (already sent)")
    p.add_argument("--fleurs-words", default="1-25", help="spacing: FLEURS sentence length in words, MIN-MAX")
    p.add_argument("--vivos-prompts", type=Path, default=None,
                   help="Vietnamese sentences from VIVOS prompts.txt instead of FLEURS vi")
    p.add_argument("--vivos-offset", type=int, default=0, help="skip the first VIVOS sentences")
    p.add_argument("--texts", type=Path, help="texts: TSV id<TAB>text")
    p.add_argument("--tries", type=int, default=3)
    p.add_argument("--gap-s", type=float, default=5.0, help="texts: seconds between calls")
    p.add_argument("--slow-ms", type=float, default=3000.0)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)

    import edge_tts  # noqa: F401  (imported before the first timed call)

    voices = [v.strip() for v in args.voice.split(",") if v.strip()]
    probe = WireProbe()
    probe.install()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    new = not args.out.is_file()
    with open(args.out, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()

        def emit(row):
            w.writerow(row)
            f.flush()
            print(f"{row['mode']:7s} {row['condition']:6s} {row['voice']:20s} {row['text_id']!s:>5s} "
                  f"{row['total_ms']:>8} ms {row['outcome']:16s} {row['cause']:15s} {row['messages'][:110]}",
                  flush=True)

        if args.mode == "spacing":
            lo, hi = (int(x) for x in args.fleurs_words.split("-"))
            sentences = {v: sentences_for(v, args.vivos_prompts, args.offset, args.vivos_offset, lo, hi)
                         for v in voices}
            need = args.blocks * args.per_block * (len(CONDITIONS) if args.distinct else 1)
            for v in voices:
                if len(sentences[v]) < need:
                    raise SystemExit(f"{v}: {len(sentences[v])} sentences, {need} needed")
            prev = None
            for b, cond, i, v, text in spacing_plan(sentences, voices, args.per_block, args.blocks, args.distinct):
                if prev is not None:
                    time.sleep(CONDITIONS[cond])
                prev = cond
                emit(one_call(probe, text, v, args.slow_ms, mode="spacing", condition=cond, block=b, text_id=i,
                              **{"try": 0}))
        else:
            rows = [line.split("\t", 1) for line in args.texts.read_text(encoding="utf-8").splitlines()
                    if "\t" in line and not line.startswith("#")]
            first = True
            for t in range(args.tries):
                for tid, text in rows:
                    for v in voices:
                        if not first:
                            time.sleep(args.gap_s)
                        first = False
                        emit(one_call(probe, text.strip(), v, args.slow_ms, mode="texts", condition="",
                                      block="", text_id=tid, **{"try": t}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
