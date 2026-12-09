"""Proper-name hints for Whisper (plan-en-asr-hotwords.md): the hint texts, faster-whisper's prompt,
WhisperASR.set_hints and the 224-token cap, the session wiring (English sources only, every session,
a cached model), and the possessive form in the English glossary."""

from __future__ import annotations

import csv
import inspect
import sys
import threading
import types

import numpy as np
import pytest

from audio_translator import asr as asr_mod
from audio_translator.asr import (HINT_MODES, HINT_TOKEN_CAP, Prompting, WhisperASR, fit_hint, hint_text,
                                  real_token_limit)
from audio_translator.config import Settings, apply_anti_stall_preset
from audio_translator.glossary import Entry, Glossary
from audio_translator.languages import PAIRS, Pair, check_tables, pair_profile
from audio_translator.model_manager import ModelManager
from audio_translator.models import INFO, RESULT, RUNNING, STOPPED, WARNING
from conftest import FakeTTS, utterance

SHIPPED_HOTWORDS = ("Hanoi University of Science and Technology, School of Information and Communication "
                    "Technology, Vietnam National University, Tran Hai Anh, Tran Trung Nghia, HUST, SoICT")
SHIPPED_PROMPT = ("A talk by Tran Hai Anh with Tran Trung Nghia about Hanoi University of Science and Technology, "
                  "School of Information and Communication Technology, Vietnam National University, HUST and SoICT.")


# ------------------------------------------------------------------ fake faster-whisper
class FakeTok:
    """hf_tokenizer stand-in: one token per word."""

    def encode(self, text, add_special_tokens=True):
        return types.SimpleNamespace(ids=list(range(len(text.split()))))

    def token_to_id(self, token):
        return 50257

    def decode(self, ids):
        return ""


class CT2:
    """CTranslate2 stand-in: records (prompt length, max_length) per attempt; ``n`` tokens out."""

    def __init__(self):
        self.seen = []
        self.n = 2

    def generate(self, features, prompts, **kw):
        self.seen.append((len(prompts[0]), kw.get("max_length")))
        n = min(self.n, real_token_limit(kw.get("max_length", 448), len(prompts[0])))
        return [types.SimpleNamespace(sequences_ids=[[7] * n], scores=[-0.1], no_speech_prob=0.1)]


class HintWhisperModel:
    """faster-whisper stand-in: builds the decoder prompt as faster-whisper does (<|startofprev|> +
    hint tokens + <|startoftranscript|>) and runs one attempt through ``self.model``."""

    instances: list = []
    during = None  # called inside transcribe, before the attempt

    def __init__(self, path, device=None, compute_type=None, **kw):
        self.path = path
        self.model = CT2()
        self.hf_tokenizer = FakeTok()
        self.calls = []
        HintWhisperModel.instances.append(self)

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        if HintWhisperModel.during is not None:
            HintWhisperModel.during()
        text = kw.get("hotwords") or kw.get("initial_prompt")
        prompt = [50361, *range(len(text.split())), 50257] if text else [50257]
        self.model.generate(None, [prompt], max_length=448)
        return iter([types.SimpleNamespace(text=" hello there ", no_speech_prob=0.1, avg_logprob=-0.2,
                                           compression_ratio=1.0, temperature=0.0)]), None


@pytest.fixture
def hint_fw(monkeypatch):
    HintWhisperModel.instances = []
    HintWhisperModel.during = None
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=HintWhisperModel))
    return HintWhisperModel


AUDIO = np.zeros(16000, np.int16)  # 1 s


