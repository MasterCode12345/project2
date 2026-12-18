"""Vietnamese -> French, Chinese, Japanese, Korean (plan-pairs-vi-x.md): tables, the text of the new
scripts, placeholders next to Han/kana/Hangul, the translator per pair, voices by region."""

import csv
import dataclasses
import json
import os
import re
import subprocess

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio_translator import languages  # noqa: E402
from audio_translator.config import Settings  # noqa: E402
from audio_translator.glossary import FORMS, INLINE, Glossary, GlossaryTranslator, protect, restore  # noqa: E402
from audio_translator.languages import (ARGOS_PACKAGES, LANGUAGES, PAIRS, check_tables, normalize,  # noqa: E402
                                        pair_profile)
from audio_translator.latency_log import LatencyLog  # noqa: E402
from audio_translator.models import RESULT, RUNNING, WARNING  # noqa: E402
from audio_translator.script_text import count_units, tidy_spaces  # noqa: E402
from audio_translator.translate import (PackageError, CT2MultilingualTranslator, OfflineTranslator,  # noqa: E402
                                        _check_package)
from audio_translator.tts import MacSayTTS, SayError  # noqa: E402
from conftest import FakeTTS, FakeTranslator, utterance  # noqa: E402

TARGETS = ("fr", "zh", "ja", "ko")
CJK = ("zh", "ja", "ko")


class AnyTTS(FakeTTS):
    def supports(self, lang):
        return True


# ------------------------------------------------------------------ tables
@pytest.mark.parametrize("target", TARGETS)
def test_profiles_keep_the_vietnamese_side_and_go_through_english(target):
    p, base = pair_profile("vi", target), pair_profile("vi", "en")
    same = ("whisper_language", "asr_model", "asr_fallback", "restore", "hallucinations", "junk_tokens", "asr_hints")
    assert all(getattr(p, f) == getattr(base, f) for f in same)
    assert [(a.source, a.target) for a in p.argos_route] == [("vi", "en"), ("en", target)]
    assert p.glossary.is_file() and p.macos_voice and p.macos_locale.startswith(target + "_")
    assert p.tts_voice.startswith(target + "-") and p.tts_fallback == "macos"


def test_backend_codes():
    assert pair_profile("vi", "zh").mt_codes["google"] == ("vi", "zh-CN")  # deep-translator refuses "zh"
    assert pair_profile("vi", "zh").mt_codes["nllb"] == ("vie_Latn", "zho_Hans")  # simplified
    assert {t: LANGUAGES[t].script for t in TARGETS} == {"fr": "latin", "zh": "han", "ja": "kana", "ko": "hangul"}


def test_the_approved_configuration_is_ready_with_its_evidence():
    # stop 2, approved 2026-12-10 (plan-pairs-vi-x.md §12, §14.6)
    got = {t: (PAIRS[("vi", t)].translator, PAIRS[("vi", t)].tts_engine, PAIRS[("vi", t)].glossary_placeholder)
           for t in TARGETS}
    assert got == {"fr": ("nllb-600m", "macos", None), "zh": ("m2m100-418m", "edge", "x"),
                   "ja": ("m2m100-418m", "edge", None), "ko": ("m2m100-418m", "edge", None)}
    assert {t: pair_profile("vi", t).macos_voice for t in TARGETS} == {"fr": "Thomas", "zh": "Tingting", "ja": "Kyoko",
                                                                      "ko": "Yuna"}
    root = languages.RESOURCE_DIR.parents[1]
    for t in TARGETS:
        pair = PAIRS[("vi", t)]
        assert pair.ready and pair_profile("vi", t).ready and not pair.note
        assert pair.evidence and all((root / f).is_file() for f in pair.evidence), t


def test_unknown_pair_translator_is_refused():
    bad = dataclasses.replace(PAIRS[("vi", "fr")], translator="deepl")
    with pytest.raises(ValueError, match="unknown translator 'deepl'"):
        check_tables(pairs={**PAIRS, ("vi", "fr"): bad})


