"""What the macOS bundle is (plan-packaging.md §8–§9): names, bundle id, Info.plist, what is collected and
what is left out. Read by ``audio_translator.spec``, ``build.py``, ``launcher.py`` and the tests, so each value
is written once.

Standard library only: the spec runs it inside PyInstaller, the launcher inside the frozen app.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

APP_NAME = "Audio Translator"
# = the QSettings domain of the "Giao diện" choice (gui_theme.PREFS_ORG "audio-translator", PREFS_APP "gui" ->
# ~/Library/Preferences/com.audio-translator.gui.plist): the .app and ``uv run`` share it.
BUNDLE_ID = "com.audio-translator.gui"
ARCH = "arm64"
MIN_MACOS = "14.0"  # ctranslate2, av and numpy wheels are macosx_14_0_arm64
SIGN_IDENTITY = "Audio Translator Dev"  # the self-signed certificate (docs/build_app.md); absent = ad-hoc
LOG_DIR = Path("~/Library/Logs") / APP_NAME
APP_LOG = "app.log"
APP_LOG_MAX_BYTES = 5 * 1024 * 1024  # larger at launch -> renamed app.log.1 (one old copy kept)
MIC_USAGE = "Audio Translator cần micro để nghe giọng nói và dịch. Âm thanh chỉ được xử lý trên máy này."

REPO = Path(__file__).resolve().parents[1]
PACKAGE_DIR = REPO / "src" / "audio_translator"


def version(repo: Path = REPO) -> str:
    """``version`` of pyproject.toml (CFBundleShortVersionString)."""
    import tomllib

    return tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def _git(repo: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def build_number(repo: Path = REPO) -> str:
    """Number of commits (CFBundleVersion); "0" outside git."""
    return _git(repo, "rev-list", "--count", "HEAD") or "0"


def git_commit(repo: Path = REPO) -> str:
    """Short commit the app is built from (the ATGitCommit key); "+" when the tree has uncommitted changes."""
    commit = _git(repo, "rev-parse", "--short", "HEAD") or "unknown"
    return commit + ("+" if _git(repo, "status", "--porcelain", "--untracked-files=no") else "")


def info_plist(version: str, build: str, commit: str) -> dict:
    """Info.plist keys added to PyInstaller's own (CFBundleExecutable, CFBundlePackageType, …)."""
    return {
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleShortVersionString": version,
        "CFBundleVersion": build,
        "LSMinimumSystemVersion": MIN_MACOS,
        "LSApplicationCategoryType": "public.app-category.productivity",
        "NSMicrophoneUsageDescription": MIC_USAGE,
        # App Nap would slow the pipeline while Meet covers the window (plan §6).
        "NSAppSleepDisabled": True,
        "NSHighResolutionCapable": True,
        "ATGitCommit": commit,
        # No NSRequiresAquaSystemAppearance: "Theo hệ thống" must follow dark mode.
    }


def dmg_name(version: str) -> str:
    return f"AudioTranslator-{version}-{ARCH}.dmg"


# ------------------------------------------------------------------ what goes in
def package_data_files(package_dir: Path = PACKAGE_DIR) -> list[Path]:
    """Every data file of the package (what ``collect_data_files("audio_translator")`` collects): not Python
    source or bytecode, not in __pycache__."""
    return sorted(p for p in package_dir.rglob("*")
                  if p.is_file() and p.suffix not in (".py", ".pyc") and "__pycache__" not in p.parts)


# Modules a stray import must not pull in (the app imports QtCore, QtGui and QtWidgets only).
EXCLUDED_MODULES = [
    "tkinter", "lxml", "pytest", "jiwer", "sacrebleu", "PyInstaller",
    *(f"PySide6.{m}" for m in (
        "QtNetwork", "QtQml", "QtQuick", "QtQuickWidgets", "QtQuickControls2", "QtWebEngineCore", "QtWebEngineWidgets",
        "QtWebChannel", "QtWebSockets", "QtPdf", "QtPdfWidgets", "QtMultimedia", "QtMultimediaWidgets", "QtSvg",
        "QtSvgWidgets", "QtOpenGL", "QtOpenGLWidgets", "QtSql", "QtTest", "QtXml", "QtPrintSupport", "Qt3DCore",
        "QtCharts", "QtDataVisualization", "QtGraphs", "QtBluetooth", "QtPositioning", "QtLocation",
        "QtSerialPort", "QtSensors", "QtTextToSpeech", "QtVirtualKeyboard", "QtDesigner", "QtUiTools", "QtHelp")),
]
# Qt libraries the kept modules and plugins link to (otool: QtGui and the cocoa plugin need QtDBus).
QT_FRAMEWORKS_KEPT = ("QtCore", "QtGui", "QtWidgets", "QtDBus")
QT_PLUGINS_KEPT = ("platforms/libqcocoa.dylib", "styles/libqmacstyle.dylib")
# Must never be inside the .app (build.py fails when it finds one).
FORBIDDEN_IN_APP = ("QtWebEngineCore", "QtPdf", "QtQml", "QtQuick", "QtVirtualKeyboard", "lxml", "Qt/translations")

_QT_LIB = re.compile(r"PySide6/Qt/lib/(Qt\w+)\.framework(/|$)")
_QT_PLUGIN = re.compile(r"PySide6/Qt/plugins/(.+)$")


def keep_entry(dest: str) -> bool:
    """Whether a collected file (its path inside the bundle) stays: no Qt translations (the app loads none),
    only the cocoa platform and the macOS style among the plugins (an image-format, input-method or icon
    plugin would pull QtPdf, QtSvg or QtQuick in), only the Qt libraries of QT_FRAMEWORKS_KEPT."""
    d = dest.replace("\\", "/")
    if "PySide6/Qt/translations/" in d or d.endswith("PySide6/Qt/translations"):
        return False
    if m := _QT_PLUGIN.search(d):
        return m.group(1) in QT_PLUGINS_KEPT
    if m := _QT_LIB.search(d):
        return m.group(1) in QT_FRAMEWORKS_KEPT
    return True


def keep_toc_entry(entry: tuple) -> bool:
    """``keep_entry`` for a PyInstaller TOC entry ``(dest, src, typecode)``; a SYMLINK also by its target
    (``QtQml`` -> ``PySide6/Qt/lib/QtQml.framework/…`` would dangle once the library is left out)."""
    dest, src, typecode = entry[:3]
    return keep_entry(dest) and (typecode != "SYMLINK" or keep_entry(str(src)))