# ------------------------------------------------------------------ hint texts
def test_hint_texts_of_the_shipped_english_glossary():
    g, _ = Glossary.load("en", "vi")
    assert g.terms()[:2] == ["Hanoi University of Science and Technology",
                             "School of Information and Communication Technology"]  # file order
    assert hint_text(g.terms(), "hotwords") == SHIPPED_HOTWORDS
    assert hint_text(g.terms(), "prompt") == SHIPPED_PROMPT
    assert hint_text(g.terms(), "off") is None and hint_text([], "hotwords") is None
    assert hint_text(["HUST"], "prompt") == "A talk about HUST."
    assert hint_text(["Tran Hai Anh"], "prompt") == "A talk by Tran Hai Anh."
    assert hint_text(["Tran Hai Anh", "Le Van Minh", "Tran Trung Nghia"], "prompt") == (
        "A talk by Tran Hai Anh with Le Van Minh and Tran Trung Nghia.")
    with pytest.raises(ValueError, match="unknown ASR hint mode"):
        hint_text(["HUST"], "loud")
    assert HINT_MODES == ("off", "hotwords", "prompt") and HINT_TOKEN_CAP == 224


def test_the_hint_keeps_the_first_terms_that_fit():
    def words(text):
        return len(text.split()) if text else 0

    assert fit_hint(["A B", "C D", "E F"], "hotwords", words, limit=4) == ("A B, C D", 2)
    assert fit_hint(["A B", "C D", "E F"], "hotwords", words, limit=100) == ("A B, C D, E F", 3)
    assert fit_hint(["A B C D E"], "hotwords", words, limit=3) == (None, 0)
    g, _ = Glossary.load("en", "vi")
    text, n = fit_hint(g.terms(), "prompt", words, limit=200)
    assert (text, n) == (SHIPPED_PROMPT, 7)


# ------------------------------------------------------------------ faster-whisper itself
def test_hotwords_and_initial_prompt_put_the_same_tokens_before_the_transcript():
    """faster-whisper 1.2.1: for one 30 s window, ``hotwords=X`` and ``initial_prompt=X`` give the same
    decoder prompt (<|startofprev|> + encode(" X") + the start-of-transcript tokens)."""
    fw = pytest.importorskip("faster_whisper.transcribe")

    class Tok:
        sot_prev, sot_sequence, no_timestamps, timestamp_begin = 50361, (50258, 50259, 50359), 50363, 50364

        def encode(self, text):
            return [ord(c) for c in text]

    tok, model, text = Tok(), types.SimpleNamespace(max_length=448), "Tran Trung Nghia, HUST, SoICT"
    by_hotwords = fw.WhisperModel.get_prompt(model, tok, [], hotwords=text)
    # what generate_segments gives get_prompt for initial_prompt (all_tokens of the first window):
    by_prompt = fw.WhisperModel.get_prompt(model, tok, tok.encode(" " + text.strip()))
    assert by_hotwords == by_prompt == [50361, *tok.encode(" " + text), 50258, 50259, 50359]
    src = inspect.getsource(fw.WhisperModel.generate_segments)
    assert 'initial_prompt = " " + options.initial_prompt.strip()' in src


# ------------------------------------------------------------------ WhisperASR
def test_set_hints_reaches_transcribe_as_the_right_parameter(hint_fw):
    a = WhisperASR("small.en", language="en")
    a.transcribe(AUDIO, 16000)
    kw = hint_fw.instances[0].calls[-1]
    assert "hotwords" not in kw and kw["initial_prompt"] is None  # off: the call of before
    a.set_hints("Tran Hai Anh, HUST", None, HINT_TOKEN_CAP)
    a.transcribe(AUDIO, 16000)
    kw = hint_fw.instances[0].calls[-1]
    assert kw["hotwords"] == "Tran Hai Anh, HUST" and kw["initial_prompt"] is None
    a.set_hints(None, "A talk by Tran Hai Anh.", HINT_TOKEN_CAP)
    a.transcribe(AUDIO, 16000)
    kw = hint_fw.instances[0].calls[-1]
    assert "hotwords" not in kw and kw["initial_prompt"] == "A talk by Tran Hai Anh."
    assert a.prompting == Prompting(None, "A talk by Tran Hai Anh.", 224) and a.initial_prompt == "A talk by Tran Hai Anh."
    a.initial_prompt = "Xin chào."  # the attribute (benches) changes only the prompt
    assert a.prompting == Prompting(None, "Xin chào.", 224)
    a.set_hints("", "", None)
    assert a.prompting == Prompting() and a.hotwords is None


