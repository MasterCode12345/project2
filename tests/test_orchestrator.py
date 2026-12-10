"""One test per row of the plan's I/O & edge-case matrix (plus lifecycle)."""

import threading
import time

import numpy as np
import pytest

from audio_translator.config import Settings
from audio_translator.models import ERROR, INFO, RESULT, STOPPED, WARNING
from conftest import FakeASR, FakeTranslator, FakeTTS, silence_frame, utterance


def test_happy_path(harness):
    h = harness()
    h.start()
    h.say([silence_frame()] * 5, utterance(30))
    ev = h.log.wait_for(lambda e: e.kind == RESULT)
    assert ev.data["source_text"] == "Xin chào, bạn khỏe không?"
    assert ev.data["text"] == "EN<Xin chào, bạn khỏe không?>"
    assert ev.data["latency"] is not None and ev.data["latency"] >= 0
    ts = ev.data["timestamps"]
    for k in ("speech_end", "asr_end", "mt_end", "tts_end", "first_audio_out"):
        assert k in ts
    assert ts["speech_end"] <= ts["asr_end"] <= ts["mt_end"] <= ts["tts_end"] <= ts["first_audio_out"]
    assert ev.session_id == h.orch.current_session and ev.segment_id == 1
    time.sleep(0.2)
    out = h.outputs[-1]
    assert out.kw["samplerate"] == 48000 and out.kw["channels"] == 2
    assert out.nonzero_samples >= 4800  # 0.1 s @ 24 kHz resampled to 48 kHz
    h.orch.stop()
    h.log.wait_state(STOPPED)
    assert h.log.of(ERROR) == []


def test_long_utterance_is_split_and_all_played_in_order(harness):
    s = Settings(max_segment_s=0.3)  # 10 frames
    h = harness(settings=s)
    h.start()
    h.say(utterance(35))
    # 4 forced cuts cover pre-roll + 35 speech frames; the closing 300 ms of
    # silence has no voiced frame, so it is discarded and never reaches ASR.
    h.log.wait_for(lambda e: e.kind == RESULT and e.segment_id == 4)
    deadline = time.monotonic() + 5
    while h.script and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.2)
    results = [e.segment_id for e in h.log.of(RESULT)]
    assert results == sorted(results) == [1, 2, 3, 4]
    assert [a.size for a in h.asr.calls] == [10 * 480] * 4
    joined = np.concatenate(h.asr.calls)
    speech = np.concatenate([f for f in utterance(35, 0)])
    start = int(np.flatnonzero(joined)[0]) - 1  # sine starts at an exact zero sample
    assert np.array_equal(joined[start:start + speech.size], speech)  # no audio lost at the cuts


def test_network_failure_skips_segment_and_session_continues(harness):
    asr = FakeASR(responses=["một", "hai"])
    h = harness(asr=asr, translator=FakeTranslator(fail_on={"một"}))
    h.start()
    h.say(utterance(15), utterance(15))
    warn = h.log.wait_for(lambda e: e.kind == WARNING and "translation failed" in e.message)
    assert warn.segment_id == 1
    res = h.log.wait_for(lambda e: e.kind == RESULT)
    assert res.segment_id == 2 and res.data["source_text"] == "hai"
    assert h.orch.state == "running"


def test_tts_failure_skips_segment(harness):
    asr = FakeASR(responses=["một", "hai"])
    h = harness(asr=asr, tts=FakeTTS(fail_on={"EN<một>"}))
    h.start()
    h.say(utterance(15), utterance(15))
    h.log.wait_for(lambda e: e.kind == WARNING and "synthesis failed" in e.message)
    res = h.log.wait_for(lambda e: e.kind == RESULT)
    assert res.segment_id == 2  # no 5 s gap wait: the failed id was skipped explicitly
    assert res.data["timestamps"]["first_audio_out"] - res.data["timestamps"]["tts_end"] < 1.0


def test_empty_transcript_makes_no_mt_or_tts_call(harness):
    h = harness(asr=FakeASR(default="   "))
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == INFO and "no speech" in e.message)
    time.sleep(0.1)
    assert h.translator.calls == [] and h.tts.calls == []
    assert h.log.of(RESULT) == []