@pytest.mark.parametrize("target", TARGETS)
def test_glossary_lists_the_same_terms_and_states_its_sources(target):
    vi_en = {e.source for e in Glossary.load("vi", "en")[0].entries}
    gl, problems = Glossary.load("vi", target)
    assert not problems and {e.source for e in gl.entries} == vi_en
    names = {e.source: e.target for e in gl.entries}
    assert names["Trần Hải Anh"] == "Tran Hai Anh" and names["Trần Trung Nghĩa"] == "Tran Trung Nghia"
    # every school is either sourced or marked as unverified with its English name
    text = pair_profile("vi", target).glossary.read_text(encoding="utf-8")
    for block in re.split(r"\n#\n", text)[1:]:
        if "# People" not in block:
            assert "Source: " in block or ("[CẦN KIỂM TRA]" in block and re.search(r"\t(Hanoi|School|Vietnam) ", block))
    # the French name of USTH, another university, is never used for HUST
    assert not any(re.search(r"niversité des sciences", t) for t in names.values())


# ------------------------------------------------------------ text of a script
def test_tidy_spaces():
    assert tidy_spaces("谢谢。 我们 开始吧。", "zh") == "谢谢。我们开始吧。"
    assert tidy_spaces("私は HUST の学生 です。 はい。", "ja") == "私は HUST の学生です。はい。"
    for lang in ("ko", "fr", "en", "vi", None):
        assert tidy_spaces("안녕하세요 여러분。 네  ", lang) == "안녕하세요 여러분。 네  "


def test_count_units():
    assert count_units("我是HUST的学生。", "zh") == 6
    assert count_units("5.2%増加した、と", "ja") == 6
    assert count_units("저는 학생입니다.", "ko") == 2 and count_units("C'est la vie", "fr") == 3
    for text in ("Xin chào, bạn khỏe không?", "I'm at  HUST - now."):  # exactly the old count
        assert count_units(text, "vi") == count_units(text, "en") == len(text.split())


def test_normalizers():
    assert normalize("ＨＵＳＴ、 5.2％ です。", "ja") == "hust52です" and normalize("저는, 학생!", "ko") == "저는 학생"


def test_latency_log_counts_characters_for_chinese_only(tmp_path):
    for pair, text, n in (("vi-zh", "我是学生。", "4"), ("vi-ko", "저는 학생입니다.", "2"), ("vi-en", "I am here.", "3")):
        p = tmp_path / f"{pair}.csv"
        log = LatencyLog(p)
        log.write(session_id=1, segment_id=1, status="played", timestamps={}, session={"pair": pair},
                  text_vi="Tôi là sinh viên", text_en=text)
        log.close()
        row = next(csv.DictReader(open(p, encoding="utf-8")))
        assert (row["n_words_vi"], row["n_words_en"]) == ("4", n)


# ------------------------------------------------------------ placeholders
def _found(n=1):
    gl, _ = Glossary.load("vi", "zh")
    text = "Trần Hải Anh gặp Trần Trung Nghĩa." if n == 2 else "Trần Hải Anh là giảng viên."
    return text, gl.find(text)


@pytest.mark.parametrize("out, want", [
    ("我是ZQX1的学生。", "我是Tran Hai Anh的学生。"),
    ("私はZQX1です。", "私はTran Hai Anhです。"),
    ("저는 ZQX1의 학생입니다.", "저는 Tran Hai Anh의 학생입니다."),
    ("カタカナＺＱＸ１カナ", "カタカナTran Hai Anhカナ"),  # full-width form
    ("ZQX1", "Tran Hai Anh"),
])
def test_placeholder_is_restored_next_to_han_kana_and_hangul(out, want):
    text, found = _found()
    _, slots = protect(text, found, "zqx")
    assert restore(out, slots, "zqx", latin_target=False) == want


