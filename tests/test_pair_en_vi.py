"""English -> Vietnamese (plan-pair-en-vi.md): the pair's tables, conditional ghost entries, the glossary
per pair, --tts-voice, the ASR model per source language, and switching the pair while running."""

import csv
import dataclasses
import os
import threading
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio_translator import cli  # noqa: E402
from audio_translator.asr import BLACKLIST_PATH, SegmentFilter, filter_from_settings, load_blacklist, parse_blacklist  # noqa: E402
from audio_translator.config import Settings, glossary_settings  # noqa: E402
from audio_translator.glossary import Glossary, GlossaryError, read_pair_header  # noqa: E402
from audio_translator.languages import PAIRS, Pair, asr_model_supports, check_tables, pair_profile  # noqa: E402
from audio_translator.model_manager import CATALOG, ModelManager  # noqa: E402
from audio_translator.models import ERROR, INFO, MODEL, RESULT, RUNNING, STARTING, STOPPED, WARNING  # noqa: E402
from conftest import FakeASR, FakeModelFactory, FakeTTS, utterance  # noqa: E402

EN_MODEL = pair_profile("en", "vi").asr_model


class AnyTTS(FakeTTS):
    """Speaks every language (the fake of conftest only English)."""

    def supports(self, lang):
        return True


@dataclasses.dataclass
class Seg:
    text: str
    no_speech_prob: float = 0.0
    avg_logprob: float = -0.2
    compression_ratio: float = 1.2


def _switch(h, source, target):
    n = len(h.log.events)
    assert h.orch.switch_pair(source, target)
    h.log.wait_state(RUNNING, after=n)


def _result_after(h, n, timeout=5.0):
    return h.log.wait_for(lambda e: e.kind == RESULT and h.log.events.index(e) >= n, timeout)


# ------------------------------------------------------------------ tables
def test_en_vi_profile():
    prof = pair_profile("en", "vi")
    assert prof.ready and prof.whisper_language == "en" and prof.asr_model == "small.en"  # stop 2
    assert prof.restore is False and prof.junk_tokens is None  # Whisper writes casing; "ofc" is English
    assert prof.hallucinations.name == "hallucinations_en.txt" and prof.hallucinations.is_file()
    assert prof.glossary.name == "glossary_en_vi.tsv"
    assert [p.url.rsplit("/", 1)[1] for p in prof.argos_route] == ["translate-en_vi-1_9.argosmodel"]  # direct
    assert prof.tts_voice == "vi-VN-HoaiMyNeural"
    # speech (stop 2): the macOS voice Linh; the cloud voice HoaiMy, if chosen, with way (d)
    assert (prof.tts_engine, prof.macos_voice, prof.tts_policy, prof.tts_call_timeout_s, prof.tts_fallback) == (
        "macos", "Linh", "hedge", 5.0, "macos")
    assert prof.mt_codes["nllb"] == ("eng_Latn", "vie_Latn") and prof.mt_codes["google"] == ("en", "vi")


def test_pair_speech_settings_are_checked():
    from audio_translator.languages import LANGUAGES

    for field, value in (("tts_engine", "espeak"), ("tts_policy", "twice"), ("tts_fallback", "beep"),
                         ("tts_call_timeout_s", 0.0)):
        bad = dataclasses.replace(PAIRS[("vi", "en")], **{field: value})
        with pytest.raises(ValueError, match="unknown speech setting"):
            check_tables(pairs={**PAIRS, ("vi", "en"): bad})
    no_voice = {**LANGUAGES, "vi": dataclasses.replace(LANGUAGES["vi"], macos_voice=None)}
    with pytest.raises(ValueError, match="macOS voice but 'vi' has none"):
        check_tables(languages=no_voice)


def test_small_en_is_offered_for_english_only():
    assert "small.en" in CATALOG
    assert asr_model_supports("small.en", "en") and not asr_model_supports("small.en", "vi")


def test_a_pair_placeholder_form_must_exist():
    bad = dataclasses.replace(PAIRS[("en", "vi")], glossary_placeholder="zz")
    with pytest.raises(ValueError, match="placeholder"):
        check_tables(pairs={**PAIRS, ("en", "vi"): bad})


