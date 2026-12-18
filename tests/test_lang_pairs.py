"""Language-pair groundwork (plan-lang-pairs.md): pair table, pair profile, the PhoWhisper guard,
precedence of user choices, pivot routing, the pair dropdown and CLI flags, the latency-log column.

vi->en is the only pair; tests that need another one add it with monkeypatch (a French row)."""

import csv
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio_translator import cli, languages  # noqa: E402
from audio_translator.asr import (  # noqa: E402
    BLACKLIST_PATH, JUNK_TOKENS, JUNK_TOKENS_PATH, LOCAL_MODELS, SegmentFilter, WhisperASR, filter_from_settings,
    load_blacklist, parse_blacklist,
)
from audio_translator.config import Settings  # noqa: E402
from audio_translator.glossary import Glossary, glossary_path  # noqa: E402
from audio_translator.languages import (  # noqa: E402
    ARGOS_PACKAGES, LANGUAGES, PAIRS, SOURCE_SCRIPTS, ArgosPackage, Language, Pair, asr_model_supports, check_tables,
    pair_profile, ready_pairs,
)
from audio_translator.latency_log import COLUMNS, VERIFY_FIELDS, LatencyLog  # noqa: E402
from audio_translator.model_manager import ModelManager  # noqa: E402
from audio_translator.models import ERROR, RESULT, STOPPED, WARNING, Event  # noqa: E402
from conftest import FakeASR, FakeModelFactory, FakeTranslator, FakeTTS, utterance  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
VI_EN_URL = "https://argos-net.com/v1/translate-vi_en-1_9.argosmodel"
FR = Language("fr", "French", whisper="fr", asr_model="small", edge_voice="fr-FR-DeniseNeural", fleurs="fr_fr",
              normalizer="en", bleu_tokenize="13a", mt={"argos": "fr", "google": "fr", "nllb": "fra_Latn"})
EN_FR = ArgosPackage("en", "fr", "https://example.invalid/translate-en_fr-1_9.argosmodel", 65)


def _load_eval(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "eval" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, mod)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def french(monkeypatch):
    """A French row, the en->fr Argos package and a vi->fr pair (not ready unless set)."""
    monkeypatch.setitem(LANGUAGES, "fr", FR)
    monkeypatch.setitem(ARGOS_PACKAGES, ("en", "fr"), EN_FR)

    def add(ready=False):
        monkeypatch.setitem(PAIRS, ("vi", "fr"), Pair("vi", "fr", ready=ready))
    add()
    return add


class FrenchTTS(FakeTTS):
    def supports(self, lang):
        return lang == "fr"


# ------------------------------------------------------------------ tables and profile
def test_vi_en_profile_is_todays_configuration():
    p = pair_profile("vi", "en")
    assert p.ready and p.not_ready == "" and p.key == "vi-en"
    assert (p.whisper_language, p.asr_model, p.asr_fallback, p.restore) == ("vi", "phowhisper-small", "small", True)
    assert p.hallucinations == BLACKLIST_PATH and p.junk_tokens == JUNK_TOKENS_PATH
    assert p.glossary == glossary_path("vi", "en")
    assert [pkg.url for pkg in p.argos_route] == [VI_EN_URL]
    assert p.tts_voice == "en-US-AriaNeural"
    assert p.mt_codes["nllb"] == ("vie_Latn", "eng_Latn") and p.mt_codes["m2m100"] == ("vi", "en")
    assert p.mt_codes["google"] == ("vi", "en") and p.mt_codes["argos"] == ("vi", "en")


def test_settings_defaults_match_the_vi_en_profile():
    """The Settings defaults are the vi->en values: the two cannot drift apart."""
    s, p = Settings(), pair_profile("vi", "en")
    assert (s.source_lang, s.target_lang) == ("vi", "en")
    assert (s.model_size, s.asr_fallback_model, s.tts_voice) == (p.asr_model, p.asr_fallback, p.tts_voice)
    assert s.restore == "auto" and s.glossary is True
    assert s.translator is None and p.translator == "offline"  # the translator is the pair's (plan-pairs-vi-x.md)
    assert not hasattr(s, "argos_vi_en_url")  # moved to languages.ARGOS_PACKAGES


