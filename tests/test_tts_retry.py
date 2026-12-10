"""Edge TTS reliability (plan-pair-en-vi.md §5.1): the three policies (off / retry / hedge), the
per-request cap, and what the app does when the speech of a segment cannot be made."""

from __future__ import annotations

import asyncio
import csv
import time

import numpy as np
import pytest

from conftest import FakeASR, FakeTTS, utterance

from audio_translator import tts as tts_mod
from audio_translator.config import Settings
from audio_translator.health import TTS, YELLOW, HealthTracker, Metrics, assess
from audio_translator.models import HEALTH, RESULT, WARNING
from audio_translator.tts import (Attempt, EdgeTTS, NoAudio, TTSFailed, extra_requests, format_attempts, retryable,
                                  run_policy, synthesize_with_policy)

PCM = (np.full(2400, 0.5, dtype=np.float32), 24000)
FA, CAP = 0.1, 0.3  # first-audio deadline and per-request cap of the tests (seconds)


async def _play(plan, on_first):
    """One scripted request: ("ok", first_s, rest_s) | ("noaudio", s) | ("stall", first_s) | ("hang",)
    | ("error", exc, s)."""
    kind = plan[0]
    if kind == "ok":
        await asyncio.sleep(plan[1])
        on_first()
        await asyncio.sleep(plan[2])
        return b"mp3"
    if kind == "noaudio":
        await asyncio.sleep(plan[1])
        raise NoAudio("No audio was received.")
    if kind == "stall":
        await asyncio.sleep(plan[1])
        on_first()
        await asyncio.sleep(100)
    if kind == "hang":
        await asyncio.sleep(100)
    if kind == "error":
        await asyncio.sleep(plan[2])
        raise plan[1]
    raise AssertionError(plan)


def scripted(*plans):
    plans, calls = list(plans), []

    async def fetch(on_first):
        calls.append(time.monotonic())
        return await _play(plans.pop(0), on_first)

    return fetch, calls


def run(fetch, policy, cap=CAP, **kw):
    t0 = time.monotonic()
    out = asyncio.run(run_policy(fetch, policy=policy, first_audio_timeout_s=FA, call_timeout_s=cap, **kw))
    return out, time.monotonic() - t0


def fails(fetch, policy, cap=CAP, **kw):
    t0 = time.monotonic()
    with pytest.raises(TTSFailed) as e:
        asyncio.run(run_policy(fetch, policy=policy, first_audio_timeout_s=FA, call_timeout_s=cap, **kw))
    return e.value, time.monotonic() - t0


def outcomes(attempts):
    return [(a.kind, a.outcome) for a in attempts]


# ------------------------------------------------------------ off
def test_off_is_one_request_without_deadline():
    fetch, calls = scripted(("ok", 0.2, 0.0))
    (data, att), _ = run(fetch, "off", cap=None)
    assert data == b"mp3" and outcomes(att) == [("", "ok")] and len(calls) == 1
    fetch, calls = scripted(("noaudio", 0.0), ("ok", 0.0, 0.0))
    f, _ = fails(fetch, "off", cap=None)
    assert outcomes(f.attempts) == [("", "NoAudioReceived")] and len(calls) == 1


def test_the_cap_ends_a_request_that_hangs_or_stalls_after_its_audio_began():
    f, took = fails(scripted(("hang",))[0], "off")
    assert outcomes(f.attempts) == [("", "cap 0.3 s")] and took < CAP + 0.15
    f, took = fails(scripted(("stall", 0.05))[0], "off")
    assert outcomes(f.attempts) == [("", "cap 0.3 s")] and took < CAP + 0.15


# ------------------------------------------------------------ retry
def test_retry_cancels_a_request_without_audio_and_sends_one_more():
    fetch, calls = scripted(("hang",), ("ok", 0.01, 0.01))
    (_d, att), took = run(fetch, "retry")
    assert outcomes(att) == [("", "timeout 0.1 s"), ("retry", "ok")] and took < FA + 0.1
    assert calls[1] - calls[0] == pytest.approx(FA, abs=0.05)


def test_retry_after_no_audio_and_after_a_stall():
    (_d, att), _ = run(scripted(("noaudio", 0.02), ("ok", 0.0, 0.0))[0], "retry")
    assert outcomes(att) == [("", "NoAudioReceived"), ("retry", "ok")]
    (_d, att), _ = run(scripted(("stall", 0.02), ("ok", 0.0, 0.0))[0], "retry")
    assert outcomes(att) == [("", "cap 0.3 s"), ("retry", "ok")]


def test_retry_drops_after_two_failures_within_the_bound():
    f, took = fails(scripted(("hang",), ("hang",))[0], "retry")
    assert outcomes(f.attempts) == [("", "timeout 0.1 s"), ("retry", "timeout 0.1 s")] and took < 2 * FA + 0.15
    assert extra_requests(f.attempts) == 1


def test_errors_another_request_cannot_fix_are_not_repeated():
    fetch, calls = scripted(("error", ConnectionError("network unreachable"), 0.0), ("ok", 0.0, 0.0))
    for policy in ("retry", "hedge"):
        fetch, calls = scripted(("error", ConnectionError("network unreachable"), 0.0), ("ok", 0.0, 0.0))
        f, _ = fails(fetch, policy)
        assert outcomes(f.attempts) == [("", "ConnectionError")] and len(calls) == 1
    assert not retryable(ValueError()) and retryable(NoAudio())

    class NoAudioReceived(Exception):  # edge-tts's own class, by name
        pass

    assert retryable(NoAudioReceived())


# ------------------------------------------------------------ hedge
def test_hedge_sends_a_second_request_next_to_the_first_and_the_faster_wins():
    fetch, calls = scripted(("ok", 0.25, 0.05), ("ok", 0.01, 0.01))
    (_d, att), took = run(fetch, "hedge")
    assert outcomes(att) == [("", "cancelled"), ("hedge", "ok")] and took < FA + 0.1
    assert att[1].at_ms == pytest.approx(FA * 1000, abs=50) and extra_requests(att) == 1
    assert format_attempts(att).startswith("cancelled ") and "; hedge@1" in format_attempts(att)


def test_hedge_keeps_the_first_request_and_uses_it_when_it_finishes_first():
    fetch, calls = scripted(("ok", 0.12, 0.01), ("ok", 0.2, 0.0))
    (_d, att), took = run(fetch, "hedge")
    assert outcomes(att) == [("", "ok"), ("hedge", "cancelled")] and took < 0.2


def test_hedge_is_not_sent_when_the_audio_came_in_time():
    fetch, calls = scripted(("ok", 0.02, 0.2), ("ok", 0.0, 0.0))
    (_d, att), _ = run(fetch, "hedge")
    assert outcomes(att) == [("", "ok")] and len(calls) == 1


def test_hedge_after_an_early_failure_is_sent_at_once():
    fetch, calls = scripted(("noaudio", 0.02), ("ok", 0.0, 0.0))
    (_d, att), took = run(fetch, "hedge")
    assert outcomes(att) == [("", "NoAudioReceived"), ("hedge", "ok")] and took < FA


def test_hedge_drops_when_both_fail_within_the_bound():
    f, took = fails(scripted(("hang",), ("hang",))[0], "hedge")
    assert outcomes(f.attempts) == [("", "cap 0.3 s"), ("hedge", "cap 0.3 s")]
    assert took < FA + CAP + 0.15