# ------------------------------------------------------- ghost sentences
def test_conditional_entries_drop_only_a_whole_segment_with_high_no_speech(tmp_path):
    f = tmp_path / "ghosts.txt"
    f.write_text("# comment\nsubscribe to the channel please\t# A: text only\n"
                 "Thank you.\tno_speech>=0.30\t# B: conditional\n", encoding="utf-8")
    phrases, rules = parse_blacklist(f)
    assert phrases == ("subscribe to the channel please",) and rules == (("thank you", 0.3),)
    filt = SegmentFilter(blacklist=phrases, short_rules=rules, junk_tokens=())
    assert filt.reason(Seg("Thank you.", 0.45)) == "blacklist_short"
    assert filt.reason(Seg(" thank  you ", 0.30)) == "blacklist_short"  # threshold included, normalised text
    assert filt.reason(Seg("Thank you.", 0.10)) is None  # said for real: low no_speech_prob
    assert filt.reason(Seg("Thank you for coming today.", 0.50)) is None  # never inside a longer segment
    assert filt.reason(Seg("Please subscribe to the channel please.")) == "blacklist"


@pytest.mark.parametrize("cond", ["no_speech>=1.5", "nospeech>=0.3", "no_speech<0.3"])
def test_a_bad_condition_is_refused(tmp_path, cond):
    f = tmp_path / "ghosts.txt"
    f.write_text(f"Okay.\t{cond}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="condition"):
        parse_blacklist(f)


def test_the_vietnamese_list_parses_as_before():
    phrases, rules = parse_blacklist(BLACKLIST_PATH)
    assert rules == () and phrases == load_blacklist()
    assert SegmentFilter().short_rules == ()


def test_an_english_session_filters_with_the_english_list():
    prof = pair_profile("en", "vi")
    filt = filter_from_settings(Settings(), prof)
    assert (filt.blacklist, filt.short_rules) == parse_blacklist(prof.hallucinations)
    assert filt.junk_tokens == ()


# ------------------------------------------------------------------ glossary
def test_abbreviations_match_whole_words_only():
    gl, problems = Glossary.load("en", "vi")
    assert problems == []
    for text in ("I love the hustle and bustle.", "HUSTLE culture", "Hustlers never sleep.", "SoICTs",
                 "the soict_lab", "Houston"):
        assert gl.find(text) == [], text
    found = gl.find("SoICT is part of HUST.")
    assert [e.target for _a, _b, e in found] == ["Trường Công nghệ Thông tin và Truyền thông", "Đại học Bách khoa Hà Nội"]
    assert len(gl.find("i study at hust")) == 1  # case-insensitive, like every term


def test_pair_header(tmp_path):
    f = tmp_path / "g.tsv"
    f.write_text("\n# pair: en-vi\nJohn Ronald Smith\tGiôn\n", encoding="utf-8")
    assert read_pair_header(f) == ("en", "vi")
    f.write_text("# Pair : VI → EN\n", encoding="utf-8")
    assert read_pair_header(f) == ("vi", "en")
    f.write_text("# my names\nNguyễn Văn An\tNguyen Van An\n", encoding="utf-8")
    assert read_pair_header(f) is None
    for bad in ("# pair: english\n", "# pair: en-en\n"):
        f.write_text(bad, encoding="utf-8")
        with pytest.raises(GlossaryError, match="pair"):
            read_pair_header(f)


def test_repeated_glossary_flag():
    p = cli.build_parser()
    assert glossary_settings(p.parse_args(["--glossary", "a.tsv", "--glossary", "b.tsv"])) == {
        "glossary": True, "glossary_path": ("a.tsv", "b.tsv")}
    assert glossary_settings(p.parse_args(["--glossary", "--glossary", "a.tsv"])) == {
        "glossary": True, "glossary_path": "a.tsv"}


def test_user_glossaries_apply_to_their_pair(harness, tmp_path):
    for_en = tmp_path / "en.tsv"
    for_en.write_text("# pair: en-vi\nJohn Ronald Smith\tGiôn Rô-nan Xmít\n", encoding="utf-8")
    plain = tmp_path / "plain.tsv"  # no header: the pair the app was launched with (vi->en)
    plain.write_text("Nguyễn Văn An\tNguyen Van An\n", encoding="utf-8")
    for_vi = tmp_path / "vi.tsv"
    for_vi.write_text("# pair: vi-en\nTrần Văn Bình\tTran Van Binh\n", encoding="utf-8")
    s = Settings(glossary=True, glossary_path=(str(for_en), str(plain), str(for_vi)))
    h = harness(settings=s, tts=AnyTTS())
    h.start()
    gl = h.orch._mt.glossary
    assert gl.find("Nguyễn Văn An") and gl.find("Trần Văn Bình") and not gl.find("John Ronald Smith")
    skipped = [e for e in h.log.of(INFO) if e.data.get("glossary_skipped")]
    assert [(e.data["glossary_skipped"], e.data["glossary_pair"]) for e in skipped] == [(str(for_en), "en-vi")]
    n = len(h.log.events)
    _switch(h, "en", "vi")
    gl = h.orch._mt.glossary
    assert gl.find("John Ronald Smith") and gl.find("HUST") and not gl.find("Nguyễn Văn An")
    skipped = [e.data["glossary_skipped"] for e in h.log.events[n:] if e.data.get("glossary_skipped")]
    assert skipped == [str(plain), str(for_vi)]


def test_a_bad_pair_header_skips_the_file_with_a_warning(harness, tmp_path):
    f = tmp_path / "bad.tsv"
    f.write_text("# pair: vietnamese\nNguyễn Văn An\tNguyen Van An\n", encoding="utf-8")
    h = harness(settings=Settings(glossary=True, glossary_path=str(f)))
    h.start()
    w = h.log.wait_for(lambda e: e.kind == WARNING and e.data.get("glossary_problem"))
    assert "bad.tsv:1" in w.message and not h.orch._mt.glossary.find("Nguyễn Văn An")


def test_a_pair_placeholder_form_is_used_for_that_pair_only(harness, monkeypatch):
    monkeypatch.setitem(PAIRS, ("en", "vi"), dataclasses.replace(PAIRS[("en", "vi")], glossary_placeholder="bracket"))
    h = harness(settings=Settings(source_lang="en", target_lang="vi"), tts=AnyTTS())
    h.start()
    assert h.orch._mt.form == "bracket"
    _switch(h, "vi", "en")
    assert h.orch._mt.form == Settings().glossary_placeholder == "zqx"


# ------------------------------------------------------------------ voice
def test_tts_voice_flag():
    p = cli.build_parser()
    assert p.parse_args(["--tts-voice", "vi-VN-NamMinhNeural"]).tts_voice == "vi-VN-NamMinhNeural"
    assert cli.tts_settings(p.parse_args([])) == {}
    for bad in ("NamMinh", "vi_VN_NamMinh", "vi-VN-NamMinh"):
        with pytest.raises(SystemExit):
            p.parse_args(["--tts-voice", bad])


def test_tts_voice_is_used_for_the_pair_whose_target_it_speaks():
    from audio_translator.orchestrator import Orchestrator

    o = Orchestrator(Settings(tts_voice="vi-VN-NamMinhNeural"), asr=FakeASR(), translator=object())
    assert o._session_voice(pair_profile("en", "vi")) == "vi-VN-NamMinhNeural"
    assert o._session_voice(pair_profile("vi", "en")) == "en-US-AriaNeural"  # the pair's voice
    assert Orchestrator(Settings(), asr=FakeASR(), translator=object())._session_voice(
        pair_profile("en", "vi")) == "vi-VN-HoaiMyNeural"


def test_cli_refuses_small_en_for_a_vietnamese_source(capsys):
    with pytest.raises(SystemExit):
        cli.parse_args(["--model", "small.en"])
    assert "cannot recognise 'vi'" in capsys.readouterr().err


# ------------------------------------------------------ model per source
def test_model_choice_is_remembered_per_source_language(harness):
    mgr = ModelManager(FakeModelFactory(), max_loaded=2, is_downloaded=lambda n: True)
    h = harness(model_manager=mgr)
    assert h.orch.selected_model == "phowhisper-small"
    assert h.orch.switch_pair("en", "vi")  # stopped: for the next start
    assert h.orch.selected_model == EN_MODEL  # never chosen for English: the pair's model, no warning
    assert h.orch.select_model("phowhisper-small") is False  # cannot recognise English
    assert h.orch.select_model("medium")
    h.log.wait_for(lambda e: e.kind == MODEL and e.data.get("detail") == "selected" and e.data["model"] == "medium")
    assert h.orch.selected_model == "medium"
    assert h.orch.switch_pair("vi", "en")
    assert h.orch.selected_model == "phowhisper-small"
    assert h.orch.select_model("small.en") is False
    assert h.orch.switch_pair("en", "vi")
    assert h.orch.selected_model == "medium"
    assert not [e for e in h.log.of(WARNING) if e.data.get("model_language_fallback")]


# ------------------------------------------------------------ switching
def test_switching_back_and_forth_reuses_models_and_routes(harness, tmp_path):
    from test_orchestrator import Backends

    factory = FakeModelFactory()
    mgr = ModelManager(factory, max_loaded=2, is_downloaded=lambda n: True)
    b = Backends()
    p = tmp_path / "lat.csv"
    h = harness(settings=Settings(latency_log=str(p)), model_manager=mgr, mt=b.kwargs(), tts=AnyTTS())
    h.start()
    sessions = [h.orch.current_session]
    for source, target in [("en", "vi"), ("vi", "en")] * 3:
        _switch(h, source, target)
        sessions.append(h.orch.current_session)
        n = len(h.log.events)
        h.say(utterance(15))
        ev = _result_after(h, n)
        assert ev.session_id == h.orch.current_session
        assert (ev.data["source_lang"], ev.data["target_lang"]) == (source, target)
        model = EN_MODEL if source == "en" else "phowhisper-small"
        assert ev.data["source_text"] == f"text from {model}"
    assert sessions == list(range(sessions[0], sessions[0] + 7))  # a new session every time
    assert sorted(factory.load_calls) == sorted(["phowhisper-small", EN_MODEL])  # each loaded once
    assert b.prepare_calls == 2  # each Argos route prepared once
    assert not [e for e in h.log.of(WARNING) if e.data.get("model_language_fallback")]
    switched = [e for e in h.log.of(INFO) if e.data.get("pair_switched")]
    assert [e.data["pair_switched"] for e in switched] == ["en-vi", "vi-en"] * 3
    assert all(e.data["restart"] for e in switched)
    h.orch.stop()
    h.log.wait_state(STOPPED)
    with open(p, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["status"] == "played"]
    pairs = {int(r["session_id"]): r["pair"] for r in rows}
    assert [pairs[sid] for sid in sessions[1:]] == ["en-vi", "vi-en"] * 3


def test_a_multilingual_model_is_shared_by_both_pairs(harness):
    made, views = [], []

    class Model:
        def __init__(self, source, target):
            self.source, self.target = source, target

        def load(self):
            pass

        def for_pair(self, source, target):
            views.append((source, target))
            return Model(source, target)

        def translate(self, text):
            return f"{self.source}>{self.target}<{text}>"

    def factory(name, source, target):
        made.append((name, source, target))
        return Model(source, target)

    from test_orchestrator import Backends

    h = harness(settings=Settings(translator="nllb-600m"), mt={**Backends().kwargs(), "mt_model_factory": factory},
                tts=AnyTTS())
    h.start()
    _switch(h, "en", "vi")
    n = len(h.log.events)
    h.say(utterance(15))
    assert _result_after(h, n).data["text"].startswith("en>vi<")
    _switch(h, "vi", "en")
    assert made == [("nllb-600m", "vi", "en")] and views == [("en", "vi"), ("vi", "en")]


def test_switch_while_a_translation_is_held_in_tts_never_plays_it(harness):
    gate = threading.Event()
    tts = AnyTTS(gate=gate)
    h = harness(tts=tts)
    h.start()
    old = h.orch.current_session
    h.say(utterance(15))
    assert tts.entered.wait(5)
    out = h.outputs[-1]
    _switch(h, "en", "vi")  # the old synthesis is still blocked
    gate.set()  # it completes now, for a session that is gone
    time.sleep(0.3)
    assert h.log.of(RESULT) == []
    assert out.nonzero_samples == 0 and not out.active
    assert all(o.nonzero_samples == 0 for o in h.outputs)
    n = len(h.log.events)
    h.say(utterance(15))
    ev = _result_after(h, n)
    assert ev.session_id == h.orch.current_session != old and ev.data["target_lang"] == "vi"


def test_switch_during_playback_cuts_the_sentence(harness):
    class LongTTS(AnyTTS):
        def synthesize(self, text):
            self.calls.append(text)
            return np.full(24000 * 4, 0.5, dtype=np.float32), 24000  # 4 s

    h = harness(tts=LongTTS())
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT)  # the clip started playing
    out = h.outputs[-1]
    deadline = time.monotonic() + 5
    while out.nonzero_samples == 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert out.nonzero_samples > 0
    _switch(h, "en", "vi")
    played = out.nonzero_samples
    assert not out.active
    assert played < 4 * 48000  # cut before its end
    time.sleep(0.3)
    assert out.nonzero_samples == played
    assert h.outputs[-1] is not out and h.outputs[-1].nonzero_samples == 0  # nothing of it on the new stream


