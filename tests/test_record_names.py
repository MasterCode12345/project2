"""eval/record_names.py: the recorder of the user's own voice (plan-en-asr-hotwords.md §3), with a
fake microphone and scripted keys; no audio device is opened."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

from audio_translator.glossary import Glossary

ROOT = Path(__file__).resolve().parents[1]


def _module():
    spec = importlib.util.spec_from_file_location("record_names", ROOT / "eval" / "record_names.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["record_names"] = mod
    spec.loader.exec_module(mod)
    return mod


rn = _module()


class FakeStream:
    """Stands in for ``sounddevice.InputStream``: ``start`` feeds the callback a fixed tone."""

    made: list = []

    def __init__(self, *, device, samplerate, channels, dtype, blocksize, callback, amplitude=8000, blocks=50):
        assert (samplerate, channels, dtype) == (16000, 1, "int16")  # as the app's capture
        self.device, self.callback, self.amplitude, self.blocks = device, callback, amplitude, blocks
        self.stopped = self.closed = False
        FakeStream.made.append(self)

    def start(self):
        for _ in range(self.blocks):  # 50 x 480 frames = 1.5 s
            self.callback(np.full((480, 1), self.amplitude, dtype=np.int16), 480, None, None)

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


def keys(*answers):
    it = iter(answers)
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return next(it)

    ask.asked = asked
    return ask


def _run(out, ask, **kw):
    shown, played = [], []
    saved = rn.run(out, rn.Recorder(3, stream_factory=FakeStream), "Fake Mic", ask=ask, show=shown.append,
                   player=played.append, now=lambda: "2026-12-06T22:00:00", **kw)
    return saved, shown, played


def test_the_clip_plan_has_two_takes_of_22_sentences():
    plan = rn.clip_plan()
    assert len(rn.SENTENCES) == 22 and len(plan) == 44 and len({p["clip"] for p in plan}) == 44
    assert [p["sentence"] for p in plan[:22]] == [s[0] for s in rn.SENTENCES]  # take 1 in list order
    second = [p["sentence"] for p in plan[22:]]
    assert sorted(second) == sorted(s[0] for s in rn.SENTENCES) and second != [s[0] for s in rn.SENTENCES]
    assert second == [p["sentence"] for p in rn.clip_plan()[22:]]  # fixed seed


def test_the_sentences_hold_the_names_they_claim():
    g, _ = Glossary.load("en", "vi")
    occurrences = 0
    for sid, text, names in rn.SENTENCES:
        found = sorted(e.source for _, _, e in g.find(text))
        assert found == sorted(n for n in names if n not in rn.NOT_GLOSSARY), sid
        occurrences += len(found)
        if sid.startswith("t"):
            assert names == () and found == []  # traps: no name at all
    assert occurrences == 18  # 36 over the two takes (plan §5)
    assert [n for _, _, names in rn.SENTENCES for n in names if n in rn.NOT_GLOSSARY] == ["Hanoi"]


def test_an_output_folder_inside_the_repo_is_refused(tmp_path):
    for inside in (ROOT, ROOT / "results" / "names", ROOT / "eval"):
        with pytest.raises(SystemExit, match="inside the repo"):
            rn.check_out_dir(inside)
    assert rn.check_out_dir(tmp_path / "names_en") == (tmp_path / "names_en").resolve()
    assert rn.DEFAULT_OUT == Path("~/gr2_manual/names_en")


def test_records_every_clip_and_resumes_where_it_stopped(tmp_path):
    out = tmp_path / "names_en"
    # first run: two clips kept, then q
    saved, shown, _ = _run(out, keys("", "", "", "", "", "", "q"))
    assert saved == 2
    files = sorted(f.name for f in out.glob("*.wav"))
    assert files == ["n01-1.wav", "n02-1.wav"]
    pcm = rn.read_wav(out / "n01-1.wav")
    assert pcm.dtype == np.dtype("<i2") and pcm.size == 50 * 480 and int(pcm[0]) == 8000
    rows = rn.read_manifest(out)
    assert rows["n01-1"]["text"] == "My name is Tran Trung Nghia." and rows["n01-1"]["names"] == "Tran Trung Nghia"
    assert rows["n01-1"]["device"] == "Fake Mic" and rows["n01-1"]["seconds"] == "1.5"
    assert any("Chạy lại" in s for s in shown)
    # second run: only the missing ones (42), starting with n03-1
    _, shown, _ = _run(out, keys("q"))
    assert any("cần ghi 42/44" in s for s in shown) and any(s.startswith("[1/42] n03-1") for s in shown)


def test_redo_replaces_one_clip_and_its_row(tmp_path):
    out = tmp_path / "names_en"
    _run(out, keys("", "", "", "q"))
    before = rn.read_manifest(out)["n01-1"]
    FakeStream.made = []
    shown = []
    rn.run(out, rn.Recorder(3, stream_factory=lambda **k: FakeStream(**k, amplitude=4000)), "Other Mic",
           redo={"n01-1"}, ask=keys("", "", "", "q"), show=shown.append, player=list.append,
           now=lambda: "2026-12-06T23:00:00")
    assert int(rn.read_wav(out / "n01-1.wav")[0]) == 4000
    after = rn.read_manifest(out)["n01-1"]
    assert (after["device"], after["recorded_at"]) == ("Other Mic", "2026-12-06T23:00:00") != (
        before["device"], before["recorded_at"])
    with pytest.raises(SystemExit, match="unknown clip"):
        _run(out, keys("q"), redo={"n99-1"})


def test_play_back_record_again_and_skip(tmp_path):
    out = tmp_path / "names_en"
    # n01-1: record, play, record again, keep; n02-1: skip; then quit
    saved, _, played = _run(out, keys("", "", "p", "r", "", "", "", "s", "q"))
    assert saved == 1 and len(played) == 1 and played[0].size == 50 * 480
    assert sorted(f.name for f in out.glob("*.wav")) == ["n01-1.wav"]


def test_levels_warn_about_short_quiet_and_clipped_clips():
    ok = rn.levels(np.full(32000, 8000, dtype=np.int16))
    assert ok["warnings"] == [] and ok["seconds"] == 2.0 and -13 < ok["peak_dbfs"] < -12
    assert any("ngắn" in w for w in rn.levels(np.full(8000, 8000, dtype=np.int16))["warnings"])
    assert any("nhỏ" in w for w in rn.levels(np.full(32000, 300, dtype=np.int16))["warnings"])
    assert any("vỡ" in w for w in rn.levels(np.full(32000, 32767, dtype=np.int16))["warnings"])


def test_check_lists_recorded_and_missing(tmp_path):
    out = tmp_path / "names_en"
    _run(out, keys("", "", "", "q"))  # start, stop, keep; quit
    shown = []
    assert rn.check(out, show=shown.append) == 43
    assert any(s.strip().startswith("ok") and "n01-1" in s for s in shown)
    assert any("THIẾU" in s and "n02-1" in s for s in shown) and shown[-1].startswith("1/44")


def test_the_virtual_microphone_is_refused(tmp_path, monkeypatch):
    from audio_translator import devices
    from audio_translator.devices import DeviceInfo

    monkeypatch.setattr(devices, "resolve_device", lambda name, kind: DeviceInfo(1, "BlackHole 2ch", 48000.0, 2))
    with pytest.raises(SystemExit, match="virtual microphone"):
        rn.main(["--input", "BlackHole", "--out", str(tmp_path / "names_en")])
