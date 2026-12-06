"""Benches of the name hints (plan-en-asr-hotwords.md §4) with fake recognizers: asr_bench --hint-modes,
names_bench on recordings, short_phrase_bench --hint-modes. No model, no microphone."""

from __future__ import annotations

import csv
import importlib.util
import sys
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "eval" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ab = _load("asr_bench")
nb = _load("names_bench")


class HintRec:
    """A recognizer that takes hints; ``said(hinted, audio)`` decides the text."""

    def __init__(self, said):
        self.said, self.prompting, self.calls = said, None, []

    def set_hints(self, hotwords=None, initial_prompt=None, token_cap=None):
        self.prompting = (hotwords, initial_prompt, token_cap)

    def count_tokens(self, text):
        return len((text or "").split())

    def transcribe(self, audio, rate):
        hinted = bool(self.prompting and (self.prompting[0] or self.prompting[1]))
        self.calls.append(self.prompting)
        return self.said(hinted, audio)


# ------------------------------------------------------------------ asr_bench helpers
def test_hint_words_insertions_and_echoes():
    gl = ab.hint_glossary("en")
    words = ab.hint_words(gl.terms())
    assert {"tran", "trung", "nghia", "hai", "anh", "hust", "soict", "hanoi", "vietnam"} == set(words)
    assert "university" not in words and "technology" not in words
    assert ab.inserted("He went to HUST with Tran.", "He went to the house with Dan.", gl, words) == (1, 2)
    assert ab.inserted("Hanoi is big.", "Hanoi is big.", gl, words) == (0, 0)  # in the reference: not inserted
    assert ab.inserted("The University of Science", "the university of science", gl, words) == (0, 0)
    assert ab.is_echo("Tran Trung Nghia.", gl, words) and ab.is_echo("SoICT", gl, words)
    assert not ab.is_echo("Thank you.", gl, words) and not ab.is_echo("", gl, words)


def test_apply_hint_sets_what_a_session_sets():
    from audio_translator.asr import HINT_TOKEN_CAP

    rec = HintRec(lambda h, a: "")
    terms = ab.hint_glossary("en").terms()
    assert ab.apply_hint(rec, "hotwords", terms).startswith("Hanoi University of Science and Technology, ")
    assert rec.prompting[1:] == (None, HINT_TOKEN_CAP)
    text = ab.apply_hint(rec, "prompt_nocap", terms)
    assert rec.prompting == (None, text, None) and text.startswith("A talk by Tran Hai Anh")
    assert ab.apply_hint(rec, "off", terms) is None and rec.prompting == (None, None, None)
    with pytest.raises(ValueError):
        ab.apply_hint(rec, "loud", terms)


def test_asr_bench_smoke_with_hint_modes(tmp_path):
    out = tmp_path / "hints.csv"
    assert ab.main(["--smoke", "--hint-modes", "off,hotwords,hotwords_nocap", "--language", "en", "--vads", "webrtc",
                    "--snrs", "clean", "--out", str(out)]) == 0
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    assert [r["hint"] for r in rows if r["model"] == "toy-a"] == ["off", "hotwords", "hotwords_nocap"]
    assert [r["cap_same"] for r in rows if r["model"] == "toy-a"] == ["", "", "3/3"]
    assert all(r["hint_insertions"] == "0" and r["hint_echoes"] == "0" and r["prompt"] == "off" for r in rows)
    assert ab.main(["--smoke", "--hint-modes", "loud", "--out", str(out)]) == 2


def test_asr_bench_without_hints_keeps_its_rows(tmp_path):
    out = tmp_path / "plain.csv"
    assert ab.main(["--smoke", "--vads", "webrtc", "--snrs", "clean", "--prompt-modes", "off", "--out", str(out)]) == 0
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    assert rows and all(r["hint"] == "" and r["cap_same"] == "" for r in rows)


# ------------------------------------------------------------------ names_bench
def _clip(clip, sentence, text, names, level):
    return {"clip": clip, "sentence": sentence, "text": text, "names": names,
            "audio": np.concatenate([np.zeros(8000), np.full(16000, level), np.zeros(8000)]).astype(np.int16)}


CLIPS = [_clip("n07-1", "n07", "I study at HUST.", ["HUST"], 1000),
         _clip("n17-1", "n17", "I live in Hanoi with my family.", ["Hanoi"], 2000),
         _clip("t01-1", "t01", "Who will host the meeting tomorrow?", [], 3000)]


def _said(hinted, audio):
    level = int(np.abs(audio).max())
    if level < 1500:  # n07 (also with noise of the 10 dB condition, which stays well below)
        return "I study at HUST." if hinted else "I study at host."
    if level < 2500:
        return "I live in Ha Noi with my family."
    return "Who will HUST the meeting tomorrow?" if hinted else "Who will host the meeting tomorrow?"


def _run_names(hints=("off", "hotwords", "hotwords_nocap"), snrs=(None,), translate="auto"):
    rows, clips_out = [], []
    rec = HintRec(_said)
    gl = ab.hint_glossary("en", "vi")
    tr = (lambda t: t.replace("HUST", "Đại học Bách khoa Hà Nội")) if translate == "auto" else translate
    nb.run(CLIPS, rec, lambda: None, lambda audio, vad: [(0, audio.size, audio)], [np.zeros(16000)],
           list(snrs), hints, gl, tr, model="fake", seed=0, emit=rows.append,
           emit_clip=lambda h, r: clips_out.append(r), wnorm=ab.whisper_normalizer("en"))
    return rows, clips_out, rec


