"""Screenshots of the console GUI for review (plan-ui-console.md §11): 21 PNG files, at 2x, offscreen.

    uv run python scripts/ui_screenshots.py [--out docs/ui]

A stand-in orchestrator plays sample events (sentences, light levels, a pair switch, an error); each window is
taken with ``QWidget.grab`` (the content only: no macOS title bar). Effects are off, so every picture shows the
end state. The "Giao diện" choice is saved to a temporary file, never to the user's own settings.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_FONT_DPI"] = "72"  # macOS points: 1 pt is 1 px at 1x, as on the real screen
os.environ["QT_SCALE_FACTOR"] = "2"  # a Retina picture
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from audio_translator import gui_theme  # noqa: E402
from audio_translator.config import Settings  # noqa: E402
from audio_translator.model_manager import ModelInfo  # noqa: E402
from audio_translator.models import (  # noqa: E402
    ERROR, HEALTH, INFO, RESULT, RUNNING, STARTING, STATUS, STOPPED, Event,
)

DEFAULT_OUT = Path(__file__).resolve().parents[1] / "docs" / "ui"
INPUTS = ["MacBook Pro Microphone", "AirPods Pro"]
OUTPUTS = ["MacBook Pro Speakers", "BlackHole 2ch"]

LIGHTS = {  # level: (reason, other reasons), the health monitor's own words
    "green": ("Đang nghe, nói bình thường", []),
    "yellow": ("Câu dài, hãy ngắt nghỉ (câu 9,1 s)", ["Đang xử lý, nói chậm lại"]),
    "red": ("Dừng lại một chút (câu 12,4 s)", ["Đang xử lý, nói chậm lại"]),
}
SENTENCES = {  # target: (source, translation, latency s)
    "en": [("Cuộc họp sẽ bắt đầu lúc ba giờ chiều nay.", "The meeting will begin at three o'clock this afternoon.", 2.8),
           ("Tôi là sinh viên năm ba của Đại học Bách khoa Hà Nội.",
            "I am a third-year student at Hanoi University of Science and Technology.", 3.1),
           ("Tôi sẽ gửi báo cáo cho bạn vào sáng mai.", "I will send you the report tomorrow morning.", 2.9)],
    "fr": [("Tôi sẽ gửi báo cáo cho bạn vào sáng mai.", "Je vous enverrai le rapport demain matin.", 3.4),
           ("Chúng ta có thể bàn thêm sau cuộc họp.", "Nous pouvons en discuter après la réunion.", 3.2)],
    "zh": [("Cuộc họp sẽ bắt đầu lúc ba giờ chiều nay.", "会议将在今天下午三点开始。", 3.6),
           ("Tôi sẽ gửi báo cáo cho bạn vào sáng mai.", "我明天早上会把报告发给你。", 3.3),
           ("Xin hãy xem trước khi họp và cho tôi biết ý kiến của bạn.", "请在开会之前看一下，并告诉我你的意见。", 4.1)],
}
CHANNEL = {"en": 0, "fr": 2, "zh": 3}  # index in the channel column (ready_pairs order)
WIDE_SIZE = (1600, 900)  # a full-screen-like window: the running text keeps its 960 px column
LONG = ("Tôi xin giới thiệu đồ án của nhóm: một ứng dụng nghe người nói tiếng Việt, dịch sang ngôn ngữ khác, rồi đọc "
        "bản dịch cho người ở đầu bên kia cuộc gọi nghe, gần như ngay lập tức.",
        "I would like to introduce our group's project: an application that listens to a Vietnamese speaker, "
        "translates into another language, and reads the translation aloud to the person at the other end of the "
        "call, almost instantly.", 4.2)


class Stage:
    """Orchestrator stand-in: the settings, a model catalogue, start and stop, a pair switch that succeeds."""

    def __init__(self) -> None:
        self.settings = Settings()
        self.on_event = None
        self.state = STOPPED
        self.current_session = None
        self.selected_model = "phowhisper-small"
        self.switched = threading.Event()

    def list_models(self) -> list[ModelInfo]:
        return [ModelInfo("phowhisper-small", 485, "loaded", True), ModelInfo("large-v3-turbo", 1620, "downloaded"),
                ModelInfo("small", 485, "downloaded")]

    def select_model(self, name: str) -> bool:
        return False

    def start(self, inp=None, out=None) -> bool:
        self.state = STARTING
        return True

    def stop(self) -> None:
        pass

    def switch_pair(self, source: str, target: str) -> bool:
        self.settings.source_lang, self.settings.target_lang = source, target
        self.switched.set()
        return True

    def shutdown(self) -> None:
        pass


class Shots:
    def __init__(self, app: QApplication, out: Path) -> None:
        self.app, self.out = app, out
        self.files: list[Path] = []

    # ------------------------------------------------------------ helpers
    def window(self, theme: str, target: str = "en", size: tuple[int, int] | None = None):
        from audio_translator.gui import DEFAULT_SIZE, MainWindow

        stage = Stage()
        w = MainWindow(stage, input_devices=INPUTS, output_devices=OUTPUTS)
        w.theme.set_choice(theme)
        w.input_combo.setCurrentIndex(w.input_combo.findText(INPUTS[0]))
        if target != "en":
            w.channels.button(CHANNEL[target]).click()
        w.resize(*(size or DEFAULT_SIZE))
        w.show()
        self.settle()
        return w, stage

    def settle(self) -> None:
        for _ in range(3):
            self.app.processEvents()

    def run(self, w, stage: Stage, sid: int = 1) -> None:
        w.button.click()
        stage.current_session = sid
        w.on_event(Event(STATUS, "Listening", sid, data={"state": RUNNING}))

    def say(self, w, target: str, sid: int = 1, count: int | None = None) -> None:
        for vi, text, latency in SENTENCES[target][:count]:
            w.on_event(Event(RESULT, "", sid, 1, data={"source_text": vi, "text": text, "latency": latency,
                                                       "source_lang": "vi", "target_lang": target}))

    def light(self, w, level: str, sid: int = 1) -> None:
        reason, others = LIGHTS[level]
        w.on_event(Event(HEALTH, "", sid, data={"level": level, "reason": reason, "others": others}))

    def save(self, widget, name: str) -> None:
        self.settle()
        path = self.out / f"{name}.png"
        if not widget.grab().save(str(path), "PNG"):
            raise SystemExit(f"could not write {path}")
        self.files.append(path)
        print(path)

    def close(self, w) -> None:
        w.shutdown()
        w.compact.hide()
        w.hide()
        w.compact.deleteLater()
        w.deleteLater()
        self.settle()

    # ------------------------------------------------------------ scenes
    def full(self, theme: str) -> None:
        w, stage = self.window(theme)  # just opened: nothing running yet
        self.save(w, f"full-{theme}-off")
        self.close(w)
        for level in ("green", "yellow", "red"):
            w, stage = self.window(theme)
            self.run(w, stage)
            self.say(w, "en")
            self.light(w, level)
            self.save(w, f"full-{theme}-{level}")
            self.close(w)

    def settings(self, theme: str) -> None:
        w, stage = self.window(theme, "zh")
        self.run(w, stage)
        self.say(w, "zh")
        self.light(w, "yellow")
        w.open_settings()
        self.save(w, f"settings-{theme}")
        self.close(w)

    def error(self, theme: str) -> None:
        w, stage = self.window(theme)
        self.run(w, stage)
        self.say(w, "en", count=2)
        self.light(w, "green")
        w.on_event(Event(ERROR, "Output device 'BlackHole 2ch' stopped responding", 1))
        w.on_event(Event(STATUS, "Stopped", 1, data={"state": STOPPED}))
        self.save(w, f"error-{theme}")
        self.close(w)

    def switched(self, theme: str) -> None:
        w, stage = self.window(theme)
        self.run(w, stage)
        self.say(w, "en", count=2)
        w.channels.button(CHANNEL["fr"]).click()  # Việt → Anh to Việt → Pháp while running
        end = time.monotonic() + 5
        while not stage.switched.is_set():
            if time.monotonic() > end:
                raise SystemExit("the pair switch did not happen")
            self.app.processEvents()
            time.sleep(0.01)
        for ev in (Event(STATUS, "Stopped", 1, data={"state": STOPPED}),
                   Event(INFO, "switched", data={"pair_switched": "vi-fr", "previous_pair": "vi-en", "restart": True}),
                   Event(STATUS, "Starting", 2, data={"state": STARTING}),
                   Event(STATUS, "Listening", 2, data={"state": RUNNING})):
            w.on_event(ev)
        stage.current_session = 2
        self.say(w, "fr", sid=2, count=1)
        self.light(w, "green", sid=2)
        self.save(w, f"switched-{theme}")
        self.close(w)

    def wide(self, theme: str) -> None:
        """A very wide window: the sentences, their latency, lines and the divider stay in a 960 px column."""
        w, stage = self.window(theme, size=WIDE_SIZE)
        self.run(w, stage)
        self.say(w, "en", count=2)
        vi, text, latency = LONG
        w.on_event(Event(RESULT, "", 1, 1, data={"source_text": vi, "text": text, "latency": latency,
                                                 "source_lang": "vi", "target_lang": "en"}))
        w.channels.button(CHANNEL["fr"]).click()
        end = time.monotonic() + 5
        while not stage.switched.is_set():
            if time.monotonic() > end:
                raise SystemExit("the pair switch did not happen")
            self.app.processEvents()
            time.sleep(0.01)
        for ev in (Event(STATUS, "Stopped", 1, data={"state": STOPPED}),
                   Event(INFO, "switched", data={"pair_switched": "vi-fr", "previous_pair": "vi-en", "restart": True}),
                   Event(STATUS, "Starting", 2, data={"state": STARTING}),
                   Event(STATUS, "Listening", 2, data={"state": RUNNING})):
            w.on_event(ev)
        stage.current_session = 2
        self.say(w, "fr", sid=2, count=1)
        self.light(w, "green", sid=2)
        self.save(w, f"wide-{theme}")
        self.close(w)

    def compact(self, theme: str) -> None:
        for level in ("green", "yellow", "red"):
            w, stage = self.window(theme, "fr")
            self.run(w, stage)
            self.say(w, "fr")
            self.light(w, level)
            w.to_compact()
            self.save(w.compact, f"compact-{theme}-{level}")
            self.close(w)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=DEFAULT_OUT, help="folder for the PNG files (default: docs/ui)")
    args = p.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    gui_theme.PREFS_FILE = Path(tempfile.mkdtemp(prefix="ui-shots-")) / "prefs.ini"
    gui_theme.LIGHT_FADE_MS = 0
    gui_theme.DRAWER_SLIDE_MS = 0
    app = QApplication.instance() or QApplication(["audio-translator"])
    shots = Shots(app, args.out)
    for theme in ("light", "dark"):
        shots.full(theme)
        shots.settings(theme)
        shots.error(theme)
        shots.switched(theme)
        shots.compact(theme)
    shots.wide("light")
    print(f"{len(shots.files)} files in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