def test_stop_mid_flight_discards_old_session(harness):
    gate = threading.Event()
    h = harness(tts=FakeTTS(gate=gate))
    h.start()
    h.say(utterance(15), utterance(15))
    assert h.tts.entered.wait(5)
    deadline = time.monotonic() + 5
    while h.orch._tl_q.qsize() == 0 and time.monotonic() < deadline:
        time.sleep(0.01)  # let segment 2 queue up behind the blocked TTS
    out = h.outputs[-1]
    h.orch.stop()
    h.log.wait_state(STOPPED)
    gate.set()  # in-flight synthesis now completes for a dead session
    time.sleep(0.3)
    assert h.log.of(RESULT) == []
    assert out.nonzero_samples == 0 and not out.active
    assert h.orch.stats()["dropped_stale"] >= 1
    stopped = [e for e in h.log.events if e.data.get("state") == STOPPED][-1]
    assert stopped.data["discarded"] >= 1


def test_restart_after_stop_uses_new_session(harness):
    h = harness()
    h.start()
    first = h.orch.current_session
    h.orch.stop()
    n = len(h.log.events)
    h.log.wait_state(STOPPED)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state("running", after=n)
    assert h.orch.current_session == first + 1
    h.say(utterance(15))
    ev = h.log.wait_for(lambda e: e.kind == RESULT)
    assert ev.session_id == first + 1 and ev.segment_id == 1


def test_overload_drops_oldest_pending_and_warns(harness):
    gate = threading.Event()
    s = Settings(translation_queue_size=1, playout_max_pending=8)
    h = harness(settings=s, asr=FakeASR(responses=[f"câu {i}" for i in range(1, 7)]),
                tts=FakeTTS(gate=gate))
    h.start()
    for _ in range(5):
        h.say(utterance(12, 12))
    h.log.wait_for(lambda e: e.kind == WARNING and "Overload" in e.message)
    gate.set()
    h.log.wait_for(lambda e: e.kind == RESULT and e.segment_id == 5)
    played = [e.segment_id for e in h.log.of(RESULT)]
    dropped = [e.segment_id for e in h.log.of(WARNING) if "Overload" in e.message]
    assert played == sorted(played)
    assert set(played).isdisjoint(dropped) and set(played) | set(dropped) == {1, 2, 3, 4, 5}
    assert h.orch.stats()["dropped_overload"] == len(dropped) >= 1
    assert h.orch.state == "running"


def test_output_device_removed_reports_and_stops(harness):
    h = harness()
    h.start()
    h.outputs[-1].remove_device(notify=True)
    err = h.log.wait_for(lambda e: e.kind == ERROR)
    assert "BlackHole 2ch" in err.message
    h.log.wait_state(STOPPED)
    assert h.orch.state == STOPPED
    assert h.inputs[-1].closed and h.outputs[-1].closed


def test_output_device_hang_detected_by_watchdog(harness):
    h = harness()
    h.start()
    h.outputs[-1].hang()
    err = h.log.wait_for(lambda e: e.kind == ERROR, timeout=3)
    assert "Output device 'BlackHole 2ch'" in err.message
    h.log.wait_state(STOPPED)


def test_input_device_removed_reports_and_stops(harness):
    h = harness()
    h.start()
    h.inputs[-1].remove_device(notify=False)
    err = h.log.wait_for(lambda e: e.kind == ERROR, timeout=3)
    assert "Input device 'Fake Mic'" in err.message
    h.log.wait_state(STOPPED)


def test_missing_output_device_fails_start_cleanly(harness):
    h = harness(missing_output=True)
    assert h.orch.start(None, "BlackHole")
    err = h.log.wait_for(lambda e: e.kind == ERROR)
    assert "BlackHole" in err.message
    h.log.wait_state(STOPPED)
    assert h.outputs == [] and h.inputs == []
    assert not h.asr.loaded  # devices are resolved before the (large) model load


def test_failure_after_stop_is_not_reported(harness):
    gate = threading.Event()

    class SlowFailingMT(FakeTranslator):
        def translate(self, text):
            self.calls.append(text)
            gate.wait(5)
            raise ConnectionError("network unreachable")

    h = harness(translator=SlowFailingMT())
    h.start()
    h.say(utterance(15))
    deadline = time.monotonic() + 5
    while not h.translator.calls and time.monotonic() < deadline:
        time.sleep(0.01)
    h.orch.stop()
    h.log.wait_state(STOPPED)
    gate.set()
    time.sleep(0.3)
    assert h.log.of(WARNING) == []
    assert h.orch.stats()["segments_skipped"] == 0


