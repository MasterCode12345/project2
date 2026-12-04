"""eval/tts_bench.py: summary of first vs later calls, and a session with a fake Edge TTS (no network)."""

import importlib.util
import sys
import types
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("tts_bench", _ROOT / "eval" / "tts_bench.py")
tb = importlib.util.module_from_spec(_spec)
sys.modules["tts_bench"] = tb
_spec.loader.exec_module(tb)


def _row(session, call, total, **kw):
    return {"session": session, "call": call, "first": int(call == 0),
            "total_ms": total, "import_ms": kw.get("import_ms", 0), "connect_ms": kw.get("connect_ms", 300),
            "dns_ms": kw.get("dns_ms", 2), "first_audio_ms": 150, "stream_ms": 200, "decode_ms": 2,
            "error": kw.get("error", "")}


def test_summary_splits_first_and_later_calls_and_counts_slow_ones():
    rows = [_row(0, 0, 5000, dns_ms=4000), _row(0, 1, 800), _row(0, 2, 3500),
            _row(1, 0, 900), _row(1, 1, 700), _row(1, 2, 0, error="WSServerHandshakeError: 403")]
    out = tb.summarize(rows)
    assert out.startswith("2 session(s), 5 call(s) ok")
    assert "first call   total_ms   n=2" in out and "later calls  total_ms   n=3" in out
    assert ">= 3000 ms: first 1/2, later 1/3" in out
    assert "slow calls: dns_ms 2-4000, time above the median 2600-4100 ms" in out
    assert "session 0: 5000 800 3500" in out and "session 1: 900 700" in out
    assert "errors: 1: WSServerHandshakeError: 403" in out


class _FakeCommunicate:
    def __init__(self, text, voice):
        self.text = text

    async def stream(self):
        yield {"type": "WordBoundary"}
        yield {"type": "audio", "data": b"mp3"}


def test_run_session_times_every_call(monkeypatch):
    monkeypatch.setitem(sys.modules, "edge_tts", types.SimpleNamespace(Communicate=_FakeCommunicate))
    monkeypatch.setitem(sys.modules, "miniaudio", types.SimpleNamespace())
    import numpy as np

    from audio_translator import tts

    monkeypatch.setattr(tts, "decode_mp3", lambda data, rate: np.zeros(2400, dtype=np.float32))
    probe = tb._Probe()  # not installed: no aiohttp involved
    rows = tb.run_session(session=3, calls=3, gap_s=0.0, voice="en-US-AriaNeural", probe=probe)
    assert [(r["session"], r["call"], r["first"]) for r in rows] == [(3, 0, 1), (3, 1, 0), (3, 2, 0)]
    assert all(r["error"] == "" and r["audio_s"] == pytest.approx(0.1) and r["total_ms"] >= 0 for r in rows)
    assert all(r["import_ms"] == 0 for r in rows)  # edge_tts already in sys.modules: nothing to import
    assert rows[0]["chars"] == len(tb.SENTENCES[0])
