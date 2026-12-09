"""The verified two-pass name hint (``--asr-hints verify``, plan-en-asr-hotwords.md §16) and glossary
aliases: the trigger, the judge and its reasons, the per-call prompt of pass 2, the session wiring
(backlog skip, latency log), and an alias that is matched but never hinted."""

from __future__ import annotations

import time
import types

import pytest

from audio_translator.asr import ASR_HINT_CHOICES, HINT_TOKEN_CAP, VERIFY_MODES, Prompting, WhisperASR
from audio_translator.config import Settings
from audio_translator.glossary import ALIAS, Entry, Glossary, GlossaryTranslator, parse
from audio_translator.health import GREEN, RED, YELLOW, backlog_level
from audio_translator.languages import pair_profile
from audio_translator.models import HEALTH, INFO, RESULT, RUNNING, WARNING
from audio_translator.name_verify import (NameVerifier, Trigger, VerifyResult, judge, near_terms, phrase_key,
                                          sound_key)
from conftest import utterance
from test_asr_hints import (AUDIO, SHIPPED_HOTWORDS, SHIPPED_PROMPT, HintWhisperModel, _harness, _hint_lines,
                            _rows, _session, _stop, hint_fw)  # noqa: F401 (hint_fw: fixture)


def _gl():
    return Glossary.load("en", "vi")[0]


# ------------------------------------------------------------------ glossary aliases
def test_alias_is_matched_and_translated_but_never_hinted(tmp_path):
    p = tmp_path / "g.tsv"
    p.write_text("Le Van Minh\tLê Văn Minh\nLe Van Ming\tLê Văn Minh\talias\n", encoding="utf-8")
    entries, problems = parse(p, strict=True)
    assert problems == [] and [e.alias for e in entries] == [False, True] and ALIAS == "alias"
    g = Glossary(entries, possessive=True)
    assert g.terms() == ["Le Van Minh"]
    assert [e.target for _a, _b, e in g.find("I met Le Van Ming today.")] == ["Lê Văn Minh"]
    assert g.canonical(entries[1]) == "Le Van Minh" and g.canonical(entries[0]) == "Le Van Minh"
    lonely = Entry("Only Alias Here", "X", "t:1", alias=True)
    assert Glossary([lonely]).canonical(lonely) == "Only Alias Here"  # no other spelling: itself


def test_shipped_alias_tran_chung_nghia():
    g = _gl()
    alias = [e for e in g.entries if e.alias]
    assert [(e.source, e.target) for e in alias] == [("Tran Chung Nghia", "Trần Trung Nghĩa")]
    assert "Tran Chung Nghia" not in g.terms() and len(g.terms()) == 7  # the hint texts do not change
    assert [e.target for _a, _b, e in g.find("Please send it to Tran Chung Nghia before Friday.")] == ["Trần Trung Nghĩa"]

    class Echo:
        def translate(self, text):
            return text

    tr = GlossaryTranslator(Echo(), g, "zqx")
    assert tr.translate("My name is Tran Chung Nghia.") == "My name is Trần Trung Nghĩa." and tr.last == "Tran Chung Nghia"


@pytest.mark.parametrize("text", [
    "Tran Chung is here.", "Chung Nghia called.", "Tran Chungnghia", "the Chung family from Tran",
    "Tran, Chung Nghia", "Tran Chung Nghiax", "Tran Chung. Nghia", "change the plan",
])
def test_the_alias_makes_no_false_match(text):
    assert _gl().find(text) == []


# ------------------------------------------------------------------ trigger
def test_sound_keys():
    assert sound_key("Tran") == sound_key("Chan") == "CVn" and sound_key("HUST") == sound_key("host") == "hVst"
    assert sound_key("SoICT") == sound_key("SOICD") == "sVkt" and phrase_key(["train", "in"]) == phrase_key(
        ["Tran", "Hai", "Anh"])


