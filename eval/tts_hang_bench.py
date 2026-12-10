"""How long a sentence waits for the backup voice when Edge hangs, without and with the limit per sentence
(``tts_sentence_timeout_s``, plan-pairs-vi-x.md §15).

The three sentences Edge did not read in the latency benches of 2026-12-10 are found in their logs
(``results/pair_latency_six*/latency.csv``, "backup voice" in ``detail``) and spoken again with the app's own
``synthesize_with_policy`` (way (d)) and the pair's real macOS voice, while the service hangs the way it did:

* ``silent``: the connection opens and nothing comes (a local server that accepts and never answers; the
  request is the app's ``EdgeTTS``); both French sentences;
* ``stall``: the first request has its audio after 1.7 s, then nothing more, the second one is silent (scripted);
  the Japanese sentence;

and, for every Edge pair and the first of these sentences in its language (vi->en: a fixed one),

* ``lookup``: the name lookup takes 12 s (``EdgeTTS`` again; the network half down).

Nothing is sent to Edge. One row per sentence, pattern, limit and repetition: ``tts_ms`` as the app's log has it.

    uv run --group eval python eval/tts_hang_bench.py --limit 5 --out results/tts_hang_m6.csv
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import csv
import socket
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from audio_translator.languages import PAIRS, pair_profile  # noqa: E402
from audio_translator.tts import EdgeTTS, MacSayTTS, format_attempts, synthesize_with_policy  # noqa: E402

RESULTS = Path(__file__).resolve().parents[1] / "results"
COLUMNS = ["wall_time", "pair", "pattern", "limit_s", "run", "tts_ms", "backup_ms", "logged_ms", "attempts", "text"]
OTHER = {"vi-en": "The meeting starts at three in the afternoon.", "vi-zh": "会议下午三点开始。", "vi-ko": "회의는 오후 3시에 시작합니다."}


def failed_sentences(results: Path = RESULTS) -> list[dict]:
    """The sentences the backup voice read in the six-pair benches, with the time they took."""
    out = []
    for path in sorted(results.glob("pair_latency_six*/latency.csv")):
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if "backup voice" in (r.get("detail") or ""):
                    stalled = "hedge@5" in r["detail"]  # a second request only after the first one's cap
                    out.append({"pair": r["pair"], "text": r["text_en"], "logged_ms": round(float(r["tts_ms"])),
                                "pattern": "stall" if stalled else "silent"})
    return out


class Stalling(EdgeTTS):
    """First request: audio after 1.7 s, then nothing; the next one: nothing."""

    def __init__(self, voice: str) -> None:
        super().__init__(voice)
        self.sent = 0

    async def fetch(self, text, on_first_audio=None):
        self.sent += 1
        if self.sent == 1:
            await asyncio.sleep(1.7)
            on_first_audio()
        await asyncio.sleep(3600)


@contextlib.contextmanager
def service(pattern: str):
    """``socket.getaddrinfo`` of this process sends the service's host to a silent local server, or takes 12 s."""
    real = socket.getaddrinfo
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(64)
        port = srv.getsockname()[1]

        def silent(host, p, *a, **k):
            return real("127.0.0.1", port, *a, **k)

        def lookup(host, p, *a, **k):
            time.sleep(12)
            raise socket.gaierror(8, "nodename nor servname provided, or not known")

        socket.getaddrinfo = {"silent": silent, "lookup": lookup}.get(pattern, real)
        try:
            yield
        finally:
            socket.getaddrinfo = real


def speak(pair: str, pattern: str, text: str, limit: float | None) -> tuple[float, list]:
    prof = pair_profile(*pair.split("-"))
    voice = MacSayTTS(prof.macos_voice, prof.target, locale=prof.macos_locale)
    if voice.check():
        raise SystemExit(voice.check())
    synth = Stalling(prof.tts_voice) if pattern == "stall" else EdgeTTS(prof.tts_voice)
    with service(pattern):
        t0 = time.monotonic()
        _, attempts = synthesize_with_policy(synth, text, policy=prof.tts_policy, first_audio_timeout_s=2.5,
                                             call_timeout_s=prof.tts_call_timeout_s, fallback=voice,
                                             sentence_timeout_s=limit)
        return (time.monotonic() - t0) * 1000, attempts


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--limit", type=float, default=PAIRS[("vi", "en")].tts_sentence_timeout_s)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    cases = failed_sentences()
    first = {c["pair"]: c["text"] for c in reversed(cases)} | OTHER
    cases += [{"pair": x, "pattern": "lookup", "text": first[x], "logged_ms": ""} for x in ("vi-en", "vi-zh", "vi-ja", "vi-ko")]
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        for run in range(args.runs):
            for c in cases:
                for limit in (None, args.limit):
                    ms, attempts = speak(c["pair"], c["pattern"], c["text"], limit)
                    w.writerow({"wall_time": datetime.now().isoformat(timespec="seconds"), **c, "run": run,
                                "limit_s": "" if limit is None else limit, "tts_ms": round(ms),
                                "backup_ms": round(attempts[-1].ms), "attempts": format_attempts(attempts)})
                    f.flush()
                    print(f"{c['pair']} {c['pattern']:7s} limit {str(limit):5s} {ms:6.0f} ms | {format_attempts(attempts)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