def test_switch_during_a_decode_drops_its_text(harness):
    gate, entered = threading.Event(), threading.Event()

    class GatedASR(FakeASR):
        def transcribe(self, audio, sample_rate):
            entered.set()
            assert gate.wait(5)
            return super().transcribe(audio, sample_rate)

    h = harness(asr=GatedASR(responses=["old session text"], default="new session text"), tts=AnyTTS())
    h.start()
    h.say(utterance(15))
    assert entered.wait(5)
    _switch(h, "en", "vi")
    gate.set()
    n = len(h.log.events)
    h.say(utterance(15))
    ev = _result_after(h, n)
    assert ev.data["source_text"] == "new session text" and ev.data["target_lang"] == "vi"
    assert [e.data["source_text"] for e in h.log.of(RESULT)] == ["new session text"]
    assert h.orch.stats()["dropped_stale"] >= 1


def test_switch_is_refused_while_starting(harness):
    factory = FakeModelFactory(gated=("phowhisper-small",))
    mgr = ModelManager(factory, max_loaded=2, is_downloaded=lambda n: True)
    h = harness(model_manager=mgr)
    assert h.orch.start(None, "BlackHole")
    assert factory.started["phowhisper-small"].wait(5)
    assert h.orch.state == STARTING
    assert h.orch.switch_pair("en", "vi") is False
    w = h.log.wait_for(lambda e: e.kind == WARNING and "Cannot switch" in e.message)
    assert w.data["pair"] == "en-vi" and (h.orch.settings.source_lang, h.orch.settings.target_lang) == ("vi", "en")
    factory.release("phowhisper-small")
    h.log.wait_state(RUNNING)


