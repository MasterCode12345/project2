"""A headset paired again after it dropped opens at the next Start (plan-device-reconnect.md).

PortAudio reads its device list once, when it starts; ``devices.refresh`` starts it again. Here a fake
sounddevice keeps the list it read at ``_initialize`` (like the real one), a fake machine makes a stale
entry fail to open with PaErrorCode -9986 (as on 21/12 with AirPods). The window: tests/test_gui_device_lists.py.
"""

import collections
import queue
import threading
import time

import pytest

from audio_translator import devices
from audio_translator.config import Settings
from audio_translator.devices import DeviceError, DeviceInfo
from audio_translator.models import ERROR, INFO, RESULT, RUNNING, STATUS, STOPPED, WARNING
from conftest import EventLog, FakeASR, FakeInputStream, FakeOutputStream, FakeTranslator, FakeTTS, energy_vad, \
    utterance


# ------------------------------------------------------------------ devices.refresh
def dev(name, inputs=0, outputs=0):
    return {"name": name, "max_input_channels": inputs, "max_output_channels": outputs, "default_samplerate": 48000.0}


class FakeSD:
    """sounddevice stand-in: the list is the one ``macos`` had at the last ``_initialize``."""

    def __init__(self, macos):
        self.macos = macos
        self._initialized = 1  # import sounddevice initialises once
        self.snapshot = list(macos)
        self.calls = []
        self.busy = False
        self.slow = 0.0
        self.fail_terminate = self.fail_initialize = False

    def _terminate(self):
        self.calls.append("terminate")
        if self.fail_terminate:
            raise RuntimeError("Error terminating PortAudio")
        self._initialized -= 1

    def _initialize(self):
        self.calls.append("initialize")
        self.busy = True
        try:
            time.sleep(self.slow)
            if self.fail_initialize:
                raise RuntimeError("Error initializing PortAudio")
            self.snapshot = list(self.macos)
            self._initialized += 1
        finally:
            self.busy = False

    def query_devices(self, kind=None):
        assert not self.busy, "device list read while PortAudio restarts"
        if self._initialized <= 0:
            raise RuntimeError("PortAudio not initialized")
        if kind == "input":
            return next(d for d in self.snapshot if d["max_input_channels"] > 0)
        return self.snapshot


@pytest.fixture
def fake_sd(monkeypatch):
    macos = [dev("Micrô MacBook Pro", inputs=1), dev("BlackHole 2ch", inputs=2, outputs=2)]
    sd = FakeSD(macos)
    monkeypatch.setattr(devices, "_sd", lambda: sd)
    return sd


def test_refresh_reads_the_list_macos_has_now(fake_sd):
    fake_sd.macos.insert(0, dev("AirPods", inputs=1, outputs=2))  # paired after PortAudio started
    with pytest.raises(DeviceError, match="not found"):
        devices.resolve_device("AirPods", "input")
    devices.refresh()
    assert fake_sd.calls == ["terminate", "initialize"]
    assert devices.resolve_device("AirPods", "input") == DeviceInfo(0, "AirPods", 48000.0, 1)
    assert devices.resolve_device("BlackHole", "output").index == 2  # indices of the new start


def test_a_failed_terminate_does_not_initialize_twice(fake_sd):
    fake_sd.fail_terminate = True
    with pytest.raises(DeviceError, match="Cannot refresh the audio devices"):
        devices.refresh()
    assert fake_sd.calls == ["terminate"] and fake_sd._initialized == 1
    assert [d.name for d in devices.list_devices("input")] == ["Micrô MacBook Pro", "BlackHole 2ch"]


def test_a_failed_initialize_is_started_by_the_next_refresh(fake_sd):
    fake_sd.fail_initialize = True
    with pytest.raises(DeviceError, match="Error initializing PortAudio"):
        devices.refresh()
    assert fake_sd._initialized == 0
    fake_sd.fail_initialize = False
    devices.refresh()  # PortAudio is stopped: only started, not terminated again
    assert fake_sd.calls == ["terminate", "initialize", "initialize"] and fake_sd._initialized == 1
    assert devices.resolve_device(None, "input").name == "Micrô MacBook Pro"