def test_near_terms_one_per_target_and_none_when_already_right():
    g = _gl()
    assert [t.label for t in near_terms("My name is Chanchung Nia.", g)] == ["Tran Trung Nghia<-Chanchung Nia"]
    assert near_terms("My name is Tran Chung Nghia.", g) == []  # the alias finds it: nothing to check
    assert [t.label for t in near_terms("SOICD is part of Boost.", g)] == ["SoICT<-SOICD"]
    assert near_terms("I study at HUST.", g) == [] and near_terms("", g) == []
    labels = [t.label for t in near_terms("I study at host and at Hanoi's University of Science and Technology.", g)]
    assert labels == []  # the full name is found (possessive), so its target never triggers, HUST included


# ------------------------------------------------------------------ judge
def _t(text, g=None):
    return near_terms(text, g or _gl())


@pytest.mark.parametrize("p1, p2, ok, reason", [
    ("I study at host.", "I study at HUST.", True, ""),
    ("I study at host.", "", False, "empty"),
    ("I study at host.", "I study at the host.", False, "term_missing: HUST"),
    ("I study at host.", "My supervisor is Tran Hai Anh. I study at HUST.", False, "other_term: Tran Hai Anh"),
    ("I study at host.", "We all study at HUST in the evening.", False, "rest_changed: 0.40"),
    # another new term near a pass-1 phrase at the same place (n12-1 at 10 dB)
    ("SOICD is part of Boost.", "SoICT is part of HUST.", True, ""),
    ("SOICD is part of the lab.", "SoICT is part of HUST.", False, "other_term: HUST"),
    # a term pass 1 already holds is left out of the rest on both sides
    ("Vietnam National University and panels University of Science and Technology work on it",
     "Vietnam National University and Hanoi University of Science and Technology work on it", True, ""),
])
def test_judge(p1, p2, ok, reason):
    v = judge(p1, p2, _t(p1), _gl())
    assert (v.accepted, v.reason) == (ok, reason)


@pytest.mark.parametrize("p1, p2, reason", [
    # live test, segment 5 (plan §18), rebuilt without the dotted form: pass 2 writes SoICT so the
    # glossary cannot match it ("S O I C T"), so the name is lost
    ("Chun-Hai Aang teaches us SOICT", "Tran Hai Anh teaches us S O I C T.", "term_lost: SoICT"),
    ("Chun-Hai Aang teaches us SOICT", "Tran Hai Anh teaches us so ICT.", "term_lost: SoICT"),
    # counted: one of two occurrences lost
    ("Chen Hayang studies at HUST, not at HUST.", "Tran Hai Anh studies at HUST, not at host.", "term_lost: HUST"),
    # two lost, in pass-1 order, by their pass-1 spelling (an alias too)
    ("Tran Chung Nghia met Chen Hayang at HUST.", "Chen Chung met Tran Hai Anh at host.", "term_lost: Tran Chung Nghia; HUST"),
])
def test_judge_rejects_a_pass_2_that_loses_a_term_of_pass_1(p1, p2, reason):
    g = _gl()
    assert _t(p1, g)  # a trigger: pass 2 runs
    v = judge(p1, p2, _t(p1, g), g)
    assert (v.accepted, v.reason) == (False, reason)


def test_judge_keeps_a_term_written_another_way_for_the_same_target():
    p1 = "Tran Chung Nghia met Chen Hayang."  # alias -> Trần Trung Nghĩa
    v = judge(p1, "Tran Trung Nghia met Tran Hai Anh.", _t(p1), _gl())
    assert (v.accepted, v.reason) == (True, "")
    p1 = "Chun-Hai Aang teaches us SOICT"
    assert judge(p1, "Tran Hai Anh teaches us S.O.I.C.T.", _t(p1), _gl()).accepted  # the dotted form keeps it


def test_lost_terms_counts_by_target():
    from audio_translator.name_verify import lost_terms

    g = _gl()
    assert lost_terms(g.find("HUST and HUST and SoICT"), g.find("HUST and SoICT")) == ["HUST"]
    assert lost_terms(g.find("Tran Chung Nghia"), g.find("Tran Trung Nghia")) == []
    assert lost_terms(g.find("nothing here"), g.find("HUST")) == [] and lost_terms([], []) == []