def test_switch_to_an_unknown_language_raises(harness):
    h = harness()
    with pytest.raises(ValueError, match="Unknown language"):
        h.orch.switch_pair("xx", "vi")


def test_a_failed_restart_ends_stopped_with_the_new_pair(harness):
    h = harness(tts=AnyTTS())
    h.start()
    h.missing_output = True  # e.g. the virtual mic was removed meanwhile
    n = len(h.log.events)
    assert h.orch.switch_pair("en", "vi")
    h.log.wait_state(STOPPED, after=h.log.events.index(h.log.wait_for(
        lambda e: e.data.get("pair_switched") and h.log.events.index(e) >= n)))
    assert (h.orch.settings.source_lang, h.orch.settings.target_lang) == ("en", "vi")
    assert "not found" in [e for e in h.log.events[n:] if e.kind == ERROR][-1].message


# ------------------------------------------------------------------ GUI
@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _switch_window(result=True, settings=None):
    from test_frontends import ModelOrch

    from audio_translator.gui import MainWindow

    class SwitchOrch(ModelOrch):
        def __init__(self):
            super().__init__(settings or Settings(), selected="phowhisper-small", downloaded=tuple(CATALOG))
            self.switch_calls, self.result = [], result

        def switch_pair(self, source, target):
            self.switch_calls.append((source, target))
            if self.result:
                self.settings.source_lang, self.settings.target_lang = source, target
            return self.result

    orch = SwitchOrch()
    return MainWindow(orch, input_devices=["Mic A"], output_devices=["BlackHole 2ch"]), orch