@pytest.mark.parametrize("form, bad", [
    ("zqx", ["我是学生。", "ZQX1和ZQX1", "ZQX11的", "AZQX1的", "Z<unk>1是", "ZQ X1的", "ZQX1和ZQX", "ZQX1和zqx2", "ZQX1和ＺＱ",
             "ZQX1和Z Q", "ZQX1和Z<unk>2"]),
    ("x", ["在学", "在X11学", "在X1和X2学", "X1和X 2"]),
    ("bracket", ["在学", "[1]和[2]", "[1]和【1】", "[1]和［2］"]),
    ("under", ["在学", "__T1__和__", "__T1__和T2__", "__T1__和_T2"]),
])
def test_damaged_placeholders_are_refused_and_never_leak(form, bad):
    text, found = _found()
    _, slots = protect(text, found, form)
    for out in bad:
        assert restore(out, slots, form, latin_target=False) is None, out


def test_the_rule_of_latin_targets_is_unchanged():
    """The same outputs as before for vi->en and en->vi: a placeholder is a whole word."""
    text, found = _found()
    _, slots = protect(text, found, "zqx")
    assert restore("I am ZQX1's student.", slots, "zqx") == "I am Tran Hai Anh's student."
    assert restore("我是ZQX1的学生。", slots, "zqx") is None and restore("àZQX1", slots, "zqx") is None


LOOKS_LIKE_A_PLACEHOLDER = re.compile(r"ZQ|QX|[ＺＱＸ]|X\d|\[\d|［|__|T\d|<unk>")


@pytest.mark.parametrize("form", [*FORMS, INLINE])
@pytest.mark.parametrize("target", TARGETS)
def test_no_damage_to_a_placeholder_ever_reaches_the_output(form, target):
    """A translator that drops, repeats, widens, splits or renumbers placeholders: the result is the
    restored sentence or the plain translation, never a piece of a placeholder."""
    wide = str.maketrans({c: c + 0xFEE0 for c in range(0x21, 0x7F)})
    damage = [lambda t: t, lambda t: "", lambda t: t + t, lambda t: t.translate(wide), lambda t: t[:-1],
              lambda t: t[1:], lambda t: " ".join(t), lambda t: t.lower(), lambda t: t + "9", lambda t: t[:1] + "<unk>" + t[2:],
              lambda t: f"{t}和{t[:2]}"]
    gl, _ = Glossary.load("vi", target)
    text, _ = _found(2)
    plain = {"fr": "Bonjour.", "zh": "你好。", "ja": "こんにちは。", "ko": "안녕하세요."}[target]

    class Damaging:
        def __init__(self, fn):
            self.fn = fn

        def translate(self, s):
            if s == text:
                return plain
            ph = [e for e in re.findall(r"ZQX\d|X\d|\[\d\]|__T\d__", s)] or ["Tran Hai Anh", "Tran Trung Nghia"]
            return f"在{self.fn(ph[0])}学{ph[1]}的"

    for fn in damage:
        tr = GlossaryTranslator(Damaging(fn), gl, form, latin_target=LANGUAGES[target].script == "latin")
        out = tr.translate(text)
        assert out == plain or not LOOKS_LIKE_A_PLACEHOLDER.search(out), (form, target, out)
        assert out == plain or ("Tran Hai Anh" in out and "Tran Trung Nghia" in out)


# ------------------------------------------------------------ translators
def _argos_dir(tmp_path, src, tgt, old=False):
    d = tmp_path / f"{src}_{tgt}"
    (d / "model").mkdir(parents=True)
    (d / "metadata.json").write_text(json.dumps({"from_code": src, "to_code": tgt}))
    names = ["sentencepiece.model", "model/model.bin"]
    names += ["model/shared_vocabulary.txt"] if old else ["model/config.json", "model/shared_vocabulary.json"]
    for n in names:
        (d / n).write_text("x")
    return d


class _Hyp:
    def __init__(self, tokens):
        self.hypotheses = [tokens]


class _Model:
    def __init__(self, *outputs):
        self.outputs, self.kwargs = outputs, []

    def translate_batch(self, batch, **kw):
        self.kwargs.append(kw)
        return [_Hyp(list(self.outputs[i])) for i in range(len(batch))]


class _Spm:
    def encode(self, s, out_type=str):
        return s.split()


