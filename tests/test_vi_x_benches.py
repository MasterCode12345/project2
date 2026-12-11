"""The bench scripts of the vi->fr/zh/ja/ko pairs (plan-pairs-vi-x.md): selection, counting, comparison."""

import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))

import glossary_bench as gb  # noqa: E402
import pair_latency_bench as plb  # noqa: E402
import tts_pairs_bench as tpb  # noqa: E402

from audio_translator.glossary import Glossary  # noqa: E402
from audio_translator.languages import LANGUAGES  # noqa: E402

TARGETS = ("fr", "zh", "ja", "ko")


@pytest.mark.parametrize("target", TARGETS)
def test_term_sentences_expect_the_pairs_own_names(target):
    gl, problems = Glossary.load("vi", target)
    assert not problems
    rows = gb.load_vi_x_set(gl)
    english = {x for r in gb.load_vi_x_set(Glossary.load("vi", "en")[0]) for x in r["expect"]}
    with_term = [r for r in rows if r["expect"]]
    assert len(with_term) >= 60
    assert all(not r["expect"] for r in rows if r["category"] == "generic")
    assert all(r["expect"] for r in rows if r["category"] == "term")  # the 40 added sentences
    names = {x for r in rows for x in r["expect"]}
    assert len(names) == len(english) == 5  # every name of the list is measured: 3 schools, 2 people


@pytest.mark.parametrize("text,bad", [
    ("我在ZQX1学习", True), ("我在ＺＱＸ１学习", True), ("我在[1学习", True), ("我在X1学习", True), ("<unk>学习", True),
    ("我在河内学习。", False), ("2026年12月", False), ("Il est chez quelqu'un, quiz quotidien.", False), (None, False)])
def test_leaks_of_new_targets(text, bad):
    assert gb.leaked(text, True) is bad


def test_leak_rule_of_the_two_old_pairs_is_the_old_one():
    assert gb.leaked("at ZQX1.", False) and not gb.leaked("<unk>", False)


def test_rounds_start_one_session_later_and_use_the_pairs_defaults():
    pairs = [plb.parse_pair(x) for x in ("vi-en", "en-vi", "vi-fr")]
    assert pairs == [(("vi", "en"), "pair"), (("en", "vi"), "pair"), (("vi", "fr"), "pair")]
    assert plb.plan_pairs(pairs, 0) == pairs == plb.plan_pairs(pairs, 3)
    assert [p for p, _ in plb.plan_pairs(pairs, 1)] == [("en", "vi"), ("vi", "fr"), ("vi", "en")]
    assert set(plb.TTS_CONFIGS["pair"].values()) == {None}


def test_a_pair_with_another_translator_or_engine_leaves_nothing_behind():
    from audio_translator.config import Settings

    s = Settings()
    assert plb.parse_pair("vi-zh:offline+edge") == (("vi", "zh"), "offline+edge")
    plb.apply_pair(s, "offline+edge")
    assert (s.translator, s.tts_engine) == ("offline", "edge")
    plb.apply_pair(s, "macos")
    assert (s.translator, s.tts_engine) == (None, "macos")
    plb.apply_pair(s, "pair")  # the next session: the pair decides again
    assert (s.translator, s.tts_engine, s.tts_policy, s.tts_call_timeout_s, s.tts_fallback) == (None,) * 5
    for bad in ("vi-zh:argos", "vi", "vi-zh:offline+x"):
        with pytest.raises(SystemExit):
            plb.parse_pair(bad)


def test_sentences_of_earlier_benches_are_recognised(tmp_path):
    for name, column, text in (("pair_latency_a/latency.csv", "text_en", "Bonjour."), ("tts_x.csv", "text", "你好。"),
                               ("pair_latency_now/latency.csv", "text_en", "new"), ("mt_x.csv", "text", "never spoken")):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(f"pair,{column}\nvi-fr,{text}\nvi-fr,\n", encoding="utf-8")
    assert plb.sentences_sent(tmp_path, tmp_path / "pair_latency_now/latency.csv") == {"Bonjour.", "你好。"}


def test_ratio_to_vi_en():
    s = {"vi-en": {"processing_ms": {"p50": 3000}}, "vi-fr": {"processing_ms": {"p50": 3600}}, "vi-ko": {"processing_ms": {}}}
    assert plb.against_vi_en(s) == {"vi-en": 1.0, "vi-fr": 1.2}
    assert plb.against_vi_en({"vi-fr": s["vi-fr"]}) == {}


def test_shortest_and_longest_sentences_by_the_targets_own_units():
    rows = [{"target": "zh", "kind": "sentence", "id": str(i), "text": "字" * i} for i in (5, 1, 9, 3)]
    rows += [{"target": "zh", "kind": "term", "id": "t", "text": "字"}, {"target": "ja", "kind": "sentence", "id": "j", "text": "字"}]
    got = tpb.pick(rows, "zh", 2)
    assert [r["id"] for r in got["short"]] == ["1", "3"] and [r["id"] for r in got["long"]] == ["5", "9"]