def test_unsupported_tts_language_fails_start():
    from conftest import Harness

    class FrenchOnly(FakeTTS):
        def supports(self, lang):
            return lang == "fr"

    h = Harness(tts=FrenchOnly())
    try:
        h.orch.start(None, "BlackHole")
        err = h.log.wait_for(lambda e: e.kind == ERROR)
        assert "target language 'en'" in err.message
    finally:
        h.orch.shutdown()


def test_stop_while_starting_aborts(harness):
    load_gate = threading.Event()

    class SlowASR(FakeASR):
        def load(self):
            load_gate.wait(5)

    h = harness(asr=SlowASR())
    assert h.orch.start(None, "BlackHole")
    h.orch.stop()
    load_gate.set()
    h.log.wait_state(STOPPED)
    assert h.inputs == [] and h.outputs == []


# ------------------------------------------------- model selection (plan-model-selection)
from audio_translator.model_manager import ModelManager  # noqa: E402
from audio_translator.models import MODEL, RUNNING, STARTING  # noqa: E402
from conftest import FakeModelFactory  # noqa: E402


def model_harness(harness, gated=(), fail=(), downloaded=("small", "medium"), model="medium"):
    f = FakeModelFactory(gated=gated, fail=fail)
    mgr = ModelManager(f, max_loaded=2, is_downloaded=lambda n: n in downloaded)
    h = harness(settings=Settings(model_size=model), model_manager=mgr)
    return h, f, mgr


def selected_event(h, name):
    return h.log.wait_for(lambda e: e.kind == MODEL and e.data.get("model") == name
                          and e.data.get("detail") == "selected")


def test_list_models_marks_selected_and_download_state(harness):
    h, _, _ = model_harness(harness)
    info = {m.name: m for m in h.orch.list_models()}
    assert info["medium"].selected and not info["small"].selected
    assert info["small"].status == "downloaded" and info["large-v3"].status == "not-downloaded"


def test_cached_switch_is_immediate_without_reload(harness):
    h, f, _ = model_harness(harness)
    for name in ("small", "medium"):
        assert h.orch.select_model(name)
        selected_event(h, name)
    assert sorted(f.load_calls) == ["medium", "small"]
    for name in ("small", "medium", "small"):
        t0 = time.monotonic()
        assert h.orch.select_model(name)
        assert h.orch.selected_model == name and time.monotonic() - t0 < 1.0
    assert sorted(f.load_calls) == ["medium", "small"]  # no reload


def test_background_preload_returns_at_once(harness):
    h, f, mgr = model_harness(harness, gated=["large-v3-turbo"])
    t0 = time.monotonic()
    assert h.orch.select_model("large-v3-turbo")
    assert time.monotonic() - t0 < 0.2
    loading = h.log.wait_for(lambda e: e.kind == MODEL and e.data.get("status") == "loading")
    assert "downloading" in loading.message  # not on disk -> download first
    assert h.orch.selected_model == "medium"  # not applied until loaded
    f.release("large-v3-turbo")
    selected_event(h, "large-v3-turbo")
    assert h.orch.selected_model == "large-v3-turbo"
    statuses = [e.data["status"] for e in h.log.of(MODEL) if e.data.get("model") == "large-v3-turbo"]
    assert statuses.index("loading") < statuses.index("loaded")


def test_start_during_preload_waits_for_same_load(harness):
    h, f, _ = model_harness(harness, gated=["small"])
    h.orch.select_model("small")
    assert f.started["small"].wait(2)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_for(lambda e: e.kind == "status" and "Loading ASR model 'small'" in e.message)
    assert h.orch.state == STARTING
    f.release("small")
    h.log.wait_state(RUNNING)
    assert f.load_calls == ["small"]
    assert h.orch.selected_model == "small"
    h.say(utterance(15))
    res = h.log.wait_for(lambda e: e.kind == RESULT)
    assert res.data["source_text"] == "text from small"