def test_argos_options_and_spaces_per_direction(tmp_path):
    out = (["▁谢", "谢", "。"], ["▁我", "▁们", "<unk>", "。"])
    m = _Model(*out)
    tr = OfflineTranslator(_argos_dir(tmp_path, "en", "zh"), translator_factory=lambda d: m, tokenizer_factory=lambda f: _Spm())
    assert tr.translate("Thanks. We go.") == "谢谢。我们。"
    assert m.kwargs == [{"beam_size": 4, "replace_unknowns": True}]
    plain = _Model(["▁Thanks", "."], ["▁We", "▁go", "."])
    tr = OfflineTranslator(_argos_dir(tmp_path, "vi", "en"), translator_factory=lambda d: plain, tokenizer_factory=lambda f: _Spm())
    assert tr.translate("Cảm ơn. Ta đi.") == "Thanks. We go." and plain.kwargs == [{"beam_size": 4}]  # as always


def test_multilingual_model_never_writes_unknown_tokens_for_new_targets(tmp_path):
    d = tmp_path / "nllb-600m-ct2"
    d.mkdir()
    for n in ("model.bin", "sentencepiece.bpe.model"):
        (d / n).write_text("x")
    m = _Model(["zho_Hans", "▁你", "好"])
    tr = CT2MultilingualTranslator("nllb-600m", "vi", "en", root=tmp_path, translator_factory=lambda _d: m,
                                   tokenizer_factory=lambda f: _Spm())
    assert tr.for_pair("vi", "zh").translate("Xin chào") == "你好" and m.kwargs[-1]["disable_unk"] is True
    for pair in (("vi", "en"), ("en", "vi")):
        tr.for_pair(*pair).translate("Xin chào")
        assert "disable_unk" not in m.kwargs[-1]


def test_old_argos_layout_is_accepted(tmp_path):
    _check_package(_argos_dir(tmp_path, "en", "ja", old=True), "en", "ja")
    broken = _argos_dir(tmp_path, "en", "ko", old=True)
    (broken / "model/shared_vocabulary.txt").unlink()
    with pytest.raises(PackageError):
        _check_package(broken, "en", "ko")


def test_google_gets_its_own_codes(monkeypatch):
    import deep_translator

    made = []
    monkeypatch.setattr(deep_translator, "GoogleTranslator", lambda source, target: made.append((source, target)))
    from audio_translator.translate import GoogleTranslator

    for t in ("en", *TARGETS):
        GoogleTranslator("vi", t)
    assert made == [("vi", "en"), ("vi", "fr"), ("vi", "zh-CN"), ("vi", "ja"), ("vi", "ko")]


def test_google_codes_are_accepted_by_the_library():
    """Built for real (no request is sent): "zh" raised LanguageNotSupportedException."""
    from audio_translator.translate import GoogleTranslator

    for t in TARGETS:
        GoogleTranslator("vi", t)


# ------------------------------------------------------------ translator per pair
class _Mt:
    """Model factory seam: ``made`` = the (name, source, target) asked for."""

    def __init__(self, fail=False):
        self.made, self.fail = [], fail

    def __call__(self, name, source, target):
        self.made.append((name, source, target))
        if self.fail:
            raise RuntimeError("not converted yet")
        tr = FakeTranslator()
        tr.translate = lambda text: f"{name}<{text}>"
        return tr


def _pair_session(harness, monkeypatch, tmp_path, *, settings=None, fail=False):
    from test_orchestrator import Backends

    monkeypatch.setitem(PAIRS, ("vi", "ja"), dataclasses.replace(PAIRS[("vi", "ja")], translator="nllb-600m"))
    b, mt = Backends(), _Mt(fail)
    s = settings or Settings()
    s.source_lang, s.target_lang, s.glossary = "vi", "ja", False
    s.latency_log = str(tmp_path / "log.csv")
    h = harness(settings=s, mt={**b.kwargs(), "mt_model_factory": mt}, tts=AnyTTS())
    h.start()
    h.say(utterance(15))
    text = h.log.wait_for(lambda e: e.kind == RESULT).data["text"]
    h.orch.stop()
    h.orch.wait_until_stopped(5)
    return h, b, mt, text, next(csv.DictReader(open(tmp_path / "log.csv", encoding="utf-8")))