def test_names_bench_counts_found_false_and_vietnamese_names():
    rows, clips_out, rec = _run_names()
    by = {r["hint"]: r for r in rows}
    assert by["off"]["names_expected"] == 1 and by["off"]["names_found"] == 0 and by["off"]["false_names"] == 0
    assert by["hotwords"]["names_found"] == 1 and by["hotwords"]["found_rate"] == "1.000"
    assert by["hotwords"]["false_names"] == 1 and by["hotwords"]["false_names_traps"] == 1  # "host" -> HUST
    assert by["off"]["vi_right"] == 0 and by["hotwords"]["vi_right"] == 1
    assert by["off"]["ha_noi_split"] == 1 and by["off"]["hanoi_vi"] == "0/1"
    assert by["hotwords_nocap"]["cap_same"] == "3/3" and by["hotwords"]["cap_same"] == ""
    assert [c["clip"] for c in clips_out[:3]] == ["n07-1", "n17-1", "t01-1"]
    assert clips_out[3]["found"] == "Đại học Bách khoa Hà Nội" and clips_out[5]["false"] == "Đại học Bách khoa Hà Nội"
    assert rec.calls[0] == (None, None, None) and rec.calls[3][2] == 224 and rec.calls[6][2] is None


def test_names_bench_without_translation_and_with_noise():
    rows, _, _ = _run_names(hints=("off",), snrs=(None, 10.0), translate=None)
    assert [r["condition"] for r in rows] == ["clean", "10"]
    assert rows[0]["vi_right"] == "" and rows[0]["hanoi_vi"] == ""


def test_speech_span_and_snr_over_the_spoken_part():
    rng = np.random.default_rng(0)
    pcm = np.concatenate([np.zeros(16000), (3000 * rng.standard_normal(32000)), np.zeros(16000)]).astype(np.int16)
    a, b = nb.speech_span(pcm)
    assert abs(a - 16000) <= 480 and abs(b - 48000) <= 480
    noise = rng.standard_normal(200000) * 1000
    mixed = nb.condition_audio(pcm, 10.0, noise, np.random.default_rng(1))
    clean = nb.condition_audio(pcm, None, noise, np.random.default_rng(1))
    n = mixed.astype(float) - clean.astype(float)
    head = clean.size - pcm.size - int(nb.db.TAIL_S * nb.db.RATE)  # where the recording starts in the clip
    span = slice(head + a, head + b)
    snr = 20 * np.log10(nb.db.rms(clean[span].astype(float)) / nb.db.rms(n[span]))
    assert abs(snr - 10.0) < 0.5


def test_names_bench_refuses_a_clips_dir_inside_the_repo(tmp_path):
    with pytest.raises(SystemExit, match="inside the repo"):
        nb.main(["--clips-dir", str(ROOT / "results"), "--snrs", "clean", "--out", str(tmp_path / "x.csv")])
    assert nb.main(["--clips-dir", str(tmp_path / "none"), "--snrs", "clean", "--out", str(tmp_path / "x.csv")]) == 2
    assert nb.main(["--hint-modes", "loud", "--out", str(tmp_path / "x.csv")]) == 2


def test_load_clips_reads_the_recorders_manifest(tmp_path):
    rn = sys.modules["record_names"]
    out = tmp_path / "names_en"
    out.mkdir()
    rows = {}
    for item in rn.clip_plan()[:2]:
        rn.write_wav(out / f"{item['clip']}.wav", np.full(16000, 100, np.int16))
        rows[item["clip"]] = {**item, "names": ";".join(item["names"]), "device": "Fake", "recorded_at": "t",
                              "seconds": "1.0", "peak_dbfs": "-50", "rms_dbfs": "-50"}
    rn.write_manifest(out, rows)
    clips = nb.load_clips(out)
    assert [c["clip"] for c in clips] == ["n01-1", "n02-1"] and clips[0]["names"] == ["Tran Trung Nghia"]
    assert clips[0]["audio"].size == 16000


# ------------------------------------------------------------------ short_phrase_bench
def test_short_phrase_bench_runs_once_per_hint(tmp_path):
    sp = _load("short_phrase_bench")
    seg = types.SimpleNamespace(text=" Thank you. ", no_speech_prob=0.01, avg_logprob=-0.2, compression_ratio=1.0)
    rec = HintRec(lambda h, a: "")
    rec.transcribe_segments = lambda audio, rate: [types.SimpleNamespace(**{**vars(seg), "text": " Thank you, Tran. "})] \
        if rec.prompting and rec.prompting[0] else [seg]
    cache = tmp_path / "cache"
    cache.mkdir()
    import wave

    with wave.open(str(cache / sp.cache_name("v1", "Thank you.")), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.full(8000, 5000, np.int16).tobytes())
    from audio_translator.asr import SegmentFilter

    filters = {"nolist": SegmentFilter(blacklist=(), junk_tokens=()), "list": SegmentFilter(junk_tokens=())}
    from conftest import energy_vad

    rows = []
    sp.run(rec, lambda: energy_vad, [], ["Thank you."], ["v1"], [None], cache, filters, 0, rows.append,
           hints=("off", "hotwords"), language="en")
    assert [r["hint"] for r in rows] == ["off", "hotwords"]
    assert rows[0]["hint_words"] == "" and rows[1]["hint_words"] == "tran"
    assert "hint hotwords:" in sp.summary(rows, ())
    plain = []
    sp.run(rec, lambda: energy_vad, [], ["Thank you."], ["v1"], [None], cache, filters, 0, plain.append)
    assert "hint" not in plain[0]  # without --hint-modes: the rows of before