def test_judge_counts_an_alias_as_the_term():
    p1 = "My name is Chanchung Nia."
    assert judge(p1, "My name is Tran Chung Nghia.", _t(p1), _gl()).accepted


def test_a_dotted_abbreviation_counts_as_the_term():
    g = _gl()
    assert near_terms("Tran Hai Anh teaches us S.O.I.C.T.", g) == []  # found: nothing to check
    p1 = "SOICD is part of the lab."
    assert [t.label for t in _t(p1)] == ["SoICT<-SOICD"]
    v = judge(p1, "S.O.I.C.T. is part of the lab.", _t(p1), g)
    assert (v.accepted, v.reason) == (True, "")


# ------------------------------------------------------------------ NameVerifier
class Recog:
    def __init__(self, text):
        self.text, self.calls = text, []

    def __call__(self, prompting):
        self.calls.append(prompting)
        return self.text


def test_verifier_runs_pass_2_only_on_a_trigger_with_the_near_terms():
    v = NameVerifier(_gl(), count_tokens=lambda t: len(t.split()), clock=iter([1.0, 1.25]).__next__)
    rec = Recog("I study at HUST.")
    assert v.run("Social media is popular.", rec) == VerifyResult("Social media is popular.") and rec.calls == []
    res = v.run("I study at host.", rec)
    assert rec.calls == [Prompting(initial_prompt="A talk about HUST.", token_cap=HINT_TOKEN_CAP)]
    assert res == VerifyResult("I study at HUST.", "accepted", "", "HUST<-host", "A talk about HUST.", 250.0,
                               other="I study at host.")


def test_verifier_hints_the_spelling_of_the_term_not_the_alias_and_all_scope():
    g = _gl()
    alias = next(e for e in g.entries if e.alias)
    trig = [Trigger(alias, (3, 5), "Chanchung Nia")]
    assert NameVerifier(g).hint(trig) == "A talk by Tran Trung Nghia."
    assert NameVerifier(g, scope="all").hint(trig) == SHIPPED_PROMPT
    with pytest.raises(ValueError):
        NameVerifier(g, scope="some")


def test_verifier_rejects_and_skips_when_busy():
    v = NameVerifier(_gl())
    rec = Recog("Who will HUST the meeting? Tran Hai Anh.")
    res = v.run("Who will host the meeting?", rec)
    assert (res.text, res.outcome, res.reason, res.other) == (
        "Who will host the meeting?", "rejected", "other_term: Tran Hai Anh", "Who will HUST the meeting? Tran Hai Anh.")
    res = v.run("Who will host the meeting?", rec, busy=lambda: "1 queued")
    assert (res.outcome, res.reason, res.terms, len(rec.calls)) == ("skipped", "busy: 1 queued", "HUST<-host", 1)


# ------------------------------------------------------------------ the indicator's backlog rule
def test_backlog_level_is_the_indicator_rule():
    s = Settings()
    assert backlog_level(0, 0.5, s) == GREEN and backlog_level(1, 0.5, s) == YELLOW and backlog_level(0, 3.5, s) == YELLOW
    assert backlog_level(2, 0.0, s) == RED and backlog_level(0, 6.5, s) == RED


# ------------------------------------------------------------------ pass 2's own prompt
def test_a_call_prompt_replaces_the_session_hint_for_that_call_only(hint_fw):
    asr = WhisperASR("small.en", language="en")
    asr.set_hints(SHIPPED_HOTWORDS, None, HINT_TOKEN_CAP)
    asr.transcribe(AUDIO, 16000, prompting=Prompting(initial_prompt="A talk about HUST.", token_cap=HINT_TOKEN_CAP))
    m = hint_fw.instances[0]
    assert m.calls[-1]["initial_prompt"] == "A talk about HUST." and "hotwords" not in m.calls[-1]
    asr.transcribe(AUDIO, 16000)
    assert m.calls[-1]["hotwords"] == SHIPPED_HOTWORDS and m.calls[-1]["initial_prompt"] is None
    assert asr.prompting == Prompting(SHIPPED_HOTWORDS, None, HINT_TOKEN_CAP)