def test_vi_en_argos_package_keeps_url_version_and_cache_dir():
    """A machine that already has the package must find it where it always was (no new download)."""
    pkg = ARGOS_PACKAGES[("vi", "en")]
    assert pkg.url == VI_EN_URL and (pkg.source, pkg.target, pkg.size_mb) == ("vi", "en", 66)
    stem = Path(urlparse(pkg.url).path).stem  # what ensure_argos_package names the install dir
    assert stem == "translate-vi_en-1_9"  # version 1.9
    cache = Path("~/.cache/audio-translator/argos").expanduser()
    assert Path(Settings().translation_cache_dir).expanduser() == cache
    assert _load_eval("mt_bench").default_argos_package() == cache / "translate-vi_en-1_9"


VI_X = [("vi", t) for t in ("fr", "zh", "ja", "ko")]


def test_the_six_measured_pairs_are_ready():
    # en->vi since stop 2 of plan-pair-en-vi.md (2026-12-06), vi->fr/zh/ja/ko since that of
    # plan-pairs-vi-x.md (2026-12-10)
    assert ready_pairs() == [("vi", "en"), ("en", "vi"), *VI_X]
    assert list(PAIRS)[:2] == [("vi", "en"), ("en", "vi")] and PAIRS[("en", "vi")].ready
    assert set(LANGUAGES) == {"vi", "en", "fr", "zh", "ja", "ko"}
    assert SOURCE_SCRIPTS == ("latin",)  # Chinese / Japanese / Korean sources not supported


def test_unknown_language_is_refused():
    with pytest.raises(ValueError, match="Unknown language 'xx'"):
        pair_profile("vi", "xx")


def test_unlisted_and_same_language_pairs_are_not_ready_and_say_why(french):
    p = pair_profile("fr", "vi")  # both languages known, the pair not in PAIRS
    assert not p.ready and "not in languages.PAIRS" in p.not_ready
    assert (p.asr_model, p.asr_fallback, p.restore, p.hallucinations, p.junk_tokens) == ("small", None, False, None, None)
    assert p.argos_route == () and p.glossary is None and p.tts_voice == "vi-VN-HoaiMyNeural"
    same = pair_profile("en", "en")
    assert not same.ready and "same language" in same.not_ready


def test_same_language_pair_is_never_offered(monkeypatch):
    monkeypatch.setitem(PAIRS, ("en", "en"), Pair("en", "en", ready=True))
    assert ready_pairs() == [("vi", "en"), ("en", "vi"), *VI_X]


def test_not_ready_pair_is_not_offered(french):
    assert ready_pairs() == [("vi", "en"), ("en", "vi"), *VI_X[1:]]
    french(ready=True)
    assert ready_pairs() == [("vi", "en"), ("en", "vi"), *VI_X]


def test_asr_model_languages():
    assert asr_model_supports("phowhisper-small", "vi") and not asr_model_supports("phowhisper-small", "en")
    assert asr_model_supports("small", "en") and asr_model_supports("large-v3-turbo", "vi")
    assert set(LOCAL_MODELS) <= set(languages.ASR_MODEL_LANGUAGES)  # every Vietnamese-only fine-tune is listed