def test_the_list_is_not_read_while_portaudio_restarts(fake_sd):
    fake_sd.slow = 0.2
    worker = threading.Thread(target=devices.refresh)
    worker.start()
    end = time.monotonic() + 2
    while not fake_sd.busy and time.monotonic() < end:
        time.sleep(0.001)
    assert fake_sd.busy
    assert [d.name for d in devices.list_devices("output")] == ["BlackHole 2ch"]  # waited for the restart
    assert devices.resolve_device(None, "input").name == "Micrô MacBook Pro"
    worker.join(2)


def test_the_installed_sounddevice_has_what_refresh_uses():
    sd = pytest.importorskip("sounddevice")  # a newer sounddevice must still have these (private) names
    assert callable(sd._initialize) and callable(sd._terminate) and isinstance(sd._initialized, int)


# ------------------------------------------------------------------ orchestrator
class Machine:
    """PortAudio seen by the orchestrator. An entry is the generation of PortAudio it was read in
    (index // 10); unpairing the headset makes the entries of the current generation stale, and only a
    refresh (a new generation) finds the headset again."""

    def __init__(self):
        self.script = collections.deque()
        self.gen = 0
        self.stale = set()
        self.inputs, self.outputs = [], []
        self.order = []

    def refresh(self):
        open_now = [s for s in self.inputs + self.outputs if not s.closed]
        assert not open_now, "PortAudio restarted while a stream was open"
        self.order.append("refresh")
        self.gen += 1

    def resolve(self, name, kind):
        self.order.append(f"resolve {kind}")
        if kind == "input":
            return DeviceInfo(self.gen * 10, "AirPods", 24000.0, 1)
        return DeviceInfo(self.gen * 10 + 1, "BlackHole 2ch", 48000.0, 2)

    def in_factory(self, **kw):
        if kw["device"] // 10 in self.stale:
            raise RuntimeError("Error opening InputStream: Internal PortAudio error [PaErrorCode -9986]")
        s = FakeInputStream(self.script, **kw)
        self.inputs.append(s)
        return s

    def out_factory(self, **kw):
        s = FakeOutputStream(**kw)
        self.outputs.append(s)
        return s

    def unpair(self):
        self.stale.add(self.gen)
        self.inputs[-1].remove_device(notify=True)


class AnyLanguageTTS(FakeTTS):
    def supports(self, lang):
        return True


@pytest.fixture
def machine():
    from audio_translator.orchestrator import Orchestrator

    made = []

    def make(refresher="machine"):
        m = Machine()
        m.log = EventLog()
        s = Settings()
        s.silence_ms = 300
        for name, value in (("tts_policy", "off"), ("tts_call_timeout_s", 0.0), ("tts_fallback", "off")):
            if getattr(s, name) is None:
                setattr(s, name, value)
        s.device_watchdog_s = min(s.device_watchdog_s, 0.5)
        m.orch = Orchestrator(
            s, asr=FakeASR(), translator=FakeTranslator(), synthesizer=AnyLanguageTTS(),
            vad_factory=lambda aggr: energy_vad, input_stream_factory=m.in_factory,
            output_stream_factory=m.out_factory, device_resolver=m.resolve,
            device_refresher=m.refresh if refresher == "machine" else refresher, on_event=m.log,
        )
        made.append(m)
        return m

    yield make
    for m in made:
        m.orch.shutdown()
    for m in made:  # no worker left running into the next test (a GC there would collect Qt garbage)
        for t in m.orch._workers:
            t.join(timeout=5)
        assert not any(t.is_alive() for t in m.orch._workers)


def start_and_wait(m):
    after = len(m.log.events)
    assert m.orch.start("AirPods", "BlackHole 2ch")
    return m.log.wait_for(lambda e: e.kind == STATUS and e.data.get("state") in (RUNNING, STOPPED)
                          and m.log.events.index(e) >= after)


