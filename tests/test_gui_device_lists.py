"""The device lists of the window are read again (plan-device-reconnect.md): a headset paired after launch
appears when the settings open, a chosen device that went away stays chosen marked "(không thấy)".

(Apart from tests/test_device_reconnect.py: in that file, before tests/test_frontends.py, the garbage
collection after a test of test_frontends crashed in ~QBoxLayout, depending only on how many tests ran before;
here, with the other window tests, it does not.)
"""

import os

import pytest

from audio_translator.config import Settings
from audio_translator.devices import DeviceError
from audio_translator.models import RUNNING, STATUS, STOPPED, Event

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class Orch:
    """Orchestrator stand-in for the window: records Start."""

    def __init__(self):
        self.settings = Settings()
        self.on_event = None
        self.state = STOPPED
        self.started_with = None
        self.current_session = None

    def start(self, inp=None, out=None):
        self.started_with = (inp, out)
        self.state = "starting"
        return True

    def stop(self):
        pass

    def shutdown(self):
        pass


@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    from audio_translator.gui import MainWindow

    made = []

    def make(**kw):
        lists = {"input": ["Micrô MacBook Pro"], "output": ["LG ULTRAFINE", "BlackHole 2ch"]}
        calls = {"refresh": 0, "list": 0}

        def lister(kind):
            calls["list"] += 1
            return list(lists[kind])

        def refresher():
            calls["refresh"] += 1

        orch = Orch()
        w = MainWindow(orch, device_lister=kw.pop("lister", lister), device_refresher=kw.pop("refresher", refresher),
                       **kw)
        made.append(w)
        return w, orch, lists, calls

    yield make
    for w in made:  # explicit, ordered cleanup as in tests/test_gui_redesign.py
        w.shutdown()
        w.compact.hide()
        w.hide()
        w.compact.deleteLater()
        w.deleteLater()
    qapp.processEvents()


def items(combo):
    return [combo.itemText(i) for i in range(combo.count())]


def reopen_settings(w):
    w.drawer.close_drawer()
    w.open_settings()


def test_a_headset_paired_after_launch_appears_when_the_settings_open(window):
    w, orch, lists, calls = window()
    assert items(w.input_combo) == ["(Mặc định của hệ thống)", "Micrô MacBook Pro"]
    assert w.output_combo.currentText() == "BlackHole 2ch"
    lists["input"].insert(0, "AirPods")
    w.open_settings()
    assert calls["refresh"] == 1
    assert items(w.input_combo) == ["(Mặc định của hệ thống)", "AirPods", "Micrô MacBook Pro"]
    assert w.input_combo.currentIndex() == 0 and w.output_combo.currentText() == "BlackHole 2ch"
    assert "Audio device lists read again" in w.log.toPlainText()


def test_a_chosen_device_that_went_away_stays_chosen_marked(window):
    w, orch, lists, calls = window()
    lists["input"].append("AirPods")
    w.open_settings()
    w.input_combo.setCurrentIndex(w.input_combo.findData("AirPods"))
    lists["input"].remove("AirPods")  # dropped while stopped
    reopen_settings(w)
    assert w.input_combo.currentText() == "AirPods (không thấy)" and w.input_combo.currentData() == "AirPods"
    assert w.device_mic.full_text() == "AirPods (không thấy)"
    w.button.click()
    assert orch.started_with == ("AirPods", "BlackHole 2ch")  # Start reports it ("Chưa thấy thiết bị …")
    w.on_event(Event(STATUS, "Stopped", data={"state": STOPPED}))
    lists["input"].append("AirPods")  # paired again
    reopen_settings(w)
    assert w.input_combo.currentText() == "AirPods" and "AirPods (không thấy)" not in items(w.input_combo)


def test_a_missing_output_stays_chosen_and_no_speakers_are_picked(window):
    w, orch, lists, calls = window()
    lists["output"].remove("BlackHole 2ch")
    w.open_settings()
    assert w.output_combo.currentText() == "BlackHole 2ch (không thấy)"
    assert w.output_combo.currentData() == "BlackHole 2ch"
    assert items(w.output_combo)[0] == "(chọn thiết bị đầu ra)"


def test_the_default_input_starts_with_none(window):
    w, orch, lists, calls = window()
    w.button.click()
    assert orch.started_with == (None, "BlackHole 2ch")


def test_while_running_the_lists_are_read_but_portaudio_is_left_alone(window):
    w, orch, lists, calls = window()
    w.button.click()
    lists["input"].append("AirPods")
    listed = calls["list"]
    w.on_event(Event(STATUS, "Listening", 1, data={"state": RUNNING}))  # Start restarted PortAudio itself
    assert calls["list"] == listed + 2 and calls["refresh"] == 0
    assert "AirPods" in items(w.input_combo)
    w.open_settings()
    assert calls["refresh"] == 0


def test_a_failed_refresh_keeps_the_lists(window):
    def broken():
        raise DeviceError("Cannot refresh the audio devices: boom")

    w, orch, lists, calls = window(refresher=broken)
    lists["input"].append("AirPods")
    w.open_settings()
    assert "AirPods" not in items(w.input_combo)
    assert "warning: Cannot refresh the audio devices: boom" in w.log.toPlainText()


def test_fixed_lists_are_never_read_again(qapp, monkeypatch):
    from audio_translator import gui

    monkeypatch.setattr(gui, "_device_names", lambda kind: pytest.fail("PortAudio was read"))
    monkeypatch.setattr(gui, "_restart_portaudio", lambda: pytest.fail("PortAudio was restarted"))
    w = gui.MainWindow(Orch(), input_devices=["Mic A"], output_devices=["BlackHole 2ch"])
    try:
        w.open_settings()
        w.on_event(Event(STATUS, "Listening", 1, data={"state": RUNNING}))
        assert items(w.input_combo) == ["(Mặc định của hệ thống)", "Mic A"]
    finally:
        w.shutdown()
        w.compact.deleteLater()
        w.deleteLater()
        qapp.processEvents()


def test_the_banner_for_a_headset_not_there_yet():
    from audio_translator.gui_strings import error_headline

    assert (error_headline("Could not start: Input device 'AirPods' not found")
            == "Chưa thấy thiết bị 'AirPods' – kết nối lại, chờ vài giây rồi bấm Bắt đầu")
    assert error_headline("Could not start: Cannot refresh the audio devices: x").startswith(
        "Không đọc lại được danh sách thiết bị âm thanh")
    assert error_headline("Could not start: Output device 'BlackHole' not found").startswith(
        "Không tìm thấy thiết bị 'BlackHole'")