def _models(w):
    return [w.model_combo.itemData(i) for i in range(w.model_combo.count())]


def _wait(qapp, cond, timeout=5.0):
    end = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < end, "timed out"
        qapp.processEvents()
        time.sleep(0.01)


def test_gui_lists_both_pairs_and_the_models_of_the_source(qapp):
    w, orch = _switch_window()
    assert [w.channels.title(i) for i in range(w.channels.count())][:2] == [
        "Việt → Anh", "Anh → Việt"]  # then vi->fr/zh/ja/ko (the channel column, was the pair dropdown)
    assert "small.en" not in _models(w) and "phowhisper-small" in _models(w)
    w.channels.button(1).click()  # stopped: written into the settings, no switch call
    assert (orch.settings.source_lang, orch.settings.target_lang) == ("en", "vi") and orch.switch_calls == []
    assert "small.en" in _models(w) and not {"phowhisper-small", "phowhisper-medium"} & set(_models(w))
    w.shutdown()


def test_gui_switches_the_pair_while_running(qapp):
    from audio_translator.models import STATUS, STOPPING, Event

    w, orch = _switch_window()
    w.button.click()
    w.on_event(Event(STATUS, "Listening", data={"state": RUNNING}))
    w.transcript.add("Xin chào", "Hello", 1.0)
    assert w.channels.isEnabled()
    w.channels.button(1).click()
    w.channels.button(2).click()  # a second click at once is lost: the column is locked
    _wait(qapp, lambda: orch.switch_calls == [("en", "vi")])
    assert not w.channels.isEnabled() and not w.button.isEnabled()  # locked until the switch is done
    for ev in (Event(STATUS, "Stopping…", data={"state": STOPPING}), Event(STATUS, "Stopped", data={"state": STOPPED}),
               Event(INFO, "Language pair vi→en switched to en→vi", data={
                   "pair_switched": "en-vi", "previous_pair": "vi-en", "restart": True}),
               Event(STATUS, "Starting…", data={"state": STARTING}),
               Event(STATUS, "Loading ASR model 'small'…", data={"state": STARTING})):
        w.on_event(ev)
        assert not w.channels.isEnabled()
    assert w.status_label.text().startswith("Đang tải model") and w.light_level == "off"
    assert w.transcript.text_all() == "Xin chào\nHello\n\n— Anh → Việt —\n\n"  # the divider after the old sentences
    assert "small.en" in _models(w) and "phowhisper-small" not in _models(w)
    w.on_event(Event(STATUS, "Listening", data={"state": RUNNING}))
    assert w.channels.isEnabled() and w.button.isEnabled()
    assert w.selected_pair() == ("en", "vi") and w.channels.button(1).isChecked()
    assert orch.switch_calls == [("en", "vi")]
    w.shutdown()