@pytest.mark.parametrize("broken, match", [
    ({"pairs": {("zh", "en"): Pair("zh", "en", ready=True)}}, "cannot be ready"),
    ({"pairs": {("vi", "vi"): Pair("vi", "vi", ready=False)}}, "same language"),
    ({"pairs": {("vi", "xx"): Pair("vi", "xx", ready=False)}}, "unknown language"),
    ({"pairs": {("vi", "en"): Pair("vi", "en", ready=True, glossary="no_such.tsv")}}, "missing glossary"),
    ({"pairs": {("vi", "en"): Pair("vi", "en", ready=True, tts_voice="vi-VN-HoaiMyNeural")}}, "does not speak"),
    ({"languages": {"en": dataclasses.replace(LANGUAGES["en"], asr_model="phowhisper-small")}}, "does not recognise"),
    ({"packages": {("vi", "en"): ArgosPackage("en", "vi", VI_EN_URL, 66)}}, "inconsistent"),
])
def test_table_checks(broken, match):
    # (the en row's model is small.en since stop 2: a copy of it needs a multilingual model)
    langs = {**LANGUAGES, "zh": dataclasses.replace(LANGUAGES["en"], code="zh", script="han", asr_model="small")}
    langs.update(broken.get("languages", {}))
    with pytest.raises(ValueError, match=match):
        check_tables(langs, broken.get("pairs", PAIRS), broken.get("packages", ARGOS_PACKAGES))
    check_tables()  # the shipped tables are consistent


def test_argos_route_direct_pivot_or_none(french):
    assert [p.url for p in pair_profile("vi", "en").argos_route] == [VI_EN_URL]
    assert pair_profile("vi", "fr").argos_route == (ARGOS_PACKAGES[("vi", "en")], EN_FR)  # through English
    assert pair_profile("fr", "vi").argos_route == ()  # no fr->en / en->vi package


# ------------------------------------------------------------------ ASR lists, glossary file
def test_filter_lists_follow_the_profile():
    s = Settings()
    plain = filter_from_settings(s)  # benches: the Vietnamese lists, as always
    assert plain.blacklist == load_blacklist() and plain.junk_tokens == JUNK_TOKENS
    assert filter_from_settings(s, pair_profile("vi", "en")) == plain
    en = filter_from_settings(s, pair_profile("en", "en"))
    # (feat/pair-en-vi: English now has its own ghost list, hallucinations_en.txt; still no junk list)
    phrases, rules = parse_blacklist(pair_profile("en", "en").hallucinations)
    assert phrases and rules and (en.blacklist, en.short_rules) == (phrases, rules) and en.junk_tokens == ()
    assert not set(en.blacklist) & set(plain.blacklist)  # nothing Vietnamese on an English source
    assert filter_from_settings(Settings(asr_filter=False), pair_profile("vi", "en")) is None


def test_set_language_updates_a_model_in_place():
    rec = WhisperASR("small", language="vi", segment_filter=SegmentFilter())
    f = SegmentFilter(blacklist=(), junk_tokens=())
    rec.set_language("en", f)
    assert rec.language == "en" and rec.segment_filter is f


def test_glossary_file_comes_from_the_profile(tmp_path):
    user = tmp_path / "mine.tsv"
    user.write_text("Trường Đại học Thử Nghiệm\tTest University\n", encoding="utf-8")
    default, _ = Glossary.load("vi", "en")
    assert len(default) > 0
    assert len(Glossary.load("vi", "en", shipped=pair_profile("vi", "en").glossary)[0]) == len(default)
    only_user, _ = Glossary.load("vi", "en", user, shipped=None)
    assert [e.target for e in only_user.entries] == ["Test University"]