# ------------------------------------------------------------------ sessions
class VerifyWhisperModel(HintWhisperModel):
    """Writes "host" without a hint and "HUST" when the prompt names it."""

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        during = type(self).during  # read on the class: a plain function, not a method
        if during is not None:
            during()
        word = "HUST" if "HUST" in (kw.get("initial_prompt") or "") else "host"
        return iter([types.SimpleNamespace(text=f" I study at {word}. ", no_speech_prob=0.1, avg_logprob=-0.2,
                                           compression_ratio=1.0, temperature=0.0)]), None


@pytest.fixture
def verify_fw(hint_fw, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=VerifyWhisperModel))
    VerifyWhisperModel.during = None
    yield VerifyWhisperModel
    VerifyWhisperModel.during = None


def test_en_vi_verify_session_keeps_pass_2_and_logs_it(harness, verify_fw, tmp_path):
    p = tmp_path / "lat.csv"
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", asr_hints="verify",
                                   latency_log=str(p)))
    n, rec = _session(h)
    assert rec.prompting == Prompting()  # pass 1: no hint
    assert _hint_lines(h, n) == ["ASR hint: verify, 7 terms"]
    calls = verify_fw.instances[0].calls
    assert [c["initial_prompt"] for c in calls[-2:]] == [None, "A talk about HUST."]
    res = next(e for e in h.log.events[n:] if e.kind == RESULT)
    assert "I study at HUST." in res.message
    info = [e.message for e in h.log.events[n:] if e.kind == INFO and "name check" in e.message]
    assert info == ["Segment 1: name check accepted: HUST<-host"]
    _stop(h)
    row = _rows(p)[-1]
    assert (row["asr_hint"], row["asr_verify"], row["asr_verify_reason"], row["asr_verify_terms"],
            row["asr_verify_other"]) == ("verify", "accepted", "", "HUST<-host", "I study at host.")
    assert float(row["asr_verify_ms"]) >= 0 and row["text_vi"] == "I study at HUST."


def test_verify_is_off_for_vi_en_and_with_an_asr_prompt(harness, verify_fw):
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", asr_hints="verify",
                                   asr_initial_prompt="Hello."))
    n, rec = _session(h)
    assert h.orch._verifier is None and rec.prompting == Prompting(None, "Hello.", None)
    assert any("ASR hint 'verify' not used" in e.message for e in h.log.of(WARNING))
    _stop(h)
    h.orch.settings.asr_initial_prompt = None
    h.orch.settings.source_lang, h.orch.settings.target_lang, h.orch.settings.model_size = "vi", "en", "small"
    n, rec = _session(h)
    assert h.orch._verifier is None and "name hints are for English sources only" in " ".join(_hint_lines(h, n))
    _stop(h)


def test_the_backlog_skips_pass_2_and_the_recognizer_keeps_pass_1_notes(harness):
    h = harness(settings=Settings())
    o = h.orch
    seg = types.SimpleNamespace(session_id=99, segment_id=1, audio=AUDIO, sample_rate=16000)

    class Rec:
        dropped, last_temperature = [("avg_logprob", "x")], 0.0

        def transcribe(self, audio, rate, prompting=None):
            self.dropped, self.last_temperature = [], 0.4
            return "I study at the host."

    v = NameVerifier(_gl())
    r = Rec()
    assert o._verify(seg, r, "I study at host.", v, pass1_s=3.5).reason == "busy: pass 1 3.5 s"
    o._seg_q.put(object())
    assert o._verify(seg, r, "I study at host.", v, pass1_s=0.5).reason == "busy: 1 queued"
    o._seg_q.get_nowait()
    res = o._verify(seg, r, "I study at host.", v, pass1_s=0.5)
    assert (res.outcome, res.reason) == ("rejected", "term_missing: HUST")
    assert (r.dropped, r.last_temperature) == ([("avg_logprob", "x")], 0.0)  # pass 1's, the pass used


class LosingWhisperModel(HintWhisperModel):
    """Live segment 5 without the dotted form: pass 1 has SoICT, pass 2 fixes the name but loses SoICT."""

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        text = " Tran Hai Anh teaches us S O I C T. " if kw.get("initial_prompt") else " Chun-Hai Aang teaches us SOICT. "
        return iter([types.SimpleNamespace(text=text, no_speech_prob=0.1, avg_logprob=-0.2,
                                           compression_ratio=1.0, temperature=0.0)]), None


