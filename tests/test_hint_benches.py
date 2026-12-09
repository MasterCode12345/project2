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
    assert by["hotwords"]["hint_words_traps"] == 1 and by["off"]["hint_words_traps"] == 0
    assert clips_out[5]["hint_words"] == "hust" and clips_out[3]["hint_words"] == ""  # n07 says HUST itself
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


# ------------------------------------------------------------------ two_pass_sim
def test_two_pass_sound_key_trigger_and_acceptance():
    tp = _load("two_pass_sim")
    gl = tp.design_glossary()  # §15's glossary: no alias (an alias would trigger next to its term)
    assert not any(e.alias for e in gl.entries) and len(gl) == len(ab.hint_glossary("en", "vi")) - 1
    assert tp.sound_key("Tran") == tp.sound_key("Chan") == "CVn" and tp.sound_key("HUST") == tp.sound_key("host")
    assert tp.phrase_key(["Tran", "Trung", "Nghia"]) == tp.phrase_key(["Chanchungia"])
    assert tp.tokens("S.O.I.C.T is part of HUST.") == ["SOICT", "is", "part", "of", "HUST"]

    def near(text):
        return [e.source for e, _span in tp.near_terms(text, gl)]

    assert near("My name is Chanchung Nia.") == ["Tran Trung Nghia"]
    assert near("SOICD has many laboratories") == ["SoICT"]
    assert near("I study at HUST.") == []  # already right: no second pass
    assert near("Can you check the train schedule for me?") == [] and near("Social media is popular.") == []
    t = tp.near_terms("I study at host.", gl)
    assert tp.accept("I study at host.", "I study at HUST.", t, gl)
    assert not tp.accept("I study at host.", "I study at the host.", t, gl)  # the term is not there
    assert not tp.accept("I study at host.", "I study at HUST with Tran Hai Anh.", t, gl)  # another new term
    assert not tp.accept("I study at host.", "HUST, Tran Hai Anh, Vietnam National University", t, gl)
    # A term pass 1 already holds is left out of the rest on both sides, not only in pass 2.
    p1 = "Vietnam National University and panels University of Science and Technology work on it"
    t = tp.near_terms(p1, gl)
    assert [e.source for e, _s in t] == ["Hanoi University of Science and Technology"]
    assert tp.accept(p1, "Vietnam National University and Hanoi University of Science and Technology "
                         "work on it", t, gl)
    t = tp.near_terms("Who will host the meeting tomorrow?", gl)
    assert t and not tp.accept("Who will host the meeting tomorrow?", "Who will host the meeting tomorrow?", t, gl)