def test_with_a_hint_every_attempt_keeps_224_real_tokens(hint_fw):
    a = WhisperASR("small.en", language="en")
    a.load()
    words = " ".join(f"w{i}" for i in range(40))
    a.transcribe(AUDIO, 16000)
    ct2 = hint_fw.instances[0].model
    assert ct2.seen[-1] == (1, 448) and real_token_limit(448, 1) == 224  # no hint: 224
    a.set_hints(words, None, None)  # a hint without the cap: CTranslate2 would allow 448 - 42 + 1 = 407
    a.transcribe(AUDIO, 16000)
    assert ct2.seen[-1] == (42, 448)
    a.set_hints(words, None, HINT_TOKEN_CAP)
    a.transcribe(AUDIO, 16000)
    plen, max_length = ct2.seen[-1]
    assert (plen, max_length) == (42, 42 + 223) and real_token_limit(max_length, plen) == 224
    assert a.limiter is None and isinstance(hint_fw.instances[0].model, CT2)  # per call, never attached
    assert not a.last_hit_limit
    ct2.n = 500  # a decoding loop: stops at 224, and the call says so
    a.transcribe(AUDIO, 16000)
    assert a.last_hit_limit and a.last_anti_stall == "off"
    ct2.n = 2
    # with anti-stall's own (lower) limits, the lower one applies: c4b gives 20 tok/s + 32 for 1 s
    s = Settings()
    apply_anti_stall_preset(s, "c4b")
    a.set_decoding(**asr_mod.decoding_from_settings(s))
    a.transcribe(AUDIO, 16000)
    plen, max_length = ct2.seen[-1]
    assert real_token_limit(max_length, plen) == 52 and a.last_anti_stall == "c4b"


def test_a_running_call_keeps_its_hint_and_cap(hint_fw):
    a = WhisperASR("small.en", language="en")
    a.set_hints("w1 w2 w3 w4 w5 w6", None, HINT_TOKEN_CAP)
    a.load()
    hint_fw.during = lambda: a.set_hints(None, None, None)  # the next session starts meanwhile
    a.transcribe(AUDIO, 16000)
    hint_fw.during = None
    fw = hint_fw.instances[0]
    assert fw.calls[-1]["hotwords"] == "w1 w2 w3 w4 w5 w6" and fw.model.seen[-1] == (8, 8 + 223)
    a.transcribe(AUDIO, 16000)
    assert "hotwords" not in fw.calls[-1] and fw.model.seen[-1] == (1, 448)


def test_count_tokens_uses_the_models_tokenizer(hint_fw):
    a = WhisperASR("small.en", language="en")
    assert a.count_tokens("abcdef") == 2 and a.count_tokens(None) == 0  # not loaded: an estimate
    a.load()
    assert a.count_tokens("Tran Hai Anh, HUST") == 4


@pytest.mark.skipif(not __import__("importlib").util.find_spec("faster_whisper"), reason="no faster-whisper")
def test_count_tokens_with_the_real_tokenizer_if_small_en_is_cached():
    from audio_translator.model_manager import hf_is_downloaded

    if not hf_is_downloaded("small.en"):
        pytest.skip("small.en not downloaded on this machine")
    a = WhisperASR("small.en", language="en")
    a.load()
    n = a.count_tokens(SHIPPED_HOTWORDS)
    assert 30 < n < asr_mod.HINT_MAX_TOKENS  # the 7 shipped terms fit well within the limit
    assert a.count_tokens(SHIPPED_PROMPT) > n