def test_gui_refused_switch_returns_to_the_running_pair(qapp):
    from audio_translator.models import STATUS, Event

    w, orch = _switch_window(result=False)
    w.button.click()
    w.on_event(Event(STATUS, "Listening", data={"state": RUNNING}))
    w.channels.button(1).click()
    _wait(qapp, lambda: w.channels.isEnabled())
    assert w.selected_pair() == ("vi", "en") and orch.switch_calls == [("en", "vi")]  # back to the running pair
    assert "— " not in w.transcript.text_all()
    w.shutdown()


def test_gui_failed_restart_unlocks_the_dropdown(qapp):
    from audio_translator.models import STATUS, Event

    w, orch = _switch_window()
    w.button.click()
    w.on_event(Event(STATUS, "Listening", data={"state": RUNNING}))
    w.channels.button(1).click()
    _wait(qapp, lambda: orch.switch_calls)
    w.on_event(Event(STATUS, "Stopped", data={"state": STOPPED}))
    assert not w.channels.isEnabled()  # the old session stopped; the new one is not started yet
    w.on_event(Event(INFO, "switched", data={"pair_switched": "en-vi", "restart": True}))
    w.on_event(Event(STATUS, "Starting…", data={"state": STARTING}))
    w.on_event(Event(STATUS, "Stopped", data={"state": STOPPED}))  # the new start failed
    assert w.channels.isEnabled() and w.button.isEnabled() and w.button.text() == "Bắt đầu"
    w.shutdown()