def test_stop_during_model_wait_aborts_and_unpins(harness):
    h, f, mgr = model_harness(harness, gated=["medium"])
    assert h.orch.start(None, "BlackHole")
    assert f.started["medium"].wait(2)
    h.orch.stop()
    f.release("medium")
    h.log.wait_state(STOPPED)
    assert not [e for e in h.log.of("status") if e.data.get("state") == RUNNING]
    assert not mgr._pins and mgr.is_loaded("medium")


def test_session_model_is_pinned_and_never_evicted(harness):
    h, f, mgr = model_harness(harness)
    h.start()
    assert mgr._pins["medium"] == 1
    mgr.get("small")
    mgr.get("tiny")  # cap 2: "medium" is LRU but in use
    assert "medium" in mgr.loaded_names()
    h.orch.stop()
    h.log.wait_state(STOPPED)
    assert not mgr._pins


def test_rapid_reselection_latest_wins(harness):
    h, f, mgr = model_harness(harness, gated=["tiny", "base"])
    h.orch.select_model("tiny")
    h.orch.select_model("base")
    f.release("base")
    selected_event(h, "base")
    f.release("tiny")
    h.log.wait_for(lambda e: e.kind == MODEL and e.data.get("model") == "tiny"
                   and e.data.get("status") == "loaded")
    time.sleep(0.05)
    assert h.orch.selected_model == "base"
    assert mgr.is_loaded("tiny")  # earlier load lands in cache, never applied


def test_rapid_reselection_to_cached_model_beats_slow_load(harness):
    h, f, mgr = model_harness(harness, gated=["large-v3"])
    h.orch.select_model("small")
    selected_event(h, "small")
    h.orch.select_model("large-v3")
    h.orch.select_model("small")
    assert h.orch.selected_model == "small"
    f.release("large-v3")
    h.log.wait_for(lambda e: e.kind == MODEL and e.data.get("model") == "large-v3"
                   and e.data.get("status") == "loaded")
    time.sleep(0.05)
    assert h.orch.selected_model == "small"


def test_select_while_running_is_refused(harness):
    h, f, _ = model_harness(harness)
    h.start()
    assert not h.orch.select_model("small")
    h.log.wait_for(lambda e: e.kind == WARNING and "Cannot change the model" in e.message)
    assert h.orch.selected_model == "medium" and h.orch.state == "running"
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["source_text"] == "text from medium"


def test_load_failure_keeps_previous_model(harness):
    h, f, _ = model_harness(harness, fail=["small"])
    assert h.orch.select_model("small")
    err = h.log.wait_for(lambda e: e.kind == ERROR)
    assert "small" in err.message and "keeping 'medium'" in err.message
    assert h.orch.selected_model == "medium"
    h.start()  # previous model still usable
    assert f.load_calls[-1] == "medium"


def test_unknown_model_is_rejected(harness):
    h, _, _ = model_harness(harness)
    assert not h.orch.select_model("large-v2")
    assert "Unknown model" in h.log.wait_for(lambda e: e.kind == ERROR).message
    assert h.orch.selected_model == "medium"


def test_injected_asr_has_no_model_selection(harness):
    h = harness()
    assert h.orch.list_models() == []
    assert not h.orch.select_model("small")


def test_start_during_failing_preload_runs_on_previous_model(harness):
    h, f, _ = model_harness(harness, gated=["small"], fail=["small"])
    h.orch.select_model("small")
    assert f.started["small"].wait(2)
    assert h.orch.start(None, "BlackHole")
    f.release("small")
    h.log.wait_state(RUNNING)
    assert h.orch.selected_model == "medium"
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["source_text"] == "text from medium"
    assert len(h.log.of(ERROR)) == 1 and "keeping 'medium'" in h.log.of(ERROR)[0].message


def test_loaded_event_for_selected_model_is_marked_selected(harness):
    h, f, _ = model_harness(harness)
    h.orch.select_model("small")
    ev = h.log.wait_for(lambda e: e.kind == MODEL and e.data.get("model") == "small"
                        and e.data.get("status") == "loaded" and e.data.get("detail") == "ready")
    assert ev.data["selected"] is True