# ------------------------------------------------------------------ pair table
def test_pair_hint_defaults_and_the_table_refuses_a_vietnamese_hint():
    # en->vi: the name check since 2026-12-09 (plan §16.7); vi->en never gets a hint
    assert PAIRS[("vi", "en")].asr_hints == "off" and PAIRS[("en", "vi")].asr_hints == "verify"
    assert pair_profile("en", "vi").asr_hints == "verify" and pair_profile("en", "en").asr_hints == "off"
    with pytest.raises(ValueError, match="English|en sources only"):
        check_tables(pairs={("vi", "en"): Pair("vi", "en", ready=True, asr_hints="hotwords")})
    with pytest.raises(ValueError, match="unknown ASR hint mode"):
        check_tables(pairs={("en", "vi"): Pair("en", "vi", ready=True, asr_hints="loud")})
    check_tables(pairs={("en", "vi"): Pair("en", "vi", ready=True, asr_hints="prompt")})
    check_tables(pairs={("en", "vi"): Pair("en", "vi", ready=True, asr_hints="verify_all")})
    with pytest.raises(ValueError, match="English|en sources only"):
        check_tables(pairs={("vi", "en"): Pair("vi", "en", ready=True, asr_hints="verify")})


def test_cli_and_gui_take_asr_hints():
    from audio_translator import cli, gui

    assert cli.build_parser().parse_args([]).asr_hints is None  # the pair's
    assert cli.build_parser().parse_args(["--asr-hints", "prompt"]).asr_hints == "prompt"
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--asr-hints", "loud"])
    args, _ = gui.parse_args(["--asr-hints", "hotwords"])
    assert args.asr_hints == "hotwords" and Settings().asr_hints is None


# ------------------------------------------------------------------ sessions
class AnyTTS(FakeTTS):
    def supports(self, lang):
        return True


def _harness(harness, settings):
    holder = {}
    mgr = ModelManager(lambda n: holder["h"].orch._make_recognizer(n), is_downloaded=lambda n: True)
    h = harness(settings=settings, model_manager=mgr, tts=AnyTTS())
    holder["h"] = h
    return h


def _session(h):
    n = len(h.log.events)
    assert h.orch.start(None, "BlackHole")
    h.log.wait_state(RUNNING, after=n, timeout=10)
    sid, rec = h.orch.current_session, h.orch._asr
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT and e.session_id == sid, timeout=10)
    return n, rec


def _stop(h):
    n = len(h.log.events)
    h.orch.stop()
    h.log.wait_state(STOPPED, after=n)


def _hint_lines(h, n=0):
    return [e.message for e in h.log.events[n:] if e.data.get("asr_hint") is not None
            or e.data.get("asr_hint_terms_all") is not None]


def _rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_en_vi_hotwords_session(harness, hint_fw, tmp_path):
    p = tmp_path / "lat.csv"
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en",
                                   asr_hints="hotwords", latency_log=str(p)))
    n, rec = _session(h)
    assert rec.prompting == Prompting(SHIPPED_HOTWORDS, None, 224)
    assert hint_fw.instances[0].calls[-1]["hotwords"] == SHIPPED_HOTWORDS
    assert _hint_lines(h, n) == ["ASR hint: hotwords, 7 terms"]
    _stop(h)
    assert _rows(p)[-1]["asr_hint"] == "hotwords" and _rows(p)[-1]["pair"] == "en-vi"


def test_en_vi_prompt_session_and_the_pair_default_verify(harness, hint_fw, tmp_path):
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", asr_hints="prompt"))
    n, rec = _session(h)
    assert rec.prompting == Prompting(None, SHIPPED_PROMPT, 224)
    assert _hint_lines(h, n) == ["ASR hint: prompt, 7 terms"]
    _stop(h)
    h.orch.settings.asr_hints = None  # the pair's value: verify (plan §16.7), pass 1 has no hint
    n, rec = _session(h)
    assert rec.prompting == Prompting() and _hint_lines(h, n) == ["ASR hint: verify, 7 terms"]
    assert "hotwords" not in hint_fw.instances[0].calls[-1] and hint_fw.instances[0].calls[-1]["initial_prompt"] is None