# ------------------------------------------------------------------ orchestrator
def test_vi_en_session_gets_no_pair_warning_and_logs_the_pair(harness, tmp_path):
    p = tmp_path / "lat.csv"
    h = harness(settings=Settings(latency_log=str(p)))
    h.start()
    h.say(utterance(15))
    ev = h.log.wait_for(lambda e: e.kind == RESULT)
    assert ev.message.startswith("[1] VI: ") and " | EN: " in ev.message
    assert (ev.data["source_lang"], ev.data["target_lang"]) == ("vi", "en")
    assert h.orch.profile.key == "vi-en" and h.log.of(WARNING) == []
    h.orch.stop()
    h.log.wait_state(STOPPED)
    with open(p, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    i = rows[0].index("pair")  # the name-check columns follow (feat/en-asr-hotwords, plan §16)
    assert rows[0][i:i + 2] == ["pair", "asr_hint"] and rows[1][i:i + 2] == ["vi-en", "off"]  # vi->en: never a hint
    assert rows[1][rows[0].index("asr_verify")] == ""


def test_not_ready_pair_runs_with_a_warning(harness):
    h = harness(settings=Settings(source_lang="en"))  # en->en: only reachable from code or a bench
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT)
    warn = [e for e in h.log.of(WARNING) if e.data.get("pair_not_ready")]
    assert len(warn) == 1 and "en→en is not ready" in warn[0].message


def test_unknown_language_fails_the_start(harness):
    h = harness(settings=Settings(target_lang="xx"))
    h.orch.start(None, "BlackHole")
    err = h.log.wait_for(lambda e: e.kind == ERROR)
    assert "Unknown language 'xx'" in err.message


def test_default_phowhisper_on_a_non_vietnamese_source_switches_with_a_warning(harness, tmp_path):
    p = tmp_path / "lat.csv"
    mgr = ModelManager(FakeModelFactory(), is_downloaded=lambda n: True)
    h = harness(settings=Settings(source_lang="en", latency_log=str(p)), model_manager=mgr)
    assert h.orch.selected_model == "phowhisper-small"  # the default, a leftover for an English source
    h.start()
    h.say(utterance(15))
    ev = h.log.wait_for(lambda e: e.kind == RESULT)
    assert ev.data["source_text"] == "text from small.en"  # the en row's model since stop 2
    warn = h.log.wait_for(lambda e: e.kind == WARNING and e.data.get("model_language_fallback"))
    assert "'phowhisper-small' cannot recognise 'en'" in warn.message and "'small.en'" in warn.message
    assert (warn.data["model"], warn.data["fallback"]) == ("phowhisper-small", "small.en")
    assert h.orch.selected_model == "phowhisper-small"  # the selection itself is not changed
    h.orch.stop()
    h.log.wait_state(STOPPED)
    with open(p, newline="", encoding="utf-8") as f:
        row = next(csv.DictReader(f))
    assert row["asr_model"] == "small.en"  # the model that really ran


def test_explicit_incompatible_model_selection_is_refused(harness):
    mgr = ModelManager(FakeModelFactory(), is_downloaded=lambda n: True)
    h = harness(settings=Settings(source_lang="en", model_size="small"), model_manager=mgr)
    assert h.orch.select_model("phowhisper-small") is False
    err = h.log.wait_for(lambda e: e.kind == ERROR)
    assert "cannot recognise 'en'" in err.message and err.data["model"] == "phowhisper-small"
    assert h.orch.selected_model == "small"


def test_cached_model_gets_the_language_of_each_session(harness):
    calls = []

    class LangRec(FakeASR):
        def set_language(self, language, segment_filter):
            calls.append((language, segment_filter.blacklist if segment_filter else None))

    mgr = ModelManager(lambda name: LangRec(default=f"text from {name}"), is_downloaded=lambda n: True)
    h = harness(settings=Settings(model_size="small"), model_manager=mgr)
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT)
    h.orch.stop()
    h.log.wait_state(STOPPED)
    h.orch.settings.source_lang = "en"  # the pair changes between sessions; "small" stays cached
    n = len(h.log.events)
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT and h.log.events.index(e) >= n)
    assert [c[0] for c in calls] == ["vi", "en"]
    # (feat/pair-en-vi: the English session gets hallucinations_en.txt, no longer an empty list)
    assert calls[0][1] == load_blacklist() and calls[1][1] == load_blacklist(pair_profile("en", "en").hallucinations)