# ------------------------------------------------------------ MT backend selection
class Backends:
    """Fake package preparer + offline/Google factories for the orchestrator's MT wiring."""

    def __init__(self, cached=True, prepare_error=None, offline_fail_on=()):
        self.cached = cached
        self.prepare_error = prepare_error
        self.prepare_calls = 0
        self.offline = FakeTranslator(fail_on=set(offline_fail_on))
        self.google = FakeTranslator()
        self.google.translate = lambda text, _g=self.google: (_g.calls.append(text), f"G<{text}>")[1]
        self.google_made = 0

    def prepare(self, cache_dir, url, on_download=None, source="vi", target="en"):
        self.prepare_calls += 1
        self.langs = (source, target)
        if not self.cached and on_download:
            on_download()
        if self.prepare_error:
            raise self.prepare_error
        self.cached = True
        return "/fake/pkg"

    def make_google(self, source, target):
        self.google_made += 1
        return self.google

    def kwargs(self):
        return dict(package_preparer=self.prepare, offline_translator_factory=lambda pkg: self.offline,
                    google_translator_factory=self.make_google)


def test_offline_happy_path_makes_no_google_call(harness):
    b = Backends()
    h = harness(mt=b.kwargs())
    h.start()
    h.say(utterance(15))
    ev = h.log.wait_for(lambda e: e.kind == RESULT)
    assert ev.data["text"] == "EN<Xin chào, bạn khỏe không?>"
    assert b.google_made == 0 and b.google.calls == []
    assert h.log.of(WARNING) == []


def test_offline_first_run_reports_download(harness):
    b = Backends(cached=False)
    h = harness(mt=b.kwargs())
    h.start()
    assert any("Downloading translation model" in e.message for e in h.log.of("status"))
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"].startswith("EN<")


def test_offline_package_failure_starts_with_google_and_retries_next_session(harness):
    b = Backends(cached=False, prepare_error=RuntimeError("download failed: Network is unreachable"))
    h = harness(mt=b.kwargs())
    h.start()
    warn = h.log.wait_for(lambda e: e.kind == WARNING)
    assert "Network is unreachable" in warn.message and "Google" in warn.message
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "G<Xin chào, bạn khỏe không?>"
    h.orch.stop()
    h.log.wait_state(STOPPED)
    b.prepare_error = None
    n = len(h.log.events)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state(RUNNING, after=n)
    assert b.prepare_calls == 2
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT and h.log.events.index(e) > n).data["text"].startswith("EN<")


def test_offline_segment_error_falls_back_to_google_for_that_segment(harness):
    b = Backends(offline_fail_on={"một"})
    asr = FakeASR(responses=["một", "hai"])
    h = harness(mt=b.kwargs(), asr=asr)
    h.start()
    h.say(utterance(15), utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT and e.segment_id == 2)
    texts = [e.data["text"] for e in h.log.of(RESULT)]
    assert texts == ["G<một>", "EN<hai>"]
    assert b.offline.calls == ["một", "hai"] and b.google.calls == ["một"]
    assert any("Offline translation failed" in e.message for e in h.log.of(WARNING))


def test_offline_and_google_both_fail_skips_segment(harness):
    b = Backends(offline_fail_on={"một"})
    b.google.translate = lambda text: (_ for _ in ()).throw(ConnectionError("too many requests"))
    h = harness(mt=b.kwargs(), asr=FakeASR(responses=["một", "hai"]))
    h.start()
    h.say(utterance(15), utterance(15))
    ev = h.log.wait_for(lambda e: e.kind == RESULT)
    assert ev.segment_id == 2 and ev.data["text"] == "EN<hai>"
    assert any("translation failed" in e.message and "too many requests" in e.message
               for e in h.log.of(WARNING))
    assert h.orch.stats()["segments_skipped"] == 1


def test_google_mode_never_prepares_package(harness):
    b = Backends()
    h = harness(settings=Settings(translator="google"), mt=b.kwargs())
    h.start()
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "G<Xin chào, bạn khỏe không?>"
    assert b.prepare_calls == 0 and b.offline.calls == []


def test_empty_offline_result_skips_segment(harness):
    b = Backends()
    b.offline.translate = lambda text: ""
    h = harness(mt=b.kwargs())
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == INFO and "empty translation" in e.message)
    assert h.tts.calls == [] and b.google.calls == []