def test_vi_en_never_gets_a_hint_also_on_the_cached_model(harness, hint_fw, tmp_path):
    p = tmp_path / "lat.csv"
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small",
                                   asr_hints="hotwords", latency_log=str(p)))
    _, rec_en = _session(h)
    assert rec_en.hotwords == SHIPPED_HOTWORDS
    _stop(h)
    assert h.orch.switch_pair("vi", "en")
    n, rec_vi = _session(h)
    assert rec_vi is rec_en and len(hint_fw.instances) == 1  # the same cached "small"
    assert rec_vi.prompting == Prompting() and "hotwords" not in hint_fw.instances[0].calls[-1]
    assert hint_fw.instances[0].model.seen[-1] == (1, 448)  # no hint, no cap: as before
    assert _hint_lines(h, n) == ["ASR hint: off (vi→en: name hints are for English sources only)"]
    _stop(h)
    assert [r["asr_hint"] for r in _rows(p)] == ["hotwords", "off"]


def test_vi_en_without_the_flag_logs_nothing_about_hints(harness, hint_fw):
    h = _harness(harness, Settings(model_size="small"))
    n, rec = _session(h)
    assert rec.prompting == Prompting() and _hint_lines(h, n) == [] and h.orch._verifier is None


def test_user_glossary_terms_of_the_pair_join_the_hint(harness, hint_fw, tmp_path):
    for_en = tmp_path / "en.tsv"
    for_en.write_text("# pair: en-vi\nLe Van Minh\tLê Văn Minh\nHUST\tBách khoa\tshort_ok\n", encoding="utf-8")
    for_vi = tmp_path / "vi.tsv"
    for_vi.write_text("# pair: vi-en\nTrần Văn Bình\tTran Van Binh\n", encoding="utf-8")
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", asr_hints="hotwords",
                                   glossary_path=(str(for_en), str(for_vi))))
    _, rec = _session(h)
    assert rec.hotwords == SHIPPED_HOTWORDS + ", Le Van Minh"  # HUST once, Trần Văn Bình not at all


def test_a_long_glossary_is_cut_with_one_info(harness, hint_fw, tmp_path):
    many = tmp_path / "many.tsv"
    many.write_text("# pair: en-vi\n" + "".join(f"Person Number Name{i}\tNgười {i}\n" for i in range(60)),
                    encoding="utf-8")
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", asr_hints="hotwords",
                                   glossary_path=str(many)))
    n, rec = _session(h)
    lines = _hint_lines(h, n)
    assert len(lines) == 2 and lines[0].startswith("ASR hint: first ") and " of 67 terms (at most 120 tokens)" in lines[0]
    used = int(lines[0].split()[3])
    assert lines[1] == f"ASR hint: hotwords, {used} terms" and rec.count_tokens(rec.hotwords) <= 120
    assert rec.hotwords.startswith(SHIPPED_HOTWORDS)


def test_no_glossary_means_no_hint(harness, hint_fw):
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", asr_hints="hotwords",
                                   glossary=False))
    n, rec = _session(h)
    assert rec.prompting == Prompting()
    assert _hint_lines(h, n) == ["ASR hint: off (no glossary terms)", "ASR hint: off"]


def test_asr_prompt_with_each_mode(harness, hint_fw):
    h = _harness(harness, Settings(source_lang="en", target_lang="vi", model_size="small.en", asr_hints="hotwords",
                                   asr_initial_prompt="Hello."))
    n, rec = _session(h)
    assert rec.prompting == Prompting(SHIPPED_HOTWORDS, "Hello.", 224)  # both sent
    _stop(h)
    h.orch.settings.asr_hints = "prompt"
    n, rec = _session(h)
    assert rec.prompting == Prompting(None, "Hello.", None)  # the user's prompt wins
    warn = [e.message for e in h.log.events[n:] if e.kind == WARNING]
    assert warn == ["ASR hint 'prompt' not used: --asr-prompt gives Whisper its own prompt"]
    _stop(h)
    h.orch.settings.asr_hints = "off"
    n, rec = _session(h)
    assert rec.prompting == Prompting(None, "Hello.", None)  # --asr-prompt reaches a cached model too