def test_a_session_rejects_a_pass_2_that_loses_a_term_and_logs_why(harness, hint_fw, monkeypatch, tmp_path):
    import sys

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=LosingWhisperModel))
    p = tmp_path / "lat.csv"
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", latency_log=str(p)))
    n, _rec = _session(h)
    res = next(e for e in h.log.events[n:] if e.kind == RESULT)
    assert "Chun-Hai Aang teaches us SOICT." in res.message  # pass 1 stays
    info = [e.message for e in h.log.events[n:] if e.kind == INFO and "name check" in e.message]
    assert len(info) == 1 and info[0].startswith("Segment 1: name check rejected (term_lost: SoICT): Tran Hai Anh<-")
    _stop(h)
    row = _rows(p)[-1]
    assert (row["asr_verify"], row["asr_verify_reason"], row["asr_verify_other"], row["text_vi"]) == (
        "rejected", "term_lost: SoICT", "Tran Hai Anh teaches us S O I C T.", "Chun-Hai Aang teaches us SOICT.")
    assert row["glossary"].startswith("SoICT")


def test_an_error_in_pass_2_keeps_pass_1(harness):
    o = harness(settings=Settings()).orch
    seg = types.SimpleNamespace(session_id=99, segment_id=1, audio=AUDIO, sample_rate=16000)

    class Broken:
        def transcribe(self, audio, rate, prompting=None):
            raise RuntimeError("boom")

    res = o._verify(seg, Broken(), "I study at host.", NameVerifier(_gl()), pass1_s=0.1)
    assert (res.text, res.outcome, res.reason) == ("I study at host.", "rejected", "error: boom")


def test_cli_takes_verify_and_verify_all():
    from audio_translator import cli

    assert cli.parse_args(["--asr-hints", "verify"]).asr_hints == "verify"
    assert cli.parse_args(["--asr-hints", "verify_all"]).asr_hints == "verify_all"
    assert ASR_HINT_CHOICES == ("off", "hotwords", "prompt", "verify", "verify_all")
    assert VERIFY_MODES == {"verify": "near", "verify_all": "all"}


# ------------------------------------------------------------------ the default (decision of 2026-12-09)
def test_verify_is_the_en_vi_default_and_vi_en_stays_off():
    assert pair_profile("en", "vi").asr_hints == "verify" and pair_profile("vi", "en").asr_hints == "off"
    assert Settings().asr_hints is None  # None = the pair's value


def test_en_vi_default_session_runs_the_name_check(harness, verify_fw, tmp_path):
    p = tmp_path / "lat.csv"
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", latency_log=str(p)))
    n, rec = _session(h)
    assert rec.prompting == Prompting() and h.orch._verifier.scope == "near"
    assert _hint_lines(h, n) == ["ASR hint: verify, 7 terms"]
    _stop(h)
    assert (_rows(p)[-1]["asr_hint"], _rows(p)[-1]["asr_verify"]) == ("verify", "accepted")


def test_verify_all_session_hints_every_term_in_pass_2(harness, verify_fw):
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", asr_hints="verify_all"))
    n, rec = _session(h)
    assert rec.prompting == Prompting() and h.orch._verifier.scope == "all"
    assert _hint_lines(h, n) == ["ASR hint: verify_all, 7 terms"]
    assert [c["initial_prompt"] for c in verify_fw.instances[0].calls[-2:]] == [None, SHIPPED_PROMPT]
    _stop(h)


def test_an_asr_prompt_replaces_the_default_check_with_an_info_only(harness, verify_fw):
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en",
                                   asr_initial_prompt="Hello."))
    n, rec = _session(h)
    assert h.orch._verifier is None and rec.prompting == Prompting(None, "Hello.", None)
    assert [e.message for e in h.log.events[n:] if e.kind == WARNING] == []
    assert "ASR hint 'verify' not used: --asr-prompt gives Whisper its own prompt" in [
        e.message for e in h.log.events[n:] if e.kind == INFO]
    _stop(h)