def test_stop_during_translation_download_aborts_before_asr_load(harness):
    gate, entered = threading.Event(), threading.Event()
    b = Backends(cached=False)
    real = b.prepare

    def gated(*a, **kw):
        entered.set()
        assert gate.wait(5)
        return real(*a, **kw)

    asr = FakeASR()
    kw = b.kwargs()
    kw["package_preparer"] = gated
    h = harness(mt=kw, asr=asr)
    assert h.orch.start(None, "BlackHole")
    assert entered.wait(2)
    h.orch.stop()
    gate.set()
    h.log.wait_state(STOPPED)
    assert not asr.loaded and h.inputs == [] and h.outputs == []


def test_package_preparer_gets_configured_languages(harness):
    b = Backends()
    h = harness(mt=b.kwargs())
    h.start()
    assert b.langs == ("vi", "en")


def test_offline_load_failure_uses_google_and_retries_next_session(harness):
    b = Backends()
    fails = [RuntimeError("cannot load model.bin")]

    def load():
        if fails:
            raise fails.pop()

    b.offline.load = load
    h = harness(mt=b.kwargs())
    h.start()
    warn = h.log.wait_for(lambda e: e.kind == WARNING)
    assert "cannot load model.bin" in warn.message and "Google" in warn.message
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "G<Xin chào, bạn khỏe không?>"
    h.orch.stop()
    h.log.wait_state(STOPPED)
    n = len(h.log.events)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state(RUNNING, after=n)
    assert b.prepare_calls == 2
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT and h.log.events.index(e) > n).data["text"].startswith("EN<")


# ------------------------------------------------- multilingual CT2 models
class _MtModels:
    def __init__(self, load_errors=()):
        self.made, self.load_errors = [], list(load_errors)

    def factory(self, name, source, target):
        self.made.append((name, source, target))
        tr = FakeTranslator()
        tr.translate = lambda text, _t=tr: (_t.calls.append(text), f"NLLB<{text}>")[1]

        def load():
            if self.load_errors:
                raise self.load_errors.pop(0)

        tr.load = load
        return tr


def test_multilingual_model_translates_and_is_reused_across_sessions(harness):
    b, m = Backends(), _MtModels()
    h = harness(settings=Settings(translator="nllb-600m"), mt={**b.kwargs(), "mt_model_factory": m.factory})
    h.start()
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "NLLB<Xin chào, bạn khỏe không?>"
    assert m.made == [("nllb-600m", "vi", "en")] and b.prepare_calls == 0 and b.google_made == 0
    h.orch.stop()
    h.log.wait_state(STOPPED)
    n = len(h.log.events)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state(RUNNING, after=n)
    assert m.made == [("nllb-600m", "vi", "en")]  # loaded once


def test_unconverted_multilingual_model_uses_google_and_retries_next_session(harness):
    b = Backends()
    m = _MtModels(load_errors=[RuntimeError("not converted yet. Run: uv run … convert_mt_model.py nllb-600m")])
    h = harness(settings=Settings(translator="nllb-600m"), mt={**b.kwargs(), "mt_model_factory": m.factory})
    h.start()
    warn = h.log.wait_for(lambda e: e.kind == WARNING)
    assert "convert_mt_model.py nllb-600m" in warn.message and "Google" in warn.message
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "G<Xin chào, bạn khỏe không?>"
    h.orch.stop()
    h.log.wait_state(STOPPED)
    n = len(h.log.events)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state(RUNNING, after=n)
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT and h.log.events.index(e) > n).data["text"].startswith("NLLB<")


def test_multilingual_model_segment_error_falls_back_to_google(harness):
    b, m = Backends(), _MtModels()
    real = m.factory

    def failing(*key):
        tr = real(*key)
        tr.translate = lambda text: (_ for _ in ()).throw(RuntimeError("decode error"))
        return tr

    h = harness(settings=Settings(translator="m2m100-418m"), mt={**b.kwargs(), "mt_model_factory": failing})
    h.start()
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "G<Xin chào, bạn khỏe không?>"
    assert any("Offline translation failed" in e.message for e in h.log.of(WARNING))


def test_default_translator_is_still_argos():
    from audio_translator.languages import pair_profile

    assert Settings().translator is None  # = the pair's
    assert pair_profile("vi", "en").translator == pair_profile("en", "vi").translator == "offline"