def test_a_reconnected_headset_opens_at_the_next_start(machine):
    m = machine()
    assert start_and_wait(m).data["state"] == RUNNING
    assert m.order == ["refresh", "resolve input", "resolve output"]  # read again before the lookup
    m.script.extend(utterance(20))
    m.log.wait_for(lambda e: e.kind == RESULT)
    after = len(m.log.events)
    m.unpair()  # the headset drops: the stream ends, the session stops with an error
    m.log.wait_for(lambda e: e.kind == ERROR and "stopped unexpectedly" in e.message)
    m.log.wait_state(STOPPED, after=after)
    assert start_and_wait(m).data["state"] == RUNNING  # paired again, Start: a fresh entry opens
    assert m.order.count("refresh") == 2 and len(m.inputs) == 2
    refreshed = [e for e in m.log.of(INFO) if "Audio devices refreshed" in e.message]
    assert len(refreshed) == 2 and refreshed[-1].data["devices_refreshed_ms"] >= 0


def test_without_the_refresh_the_stale_entry_fails_like_on_21_12(machine):
    m = machine(refresher=lambda: None)  # the code before the fix: PortAudio never started again
    start_and_wait(m)
    after = len(m.log.events)
    m.unpair()
    m.log.wait_state(STOPPED, after=after)
    assert start_and_wait(m).data["state"] == STOPPED
    err = m.log.of(ERROR)[-1]
    assert "Cannot open input device 'AirPods'" in err.message and "-9986" in err.message


def test_a_pair_switch_while_running_does_not_restart_portaudio(machine):
    m = machine()
    start_and_wait(m)
    after = len(m.log.events)
    assert m.orch.switch_pair("vi", "fr")
    m.log.wait_for(lambda e: e.kind == STATUS and e.data.get("state") == RUNNING and m.log.events.index(e) > after)
    assert m.order.count("refresh") == 1 and len(m.inputs) == 2  # new session, same PortAudio
    after = len(m.log.events)
    m.orch.stop()
    m.log.wait_state(STOPPED, after=after)
    assert start_and_wait(m).data["state"] == RUNNING
    assert m.order.count("refresh") == 2  # a Start by the user does


def test_a_failed_refresh_stops_the_start_and_opens_nothing(machine):
    def broken():
        raise DeviceError("Cannot refresh the audio devices: Error initializing PortAudio")

    m = machine(refresher=broken)
    assert start_and_wait(m).data["state"] == STOPPED
    err = m.log.of(ERROR)[-1]
    assert err.message == "Could not start: Cannot refresh the audio devices: Error initializing PortAudio"
    assert m.inputs == [] and m.outputs == [] and "resolve input" not in m.order


def test_no_refresh_while_a_stream_is_still_open(machine):
    m = machine()
    start_and_wait(m)
    m.orch._refresh_portaudio()  # the capture of the running session is open
    assert m.order.count("refresh") == 1
    warn = m.log.of(WARNING)[-1]
    assert "not refreshed" in warn.message and warn.data == {"devices_refreshed": False}


def test_streams_say_when_they_are_closed():
    from audio_translator.capture import AudioCapture

    cap = AudioCapture(1, queue.Queue(maxsize=1000), device=0, device_name="Mic",
                       stream_factory=lambda **kw: FakeInputStream(collections.deque(), **kw))
    assert not cap.is_open
    cap.start()
    assert cap.is_open
    cap.stop()
    assert not cap.is_open


def test_an_injected_resolver_alone_never_touches_portaudio(monkeypatch):
    from audio_translator.orchestrator import Orchestrator

    real = devices.refresh
    monkeypatch.setattr(devices, "refresh", lambda: pytest.fail("the machine's PortAudio was restarted"))
    orch = Orchestrator(Settings(), asr=FakeASR(), device_resolver=lambda n, k: DeviceInfo(0, "x", 1.0, 1))
    assert orch._refresh is None
    assert Orchestrator(Settings(), asr=FakeASR())._refresh is real  # the default resolver: the real refresh
