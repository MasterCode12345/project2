"""CPU threads of the Whisper model: --asr-threads, what reaches faster-whisper, latency log (perf/m6)."""

import importlib.util
import sys
import types
from pathlib import Path

import pytest

from audio_translator import cli
from audio_translator.asr import CT2_DEFAULT_THREADS, WhisperASR, ct2_default_threads, parse_asr_threads
from audio_translator.config import Settings
from audio_translator.latency_log import COLUMNS, VERIFY_FIELDS, LatencyLog
from audio_translator.models import STOPPED
from conftest import FakeASR, utterance
from test_latency_log import rows, wait_rows


def test_parse_asr_threads():
    assert parse_asr_threads("6") == 6 and parse_asr_threads(" 0 ") == 0
    for bad in ("-1", "six", "", "1.5", "auto"):
        with pytest.raises(ValueError):
            parse_asr_threads(bad)


def test_ct2_default_threads_follows_omp_num_threads():
    assert ct2_default_threads({}) == CT2_DEFAULT_THREADS == 4
    assert ct2_default_threads({"OMP_NUM_THREADS": "2"}) == 2
    assert ct2_default_threads({"OMP_NUM_THREADS": "0"}) == 4 and ct2_default_threads({"OMP_NUM_THREADS": "x"}) == 4


class _NoThreadsModel:  # the WhisperModel call the app always made: no cpu_threads argument
    def __init__(self, model, device, compute_type):
        self.model = object()


class _ThreadsModel:
    seen: list = []

    def __init__(self, model, device, compute_type, cpu_threads=0):
        self.model = object()
        _ThreadsModel.seen.append(cpu_threads)


def test_default_load_does_not_pass_cpu_threads(monkeypatch):
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=_NoThreadsModel))
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    a = WhisperASR("small")
    a.load()  # would raise TypeError if cpu_threads were passed
    assert a.loaded and a.cpu_threads == 0 and a.threads == CT2_DEFAULT_THREADS
    monkeypatch.setenv("OMP_NUM_THREADS", "2")
    assert a.threads == CT2_DEFAULT_THREADS  # what the loaded model got, not what a new one would get
    b = WhisperASR("small")
    assert b.threads == 2
    b.load()
    assert b.threads == 2


def test_cpu_threads_reach_whisper_model(monkeypatch):
    _ThreadsModel.seen = []
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=_ThreadsModel))
    a = WhisperASR("small", cpu_threads=6)
    a.load()
    assert _ThreadsModel.seen == [6] and a.threads == 6
    with pytest.raises(ValueError):
        WhisperASR("small", cpu_threads=-1)


def test_cli_asr_threads_reach_settings():
    assert cli.build_parser().parse_args([]).asr_threads == Settings().asr_threads == 0
    assert cli.build_parser().parse_args(["--asr-threads", "6"]).asr_threads == 6
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--asr-threads", "-3"])
    seen = {}

    class Orch:
        def __init__(self, settings, on_event):
            seen["settings"] = settings
            self.on_event = on_event

        def start(self):
            from audio_translator.models import ERROR, STATUS, Event
            self.on_event(Event(ERROR, "stop here"))
            self.on_event(Event(STATUS, "Stopped", data={"state": STOPPED}))

        def stop(self):
            pass

        def shutdown(self):
            pass

    cli.main(["--asr-threads", "8"], orchestrator_factory=Orch)
    assert seen["settings"].asr_threads == 8


def test_gui_accepts_asr_threads():
    pytest.importorskip("PySide6")
    from audio_translator.gui import parse_args

    args, rest = parse_args(["--asr-threads", "6", "-style", "fusion"])
    assert args.asr_threads == 6 and rest == ["-style", "fusion"]
    assert parse_args([])[0].asr_threads == 0
    with pytest.raises(SystemExit):
        parse_args(["--asr-threads", "many"])


def test_orchestrator_recognizer_gets_threads_from_settings():
    from audio_translator.orchestrator import Orchestrator

    orch = Orchestrator.__new__(Orchestrator)  # only _make_recognizer is exercised
    orch.settings = Settings()
    assert orch._make_recognizer("small").cpu_threads == 0
    orch.settings = Settings(asr_threads=8)
    assert orch._make_recognizer("small").cpu_threads == 8


def test_latency_log_puts_asr_threads_last(tmp_path):
    # asr_threads, then pair (feat/lang-pairs), then asr_hint (feat/en-asr-hotwords), after every older
    # column, text columns included
    # column, text columns included; then the name-check columns (plan-en-asr-hotwords.md §16)
    n = len(VERIFY_FIELDS)
    assert COLUMNS[-n - 3:-n] == ["asr_threads", "pair", "asr_hint"] and COLUMNS[-n - 5:-n - 3] == ["text_vi", "text_en"]
    assert COLUMNS[-n:] == VERIFY_FIELDS
    p = tmp_path / "lat.csv"
    log = LatencyLog(p)
    log.write(session_id=1, segment_id=1, status="played", timestamps={}, session={"asr_threads": 6})
    log.close()
    assert rows(p)[0]["asr_threads"] == "6"


def test_session_logs_the_threads_of_the_running_model(harness, tmp_path):
    p = tmp_path / "lat.csv"
    asr = FakeASR()
    asr.threads = 6
    h = harness(settings=Settings(latency_log=str(p)), asr=asr)
    h.start()
    h.say(utterance(15))
    (r,) = wait_rows(p, 1)
    assert r["asr_threads"] == "6"
    h.orch.stop()
    h.log.wait_state(STOPPED)
    spec = importlib.util.spec_from_file_location(
        "latency_report_threads", Path(__file__).resolve().parents[1] / "eval" / "latency_report.py")
    lr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lr)
    assert "config: asr_model=FakeASR asr_threads=6 " in lr.report(lr.load([p]))


def test_asr_bench_asr_threads_option():
    spec = importlib.util.spec_from_file_location("asr_bench_threads",
                                                  Path(__file__).resolve().parents[1] / "eval" / "asr_bench.py")
    ab = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ab)
    assert ab.build_parser().parse_args([]).asr_threads == 0
    assert ab.build_parser().parse_args(["--asr-threads", "6"]).asr_threads == 6
    with pytest.raises(SystemExit):
        ab.build_parser().parse_args(["--asr-threads", "x"])
    # asr_threads was appended after the older columns; the English scoring columns came after it, then
    # the name-hint columns, then the name check's (feat/en-asr-hotwords)
    i = ab.COLUMNS.index("asr_threads")
    assert ab.COLUMNS[i:i + 4] == ["asr_threads", "language", "wer_wn", "cer_wn"]
    assert ab.COLUMNS[i + 4:i + 9] == ["hint", "hint_insertions", "hint_word_insertions", "hint_echoes", "cap_same"]
    assert ab.COLUMNS[i + 9:] == ["verify_triggered", "verify_accepted", "verify_ms", "noise_verify_triggered",
                                  "noise_verify_accepted"]