def test_glossary_bench_measures_the_pair_it_is_given(tmp_path, monkeypatch):
    """--src/--tgt reach the backend (2026-12-06: the set loop had overwritten the source language
    with a list of sentences, so no backend could be built for any pair)."""
    pytest.importorskip("sacrebleu")
    import importlib.util
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "eval"))
    spec = importlib.util.spec_from_file_location("glossary_bench", root / "eval" / "glossary_bench.py")
    gb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gb)
    made = []

    class Echo:  # gives every placeholder back
        def translate(self, text):
            return text

    def fake_google():
        return gb.mb.Backend("google", lambda a, b: True, lambda a, b: made.append((a, b)) or Echo())

    monkeypatch.setattr(gb.mb, "google_backend", fake_google)
    out = tmp_path / "g.csv"
    assert gb.main(["--src", "en", "--tgt", "vi", "--backends", "google", "--forms", "zqx", "--google-pause", "0",
                    "--out", str(out)]) == 0
    assert made == [("en", "vi")]
    with open(out, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows and {(r["backend"], r["form"]) for r in rows} == {("google", "zqx")}
    assert all(r["leaks"] in ("", "0") for r in rows)
    # nothing measurable: no crash on the BLEU signature
    assert gb.main(["--src", "en", "--tgt", "vi", "--backends", "", "--out", str(out)]) == 0


# ------------------------------------------------------------ voice selector (stop 2)
def _voice(w):
    """The voice a session of the selected channel gets (the dropdown shows the pick, or "Theo kênh")."""
    return w.effective_voice()


def test_gui_voice_follows_the_pair_until_picked_and_is_locked_while_running(qapp):
    from audio_translator.models import STATUS, Event

    w, orch = _switch_window()
    assert [w.voice_combo.itemText(i) for i in range(w.voice_combo.count())] == [
        "Theo kênh", "Giọng máy tính (offline, nhanh)", "Giọng cloud (tự nhiên hơn, cần mạng)"]
    assert w.voice_combo.currentText() == "Theo kênh"
    assert _voice(w) == "edge" and w.channels.subtitle(0) == "Giọng cloud"  # vi->en: Aria
    w.channels.button(1).click()
    assert _voice(w) == "macos" and w.voice_combo.currentText() == "Theo kênh"  # en->vi: Linh
    assert w.channel_uses.text() == "Anh → Việt: Argos, giọng máy tính"
    w.button.click()
    assert orch.settings.tts_engine is None  # untouched: the pair's own
    w.on_event(Event(STATUS, "Listening", data={"state": RUNNING}))
    assert not w.voice_combo.isEnabled()
    w.on_event(Event(STATUS, "Stopped", data={"state": STOPPED}))
    assert w.voice_combo.isEnabled()
    w.shutdown()


def test_gui_voice_pick_holds_for_every_pair(qapp):
    w, orch = _switch_window()
    w.channels.button(1).click()
    i = w.voice_combo.findData("edge")
    w.voice_combo.setCurrentIndex(i)
    w._on_voice_activated(i)  # the cloud voice on en->vi: HoaiMy with way (d)
    for index in (0, 1):
        w.channels.button(index).click()
        assert _voice(w) == "edge" and w.voice_combo.currentData() == "edge"
    w.button.click()
    assert orch.settings.tts_engine == "edge"
    w.shutdown()


def test_gui_voice_starts_from_the_command_line(qapp):
    w, orch = _switch_window(settings=Settings(tts_engine="macos"))
    assert _voice(w) == "macos"  # vi->en, but --tts-engine macos
    w.button.click()
    assert orch.settings.tts_engine == "macos"
    w.shutdown()


def test_gui_says_when_a_macos_voice_is_missing(qapp):
    from audio_translator.models import Event

    w, _ = _switch_window()
    w.on_event(Event(WARNING, "macOS has no 'Linh' voice for 'vi'; speaking with vi-VN-HoaiMyNeural …", data={
        "tts_engine_unavailable": "macOS has no 'Linh' voice for 'vi'", "voice": "Linh",
        "instead": "vi-VN-HoaiMyNeural", "tts_voice_missing": "Linh", "lang": "vi"}))
    assert w.warn_banner.text() == ("Máy này không có giọng Linh của macOS: đang đọc bằng giọng cloud "
                                    "vi-VN-HoaiMyNeural (cần mạng)")
    w.on_event(Event(WARNING, "Backup voice unavailable: macOS has no 'Samantha' voice for 'en'; …", data={
        "tts_fallback_unavailable": "macOS has no 'Samantha' voice for 'en'", "voice": "Samantha",
        "tts_voice_missing": "Samantha", "lang": "en"}))
    assert w.warn_banner.text() == "Máy này không có giọng Samantha của macOS: giọng cloud chạy không có giọng dự phòng"
    w.shutdown()
