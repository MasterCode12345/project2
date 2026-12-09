"""The verified two-pass name hint (``--asr-hints verify``, plan-en-asr-hotwords.md §16) and glossary
aliases: the trigger, the judge and its reasons, the per-call prompt of pass 2, the session wiring
(backlog skip, latency log), and an alias that is matched but never hinted."""

from __future__ import annotations

import types

import pytest

from audio_translator.asr import HINT_TOKEN_CAP, Prompting, WhisperASR
from audio_translator.config import Settings
from audio_translator.glossary import ALIAS, Entry, Glossary, GlossaryTranslator, parse
from audio_translator.health import GREEN, RED, YELLOW, backlog_level
from audio_translator.models import INFO, RESULT, WARNING
from audio_translator.name_verify import (NameVerifier, Trigger, VerifyResult, judge, near_terms, phrase_key,
                                          sound_key)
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


def test_judge_counts_an_alias_as_the_term():
    p1 = "My name is Chanchung Nia."
    assert judge(p1, "My name is Tran Chung Nghia.", _t(p1), _gl()).accepted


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
        word = "HUST" if "HUST" in (kw.get("initial_prompt") or "") else "host"
        return iter([types.SimpleNamespace(text=f" I study at {word}. ", no_speech_prob=0.1, avg_logprob=-0.2,
                                           compression_ratio=1.0, temperature=0.0)]), None


@pytest.fixture
def verify_fw(hint_fw, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=VerifyWhisperModel))
    return VerifyWhisperModel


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


def test_an_error_in_pass_2_keeps_pass_1(harness):
    o = harness(settings=Settings()).orch
    seg = types.SimpleNamespace(session_id=99, segment_id=1, audio=AUDIO, sample_rate=16000)

    class Broken:
        def transcribe(self, audio, rate, prompting=None):
            raise RuntimeError("boom")

    res = o._verify(seg, Broken(), "I study at host.", NameVerifier(_gl()), pass1_s=0.1)
    assert (res.text, res.outcome, res.reason) == ("I study at host.", "rejected", "error: boom")


def test_cli_takes_verify():
    from audio_translator import cli

    assert cli.parse_args(["--asr-hints", "verify"]).asr_hints == "verify" and Settings().asr_verify_scope == "near"