def test_no_second_request_for_a_segment_that_is_no_longer_wanted():
    for policy in ("retry", "hedge"):
        fetch, calls = scripted(("noaudio", 0.0), ("ok", 0.0, 0.0))
        fails(fetch, policy, keep_going=lambda: False)
        assert len(calls) == 1


def test_attempt_format():
    assert format_attempts([("NoAudioReceived", 2894.4), ("timeout 2.5 s", 2501.0, "retry")]) == \
        "NoAudioReceived 2894 ms; retry timeout 2.5 s 2501 ms"
    assert format_attempts([Attempt("cancelled", 3410.2), Attempt("ok", 912.0, "hedge", 2500.4)]) == \
        "cancelled 3410 ms; hedge@2500 ok 912 ms"


# ------------------------------------------------------------ synthesize_with_policy
class PlannedSynth:
    """A synthesizer with ``fetch``/``decode`` (like EdgeTTS) and a plain ``synthesize``."""

    def __init__(self, *plans):
        self.plans, self.fetched, self.plain = list(plans), 0, 0

    async def fetch(self, text, on_first_audio=None):
        self.fetched += 1
        return await _play(self.plans.pop(0), on_first_audio or (lambda: None))

    def decode(self, data):
        return PCM

    def synthesize(self, text):
        self.plain += 1
        return PCM


def test_off_without_a_cap_is_the_plain_call():
    synth = PlannedSynth()
    out, att = synthesize_with_policy(synth, "x")
    assert out is PCM and synth.plain == 1 and synth.fetched == 0 and outcomes(att) == [("", "ok")]


def test_a_policy_runs_the_requests_and_decodes():
    synth = PlannedSynth(("noaudio", 0.0), ("ok", 0.0, 0.0))
    out, att = synthesize_with_policy(synth, "x", policy="retry", first_audio_timeout_s=FA, call_timeout_s=CAP)
    assert out is PCM and synth.fetched == 2 and synth.plain == 0
    with pytest.raises(ValueError, match="unknown TTS policy"):
        synthesize_with_policy(synth, "x", policy="twice")


def test_a_plain_synthesizer_gets_one_more_call_without_deadlines():
    calls = []

    class Plain:
        def synthesize(self, text):
            calls.append(text)
            if len(calls) == 1:
                raise NoAudio("none")
            return PCM

    out, att = synthesize_with_policy(Plain(), "x", policy="hedge")
    assert out is PCM and outcomes(att) == [("", "NoAudioReceived"), ("retry", "ok")]


# ------------------------------------------------------------ EdgeTTS
class FakeCommunicate:
    """``edge_tts.Communicate``: chunks after delays (seconds), or an exception."""

    script: list = []

    def __init__(self, text, voice, **kw):
        self.text = text

    async def stream(self):
        for item in list(type(self).script):
            if isinstance(item, Exception):
                raise item
            delay, data = item
            await asyncio.sleep(delay)
            yield {"type": "audio", "data": data}


@pytest.fixture
def fake_edge(monkeypatch):
    import edge_tts

    monkeypatch.setattr(edge_tts, "Communicate", FakeCommunicate)
    monkeypatch.setattr(tts_mod, "decode_mp3", lambda data, rate: np.zeros(len(data), np.float32))
    return FakeCommunicate


def test_edge_fetch_reports_the_first_chunk_once(fake_edge):
    fake_edge.script = [(0.0, b"a"), (0.01, b"b")]
    seen = []
    data = asyncio.run(EdgeTTS("vi-VN-HoaiMyNeural").fetch("x", lambda: seen.append(1)))
    assert data == b"ab" and seen == [1]


def test_edge_policy_hedges_a_slow_service(fake_edge):
    fake_edge.script = [(0.0, b"a"), (0.0, b"b")]
    pcm, _ = synthesize_with_policy(EdgeTTS("vi-VN-HoaiMyNeural"), "x", policy="hedge", first_audio_timeout_s=FA,
                                    call_timeout_s=CAP)[0]
    assert pcm.size == 2


def test_edge_no_audio_becomes_no_audio(fake_edge):
    class NoAudioReceived(Exception):
        pass

    fake_edge.script = [NoAudioReceived("No audio was received.")]
    with pytest.raises(NoAudio, match="No audio was received"):
        EdgeTTS("vi-VN-HoaiMyNeural").synthesize("x")
    fake_edge.script = []
    with pytest.raises(NoAudio, match="returned no audio"):
        EdgeTTS("vi-VN-HoaiMyNeural").synthesize("x")


# ------------------------------------------------------------ the indicator
def test_indicator_tts_reason_is_yellow_and_held():
    s = Settings()
    r = assess(Metrics(tts_failed="câu 3: NoAudioReceived"), s)
    assert [(x.signal, x.level) for x in r] == [(TTS, YELLOW)]
    assert r[0].text == "Không tạo được giọng đọc (câu 3: NoAudioReceived)"
    tr = HealthTracker(s)
    tr.note_tts_failed(10.0, "câu 3: NoAudioReceived")
    assert tr.update(10.5, Metrics()).level == YELLOW
    assert tr.update(10.0 + s.indicator_tts_hold_s + s.indicator_down_hold_s + 0.1, Metrics()).level == YELLOW
    h = tr.update(10.0 + s.indicator_tts_hold_s + 2 * s.indicator_down_hold_s + 0.2, Metrics())
    assert h.level == "green"


# ------------------------------------------------------------ the app
class AppTTS(FakeTTS):
    """FakeTTS with EdgeTTS's ``fetch``/``decode``: per text, scripted requests (default: fast ok)."""

    def __init__(self, plans: dict[str, list[tuple]]):
        super().__init__()
        self.plans = {k: list(v) for k, v in plans.items()}
        self.requests: list[str] = []

    def supports(self, lang):
        return True

    def _plan(self, text):
        q = self.plans.get(text)
        return q.pop(0) if q else ("ok", 0.0, 0.0)

    async def fetch(self, text, on_first_audio=None):
        self.requests.append(text)
        self.entered.set()
        return await _play(self._plan(text), on_first_audio or (lambda: None))

    def decode(self, data):
        return PCM

    def synthesize(self, text):
        self.calls.append(text)
        self.entered.set()
        plan = self._plan(text)
        if plan[0] == "noaudio":
            raise NoAudio("No audio was received.")
        return PCM