# ------------------------------------------------- M4b casing/punctuation restoration
class _Restorers:
    def __init__(self, load_errors=(), langs=("vi",), fail=False):
        self.made, self.calls, self.load_errors, self.langs, self.fail = [], [], list(load_errors), langs, fail

    def factory(self, name):
        self.made.append(name)
        outer = self

        class R:
            def supports(self, lang):
                return lang in outer.langs

            def load(self):
                if outer.load_errors:
                    raise outer.load_errors.pop(0)

            def restore(self, text, lang):
                outer.calls.append((text, lang))
                if outer.fail:
                    raise RuntimeError("encoder blew up")
                return f"R<{text}>"

        return R()


def test_restorer_runs_before_translation_and_is_reused_across_sessions(harness):
    b, r = Backends(), _Restorers()
    h = harness(settings=Settings(restore="vibert-capu"), mt={**b.kwargs(), "restorer_factory": r.factory})
    h.start()
    h.say(utterance(15))
    ev = h.log.wait_for(lambda e: e.kind == RESULT)
    assert ev.data["text"] == "EN<R<Xin chào, bạn khỏe không?>>"
    assert r.calls == [("Xin chào, bạn khỏe không?", "vi")]
    h.orch.stop()
    h.log.wait_state(STOPPED)
    n = len(h.log.events)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state(RUNNING, after=n)
    assert r.made == ["vibert-capu"]  # loaded once


def test_unconverted_restorer_translates_as_recognised_and_retries(harness):
    b = Backends()
    r = _Restorers(load_errors=[RuntimeError("not converted yet. Run: uv run … convert_capu_model.py vibert-capu")])
    h = harness(settings=Settings(restore="vibert-capu"), mt={**b.kwargs(), "restorer_factory": r.factory})
    h.start()
    warn = h.log.wait_for(lambda e: e.kind == WARNING)
    assert "convert_capu_model.py vibert-capu" in warn.message and "as recognised" in warn.message
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "EN<Xin chào, bạn khỏe không?>"
    h.orch.stop()
    h.log.wait_state(STOPPED)
    n = len(h.log.events)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state(RUNNING, after=n)
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT and h.log.events.index(e) > n).data["text"].startswith("EN<R<")


@pytest.mark.parametrize("kind", ["segment_error", "unsupported_language"])
def test_restorer_problems_never_lose_the_segment(harness, kind):
    b = Backends()
    r = _Restorers(fail=kind == "segment_error", langs=("vi",) if kind == "segment_error" else ("fr",))
    h = harness(settings=Settings(restore="vibert-capu"), mt={**b.kwargs(), "restorer_factory": r.factory})
    h.start()
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "EN<Xin chào, bạn khỏe không?>"
    msg = "restoration failed" if kind == "segment_error" else "does not support 'vi'"
    assert any(msg in e.message for e in h.log.of(WARNING))


def test_unknown_restorer_names_are_rejected(harness):
    h = harness(settings=Settings(restore="magic"), mt=Backends().kwargs())
    with pytest.raises(ValueError, match="Unknown restorer"):
        h.orch._prepare_restorer()


def test_auto_restore_is_the_default_and_uses_a_converted_model(harness, tmp_path, monkeypatch):
    import audio_translator.restore as restore

    assert Settings().restore == "auto" and Settings().translator is None
    monkeypatch.setattr(restore, "MT_MODELS_DIR", tmp_path / "models")
    (tmp_path / "models" / "vibert-capu-ct2").mkdir(parents=True)
    (tmp_path / "models" / "vibert-capu-ct2" / "model.bin").write_text("x")
    b, r = Backends(), _Restorers()
    h = harness(mt={**b.kwargs(), "restorer_factory": r.factory})
    h.start()
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "EN<R<Xin chào, bạn khỏe không?>>"
    assert r.made == ["vibert-capu"]


@pytest.mark.parametrize("source_lang", ["vi", "en"])
def test_auto_restore_without_a_model_is_silent(harness, source_lang):
    b, r = Backends(), _Restorers()
    h = harness(settings=Settings(source_lang=source_lang), mt={**b.kwargs(), "restorer_factory": r.factory})
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT)
    assert r.made == [] and not any("Restorer" in e.message for e in h.log.of(WARNING))


# ------------------------------------------------------- M3a noise suppression
class _DelayEnhancer:
    """Pass-through enhancer delayed by exactly one frame (makes shifts exact)."""

    latency_samples = 480

    def __init__(self):
        self.reset()

    def reset(self):
        self._prev = np.zeros(480, np.float32)

    def process(self, frame):
        out, self._prev = self._prev, frame.astype(np.float32)
        return out