# ------------------------------------------------------------------ possessive form
def _en():
    return Glossary.load("en", "vi")[0]


def _found(g, text):
    return [(text[a:b], e.target) for a, b, e in g.find(text)]


def test_possessive_inside_an_english_term_matches_the_whole_term():
    g = _en()
    assert g.possessive
    text = "I graduated from Hanoi's University of Science and Technology last year."
    assert _found(g, text) == [("Hanoi's University of Science and Technology", "Đại học Bách khoa Hà Nội")]
    assert _found(g, "Hanoi’s University of Science and Technology") == [
        ("Hanoi’s University of Science and Technology", "Đại học Bách khoa Hà Nội")]
    assert _found(g, "HANOI'S UNIVERSITY OF SCIENCE AND TECHNOLOGY")[0][1] == "Đại học Bách khoa Hà Nội"
    assert _found(g, "My sister studies at Vietnam's National University.") == [
        ("Vietnam's National University", "Đại học Quốc gia")]
    assert _found(g, "Tran's Hai Anh") == [("Tran's Hai Anh", "Trần Hải Anh")]
    # after the last word: as before, the term only ("'s" left to MT)
    assert _found(g, "Tran Hai Anh's lab") == [("Tran Hai Anh", "Trần Hải Anh")]
    assert _found(g, "HUST's lab and SoICT's lab") == [("HUST", "Đại học Bách khoa Hà Nội"),
                                                       ("SoICT", "Trường Công nghệ Thông tin và Truyền thông")]


@pytest.mark.parametrize("text", [
    "Hanoi's universities of science and technology",  # plural: another phrase
    "the university's science and technology",
    "Hanois University of Science and Technology",
    "Hanoi' University of Science and Technology",
    "Hanoi 's University of Science and Technology",
    "Hanoi'sUniversity of Science and Technology",
    "Hanoi University's of Science and Technology",  # 's must end the word it follows
    "Who will host's the meeting?",
    "I love the hustle and bustle of the city.",
    "Hust",  # a word part
    "Social media is very popular among students.",
    "The science and technology museum opens at nine.",
    "Can you check the train schedule for me?",
    "I live in Hanoi with my family.",  # "Hanoi" is not a term (plan §6)
    "Hanoian food",
])
def test_possessive_never_makes_a_false_match(text):
    if text == "Hanoi University's of Science and Technology":
        # the possessive may sit on any word before the last: this one matches, as a mis-hearing would
        assert _found(_en(), text)[0][1] == "Đại học Bách khoa Hà Nội"
        return
    if text == "Hust":
        assert _found(_en(), text) == [("Hust", "Đại học Bách khoa Hà Nội")]  # case-insensitive, as before
        return
    assert _found(_en(), text) == []


def test_a_vietnamese_glossary_takes_no_possessive():
    vi, _ = Glossary.load("vi", "en")
    assert not vi.possessive
    assert _found(vi, "Trần Hải Anh's lab") == [("Trần Hải Anh", "Tran Hai Anh")]  # unchanged
    assert _found(vi, "Trần's Hải Anh") == []
    plain = Glossary([Entry("Hanoi University of Science", "X", "t:1")])  # built directly: off
    assert not plain.possessive and plain.find("Hanoi's University of Science") == []


def test_a_term_with_its_own_apostrophe_still_matches():
    g = Glossary([Entry("Saint John's College", "Trường Thánh Gioan", "t:1")], possessive=True)
    assert [e.target for _, _, e in g.find("at Saint John's College today")] == ["Trường Thánh Gioan"]
    assert [e.target for _, _, e in g.find("at Saint's John's College today")] == ["Trường Thánh Gioan"]


