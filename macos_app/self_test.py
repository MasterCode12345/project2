"""The bundle's own checks (plan-packaging.md §10.2): ``…/Contents/MacOS/Audio Translator --self-test[=net]``.

One line per check, ``OK``, ``BỎ QUA`` (skipped: e.g. a model not on this Mac) or ``LỖI`` (failed); the exit code
is 1 when one failed. It never opens the microphone (no permission prompt) and, without ``=net``, never uses the
network. ``build.py`` runs it on every build; ``uv run python macos_app/launcher.py --self-test`` runs the same
checks outside the bundle, to compare.

Also here: the models the six channels use by default (``channel_models``) and whether this Mac has them, for the
first line of app.log and for the ``models`` check.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

OK, SKIP, FAIL = "OK", "BỎ QUA", "LỖI"
THIRD_PARTY = ("PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "ctranslate2", "faster_whisper", "onnxruntime",
               "av", "sounddevice", "soxr", "miniaudio", "sentencepiece", "tokenizers", "edge_tts", "webrtcvad",
               "deep_translator", "huggingface_hub", "certifi", "numpy")


class Skip(Exception):
    """A check that cannot run here (no model, not inside the bundle): reported as BỎ QUA."""


# ------------------------------------------------------------------ models of the six channels
def channel_models() -> list[tuple[str, str]]:
    """``(kind, name)`` of every model the ready pairs use by default, in pair order, without repeats: ``asr``
    (catalog name), ``restore`` and ``mt`` (converted CT2 models), ``argos`` (package directory)."""
    from urllib.parse import urlparse

    from audio_translator.languages import pair_profile, ready_pairs
    from audio_translator.restore import RESTORE_MODELS
    from audio_translator.translate import MT_MODELS

    out: list[tuple[str, str]] = []

    def add(item: tuple[str, str]) -> None:
        if item not in out:
            out.append(item)

    for source, target in ready_pairs():
        prof = pair_profile(source, target)
        add(("asr", prof.asr_model))
        if prof.restore:
            for name, entry in RESTORE_MODELS.items():
                if source in entry[4]:
                    add(("restore", name))
        if prof.translator in MT_MODELS:
            add(("mt", prof.translator))
        elif prof.translator == "offline":
            for pkg in prof.argos_route:
                add(("argos", Path(urlparse(pkg.url).path).stem))
    return out


def model_present(kind: str, name: str, *, models_root: Path | None = None, argos_root: Path | None = None,
                  hf_cached: Callable[[str], bool] | None = None) -> bool:
    """On disk, never downloading: the same places the app reads (``~/.cache/audio-translator``, the Hugging Face
    cache)."""
    if kind == "asr":
        from audio_translator.asr import LOCAL_MODELS, local_model_dir

        if name in LOCAL_MODELS:
            return (local_model_dir(name, models_root) / "model.bin").is_file()
        if hf_cached is None:
            from audio_translator.model_manager import hf_is_downloaded as hf_cached
        return hf_cached(name)
    if kind == "restore":
        from audio_translator.restore import restore_model_dir

        return (restore_model_dir(name, models_root) / "model.bin").is_file()
    if kind == "mt":
        from audio_translator.translate import mt_model_dir

        return (mt_model_dir(name, models_root) / "model.bin").is_file()
    if kind == "argos":
        if argos_root is None:
            from audio_translator.config import Settings

            argos_root = Path(Settings().translation_cache_dir)
        return (Path(argos_root).expanduser() / name / "metadata.json").is_file()
    raise ValueError(f"unknown model kind {kind!r}")


def models_line(**where) -> tuple[list[str], list[str]]:
    """(present, missing) names of ``channel_models``."""
    have, missing = [], []
    for kind, name in channel_models():
        (have if model_present(kind, name, **where) else missing).append(name)
    return have, missing


# ------------------------------------------------------------------ checks
def _bundle_dir() -> Path:
    if not getattr(sys, "frozen", False):
        raise Skip("không chạy trong .app")
    return Path(sys.executable).resolve().parents[1]  # …/Audio Translator.app/Contents


def _inside(path: str | Path, root: Path) -> bool:
    return Path(path).resolve().is_relative_to(root.resolve())


def check_environment() -> str:
    import locale
    import ssl

    import certifi

    enc = locale.getpreferredencoding(False)
    if enc.lower().replace("-", "") != "utf8":
        raise AssertionError(f"mã hóa {enc}, cần UTF-8")
    ssl.create_default_context(cafile=certifi.where())
    import bundle_config as bc

    logs = bc.LOG_DIR.expanduser()
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=logs, prefix=".self-test-"):
        pass
    return f"UTF-8 (utf8_mode={sys.flags.utf8_mode}), LC_CTYPE={os.environ.get('LC_CTYPE') or os.environ.get('LANG')}, " \
           f"chứng chỉ SSL đọc được, ghi được vào {logs}"


def check_imports() -> str:
    import importlib
    import pkgutil

    import audio_translator

    names = sorted(m.name for m in pkgutil.iter_modules(audio_translator.__path__))
    for name in names:
        importlib.import_module(f"audio_translator.{name}")  # languages validates its resource files here
    for name in THIRD_PARTY:
        importlib.import_module(name)
    if len(names) < 25:
        raise AssertionError(f"chỉ thấy {len(names)} module của audio_translator")
    return f"{len(names)} module của audio_translator, {len(THIRD_PARTY)} thư viện"


def check_resources() -> str:
    from audio_translator.asr import load_junk_tokens, parse_blacklist
    from audio_translator.glossary import Glossary
    from audio_translator.gui_theme import FONT_DIR
    from audio_translator.languages import pair_profile, ready_pairs

    parts = []
    for source, target in ready_pairs():
        prof = pair_profile(source, target)
        glossary, problems = Glossary.load(source, target, shipped=prof.glossary)
        if prof.glossary is not None and not glossary.entries:
            raise AssertionError(f"{prof.key}: bảng thuật ngữ rỗng ({prof.glossary})")
        if problems:
            raise AssertionError(f"{prof.key}: {problems[0]}")
        if prof.hallucinations is not None:
            parse_blacklist(prof.hallucinations)
        if prof.junk_tokens is not None:
            load_junk_tokens(prof.junk_tokens)
        parts.append(f"{prof.key} {len(glossary.entries)}")
    fonts = sorted(p.name for p in FONT_DIR.glob("*.ttf"))
    if len(fonts) != 3:
        raise AssertionError(f"font: {fonts}")
    return "thuật ngữ " + ", ".join(parts) + f"; {len(fonts)} font"


def check_bundle_paths() -> str:
    contents = _bundle_dir()
    import certifi
    import sounddevice as sd

    from audio_translator import gui_theme, languages

    for label, path in (("tài nguyên", languages.RESOURCE_DIR), ("font", gui_theme.FONT_DIR),
                        ("cacert.pem", certifi.where()), ("PortAudio", sd._libname)):
        if not _inside(path, contents):
            raise AssertionError(f"{label} nằm ngoài .app: {path}")
    return "tài nguyên, font, cacert.pem, PortAudio đều nằm trong .app"


def check_vad() -> str:
    import numpy as np

    from audio_translator.segmenter import SileroVad

    vad = SileroVad()
    if vad(np.zeros(8000, np.int16).tobytes(), 16000):
        raise AssertionError("Silero báo có tiếng nói trong 0,5 s im lặng")
    return f"Silero VAD chạy (xác suất {vad.last_prob:.3f} trên 0,5 s im lặng)"


def check_argos() -> str:
    from audio_translator.config import Settings
    from audio_translator.translate import OfflineTranslator

    pkg = Path(Settings().translation_cache_dir).expanduser() / "translate-vi_en-1_9"
    if not (pkg / "metadata.json").is_file():
        raise Skip("chưa có gói Argos vi→en")
    text = OfflineTranslator(pkg).translate("xin chào các bạn")
    if not text.strip():
        raise AssertionError("Argos trả về chuỗi rỗng")
    return f"CTranslate2 + SentencePiece: 'xin chào các bạn' → '{text}'"


def check_whisper() -> str:
    import numpy as np

    from audio_translator.asr import WhisperASR, local_model_dir

    if not (local_model_dir("phowhisper-small") / "model.bin").is_file():
        raise Skip("chưa có phowhisper-small")
    asr = WhisperASR("phowhisper-small", language="vi")
    asr.load()
    text = asr.transcribe(np.zeros(16000, np.int16), 16000)
    return f"phowhisper-small nạp và giải mã được 1 s im lặng ({len(text)} ký tự, chưa qua bộ lọc câu ma)"


def check_devices() -> str:
    import sounddevice as sd

    devices = sd.query_devices()
    if not len(devices):
        raise AssertionError("không có thiết bị âm thanh nào")
    blackhole = any("blackhole" in d["name"].lower() for d in devices)
    return f"{len(devices)} thiết bị, BlackHole: {'có' if blackhole else 'KHÔNG CÓ'}; PortAudio {sd._libname}"


def check_say() -> str:
    from audio_translator.tts import MacSayTTS

    for voice, lang in (("Linh", "vi"), ("Samantha", "en")):
        why = MacSayTTS(voice, lang).check()
        if why:
            raise AssertionError(why)
    audio, rate = MacSayTTS("Linh", "vi").synthesize("Xin chào các bạn")
    seconds = len(audio) / rate
    if seconds < 0.5:
        raise AssertionError(f"Linh chỉ đọc {seconds:.2f} s")
    return f"có Linh và Samantha; Linh đọc 'Xin chào các bạn' trong {seconds:.2f} s"


def check_qt() -> str:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    from audio_translator import gui_theme

    app = QApplication.instance() or QApplication(sys.argv[:1])
    family = gui_theme.load_fonts()
    if family != gui_theme.FAMILY:
        raise AssertionError(f"font {family!r}, cần {gui_theme.FAMILY!r}")
    with tempfile.TemporaryDirectory(prefix="audio-translator-self-test-") as d:
        saved, gui_theme.PREFS_FILE = gui_theme.PREFS_FILE, Path(d) / "prefs.ini"  # never the user's theme choice
        try:
            from audio_translator.gui import MainWindow

            win = MainWindow()
            win.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # a build does not take the keyboard
            win.show()
            QTimer.singleShot(1000, app.quit)
            app.exec()
            win.shutdown()
            win.close()
        finally:
            gui_theme.PREFS_FILE = saved
    return f"nền {app.platformName()}, font {family}, cửa sổ chính mở rồi đóng"


def check_models() -> str:
    have, missing = models_line()
    if missing:
        raise Skip(f"thiếu {', '.join(missing)}; có {', '.join(have) or 'không model nào'}")
    return f"đủ {len(have)} model của sáu kênh: {', '.join(have)}"


def check_edge() -> str:
    from audio_translator.tts import EdgeTTS

    audio, rate = EdgeTTS("en-US-AriaNeural").synthesize("Hello, this is a test.")
    return f"Edge Aria đọc {len(audio) / rate:.1f} s"


CHECKS: list[tuple[str, Callable[[], str]]] = [
    ("môi trường", check_environment), ("import", check_imports), ("file đi kèm", check_resources),
    ("đường dẫn trong .app", check_bundle_paths), ("VAD", check_vad), ("Argos", check_argos),
    ("PhoWhisper", check_whisper), ("thiết bị", check_devices), ("say", check_say), ("Qt", check_qt),
    ("model", check_models),
]
NET_CHECKS: list[tuple[str, Callable[[], str]]] = [("Edge TTS", check_edge)]


def run(mode: str = "basic", out=None) -> int:
    """Run the checks (``mode`` "net" adds the network ones); 1 when one failed."""
    if mode not in ("basic", "net"):
        print(f"--self-test={mode}: chỉ có --self-test hoặc --self-test=net", file=sys.stderr)
        return 2
    out = out or sys.stdout
    checks = CHECKS + (NET_CHECKS if mode == "net" else [])
    failed = 0
    start = time.monotonic()
    for name, fn in checks:
        t0 = time.monotonic()
        try:
            status, detail = OK, fn()
        except Skip as exc:
            status, detail = SKIP, str(exc)
        except Exception as exc:  # noqa: BLE001 - every failure is reported, the next check still runs
            status, detail = FAIL, f"{type(exc).__name__}: {exc}"
            failed += 1
        print(f"{status:<7}{name}: {detail} ({(time.monotonic() - t0) * 1000:.0f} ms)", file=out, flush=True)
    print(f"{'LỖI' if failed else 'XONG'}: {len(checks)} mục, {failed} lỗi, {time.monotonic() - start:.1f} s",
          file=out, flush=True)
    return 1 if failed else 0