def test_edge_bench_never_sends_a_sentence_twice(tmp_path, monkeypatch):
    texts = tmp_path / "t.tsv"
    with open(texts, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["target", "kind", "id", "text"])
        w.writerows([[t, "sentence", str(i), f"{t} {i}"] for t in ("fr", "en") for i in range(5)])
    said = []

    def fake(synth, text, policy):
        said.append(text)
        if text == "fr 1":
            raise tpb.TTSFailed([tpb_attempt("timeout")])
        return (None, 24000), [tpb_attempt("ok")]

    def tpb_attempt(outcome):
        from types import SimpleNamespace
        return SimpleNamespace(outcome=outcome)

    class Boom(Exception):
        def __init__(self, attempts):
            self.attempts = attempts

    monkeypatch.setattr(tpb, "TTSFailed", Boom)
    monkeypatch.setattr(tpb, "synthesize_with_policy", fake)
    monkeypatch.setattr(tpb, "format_attempts", lambda a: "x")
    monkeypatch.setattr(tpb, "EdgeTTS", lambda voice: voice)
    argv = ["edge", "--texts", str(texts), "--out", str(tmp_path / "o.csv"), "--targets", "fr,en", "--gap-s", "0"]
    tpb.main([*argv, "--sentences", "3"])
    tpb.main([*argv, "--sentences", "2"])
    assert sorted(said) == sorted(f"{t} {i}" for t in ("fr", "en") for i in range(5))
    rows = list(csv.DictReader(open(tmp_path / "o.csv", encoding="utf-8")))
    assert [r["outcome"] for r in rows if r["id"] == "1" and r["target"] == "fr"] == ["timeout"]
    assert {r["voice"] for r in rows} == {LANGUAGES["fr"].edge_voice, LANGUAGES["en"].edge_voice}


def test_compare_finds_the_better_backend_and_counts_bad_outputs():
    pytest.importorskip("sacrebleu")
    import mt_compare as mc
    from sacrebleu.metrics import CHRF

    refs = [f"今天是第{i}天我们去河内开会讨论项目" for i in range(30)]
    hyps = {"good": refs, "bad": ["台灣" if i % 3 else "hello <unk>" for i in range(30)]}
    rows = [{"backend": b, "id": str(i), "reference": refs[i], "hypothesis": h[i]} for b, h in hyps.items() for i in range(30)]
    got = {r["backend"]: r for r in mc.compare("zh", rows, 100)}
    assert got["good"]["same_as_best"] == "yes" and got["bad"]["same_as_best"] == "no"
    assert float(got["good"]["chrf"]) == 100
    assert float(got["bad"]["chrf"]) == pytest.approx(CHRF().corpus_score(hyps["bad"], [refs]).score, abs=0.01)
    assert (got["bad"]["unk"], got["bad"]["latin"], got["bad"]["trad"]) == (10, 10, 20)
    assert got["good"]["trad"] == 0


def test_compare_calls_equal_backends_equal():
    pytest.importorskip("sacrebleu")
    import mt_compare as mc

    refs = [f"une phrase numéro {i} à comparer" for i in range(20)]
    rows = [{"backend": b, "id": str(i), "reference": r, "hypothesis": r} for b in "ab" for i, r in enumerate(refs)]
    assert {r["same_as_best"] for r in mc.compare("fr", rows, 50)} == {"yes"}


def test_replay_tells_the_kept_attempt_from_the_final_temperature(monkeypatch, tmp_path, capsys):
    """All attempts failed: faster-whisper reports the last temperature but may keep the beam's text."""
    import types
    from types import SimpleNamespace

    import numpy as np
    import session_replay as sr

    from audio_translator.asr import WhisperASR

    results = [SimpleNamespace(sequences_ids=[[1, 2]], scores=[-0.5]), SimpleNamespace(sequences_ids=[[3]], scores=[-2.0])]

    class Raw:
        def generate(self, *a, **kw):
            return [results[1 if kw.get("sampling_temperature") else 0]]

    class FakeWhisper:
        def generate_with_fallback(self, encoder_output, prompt, tokenizer, options):
            self.model.generate(beam_size=5)
            self.model.generate(sampling_temperature=0.2)
            return results[0], -0.4, 0.2, 1.0

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisper))
    model, raw = FakeWhisper(), Raw()
    model.model = raw
    tok = SimpleNamespace(decode=lambda ids: f"ids {ids}")
    monkeypatch.setattr(WhisperASR, "transcribe_segments",
                        lambda self, audio, rate, prompting=None: model.generate_with_fallback(None, [], tok, None))
    plain = WhisperASR.transcribe_segments
    probe = sr.DecodeProbe()
    probe.install()
    try:
        probe.clip = "a.wav"
        out = WhisperASR("small.en", language="en").transcribe_segments(np.zeros(160, dtype=np.int16), 16000)
    finally:
        probe.uninstall()
    assert out[0] is results[0] and model.model is raw and WhisperASR.transcribe_segments is plain
    (row,) = probe.rows
    assert (row["n_attempts"], row["final_temperature"], row["kept_temperature"]) == (2, "0.2", "0.0")
    assert row["attempts"] == "0.0:2:-0.333 0.2:1:-1.000" and row["samples"] == 160

    for name, end in (("main", "."), ("branch", ",")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "asr.tsv").write_text(f"a.wav\t1\tplayed\trugby{end}\tx\nb.wav\t1\tplayed\tsame\tx\n", encoding="utf-8")
        probe.write(tmp_path / name / "decode_asr.tsv")
    sr.main(["decodes", str(tmp_path / "main"), str(tmp_path / "branch")])
    told = capsys.readouterr().out
    assert "1 with a different text ['a.wav']" in told and "0 where the recogniser got different audio" in told
    assert told.count("final T 0.2 kept T 0.0") == 2