def test_vi_en_keeps_the_users_translator_and_no_glossary(harness):
    """Precedence: a user choice is never overridden by the pair (--translator nllb-600m --no-glossary)."""
    from test_orchestrator import Backends

    made = []

    class Nllb(FakeTranslator):
        def translate(self, text):
            return f"NLLB<{text}>"

    def mt_model(name, source, target):
        made.append((name, source, target))
        return Nllb()

    b = Backends()
    s = Settings(translator="nllb-600m", glossary=False)
    h = harness(settings=s, mt={**b.kwargs(), "mt_model_factory": mt_model})
    before = dataclasses.asdict(s)
    h.start()
    h.say(utterance(15))
    ev = h.log.wait_for(lambda e: e.kind == RESULT)
    assert ev.data["text"] == "NLLB<Xin chào, bạn khỏe không?>"
    assert made == [("nllb-600m", "vi", "en")] and b.prepare_calls == 0  # no Argos package prepared
    assert h.orch._mt is None  # no glossary wrapper
    assert dataclasses.asdict(s) == before  # the profile is never written into Settings


def test_vi_en_keeps_other_user_choices(harness):
    mgr = ModelManager(FakeModelFactory(), is_downloaded=lambda n: True)
    s = Settings(model_size="medium", restore="off", ns_mode="logmmse", asr_threads=6)
    h = harness(settings=s, model_manager=mgr)
    before = dataclasses.asdict(s)  # after the harness's own test tweaks (silence_ms, watchdog)
    h.start()
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["source_text"] == "text from medium"
    assert h.orch._restore is None and dataclasses.asdict(s) == before


def test_vi_en_prepares_the_same_argos_package(harness):
    from test_orchestrator import Backends

    seen = []

    class Recording(Backends):
        def prepare(self, cache_dir, url, on_download=None, source="vi", target="en"):
            seen.append((cache_dir, url, source, target))
            return super().prepare(cache_dir, url, on_download, source, target)

    b = Recording()
    h = harness(mt=b.kwargs())
    h.start()
    h.say(utterance(15))
    h.log.wait_for(lambda e: e.kind == RESULT)
    assert seen == [("~/.cache/audio-translator/argos", VI_EN_URL, "vi", "en")]


def test_pivot_route_runs_both_packages_and_follows_the_pair(harness, french):
    prepared = []

    class Leg:
        def __init__(self, path):
            self.path = path

        def translate(self, text):
            return f"{self.path}<{text}>"

    def prepare(cache_dir, url, on_download=None, source="vi", target="en"):
        prepared.append((source, target))
        return Path(urlparse(url).path).stem

    google = FakeTranslator()
    h = harness(mt=dict(package_preparer=prepare, offline_translator_factory=Leg,
                        google_translator_factory=lambda s, t: google), tts=FakeTTS())
    h.start()
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"] == "translate-vi_en-1_9<Xin chào, bạn khỏe không?>"
    h.orch.stop()
    h.log.wait_state(STOPPED)
    assert prepared == [("vi", "en")]

    h.orch.settings.target_lang = "fr"  # the pair changes: the route has two packages now
    h.orch._synth = FrenchTTS()
    for _ in range(2):  # the second session reuses the loaded route
        n = len(h.log.events)
        h.start()
        h.say(utterance(15))
        ev = h.log.wait_for(lambda e: e.kind == RESULT and h.log.events.index(e) >= n)
        assert ev.data["text"] == "translate-en_fr-1_9<translate-vi_en-1_9<Xin chào, bạn khỏe không?>>"
        assert ev.message.startswith("[1] VI: ") and " | FR: " in ev.message
        h.orch.stop()
        h.log.wait_state(STOPPED, after=n)
    assert prepared == [("vi", "en"), ("en", "fr")]  # the loaded vi->en leg is shared by both routes
    assert google.calls == []


def test_offline_without_an_argos_route_uses_google_with_a_warning(harness, french):
    from test_orchestrator import Backends

    b = Backends()
    h = harness(settings=Settings(source_lang="fr", target_lang="en"), mt=b.kwargs())
    h.start()
    h.say(utterance(15))
    assert h.log.wait_for(lambda e: e.kind == RESULT).data["text"].startswith("G<")
    assert b.prepare_calls == 0
    assert any("no Argos package for fr→en" in e.message for e in h.log.of(WARNING))