# ------------------------------------------------------------------ dotted abbreviations (plan §17)
def test_a_dotted_abbreviation_matches_like_the_plain_one():
    g = _en()
    soict, hust = "Trường Công nghệ Thông tin và Truyền thông", "Đại học Bách khoa Hà Nội"
    assert _found(g, "Tran Hai Anh teaches us S.O.I.C.T.") == [("Tran Hai Anh", "Trần Hải Anh"), ("S.O.I.C.T", soict)]
    assert _found(g, "S.O.I.C.T is part of H.U.S.T.") == [("S.O.I.C.T", soict), ("H.U.S.T", hust)]
    assert _found(g, "I study at H.U.S.T, in s.o.i.c.t!") == [("H.U.S.T", hust), ("s.o.i.c.t", soict)]
    assert _found(g, "(H.U.S.T.)") == [("H.U.S.T", hust)]
    assert _found(g, "H.U.S.T.'s lab") == [("H.U.S.T", hust)]
    # the span ends at the last letter: the final dot stays in the sentence
    assert _found(g, "I study at H.U.S.T.")[0][0] == "H.U.S.T"


@pytest.mark.parametrize("text", [
    "She moved to the U.S. last year.",  # two letters: never read as a term
    "The meeting starts at 9 a.m. and ends at 5 p.m.",
    "Bring a pen, e.g. a blue one, i.e. not red.",
    "He lives in Washington, D.C. now.",
    "The U.S.A. team won.",
    "S.O.I.C is not finished.",  # a part of the letters
    "H.U.S.T.S",  # a longer dotted run
    "X.H.U.S.T",
    "A.H.U.S.T.B",
    "H.U.S.Tx",
    "H. U. S. T.",  # spaces: not read as the abbreviation
    "H..U.S.T",
    "HU.ST",
    "I love the hustle and bustle of the city.",
    "Who will host the meeting tomorrow?",
    "S.O.I.C.T.S.",
])
def test_dotted_forms_never_make_a_false_match(text):
    assert _found(_en(), text) == []


def test_dotted_matching_takes_only_abbreviations_of_three_letters_or_more():
    from audio_translator.glossary import dotted

    assert dotted("HUST") and dotted("SoICT") and dotted("VNU")
    assert dotted("US") is None and dotted("AM") is None  # two letters
    assert dotted("Hanoi") is None and dotted("Minh") is None  # one capital: a name, not an abbreviation
    assert dotted("Tran Hai Anh") is None and dotted("H2O") is None and dotted("CO-OP") is None
    g = Glossary([Entry("US", "Mỹ", "t:1"), Entry("AM", "AM", "t:2"), Entry("Minh", "Minh", "t:3")], possessive=True)
    assert g.find("the U.S. at 9 a.m., M.I.N.H") == []
    assert [e.target for _a, _b, e in g.find("the US and Minh")] == ["Mỹ", "Minh"]  # plain forms unchanged


def test_a_vietnamese_glossary_takes_no_dotted_form():
    vi, _ = Glossary.load("vi", "en")
    assert not vi.possessive and _found(vi, "Tôi học ở H.U.S.T.") == []
    plain = Glossary([Entry("HUST", "Bách khoa", "t:1")])  # built directly: off
    assert plain.find("H.U.S.T") == [] and plain.find("HUST")


def test_the_glossary_translator_replaces_a_dotted_abbreviation():
    from audio_translator.glossary import GlossaryTranslator

    class Echo:
        def translate(self, text):
            return f"<{text}>"

    tr = GlossaryTranslator(Echo(), _en(), "zqx")
    assert tr.translate("I study at H.U.S.T.") == "<I study at Đại học Bách khoa Hà Nội.>"
    assert tr.last == "HUST"


def test_the_glossary_translator_replaces_the_possessive_span():
    from audio_translator.glossary import GlossaryTranslator

    class Echo:
        def translate(self, text):
            return f"<{text}>"

    tr = GlossaryTranslator(Echo(), _en(), "zqx")
    assert tr.translate("I visited Hanoi's University of Science and Technology.") == (
        "<I visited Đại học Bách khoa Hà Nội.>")
    assert tr.last == "Hanoi University of Science and Technology"