def test_pair_translator_is_used_and_logged(harness, monkeypatch, tmp_path):
    h, b, mt, text, row = _pair_session(harness, monkeypatch, tmp_path)
    assert text.startswith("nllb-600m<") and mt.made == [("nllb-600m", "vi", "ja")]
    assert row["translator"] == "nllb-600m" and h.orch.settings.translator is None  # never written into Settings


def test_users_translator_beats_the_pairs(harness, monkeypatch, tmp_path):
    _, b, mt, text, row = _pair_session(harness, monkeypatch, tmp_path, settings=Settings(translator="offline"))
    assert mt.made == [] and text.startswith("EN<") and row["translator"] == "offline"


def test_unconverted_pair_translator_falls_back_to_argos_not_google(harness, monkeypatch, tmp_path):
    h, b, _, text, row = _pair_session(harness, monkeypatch, tmp_path, fail=True)
    assert text.startswith("EN<") and b.google_made == 0 and row["translator"] == "offline"
    ev = [e for e in h.log.of(WARNING) if e.data.get("translator_fallback")]
    assert len(ev) == 1 and "not converted yet" in ev[0].message and "using Argos" in ev[0].message


def test_unconverted_users_translator_still_goes_to_google(harness, monkeypatch, tmp_path):
    h, b, _, text, _ = _pair_session(harness, monkeypatch, tmp_path, settings=Settings(translator="nllb-600m"), fail=True)
    assert text.startswith("G<") and any("using Google Translate" in e.message for e in h.log.of(WARNING))


def test_glossary_works_in_a_chinese_session(harness):
    from test_orchestrator import Backends
    from conftest import FakeASR

    b = Backends()
    b.offline.translate = lambda text: text.replace("Tôi là", "我是").replace(" sinh viên", "的学生")
    h = harness(settings=Settings(source_lang="vi", target_lang="zh", translator="offline"), mt=b.kwargs(), tts=AnyTTS(),
                asr=FakeASR(responses=["Tôi là Trần Hải Anh sinh viên"]))
    h.start()
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "我是 Tran Hai Anh的学生"


# ------------------------------------------------------------ macOS voices by region
LISTING = """Eddy (Tiếng Anh (Hoa Kỳ)) en_US    # Hello!
Eddy (Tiếng Pháp (Canada)) fr_CA    # Bonjour!
Eddy (Tiếng Pháp (Pháp)) fr_FR    # Bonjour
Reed (Tiếng Pháp (Canada)) fr_CA    # Bonjour!
Thomas              fr_FR    # Bonjour
Meijia              zh_TW    # 你好
Linh (Tiếng Việt (Việt Nam)) vi_VN    # Xin chào!
"""


def _say(calls):
    def run(cmd, *a, **k):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0 if cmd[1:3] == ["-v", "?"] else 1, stdout=LISTING, stderr="")
    return run


def test_voice_is_chosen_by_region_and_called_by_its_full_name():
    calls = []
    v = MacSayTTS("Eddy", "fr", locale="fr_FR", run=_say(calls))
    with pytest.raises(SayError):  # the fake `say` reads nothing
        v.synthesize("Bonjour")
    assert v.say_name == "Eddy (Tiếng Pháp (Pháp))" and calls[-1][:3] == ["say", "-v", "Eddy (Tiếng Pháp (Pháp))"]
    assert "fr_FR" in MacSayTTS("Reed", "fr", locale="fr_FR", run=_say([])).check()  # only fr_CA
    assert "zh_CN" in MacSayTTS("Meijia", "zh", locale="zh_CN", run=_say([])).check()  # zh_TW
    assert MacSayTTS("Thomas", "fr", locale="fr_FR", run=_say([])).check() is None


def test_vi_and_en_voices_are_called_as_before():
    calls = []
    v = MacSayTTS("Linh", "vi", locale=LANGUAGES["vi"].macos_locale, run=_say(calls))
    with pytest.raises(SayError):
        v.synthesize("Xin chào")
    assert len(calls) == 1 and calls[0][:3] == ["say", "-v", "Linh"]  # no listing, bare name