def test_voice_follows_the_pair_unless_the_settings_voice_fits(french):
    from audio_translator.orchestrator import Orchestrator

    orch = Orchestrator(Settings(), asr=FakeASR(), translator=FakeTranslator())
    orch._components(pair_profile("vi", "en"))
    assert orch._synth.voice == "en-US-AriaNeural"
    orch._components(pair_profile("vi", "fr"))
    assert orch._synth.voice == "fr-FR-DeniseNeural"
    gb = Orchestrator(Settings(tts_voice="en-GB-SoniaNeural"), asr=FakeASR(), translator=FakeTranslator())
    gb._components(pair_profile("vi", "en"))
    assert gb._synth.voice == "en-GB-SoniaNeural"  # a voice that speaks the target is kept


# ------------------------------------------------------------------ latency log
def test_pair_column_is_last_and_older_logs_still_read(tmp_path):
    n = len(VERIFY_FIELDS)  # asr_hint and the name-check columns: feat/en-asr-hotwords
    assert COLUMNS[-n - 2:-n] == ["pair", "asr_hint"] and COLUMNS.count("pair") == 1
    old = tmp_path / "old.csv"
    with open(old, "w", newline="", encoding="utf-8") as f:  # a log written before the column existed
        w = csv.writer(f)
        w.writerow(COLUMNS[:-2 - n])
        w.writerow(["2026-12-01T10:00:00.000", 1, 1, "played"] + [""] * (len(COLUMNS) - 6))
    log = LatencyLog(old)  # appended by the new code: the old header stays
    log.write(session_id=2, segment_id=1, status="played", timestamps={"speech_end": 1.0, "first_audio_out": 3.0},
              session={"pair": "vi-en"})
    log.close()
    lr = _load_eval("latency_report")
    rows = lr.load([old])
    assert [r["session_id"] for r in rows] == ["1", "2"] and rows[0].get("pair") is None
    assert lr.main([str(old)]) == 0


# ------------------------------------------------------------------ CLI
def test_cli_defaults_to_vi_en_and_the_pair_model():
    a = cli.parse_args([])
    assert (a.source, a.target, a.model) == ("vi", "en", "phowhisper-small")
    assert cli.parse_args(["--model", "small"]).model == "small"  # a compatible user choice is kept


def test_cli_refuses_a_pair_that_is_not_ready(capsys, french):
    # (en->vi is ready since stop 2: the not-ready pair is now vi->fr)
    with pytest.raises(SystemExit):
        cli.parse_args(["--source", "vi", "--target", "fr"])
    assert "vi->fr is not a ready language pair" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.parse_args(["--source", "en"])  # en->en
    assert "same language" in capsys.readouterr().err


def test_cli_explicit_incompatible_model_is_an_error(monkeypatch, capsys):
    assert cli.parse_args(["--source", "en", "--target", "vi"]).model == "small.en"  # default: the pair's model
    assert cli.parse_args(["--source", "en", "--target", "vi", "--model", "medium"]).model == "medium"
    with pytest.raises(SystemExit):
        cli.parse_args(["--source", "en", "--target", "vi", "--model", "phowhisper-small"])
    assert "--model phowhisper-small cannot recognise 'en'" in capsys.readouterr().err


def test_cli_list_pairs(capsys, french):
    assert cli.main(["--list-pairs"]) == 0
    out = capsys.readouterr().out
    assert "vi -> en  Vietnamese -> English  ready" in out
    assert "vi -> fr  Vietnamese -> French  not ready" in out and "Chinese, Japanese and Korean" in out