# ------------------------------------------------------------------ busy: no pass 2 (decision 3 of 2026-12-09)
def _fast(**kw):
    return Settings(source_lang="en", target_lang="vi", model_size="small.en", indicator_rate_hz=100.0,
                    indicator_down_hold_s=0.05, **kw)


def _results(h, sid, k):
    return h.log.wait_for(lambda e: len([x for x in h.log.events if x.kind == RESULT and x.session_id == sid]) >= k,
                          timeout=15)


@pytest.mark.parametrize("waiting, light", [(1, YELLOW), (2, RED)])
def test_no_pass_2_while_segments_wait_for_asr(harness, verify_fw, tmp_path, waiting, light):
    """A running en→vi session with the default check. Pass 1 of segment 1 is held until ``waiting``
    more segments wait for ASR and the light shows it (yellow / red, backlog). Every segment that
    finds another one waiting keeps pass 1 (``skipped``, ``busy``); the last one runs pass 2."""
    p = tmp_path / "lat.csv"
    h = _harness(harness, _fast(latency_log=str(p)))
    o = h.orch
    held = []

    def during():
        if o._asr_busy is None or held:  # model warm-up, or segment 1 already held
            return
        held.append(True)
        ev = h.log.wait_for(lambda e: e.kind == HEALTH and e.data["level"] == light
                            and e.data["metrics"]["asr_waiting"] >= waiting, timeout=10)
        held.append(ev)

    verify_fw.during = during
    n = len(h.log.events)
    assert o.start(None, "BlackHole")
    h.log.wait_state(RUNNING, after=n, timeout=10)
    sid = o.current_session
    h.say(*[utterance(15) for _ in range(waiting + 1)])
    _results(h, sid, waiting + 1)
    assert held[1].data["level"] == light and held[1].data["signal"] == "backlog"
    checks = [e.message for e in h.log.events[n:] if e.kind == INFO and "name check" in e.message]
    expected = [f"Segment {i}: name check skipped (busy: {waiting + 1 - i} queued): HUST<-host"
                for i in range(1, waiting + 1)]
    assert checks == expected + [f"Segment {waiting + 1}: name check accepted: HUST<-host"]
    prompts = [c["initial_prompt"] for c in verify_fw.instances[0].calls if c.get("initial_prompt")]
    assert prompts == ["A talk about HUST."]  # one pass 2: the last segment's
    _stop(h)
    rows = {r["segment_id"]: r for r in _rows(p)}
    for i in range(1, waiting + 1):
        r = rows[str(i)]
        assert (r["asr_verify"], r["asr_verify_reason"], r["asr_verify_ms"], r["text_vi"]) == (
            "skipped", f"busy: {waiting + 1 - i} queued", "", "I study at host.")
    last = rows[str(waiting + 1)]
    assert (last["asr_verify"], last["text_vi"]) == ("accepted", "I study at HUST.")


def test_no_pass_2_after_a_slow_pass_1(harness, verify_fw, tmp_path):
    """Pass 1 longer than the indicator's ASR threshold (yellow, "nhận dạng … s"): pass 2 is skipped."""
    p = tmp_path / "lat.csv"
    h = _harness(harness, _fast(latency_log=str(p), indicator_asr_warn_s=0.05, indicator_asr_stop_s=10.0))
    o = h.orch
    verify_fw.during = lambda: time.sleep(0.15) if o._asr_busy is not None else None
    n, _rec = _session(h)
    checks = [e.message for e in h.log.events[n:] if e.kind == INFO and "name check" in e.message]
    assert len(checks) == 1 and checks[0].startswith("Segment 1: name check skipped (busy: pass 1 0.")
    assert [c for c in verify_fw.instances[0].calls if c.get("initial_prompt")] == []
    _stop(h)
    row = _rows(p)[-1]
    assert (row["asr_verify"], row["text_vi"]) == ("skipped", "I study at host.")
    assert row["asr_verify_reason"].startswith("busy: pass 1 0.")
    assert backlog_level(0, 0.15, o.settings) == YELLOW