def _segments_from_worker(orch, frames, ns):
    """Drive _segment_worker directly with exact capture times t = (i+1)*30 ms."""
    from audio_translator.segmenter import Segmenter
    from conftest import energy_vad

    orch._session = 99
    orch._segmenter = Segmenter(energy_vad, silence_ms=300)
    orch._ns = ns
    for i, f in enumerate(frames):
        orch._frames_q.put((99, f, (i + 1) * 0.03))
    th = threading.Thread(target=orch._segment_worker, daemon=True)
    th.start()
    deadline = time.monotonic() + 5
    while orch._frames_q.qsize() and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.1)
    orch._shutdown.set()
    th.join(2)
    out = []
    while not orch._seg_q.empty():
        out.append(orch._seg_q.get_nowait())
    return out


def test_ns_off_by_default_keeps_no_stage(harness):
    h = harness()
    h.start()
    assert h.orch._ns is None
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT)


def test_ns_timestamps_subtract_enhancer_latency(harness):
    from audio_translator.denoise import NoiseSuppressor

    frames = [silence_frame()] * 5 + utterance(20, 15)
    off = _segments_from_worker(harness().orch, frames, None)
    ns = NoiseSuppressor(_DelayEnhancer(), mix=1.0, gate_snr_db=None)
    on = _segments_from_worker(harness().orch, frames, ns)
    assert len(off) == len(on) == 1
    # Everything arrives one frame late; subtracting the declared latency puts
    # speech_start/speech_end back on the capture timeline exactly.
    for k in ("speech_start", "speech_end"):
        assert on[0].timestamps[k] == pytest.approx(off[0].timestamps[k])
    assert np.array_equal(on[0].audio, off[0].audio)


def test_ns_logmmse_session_reaches_asr_and_resets_per_session(harness):
    s = Settings(ns_mode="logmmse", ns_mix=0.4, ns_gate_snr_db=None)
    h = harness(settings=s)
    h.start()
    first_ns = h.orch._ns
    assert first_ns is not None and first_ns.latency_samples > 0
    h.say([silence_frame()] * 5, utterance(30))
    ev = h.log.wait_for(lambda e: e.kind == RESULT)
    ts = ev.data["timestamps"]
    assert ts["speech_end"] <= ts["segmented"] - first_ns.latency_s + 1e-9
    assert h.asr.calls and h.asr.calls[0].dtype == np.int16
    h.orch.stop()
    n = len(h.log.events)
    h.log.wait_state(STOPPED)
    assert h.orch._ns is None
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state("running", after=n)
    assert h.orch._ns is not None and h.orch._ns is not first_ns  # fresh state per session


def test_ns_unknown_mode_fails_start(harness):
    h = harness(settings=Settings(ns_mode="gtcrn"))
    assert h.orch.start(None, "BlackHole")
    err = h.log.wait_for(lambda e: e.kind == ERROR)
    assert "noise suppression" in err.message
    h.log.wait_state(STOPPED)


def test_vad_backend_from_settings_is_fresh_per_session(harness, monkeypatch):
    import audio_translator.orchestrator as orch_mod
    from conftest import energy_vad

    made = []

    def fake_vad_from_settings(s):
        made.append(s.vad_backend)
        return lambda frame, rate: energy_vad(frame, rate)  # a distinct VAD object per call

    monkeypatch.setattr(orch_mod, "vad_from_settings", fake_vad_from_settings)
    h = harness(settings=Settings(vad_backend="silero"))
    h.orch._vad_factory = None  # no injected VAD: the settings-driven path
    h.start()
    first_vad = h.orch._segmenter.vad
    h.orch.stop()
    n = len(h.log.events)
    h.log.wait_state(STOPPED)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state("running", after=n)
    assert made == ["silero", "silero"] and h.orch._segmenter.vad is not first_vad
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).session_id == h.orch.current_session


def test_unknown_vad_backend_fails_the_start(harness):
    h = harness(settings=Settings(vad_backend="energy"))
    h.orch._vad_factory = None
    assert h.orch.start(None, "BlackHole")
    ev = h.log.wait_for(lambda e: e.kind == ERROR)
    assert "Unknown VAD backend 'energy'" in ev.message
    h.log.wait_state(STOPPED)