def _rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _wait_rows(path, n, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if path.exists() and len(_rows(path)) >= n:
            return _rows(path)
        time.sleep(0.02)
    raise AssertionError(f"latency log has {len(_rows(path)) if path.exists() else 0} rows, wanted {n}")


def _settings(p, policy, cap=CAP):
    return Settings(latency_log=str(p), tts_policy=policy, tts_first_audio_timeout_s=FA, tts_call_timeout_s=cap)


@pytest.mark.parametrize("policy,first,tag", [("retry", ("noaudio", 0.02), "; retry ok "),
                                              ("hedge", ("hang",), "; hedge@")])
def test_app_recovers_a_segment_and_plays_in_order(harness, tmp_path, policy, first, tag):
    p = tmp_path / "lat.csv"
    tts = AppTTS({"EN<một>": [first]})
    h = harness(settings=_settings(p, policy), asr=FakeASR(responses=["một", "hai"]), tts=tts)
    h.start()
    h.say(utterance(15), utterance(15))
    one = h.log.wait_for(lambda e: e.kind == RESULT)
    two = h.log.wait_for(lambda e: e.kind == RESULT and e.segment_id == 2)
    assert (one.segment_id, two.segment_id) == (1, 2)
    assert tts.requests == ["EN<một>", "EN<một>", "EN<hai>"] and tts.calls == []
    rows = _wait_rows(p, 2)
    assert [r["status"] for r in rows] == ["played", "played"]
    assert rows[0]["detail"].startswith("tts ") and tag in rows[0]["detail"] and rows[1]["detail"] == ""
    assert not [e for e in h.log.of(WARNING) if "synthesis failed" in e.message]


@pytest.mark.parametrize("policy", ["retry", "hedge"])
def test_app_drops_fast_when_every_request_fails_and_shows_why(harness, tmp_path, policy):
    p = tmp_path / "lat.csv"
    tts = AppTTS({"EN<một>": [("hang",), ("hang",)]})
    h = harness(settings=_settings(p, policy), asr=FakeASR(responses=["một", "hai"]), tts=tts)
    h.start()
    h.say(utterance(15), utterance(15))
    warn = h.log.wait_for(lambda e: e.kind == WARNING and "synthesis failed" in e.message)
    assert warn.segment_id == 1 and "after 2 attempts" in warn.message and warn.data["tts_failed"]
    light = h.log.wait_for(lambda e: e.kind == HEALTH and e.data.get("signal") == TTS)
    assert light.data["level"] == YELLOW and light.data["reason"].startswith("Không tạo được giọng đọc (câu 1: ")
    res = h.log.wait_for(lambda e: e.kind == RESULT)
    assert res.segment_id == 2  # the dropped id was skipped: no gap wait, order kept
    drop = next(r for r in _wait_rows(p, 2) if r["status"] == "dropped")
    assert drop["segment_id"] == "1" and drop["reason"] == "tts_error"
    first, second = drop["detail"].split("; ")
    ms = [float(x.rsplit(" ", 2)[-2]) for x in (first, second)]
    if policy == "retry":  # cancelled at the deadline, twice
        assert second.startswith("retry timeout 0.1 s") and sum(ms) < 2 * FA * 1000 + 100
    else:  # the hedge goes next to the first; both end at their cap
        at = float(second.split("@", 1)[1].split(" ", 1)[0])
        assert second.startswith("hedge@") and at + ms[1] < (FA + CAP) * 1000 + 100


def test_policy_off_without_cap_or_backup_is_one_plain_call_with_the_old_log_detail(harness, tmp_path):
    # (the default until stop 2; now the pair's way (d) is, so the choice is explicit)
    p = tmp_path / "lat.csv"
    tts = AppTTS({"EN<một>": [("noaudio", 0.0)]})
    s = Settings(latency_log=str(p), tts_policy="off", tts_call_timeout_s=0.0, tts_fallback="off")
    h = harness(settings=s, asr=FakeASR(responses=["một", "hai"]), tts=tts)
    h.start()
    h.say(utterance(15), utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT and e.segment_id == 2)
    assert tts.calls == ["EN<một>", "EN<hai>"] and tts.requests == []
    drop = next(r for r in _wait_rows(p, 2) if r["status"] == "dropped")
    assert drop["detail"] == "No audio was received."
    h.log.wait_for(lambda e: e.kind == HEALTH and e.data.get("signal") == TTS)


def test_no_second_request_for_a_segment_of_a_stopped_session(harness):
    tts = AppTTS({"EN<một>": [("noaudio", 0.5), ("ok", 0.0, 0.0)]})
    h = harness(settings=Settings(tts_policy="retry", tts_first_audio_timeout_s=2.0), asr=FakeASR(responses=["một"]),
                tts=tts)
    h.start()
    h.say(utterance(15))
    assert tts.entered.wait(5)
    h.orch.stop()
    h.log.wait_state("stopped")
    time.sleep(0.8)
    assert tts.requests == ["EN<một>"]
    assert not [e for e in h.log.of(HEALTH) if e.data.get("signal") == TTS]


def test_cli_flags_set_the_policy_and_the_cap():
    from audio_translator import cli

    a = cli.build_parser().parse_args(["--tts-policy", "hedge", "--tts-call-timeout", "5"])
    assert cli.tts_settings(a) == {"tts_policy": "hedge", "tts_call_timeout_s": 5.0}
    # 0 = no cap; None would mean the pair's cap
    assert cli.tts_settings(cli.build_parser().parse_args(["--tts-call-timeout", "0"])) == {"tts_call_timeout_s": 0.0}
    assert cli.tts_settings(cli.build_parser().parse_args([])) == {}
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--tts-policy", "twice"])


# ------------------------------------------------------------ the limit of a whole sentence
LIM = 0.25  # between the first-audio deadline (0.1) and the cap (0.3)


def test_no_audio_from_any_request_ends_the_sentence_at_the_limit():
    fetch, calls = scripted(("hang",), ("hang",))
    f, s = fails(fetch, "hedge", sentence_timeout_s=LIM)
    assert LIM <= s < LIM + 0.1 and len(calls) == 2  # without the limit: 0.1 + 0.3
    assert outcomes(f.attempts) == [("", "no audio 0.25 s"), ("hedge", "no audio 0.25 s")]
    assert isinstance(f.last, tts_mod.SentenceTimeout)


def test_a_request_with_audio_at_the_limit_may_finish():
    fetch, _ = scripted(("hang",), ("ok", 0.1, 0.15))  # hedge at 0.1: audio at 0.2, complete at 0.35
    (data, att), s = run(fetch, "hedge", sentence_timeout_s=LIM)
    assert data == b"mp3" and outcomes(att)[1] == ("hedge", "ok") and s > LIM
    assert att[1].first_audio_ms == pytest.approx(100, abs=40) and att[0].first_audio_ms is None


def test_a_request_that_stalls_after_its_audio_is_not_followed_by_another_one():
    # seen 2026-12-10: audio, then silence until the 5 s cap, then a second request that failed too: 10 s
    fetch, calls = scripted(("stall", 0.02), ("ok", 0.0, 0.0))
    f, s = fails(fetch, "hedge", sentence_timeout_s=LIM)
    assert len(calls) == 1 and s == pytest.approx(CAP, abs=0.08)
    assert outcomes(f.attempts) == [("", "cap 0.3 s")] and isinstance(f.last, tts_mod.SentenceTimeout)


def test_no_request_is_sent_shortly_before_the_limit():
    # the first one fails at its cap (0.3) with 0.05 left: another one could not have audio in time
    fetch, calls = scripted(("stall", 0.02), ("ok", 0.0, 0.0))
    f, s = fails(fetch, "hedge", sentence_timeout_s=CAP + 0.05)
    assert len(calls) == 1 and s == pytest.approx(CAP, abs=0.04) and isinstance(f.last, tts_mod.SentenceTimeout)
    fetch, calls = scripted(("stall", 0.02), ("ok", 0.0, 0.0))  # with room, it is sent as before
    (data, _), _ = run(fetch, "hedge", sentence_timeout_s=CAP + FA + 0.1)
    assert data == b"mp3" and len(calls) == 2


def test_the_limit_also_holds_when_the_only_request_with_audio_stalls_later():
    fetch, _ = scripted(("hang",), ("stall", 0.05))  # the hedge has audio at 0.15 and stalls until its cap, 0.4
    f, s = fails(fetch, "hedge", sentence_timeout_s=LIM)
    assert s == pytest.approx(FA + CAP, abs=0.08) and [a.outcome for a in f.attempts] == ["cap 0.3 s", "cap 0.3 s"]


def test_a_failure_before_the_limit_still_sends_the_second_request():
    fetch, calls = scripted(("noaudio", 0.02), ("ok", 0.02, 0.0))
    (data, _), _ = run(fetch, "hedge", sentence_timeout_s=LIM)
    assert data == b"mp3" and len(calls) == 2


@pytest.mark.parametrize("policy,limit,requests,outcome", [("off", 0.15, 1, "no audio 0.15 s"),
                                                           ("retry", 0.15, 1, "timeout 0.1 s"),  # no room for another
                                                           ("retry", 0.22, 2, "timeout 0.1 s")])
def test_the_limit_holds_for_every_policy(policy, limit, requests, outcome):
    fetch, calls = scripted(("hang",), ("hang",))
    f, s = fails(fetch, policy, cap=None, sentence_timeout_s=limit)
    assert s < limit + 0.08 and len(calls) == requests and f.attempts[-1].outcome == outcome


def test_the_backup_voice_reads_at_the_limit_and_only_a_backup_voice_allows_it():
    class Backup:
        voice = "Thomas"

        def synthesize(self, text):
            return PCM

    t0 = time.monotonic()
    out, att = synthesize_with_policy(PlannedSynth(("hang",), ("hang",)), "x", policy="hedge", first_audio_timeout_s=FA,
                                      call_timeout_s=CAP, fallback=Backup(), sentence_timeout_s=LIM)
    assert out is PCM and time.monotonic() - t0 < FA + CAP
    assert [a.outcome for a in att] == ["no audio 0.25 s", "no audio 0.25 s", "ok"]
    with pytest.raises(TTSFailed) as e:  # no backup: giving up early would lose the sentence
        synthesize_with_policy(PlannedSynth(("hang",), ("hang",)), "x", policy="hedge", first_audio_timeout_s=FA,
                               call_timeout_s=CAP, sentence_timeout_s=LIM)
    assert [a.outcome for a in e.value.attempts] == ["cap 0.3 s", "cap 0.3 s"]


def test_a_stuck_name_lookup_does_not_hold_the_sentence():
    # asyncio.run waits for the lookup's thread: with the network half down the limit did nothing
    class Lookup(PlannedSynth):
        async def fetch(self, text, on_first_audio):
            await asyncio.get_running_loop().run_in_executor(None, time.sleep, 1.5)

    t0 = time.monotonic()
    with pytest.raises(TTSFailed):
        synthesize_with_policy(Lookup(), "x", policy="hedge", first_audio_timeout_s=FA, call_timeout_s=CAP)
    assert time.monotonic() - t0 < 1.0


def test_every_pair_that_speaks_with_edge_limits_the_sentence(harness):
    from audio_translator.languages import PAIRS

    for key, pair in PAIRS.items():  # also the pairs whose voice is macOS: the user may choose Edge
        assert (pair.tts_policy, pair.tts_call_timeout_s, pair.tts_fallback) == ("hedge", 5.0, "macos"), key
        assert pair.tts_sentence_timeout_s == PAIRS[("vi", "en")].tts_sentence_timeout_s > pair.tts_call_timeout_s / 2, key


def test_the_sentence_limit_is_a_user_choice():
    from audio_translator import cli, gui

    assert cli.tts_settings(cli.build_parser().parse_args(["--tts-sentence-timeout", "6"])) == {"tts_sentence_timeout_s": 6.0}
    assert cli.tts_settings(gui.parse_args(["--tts-sentence-timeout", "0"])[0]) == {"tts_sentence_timeout_s": 0.0}
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--tts-sentence-timeout", "-1"])


# ------------------------------------------------------------ the macOS backup voice (way d)
import subprocess  # noqa: E402
import wave  # noqa: E402
from pathlib import Path  # noqa: E402

from audio_translator.models import ERROR, INFO  # noqa: E402
from audio_translator.tts import (MacSayTTS, SayError, parse_say_voices, used_fallback)  # noqa: E402

SAY_VOICES = ("Linh (Tiếng Việt (Việt Nam)) vi_VN    # Xin chào! Tên tôi là Linh.\n"
              "Samantha            en_US    # Hello! My name is Samantha.\n"
              "Bad News            en_US    # Hello! My name is Bad News.\n")


class FakeSay:
    """Stands in for ``subprocess.run`` of the ``say`` command: lists voices for ``-v ?``; otherwise
    reads the ``-f`` text file and writes a 16-bit WAV to ``-o`` (or fails as told)."""

    def __init__(self, voices=SAY_VOICES, rate=22050, channels=1, fail=None):
        self.voices, self.rate, self.channels, self.fail = voices, rate, channels, fail
        self.spoken: list[tuple[str, str]] = []
        self.commands: list[list[str]] = []

    def __call__(self, cmd, capture_output=True, text=True, timeout=None):
        self.commands.append(list(cmd))
        if cmd[1:3] == ["-v", "?"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=self.voices, stderr="")
        voice, src, out = cmd[cmd.index("-v") + 1], cmd[cmd.index("-f") + 1], cmd[cmd.index("-o") + 1]
        self.spoken.append((voice, Path(src).read_text(encoding="utf-8")))
        if self.fail == "exit":
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Voice not found")
        if self.fail == "timeout":
            raise subprocess.TimeoutExpired(cmd, timeout)
        if self.fail == "nofile":
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        with wave.open(out, "wb") as w:
            w.setnchannels(self.channels)
            w.setsampwidth(2)
            w.setframerate(self.rate)
            w.writeframes((np.full(self.rate // 10 * self.channels, 16384, dtype="<i2")).tobytes())
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


def test_say_voice_list_is_parsed_with_names_that_hold_spaces_and_brackets():
    assert parse_say_voices(SAY_VOICES) == [("Linh (Tiếng Việt (Việt Nam))", "vi_VN"), ("Samantha", "en_US"),
                                            ("Bad News", "en_US")]


def test_macos_voice_reads_the_text_from_a_file_and_returns_float_pcm():
    say = FakeSay(channels=2)
    pcm, rate = MacSayTTS("Linh", "vi", run=say).synthesize("-v Xin chào")
    assert rate == 22050 and pcm.dtype == np.float32 and pcm.shape == (2205,) and abs(pcm.max() - 0.5) < 1e-6
    assert say.spoken == [("Linh", "-v Xin chào")]
    assert "-v Xin chào" not in say.commands[0]  # never an argument: a text cannot be read as an option
    assert "--data-format=LEI16" in say.commands[0] and "--file-format=WAVE" in say.commands[0]


@pytest.mark.parametrize("fail,match", [("exit", "exited with 1: Voice not found"), ("timeout", "not finished within"),
                                        ("nofile", "wrote no audio")])
def test_macos_voice_errors_are_say_errors(fail, match):
    with pytest.raises(SayError, match=match):
        MacSayTTS("Linh", "vi", run=FakeSay(fail=fail)).synthesize("x")


def test_macos_voice_check_names_what_is_missing():
    assert MacSayTTS("Linh", "vi", run=FakeSay()).check() is None
    assert MacSayTTS("Samantha", "en", run=FakeSay()).check() is None
    assert "no 'Linh' voice for 'en'" in MacSayTTS("Linh", "en", run=FakeSay()).check()

    def missing(cmd, **kw):
        raise FileNotFoundError(2, "No such file or directory", cmd[0])

    assert "'say' command is not available" in MacSayTTS("Linh", "vi", run=missing).check()


class PlainBackup:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def synthesize(self, text):
        self.calls.append(text)
        if self.fail:
            raise self.fail
        return (np.zeros(10, dtype=np.float32), 22050)


def test_backup_voice_reads_a_segment_whose_requests_all_failed():
    # with a backup, the first NoAudioReceived ends the requests (approved at stop 2: a second request
    # saved 0 of 55 sentences); a request without audio by the deadline still gets the hedge
    backup = PlainBackup()
    synth = PlannedSynth(("noaudio", 0.0), ("noaudio", 0.0))
    out, att = synthesize_with_policy(synth, "x", policy="hedge", first_audio_timeout_s=FA, call_timeout_s=CAP,
                                      fallback=backup)
    assert out[1] == 22050 and backup.calls == ["x"] and used_fallback(att) and synth.fetched == 1
    assert outcomes(att) == [("", "NoAudioReceived"), ("fallback", "ok")]
    assert extra_requests(att) == 0  # the backup voice is not a request to the service
    assert format_attempts(att).split("; ")[-1].startswith("fallback ok ")


def test_backup_voice_is_not_used_when_the_service_answers():
    backup = PlainBackup()
    out, att = synthesize_with_policy(PlannedSynth(("ok", 0.0, 0.0)), "x", policy="hedge", first_audio_timeout_s=FA,
                                      call_timeout_s=CAP, fallback=backup)
    assert out is PCM and backup.calls == [] and not used_fallback(att)


def test_backup_voice_failing_too_keeps_the_service_failure():
    backup = PlainBackup(fail=SayError("say exited with 1"))
    with pytest.raises(TTSFailed) as e:
        synthesize_with_policy(PlannedSynth(("noaudio", 0.0)), "x", policy="off", call_timeout_s=CAP, fallback=backup)
    assert isinstance(e.value.last, NoAudio) and outcomes(e.value.attempts) == [("", "NoAudioReceived"),
                                                                                ("fallback", "SayError")]


def test_no_backup_voice_for_a_segment_no_longer_wanted():
    backup = PlainBackup()
    with pytest.raises(TTSFailed):
        synthesize_with_policy(PlannedSynth(("noaudio", 0.0)), "x", policy="off", call_timeout_s=CAP, fallback=backup,
                               keep_going=lambda: False)
    assert backup.calls == []


def test_backup_voice_follows_the_target_language(monkeypatch):
    from audio_translator.languages import pair_profile
    from audio_translator.orchestrator import Orchestrator

    say = FakeSay()
    monkeypatch.setattr(tts_mod.subprocess, "run", say)
    orch = Orchestrator(Settings(tts_fallback="macos"), synthesizer=FakeTTS())
    orch._prepare_fallback(pair_profile("en", "vi"))
    assert (orch._fallback_synth.voice, orch._fallback_synth.lang) == ("Linh", "vi")
    orch._prepare_fallback(pair_profile("vi", "en"))
    assert (orch._fallback_synth.voice, orch._fallback_synth.lang) == ("Samantha", "en")
    orch._prepare_fallback(pair_profile("en", "vi"))
    assert sum(c[1:3] == ["-v", "?"] for c in say.commands) == 2  # each voice checked once
    orch.settings.tts_fallback = "off"
    orch._components(pair_profile("vi", "en"))
    assert orch._fallback_synth is None and orch._speech.backup is None


def test_app_reads_with_the_backup_voice_in_order_and_logs_it(harness, tmp_path, monkeypatch):
    say = FakeSay()
    monkeypatch.setattr(tts_mod.subprocess, "run", say)
    p = tmp_path / "lat.csv"
    tts = AppTTS({"EN<một>": [("noaudio", 0.0), ("noaudio", 0.0)]})
    s = _settings(p, "hedge")
    s.tts_fallback = "macos"
    h = harness(settings=s, asr=FakeASR(responses=["một", "hai"]), tts=tts)
    h.start()
    h.say(utterance(15), utterance(15))
    one = h.log.wait_for(lambda e: e.kind == RESULT)
    two = h.log.wait_for(lambda e: e.kind == RESULT and e.segment_id == 2)
    assert (one.segment_id, two.segment_id) == (1, 2)
    # the first NoAudioReceived hands the sentence to the backup voice: no second request
    assert say.spoken == [("Samantha", "EN<một>")] and tts.requests == ["EN<một>", "EN<hai>"]
    info = h.log.wait_for(lambda e: e.kind == INFO and "backup voice" in e.message)
    assert info.segment_id == 1 and info.data["tts_fallback"] == "Samantha (macOS)"
    rows = _wait_rows(p, 2)
    assert [r["status"] for r in rows] == ["played", "played"]
    assert "fallback ok" in rows[0]["detail"] and rows[0]["detail"].endswith("backup voice Samantha (macOS)")
    assert not [e for e in h.log.of(WARNING) if "synthesis failed" in e.message]
    assert not [e for e in h.log.of(HEALTH) if e.data.get("signal") == TTS]  # heard: no light


def test_app_without_the_macos_voice_warns_and_drops(harness, tmp_path, monkeypatch):
    say = FakeSay(voices="Linh (Tiếng Việt (Việt Nam)) vi_VN    # Xin chào!\n")  # no English voice
    monkeypatch.setattr(tts_mod.subprocess, "run", say)
    p = tmp_path / "lat.csv"
    tts = AppTTS({"EN<một>": [("noaudio", 0.0), ("noaudio", 0.0)]})
    s = _settings(p, "hedge")
    s.tts_fallback = "macos"
    h = harness(settings=s, asr=FakeASR(responses=["một", "hai"]), tts=tts)
    h.start()
    warn = h.log.wait_for(lambda e: e.kind == WARNING and "Backup voice unavailable" in e.message)
    assert "no 'Samantha' voice for 'en'" in warn.message
    h.say(utterance(15), utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT and e.segment_id == 2)
    drop = next(r for r in _wait_rows(p, 2) if r["status"] == "dropped")
    assert drop["reason"] == "tts_error" and say.spoken == []


def test_backup_voice_is_the_pairs_by_default_and_set_by_the_flag():
    from audio_translator import cli
    from audio_translator.languages import pair_profile

    # None = the pair's: a macOS backup for both pairs since stop 2
    assert Settings().tts_fallback is None
    assert pair_profile("vi", "en").tts_fallback == pair_profile("en", "vi").tts_fallback == "macos"
    a = cli.build_parser().parse_args(["--tts-policy", "hedge", "--tts-fallback", "macos"])
    assert cli.tts_settings(a) == {"tts_policy": "hedge", "tts_fallback": "macos"}
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--tts-fallback", "espeak"])
    from audio_translator.gui import parse_args

    args, rest = parse_args(["--tts-policy", "hedge", "--tts-fallback", "macos"])
    assert rest == [] and cli.tts_settings(args) == {"tts_policy": "hedge", "tts_fallback": "macos"}


# ------------------------------------------------------------ the macOS voice as the engine
def _macos_engine_harness(harness, tmp_path, say, monkeypatch, **settings):
    """A harness whose orchestrator builds its own synthesizer (as the app does) with a fake ``say``;
    building an EdgeTTS fails the test."""
    monkeypatch.setattr(tts_mod.subprocess, "run", say)

    def no_edge(*a, **k):
        raise AssertionError("the macos engine must not build an Edge voice")

    monkeypatch.setattr(tts_mod, "EdgeTTS", no_edge)
    p = tmp_path / "lat.csv"
    s = Settings(latency_log=str(p), tts_engine="macos", **settings)
    h = harness(settings=s, asr=FakeASR(responses=["một", "hai"]))
    h.orch._synth_fixed, h.orch._synth = False, None  # not injected: the session picks its engine
    return h, p


def test_macos_engine_reads_every_segment_in_order_without_edge(harness, tmp_path, monkeypatch):
    say = FakeSay()
    # policy and backup are for Edge: with the macos engine they do nothing
    h, p = _macos_engine_harness(harness, tmp_path, say, monkeypatch, tts_policy="hedge", tts_call_timeout_s=CAP,
                                 tts_fallback="macos")
    h.start()
    h.say(utterance(15), utterance(15))
    one = h.log.wait_for(lambda e: e.kind == RESULT)
    two = h.log.wait_for(lambda e: e.kind == RESULT and e.segment_id == 2)
    assert (one.segment_id, two.segment_id) == (1, 2)
    assert say.spoken == [("Samantha", "EN<một>"), ("Samantha", "EN<hai>")]  # target en: Samantha
    assert sum(c[1:3] == ["-v", "?"] for c in say.commands) == 1  # the voice is checked once, at start
    assert h.orch._fallback_synth is None
    rows = _wait_rows(p, 2)
    assert [(r["status"], r["detail"]) for r in rows] == [("played", ""), ("played", "")]


def test_macos_engine_picks_the_voice_of_the_target_language(monkeypatch):
    from audio_translator.languages import pair_profile
    from audio_translator.orchestrator import Orchestrator

    monkeypatch.setattr(tts_mod.subprocess, "run", FakeSay())
    events = []
    orch = Orchestrator(Settings(tts_engine="macos", tts_fallback="macos"), on_event=events.append)
    orch._components(pair_profile("en", "vi"))
    assert isinstance(orch._synth, MacSayTTS) and (orch._synth.voice, orch._synth.lang) == ("Linh", "vi")
    assert orch._fallback_synth is None and orch._synth.supports("vi")
    orch._components(pair_profile("vi", "en"))
    assert (orch._synth.voice, orch._synth.lang) == ("Samantha", "en")
    orch.settings.tts_macos_voice = "Daniel"  # not on this Mac: warned, and Edge reads (no longer refused)
    orch._components(pair_profile("vi", "en"))
    assert orch._speech.engine == "edge" and orch._synth.voice == "en-US-AriaNeural"
    assert [e.message for e in events if e.kind == WARNING and "no 'Daniel' voice for 'en'" in e.message]
    orch.settings.tts_engine = "espeak"
    with pytest.raises(ValueError, match="unknown TTS engine"):
        orch._components(pair_profile("vi", "en"))


class EdgeStandIn(AppTTS):
    """Stands in for ``tts.EdgeTTS(voice)`` in a session that builds its own synthesizer."""

    made: list = []

    def __init__(self, voice):
        super().__init__({})
        self.voice = voice
        EdgeStandIn.made.append(self)


def test_macos_engine_without_the_voice_warns_once_and_speaks_with_edge(harness, tmp_path, monkeypatch):
    # (until stop 2 the session did not start; approved 2026-12-06: warn once, the pair's Edge voice
    # reads with the pair's policy and cap, without a backup since the backup is that same voice)
    say = FakeSay(voices="Linh (Tiếng Việt (Việt Nam)) vi_VN    # Xin chào!\n")  # no English voice
    h, p = _macos_engine_harness(harness, tmp_path, say, monkeypatch)
    EdgeStandIn.made = []
    monkeypatch.setattr(tts_mod, "EdgeTTS", EdgeStandIn)
    for name in ("tts_policy", "tts_call_timeout_s", "tts_fallback"):
        setattr(h.orch.settings, name, None)  # the pair's (vi->en: hedge, cap 5 s, macOS backup)
    for _ in range(2):  # two sessions of one run
        n = len(h.log.events)
        assert h.orch.start(None, "BlackHole")
        h.log.wait_state("running", after=n)
        h.say(utterance(15))
        h.log.wait_for(lambda e: e.kind == RESULT and h.log.events.index(e) >= n)
        h.orch.stop()
        h.log.wait_state("stopped", after=n)
    warns = [e for e in h.log.of(WARNING) if e.data.get("tts_voice_missing")]
    assert len(warns) == 1 and "no 'Samantha' voice for 'en'" in warns[0].message  # once per run
    assert warns[0].data["instead"] == "en-US-AriaNeural" and "tts_engine_unavailable" in warns[0].data
    plan = h.orch._speech
    assert (plan.engine, plan.voice, plan.policy, plan.cap_s, plan.backup) == ("edge", "en-US-AriaNeural", "hedge",
                                                                              5.0, None)
    assert say.spoken == [] and len(EdgeStandIn.made) == 1 and EdgeStandIn.made[0].requests == ["EN<một>", "EN<hai>"]


def test_macos_engine_failure_drops_the_segment_and_shows_why(harness, tmp_path, monkeypatch):
    h, p = _macos_engine_harness(harness, tmp_path, FakeSay(fail="exit"), monkeypatch)
    h.start()
    h.say(utterance(15))
    warn = h.log.wait_for(lambda e: e.kind == WARNING and "synthesis failed" in e.message)
    assert "after" not in warn.message and "Voice not found" in warn.message  # one call, no second attempt
    light = h.log.wait_for(lambda e: e.kind == HEALTH and e.data.get("signal") == TTS)
    assert light.data["level"] == YELLOW
    drop = _wait_rows(p, 1)[0]
    assert drop["status"] == "dropped" and drop["reason"] == "tts_error"


def test_engine_is_the_pairs_by_default_and_set_by_the_flag():
    from audio_translator import cli
    from audio_translator.gui import parse_args
    from audio_translator.languages import pair_profile

    # None = the pair's (stop 2): en->vi the macOS voice, vi->en Edge
    assert Settings().tts_engine is None and Settings().tts_macos_voice is None
    assert (pair_profile("en", "vi").tts_engine, pair_profile("vi", "en").tts_engine) == ("macos", "edge")
    a = cli.build_parser().parse_args(["--tts-engine", "macos"])
    assert cli.tts_settings(a) == {"tts_engine": "macos"}
    assert cli.tts_settings(cli.build_parser().parse_args([])) == {}
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--tts-engine", "espeak"])
    args, rest = parse_args(["--tts-engine", "macos"])
    assert rest == [] and cli.tts_settings(args) == {"tts_engine": "macos"}


# ------------------------------------------------------------ the pairs' speech (stop 2, 2026-12-06)
@pytest.mark.parametrize("policy", ["off", "retry", "hedge"])
def test_first_no_audio_ends_the_requests_when_a_backup_waits(policy):
    fetch, calls = scripted(("noaudio", 0.0), ("ok", 0.0, 0.0))
    fail, took = fails(fetch, policy, no_audio_ends=True)
    assert len(calls) == 1 and outcomes(fail.attempts) == [("", "NoAudioReceived")] and took < FA
    if policy != "off":  # without a backup, retry and hedge still send their second request
        fetch, calls = scripted(("noaudio", 0.0), ("ok", 0.0, 0.0))
        (data, _), _ = run(fetch, policy)
        assert data == b"mp3" and len(calls) == 2


def test_a_slow_request_still_gets_the_hedge_when_a_backup_waits():
    fetch, calls = scripted(("hang",), ("ok", 0.0, 0.0))  # no audio by the deadline: hedge at FA
    (data, att), _ = run(fetch, "hedge", no_audio_ends=True)
    assert data == b"mp3" and len(calls) == 2 and FA - 0.02 <= calls[1] - calls[0] < FA + 0.1
    assert ("hedge", "ok") in outcomes(att)
    fetch, calls = scripted(("hang",), ("noaudio", 0.0))  # the hedge gets no audio: the backup, at once
    fail, took = fails(fetch, "hedge", no_audio_ends=True)
    assert len(calls) == 2 and took < FA + 0.1 < CAP and isinstance(fail.last, NoAudio)


def _orch(monkeypatch, voices=SAY_VOICES, **settings):
    """An orchestrator that builds its own speech (as the app does) with a fake ``say`` and Edge."""
    from audio_translator.orchestrator import Orchestrator

    say = FakeSay(voices=voices)
    monkeypatch.setattr(tts_mod.subprocess, "run", say)
    EdgeStandIn.made = []
    monkeypatch.setattr(tts_mod, "EdgeTTS", EdgeStandIn)
    events = []
    return Orchestrator(Settings(**settings), on_event=events.append), events, say


def _plan(orch):
    p = orch._speech
    return p.engine, p.voice, p.policy, p.cap_s, p.backup


def test_each_pair_speaks_its_own_way_by_default(monkeypatch):
    from audio_translator.languages import pair_profile

    orch, events, _ = _orch(monkeypatch)
    orch._components(pair_profile("en", "vi"))  # (e): the macOS voice Linh, offline
    assert _plan(orch) == ("macos", "Linh", "off", None, None) and isinstance(orch._synth, MacSayTTS)
    orch._components(pair_profile("vi", "en"))  # Aria with way (d), Samantha as the backup
    assert _plan(orch) == ("edge", "en-US-AriaNeural", "hedge", 5.0, "Samantha")
    assert orch._speech.first_audio_s == 2.5 and orch._fallback_synth.voice == "Samantha"
    assert not [e for e in events if e.kind == WARNING]


def test_the_users_choice_comes_before_the_pairs(monkeypatch):
    from audio_translator.languages import pair_profile

    orch, _, _ = _orch(monkeypatch, tts_engine="edge")  # the cloud voice on en->vi: HoaiMy with way (d)
    orch._components(pair_profile("en", "vi"))
    assert _plan(orch) == ("edge", "vi-VN-HoaiMyNeural", "hedge", 5.0, "Linh")
    orch.settings.tts_engine = "macos"
    orch._components(pair_profile("vi", "en"))
    assert _plan(orch) == ("macos", "Samantha", "off", None, None)
    s = orch.settings
    s.tts_engine, s.tts_policy, s.tts_call_timeout_s, s.tts_fallback = None, "retry", 0.0, "off"
    orch._components(pair_profile("vi", "en"))
    assert _plan(orch) == ("edge", "en-US-AriaNeural", "retry", None, None)  # cap 0 = no cap
    s.tts_call_timeout_s = -1.0
    with pytest.raises(ValueError, match=">= 0"):
        orch._components(pair_profile("vi", "en"))
    s.tts_call_timeout_s, s.tts_policy = None, "twice"
    with pytest.raises(ValueError, match="unknown TTS policy"):
        orch._components(pair_profile("vi", "en"))


def test_without_linh_en_vi_warns_once_and_reads_with_hoaimy_way_d(monkeypatch):
    from audio_translator.languages import pair_profile

    orch, events, say = _orch(monkeypatch, voices="Samantha            en_US    # Hello!\n")
    for _ in range(2):  # two sessions
        orch._components(pair_profile("en", "vi"))
    # (d) without its backup: the missing voice is that backup
    assert _plan(orch) == ("edge", "vi-VN-HoaiMyNeural", "hedge", 5.0, None) and orch._fallback_synth is None
    warns = [e for e in events if e.kind == WARNING]
    assert len(warns) == 1 and "no 'Linh' voice for 'vi'" in warns[0].message
    assert "vi-VN-HoaiMyNeural" in warns[0].message and warns[0].data["tts_voice_missing"] == "Linh"
    assert sum(c[1:3] == ["-v", "?"] for c in say.commands) == 1  # checked once
    orch.settings.tts_engine = "edge"  # the cloud voice chosen: Linh would be its backup
    orch._components(pair_profile("en", "vi"))
    warns = [e for e in events if e.kind == WARNING]
    assert len(warns) == 2 and "Backup voice unavailable" in warns[1].message  # its own warning, once
    orch.settings.tts_engine = None
    orch._components(pair_profile("en", "vi"))
    assert len([e for e in events if e.kind == WARNING]) == 2


def test_without_samantha_vi_en_warns_once_and_aria_runs_without_backup(monkeypatch):
    from audio_translator.languages import pair_profile

    orch, events, _ = _orch(monkeypatch, voices="Linh (Tiếng Việt (Việt Nam)) vi_VN    # Xin chào!\n")
    for _ in range(2):
        orch._components(pair_profile("vi", "en"))
    assert _plan(orch) == ("edge", "en-US-AriaNeural", "hedge", 5.0, None) and orch._fallback_synth is None
    warns = [e for e in events if e.kind == WARNING]
    assert len(warns) == 1 and "Backup voice unavailable" in warns[0].message and "'Samantha'" in warns[0].message
    assert warns[0].data["tts_voice_missing"] == "Samantha" and "tts_engine_unavailable" not in warns[0].data


def test_the_speech_plan_says_how_a_session_speaks(harness):
    from audio_translator.orchestrator import SpeechPlan

    assert SpeechPlan("macos", "Linh", "off", 2.5, None, None).describe() == "Linh (macOS, offline)"
    assert SpeechPlan("edge", "en-US-AriaNeural", "hedge", 2.5, 5.0, "Samantha").describe() == (
        "en-US-AriaNeural (Edge TTS, network; hedge at 2.5 s, cap 5 s per request, backup: Samantha (macOS))")
    assert SpeechPlan("edge", "x", "off", 2.5, None, None).describe() == "x (Edge TTS, network; one request, no backup)"
    h = harness()
    h.start()
    info = next(e for e in h.log.of(INFO) if e.message.startswith("Speech: "))
    assert info.data["speech"]["engine"] == "edge" and info.data["speech"]["policy"] == "off"


def test_vi_en_by_default_reads_a_failed_sentence_with_samantha_at_once(harness, tmp_path, monkeypatch):
    """The network drops: Edge answers 'no audio', and Samantha reads at once (no second request)."""
    say = FakeSay()
    monkeypatch.setattr(tts_mod.subprocess, "run", say)
    p = tmp_path / "lat.csv"
    tts = AppTTS({"EN<một>": [("noaudio", 0.0), ("noaudio", 0.0)]})
    h = harness(settings=Settings(latency_log=str(p), tts_first_audio_timeout_s=FA), asr=FakeASR(responses=["một"]),
                tts=tts)
    for name in ("tts_policy", "tts_call_timeout_s", "tts_fallback"):
        setattr(h.orch.settings, name, None)  # the pair's (the harness keeps the old one-request speech)
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT)
    assert tts.requests == ["EN<một>"] and say.spoken == [("Samantha", "EN<một>")]
    assert _wait_rows(p, 1)[0]["detail"].endswith("backup voice Samantha (macOS)")


@pytest.mark.parametrize("target,backup", [("en", "Samantha"), ("zh", "Tingting"), ("ja", "Kyoko"), ("ko", "Yuna")])
def test_a_hanging_edge_hands_the_sentence_to_the_backup_at_the_limit(harness, tmp_path, monkeypatch, target, backup):
    """Every Edge pair: nothing comes back at all (2026-12-10: 9 to 12 s before the backup voice read)."""
    region = {"en": "en_US", "zh": "zh_CN", "ja": "ja_JP", "ko": "ko_KR"}[target]
    say = FakeSay(voices=f"{backup}    {region}    # x\n")
    monkeypatch.setattr(tts_mod.subprocess, "run", say)
    p = tmp_path / "lat.csv"

    class Hanging(AppTTS):
        def supports(self, lang):
            return True

    tts = Hanging({"EN<một>": [("hang",), ("hang",)]})
    h = harness(settings=Settings(latency_log=str(p), target_lang=target, tts_first_audio_timeout_s=FA,
                                  tts_sentence_timeout_s=LIM), asr=FakeASR(responses=["một"]), tts=tts)
    for name in ("tts_policy", "tts_call_timeout_s", "tts_fallback"):
        setattr(h.orch.settings, name, None)  # the pair's: hedge, 5 s per request, the macOS voice
    h.start()
    assert h.orch._speech.sentence_s == LIM and "after 0.25 s without audio" in h.orch._speech.describe()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT)
    assert say.spoken == [(backup, "EN<một>")]
    row = _wait_rows(p, 1)[0]
    assert "no audio 0.25 s" in row["detail"] and row["detail"].endswith(f"backup voice {backup} (macOS)")
    assert LIM * 1000 <= float(row["tts_ms"]) < 5000  # not the 5 s cap of a request


def test_en_vi_by_default_reads_with_linh_without_the_network(harness, tmp_path, monkeypatch):
    say = FakeSay()
    h, _ = _macos_engine_harness(harness, tmp_path, say, monkeypatch)  # building an Edge voice fails
    h.orch.settings.tts_engine = None  # the pair's
    h.orch.settings.source_lang, h.orch.settings.target_lang = "en", "vi"
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT)
    assert say.spoken == [("Linh", "EN<một>")] and h.orch._speech.engine == "macos"


# ------------------------------------------------------------ bench helpers (offline)
def _eval_module(name):
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "eval"))
    spec = importlib.util.spec_from_file_location(name, root / "eval" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_policy_bench_counts_backup_reads_apart_from_losses():
    b = _eval_module("tts_retry_bench")
    rows = [{"voice": "vi-VN-HoaiMyNeural", "arm": a, "outcome": o, "tts_ms": ms, "extra_requests": x, "attempts": t}
            for a, o, ms, x, t in [
                ("c", "lost", "7500", "1", "cap 5 s 5000 ms; hedge@2500 cap 5 s 5000 ms"),
                ("c", "played", "900", "0", "ok 900 ms"),
                ("d", "backup", "3300", "1", "NoAudioReceived 2400 ms; hedge@2400 NoAudioReceived 300 ms; fallback ok 600 ms"),
                ("d", "played", "800", "0", "ok 800 ms")]]
    lines = {ln.split()[1]: ln.split() for ln in b.summarize(rows).splitlines()[1:]}
    # columns: voice, arm, policy, n, lost, lost%, lost_cap, failed, failed%, backup, p50 ...
    assert lines["c"][4:10] == ["1", "50.0%", "1", "1", "50.0%", "0"]
    assert lines["d"][4:10] == ["0", "0.0%", "0", "1", "50.0%", "1"] and lines["d"][2] == "hedge+macos"


def test_policy_bench_macos_only_arm_says_the_sentences_of_d():
    b = _eval_module("tts_retry_bench")
    full = ["a", "b", "c", "d"]
    d = [b.sentence_of(full, "d", i) for i in range(5)]
    assert d == [3, 7, 11, 15, 19]
    assert [b.sentence_of(["e"], "e", i) for i in range(5)] == d  # a run of e alone
    assert [b.sentence_of(full + ["e"], "e", i) for i in range(5)] == d  # e next to the four
    assert [b.sentence_of(full + ["e"], a, 2) for a in full] == [8, 9, 10, 11]  # the Edge arms as before
    assert [b.sentence_of(["a", "c"], a, 1) for a in ("a", "c")] == [2, 3]
    rows = [{"voice": "vi-VN-HoaiMyNeural", "arm": "e", "outcome": "played", "tts_ms": ms, "extra_requests": "0",
             "attempts": f"ok {ms} ms"} for ms in ("500", "700")]
    line = b.summarize(rows).splitlines()[1].split()
    assert line[1:3] == ["e", "macos-only"] and line[3:5] == ["2", "0"]


def test_pair_bench_runs_each_en_vi_speech_configuration_after_vi_en():
    m = _eval_module("pair_latency_bench")
    assert m.plan_round(["d", "e"]) == [(("vi", "en"), "edge"), (("en", "vi"), "d"), (("en", "vi"), "e")]
    s = Settings()
    m.apply_tts(s, "d")
    assert (s.tts_engine, s.tts_policy, s.tts_call_timeout_s, s.tts_fallback) == ("edge", "hedge", 5.0, "macos")
    m.apply_tts(s, "e")
    assert (s.tts_engine, s.tts_policy, s.tts_call_timeout_s, s.tts_fallback) == ("macos", "off", 0.0, "off")
    m.apply_tts(s, "edge")  # every field set (0 = no cap): never the pair's default
    assert (s.tts_engine, s.tts_policy, s.tts_call_timeout_s, s.tts_fallback) == ("edge", "off", 0.0, "off")
    row = {"session_id": "1", "segment_id": "1", "status": "played", "reason": "", "e2e_ms": "3000",
           "playout_wait_ms": "0", "tts_ms": "2000"}
    rows = [dict(row, pair="en-vi/d", detail="tts cap 5 s 5000 ms; fallback ok 500 ms; backup voice Linh (macOS)"),
            dict(row, pair="en-vi/d", detail=""), dict(row, pair="en-vi/e", detail="")]
    out = m.summarize(rows)
    assert out["en-vi/d"]["backup_voice"] == 1 and out["en-vi/e"]["backup_voice"] == 0
    assert out["en-vi/d"]["tts_ms"] == {"p50": 2000, "p95": 2000, "max": 2000}


def test_macos_bench_lists_the_english_voices_and_marks_novelties():
    m = _eval_module("macos_tts_bench")
    text = m.list_english(parse_say_voices(SAY_VOICES))
    assert "Samantha" in text and "usable" in text.split("Samantha")[1].splitlines()[0]
    assert "novelty" in text.split("Bad News")[1].splitlines()[0] and "Linh" not in text