def test_cli_passes_the_pair_and_keeps_the_users_choices():
    from test_frontends import FakeOrch

    made = []

    def factory(settings, on_event):
        o = FakeOrch(settings, on_event)
        o.start = lambda inp=None, out=None: (on_event(Event("status", "Stopped", data={"state": STOPPED})), True)[1]
        made.append(o)
        return o

    assert cli.main(["--translator", "nllb-600m", "--no-glossary"], orchestrator_factory=factory) == 0
    s = made[0].settings
    assert (s.source_lang, s.target_lang, s.model_size) == ("vi", "en", "phowhisper-small")
    assert s.translator == "nllb-600m" and s.glossary is False


def test_cli_result_labels_follow_the_event():
    ev = Event(RESULT, "", 1, 3, data={"source_text": "Bonjour", "text": "Hello", "latency": 1.0,
                                       "source_lang": "fr", "target_lang": "en"})
    out = cli.format_event(ev)
    assert "FR: Bonjour" in out and "EN: Hello" in out
    assert "VI: Xin chào" in cli.format_event(Event(RESULT, "", 1, 1, data={"source_text": "Xin chào", "text": "Hi"}))


# ------------------------------------------------------------------ GUI
@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _window(orch=None):
    from audio_translator.gui import MainWindow
    from test_frontends import FakeOrch

    orch = orch or FakeOrch(Settings())
    return MainWindow(orch, input_devices=["Mic A"], output_devices=["BlackHole 2ch"]), orch


def test_pair_dropdown_lists_only_ready_pairs(qapp, french, monkeypatch):
    monkeypatch.setitem(PAIRS, ("en", "en"), Pair("en", "en", ready=True))
    w, _ = _window()
    # the channel column (was the pair dropdown): one channel per ready pair, short names
    assert [w.channels.title(i) for i in range(w.channels.count())] == [
        "Việt → Anh", "Anh → Việt", "Việt → Trung", "Việt → Nhật", "Việt → Hàn"]  # the fixture's vi->fr is not ready
    assert w.channels.pairs == [("vi", "en"), ("en", "vi"), ("vi", "zh"), ("vi", "ja"), ("vi", "ko")]
    tip = w.channels.button(0).toolTip()
    assert "Tiếng Việt" in tip and "dừng" in tip
    w.shutdown()


def test_pair_dropdown_writes_the_pair_and_is_locked_while_starting_or_stopping(qapp, french):
    # (feat/pair-en-vi: the pair can now change while running, test_pair_en_vi.py; it stays locked
    # while a session starts or stops)
    from audio_translator.models import RUNNING, STARTING, STATUS, STOPPING

    french(ready=True)
    w, orch = _window()
    assert w.channels.count() == 6 and w.selected_pair() == ("vi", "en")
    w.channels.button(2).click()  # Việt → Pháp
    assert (orch.settings.source_lang, orch.settings.target_lang) == ("vi", "fr")
    w.button.click()
    w.on_event(Event(STATUS, "Starting", data={"state": STARTING}))
    assert not w.channels.isEnabled()
    w.on_event(Event(STATUS, "Listening", data={"state": RUNNING}))
    assert w.channels.isEnabled()
    w.on_event(Event(STATUS, "Stopping", data={"state": STOPPING}))
    assert not w.channels.isEnabled()
    w.channels.button(0).click()  # locked: ignored
    assert w.selected_pair() == ("vi", "fr")
    w.on_event(Event(STATUS, "Stopped", data={"state": STOPPED}))
    assert w.channels.isEnabled()
    w.shutdown()


def test_model_language_fallback_is_shown_in_the_banner(qapp):
    w, _ = _window()
    w.on_event(Event(WARNING, "Model 'phowhisper-small' cannot recognise 'en' …", data={
        "model_language_fallback": True, "model": "phowhisper-small", "fallback": "small", "source_lang": "en"}))
    assert w.error_label.text() == "Model 'phowhisper-small' không nhận dạng được Tiếng Anh, phiên này dùng 'small'"
    w.shutdown()