def test_two_pass_sim_on_clip_and_segment_files(tmp_path):
    tp = _load("two_pass_sim")
    gl = tp.design_glossary()
    cols = nb.CLIP_COLUMNS
    for mode, text in (("off", "I study at host."), ("prompt", "I study at HUST.")):
        with open(tmp_path / f"results_{mode}.tsv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, delimiter="\t")
            w.writeheader()
            w.writerow({"condition": "clean", "hint": mode, "clip": "n07-1", "names": "HUST", "text": text,
                        "asr_ms": "1000"})
            w.writerow({"condition": "clean", "hint": mode, "clip": "t05-1", "names": "",
                        "text": "Can you check the train schedule for me?", "asr_ms": "800"})
    rows = tp.sim_recordings(tmp_path, "prompt", gl, ab.whisper_normalizer("en"),
                             {"n07-1": "I study at HUST.", "t05-1": "Can you check the train schedule for me?"})
    r = rows[0]
    assert (r["triggered"], r["accepted"], r["names_pass1"], r["names_two_pass"], r["extra_ms_total"]) == (
        1, 1, 0, 1, "1000")
    seg = tmp_path / "segs.tsv"
    with open(seg, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ab.SEG_COLUMNS, delimiter="\t")
        w.writeheader()
        for mode, text, noise in (("off", "He was the host of the show.", "you"),
                                  ("prompt", "He was the HUST of the show.", "Tran Hai Anh, HUST")):
            w.writerow({"snr_db": "10", "clip": "0", "kind": "speech", "asr_ms": "900", "text": text,
                        "ref": "he was the host of the show", "filter": "on", "hint": mode})
            w.writerow({"snr_db": "10", "clip": "0", "kind": "noise", "asr_ms": "500", "text": noise,
                        "ref": "", "filter": "on", "hint": mode})
    rows = tp.sim_fleurs(tp.read_segments([seg]), "prompt", gl, ab.whisper_normalizer("en"))
    r = rows[0]
    assert (r["triggered"], r["accepted"], r["wrong_accepted"], r["noise_triggered"]) == (1, 1, 1, 0)
    assert float(r["wer_two_pass"]) > float(r["wer_pass1"])


# ------------------------------------------------------------------ the name check (plan §16)
class VerifyRec(HintRec):
    """HintRec whose transcribe also takes a per-call prompt (pass 2); ``dropped`` = the filter's notes."""

    def __init__(self, said, dropped=None):
        super().__init__(said)
        self.dropped_for = dropped or (lambda hinted, audio: [])

    def transcribe(self, audio, rate, prompting=None):
        if prompting is None:
            return super().transcribe(audio, rate)
        self.calls.append(prompting)
        self.dropped = self.dropped_for(True, audio)
        return self.said(True, audio)


def _said_dropping(hinted, audio):
    return [] if hinted or int(np.abs(audio).max()) < 2500 else [("avg_logprob", "Who will host?")]


def test_names_bench_verify_rows_count_pass_2_and_the_filter():
    rec = VerifyRec(_said)
    base = rec.transcribe

    def transcribe(audio, rate, prompting=None):
        out = base(audio, rate, prompting)
        if prompting is None:
            rec.dropped = _said_dropping(False, audio)
        return out

    rec.transcribe = transcribe
    rows, clips_out = [], []
    gl = ab.hint_glossary("en", "vi")
    nb.run(CLIPS, rec, lambda: None, lambda audio, vad: [(0, audio.size, audio)], [np.zeros(16000)], [None],
           ("off", "verify", "verify_all"), gl, None, model="fake", seed=0, emit=rows.append,
           emit_clip=lambda h, r: clips_out.append(r), wnorm=ab.whisper_normalizer("en"))
    by = {r["hint"]: r for r in rows}
    assert by["off"]["names_found"] == 0 and "verify_triggered" not in by["off"]  # written empty
    v = by["verify"]
    assert (v["names_found"], v["verify_triggered"], v["verify_accepted"]) == (1, 2, 2)
    # the trap "Who will host …" is written "Who will HUST …" by pass 2: kept, a false name (what the fresh set checks)
    assert (v["verify_traps_triggered"], v["verify_traps_accepted"], v["false_names_traps"]) == (1, 1, 1)
    assert by["off"]["filter_clips"] == 1 and by["off"]["filter_empty"] == 0  # the trap's pass-1 note
    assert by["verify"]["filter_clips"] == 0  # the trap kept pass 2, which dropped nothing
    from audio_translator.asr import Prompting, fit_hint

    shipped_prompt = fit_hint(gl.terms(), "prompt", rec.count_tokens)[0]
    pass2 = [c.initial_prompt for c in rec.calls if isinstance(c, Prompting)]
    assert pass2 == ["A talk about HUST."] * 2 + [shipped_prompt] * 2  # verify: the near term; verify_all: all
    verify_clip = [c for c in clips_out if c["hint"] == "verify" and c["clip"] == "n07-1"][0]
    assert verify_clip["verify"] == "accepted: -; HUST<-host; other: I study at host."
    off_trap = [c for c in clips_out if c["hint"] == "off" and c["clip"] == "t01-1"][0]
    assert off_trap["dropped"] == "avg_logprob: Who will host?"
    line = nb.format_row(by["off"])  # a row without the name check's columns prints them empty
    assert "verify_triggered=  " in line and line.startswith("condition=clean  hint=off")


def test_verify_asr_sums_both_passes_and_keeps_pass_1_notes():
    class Timed:
        def __init__(self):
            self.last_call_s, self.last_decode, self.last_limiter_stats, self.dropped = None, None, None, []

        def transcribe(self, audio, rate, prompting=None):
            hinted = prompting is not None
            self.last_call_s = 0.5 if hinted else 1.0
            self.last_decode = [(self.last_call_s, 0.0, 3, 224)]
            self.last_limiter_stats = (0, "", 0, False)
            self.dropped = [] if hinted else [("no_speech", "uh")]
            return "I study at HUST." if hinted else "I study at host."

    from audio_translator.name_verify import NameVerifier

    v = ab.VerifyASR(Timed(), NameVerifier(ab.hint_glossary("en")))
    assert v.transcribe(np.zeros(16000, np.int16), 16000) == "I study at HUST."
    assert v.last_call_s == 1.5 and len(v.last_decode) == 2 and v.last_verify.ms == 500.0
    assert v.dropped1 == [("no_speech", "uh")] and v.results[0].outcome == "accepted"


def test_memo_and_probe_pass_the_call_prompt_through():
    from audio_translator.asr import Prompting

    calls = []

    class Rec:
        initial_prompt, prompting = None, Prompting()

        def transcribe_segments(self, audio, rate, prompting=None):
            calls.append(prompting)
            return [types.SimpleNamespace(text="x")]

    r = Rec()
    ab.memoize_segments(r)
    a = np.zeros(10, np.int16)
    p = Prompting(initial_prompt="A talk about HUST.", token_cap=224)
    r.transcribe_segments(a, 16000)
    r.transcribe_segments(a, 16000, prompting=p)
    r.transcribe_segments(a, 16000, prompting=p)
    r.transcribe_segments(a, 16000)
    assert calls == [None, p]  # one real call per (audio, prompt)


def test_asr_bench_smoke_with_verify_modes(tmp_path):
    out = tmp_path / "verify.csv"
    assert ab.main(["--smoke", "--hint-modes", "off,verify,verify_all", "--language", "en", "--vads", "webrtc",
                    "--snrs", "clean", "--out", str(out)]) == 0
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    toy = [r for r in rows if r["model"] == "toy-a"]
    assert [r["hint"] for r in toy] == ["off", "verify", "verify_all"]
    assert toy[0]["verify_triggered"] == "" and toy[1]["verify_triggered"] == "0" and toy[1]["noise_verify_accepted"] == "0"


def test_record_names_has_a_fresh_verify_set(tmp_path):
    rn = _load("record_names")
    plan = rn.clip_plan(sentences=rn.VERIFY_SENTENCES)
    assert len(plan) == 24 and {p["sentence"] for p in plan} == {f"v0{i}" for i in range(1, 9)} | {"t06", "t07", "t08",
                                                                                                    "t09"}
    assert all(not p["names"] for p in plan if p["sentence"].startswith("t"))
    design = {t for _i, t, _n in rn.SENTENCES}
    assert not design & {t for _i, t, _n in rn.VERIFY_SENTENCES}  # no sentence of the design set again
    gl = ab.hint_glossary("en", "vi")
    for _i, text, names in rn.VERIFY_SENTENCES:  # each said name is a glossary term, written right
        assert sorted(e.source for _a, _b, e in gl.find(text)) == sorted(names)
    assert rn.SETS["verify"][1] == rn.VERIFY_OUT and str(rn.VERIFY_OUT).endswith("names_en_verify")
    out = tmp_path / "set"
    assert rn.main(["--set", "verify", "--check", "--out", str(out)]) == 1  # all 24 missing


def test_short_phrase_bench_refuses_the_name_check():
    sp = _load("short_phrase_bench")
    with pytest.raises(ValueError):
        sp.run(None, None, [], [], [], [None], None, {}, 0, print, hints=("verify",), language="en")


def test_the_benches_verify_modes_are_the_apps():
    from audio_translator.asr import VERIFY_MODES

    assert ab.VERIFY_BENCH_MODES == VERIFY_MODES