# ------------------------------------------------------------ GUI
@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_gui_lists_ready_pairs_and_follows_each_pairs_defaults(qapp, monkeypatch):
    from audio_translator.gui import MainWindow
    from audio_translator.orchestrator import Orchestrator
    from conftest import FakeASR

    monkeypatch.setitem(PAIRS, ("vi", "ja"), dataclasses.replace(PAIRS[("vi", "ja")], ready=True, note="",
                                                                 translator="nllb-600m", tts_engine="macos"))
    monkeypatch.setitem(PAIRS, ("vi", "fr"), dataclasses.replace(PAIRS[("vi", "fr")], ready=False, note="x"))
    s = Settings()
    w = MainWindow(Orchestrator(s, asr=FakeASR()), s, input_devices=["Mic"], output_devices=["BlackHole 2ch"])
    data = [f"{s}-{t}" for s, t in w.channels.pairs]  # the channel column (was the pair dropdown)
    assert "vi-ja" in data and "vi-fr" not in data
    assert w.channels.title(data.index("vi-ja")) == "Việt → Nhật"

    def pick(pair):
        w.channels.button(data.index(pair)).click()

    def used():  # what a session of the selected channel gets; both dropdowns show "Theo kênh" until a pick
        assert (w.translator_combo.currentText(), w.voice_combo.currentText()) == ("Theo kênh", "Theo kênh")
        return w.effective_translator(), w.effective_voice()

    assert used() == ("offline", "edge")
    pick("vi-ja")
    assert used() == ("nllb-600m", "macos")
    assert w.channel_uses.text() == "Việt → Nhật: NLLB-600M, giọng máy tính"
    assert w.channels.subtitle(data.index("vi-ja")) == "Giọng máy tính"
    w._apply_settings()
    assert s.translator is None and s.tts_engine is None  # the pair decides, nothing written
    i = w.translator_combo.findData("google")
    w.translator_combo.setCurrentIndex(i)
    w.translator_combo.activated.emit(i)
    pick("vi-en")  # a pick holds for every pair
    w._apply_settings()
    assert w.translator_combo.currentData() == "google" and s.translator == "google"
    assert "• Việt → Nhật: giọng máy tính Kyoko\n" in w.voice_combo.toolTip()  # one pair per line
    assert "• Việt → Nhật: NLLB-600M\n" in w.translator_combo.toolTip() and "Pháp" not in w.translator_combo.toolTip()
    w.shutdown()


def test_every_language_has_vietnamese_names_in_the_gui():
    from audio_translator.gui_strings import LANG_NAMES, LANG_SHORT

    assert set(LANG_NAMES) == set(LANG_SHORT) == set(LANGUAGES)


def test_live_switch_across_all_pairs(harness):
    from test_orchestrator import Backends

    b, mt = Backends(), _Mt()  # never the models converted on this machine
    h = harness(mt={**b.kwargs(), "mt_model_factory": mt}, tts=AnyTTS())
    h.start()
    for t in (*TARGETS, "en"):
        n = len(h.log.events)
        assert h.orch.switch_pair("vi", t)
        h.log.wait_state(RUNNING, after=n)
        h.say(utterance(15))
        ev = h.log.wait_for(lambda e: e.kind == RESULT and h.log.events.index(e) >= n)
        assert ev.data["target_lang"] == t
        name = PAIRS[("vi", t)].translator
        assert ev.data["text"].startswith("EN<" if name == "offline" else f"{name}<")
    assert mt.made == [(PAIRS[("vi", t)].translator, "vi", t) for t in TARGETS if PAIRS[("vi", t)].translator != "offline"]
    # vi->en is loaded once, then one more package per target (3 routes are kept)
    assert b.prepare_calls <= 1 + len(TARGETS) + 1


def test_packages_of_every_new_route_are_pinned():
    for t in TARGETS:
        assert re.search(rf"translate-en_{t}-1_\d\.argosmodel$", ARGOS_PACKAGES[("en", t)].url)
    assert languages.SOURCE_SCRIPTS == ("latin",)  # still targets only
