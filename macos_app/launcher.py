"""Entry point of Audio Translator.app (plan-packaging.md §6, §7, §10.2). ``uv run audio-translator`` never comes
here: it starts ``audio_translator.__main__`` directly, and that module is unchanged.

Before ``audio_translator.__main__.main``:

* **Opened by macOS** (Finder, Dock, Launchpad: the parent process is launchd). Stdout and stderr go to
  ``~/Library/Logs/Audio Translator/app.log`` at the file-descriptor level, so Qt, CTranslate2, onnxruntime and the
  Hugging Face progress bars land there too; faulthandler writes there. The first line says the version, commit
  and macOS; a background thread then lists the models of the six channels this Mac has or lacks. The GUI gets
  ``--latency-log ~/Library/Logs/Audio Translator/latency_<date>_<time>.csv`` (one new file per launch) unless a
  latency log was given. An exception out of ``main`` goes to app.log and a dialog points at it.
* **No locale at all** (Finder gives the app none): ``LC_CTYPE=UTF-8``, inherited by the ``say`` child processes.
  Python itself runs in UTF-8 mode (the spec's ``X utf8`` option).
* ``--self-test[=net]``: the bundle's own checks (``self_test.py``), printed; exit code 1 when one failed.
* A multiprocessing helper process (``-c from multiprocessing.resource_tracker import main…``, started by a lock
  of tqdm) runs as itself and exits (``multiprocessing.freeze_support``), instead of opening a second app.

From Terminal (``…/Contents/MacOS/Audio Translator --cli --list-devices``) or from build.py, the output stays where
it is and no latency log is added.
"""

from __future__ import annotations

import faulthandler
import os
import platform
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

import bundle_config as bc

SELF_TEST = "--self-test"


def launched_by_macos(ppid: int | None = None) -> bool:
    """LaunchServices (Finder, Dock, Launchpad, ``open``) starts the app as a child of launchd (pid 1)."""
    return (os.getppid() if ppid is None else ppid) == 1


def log_dir() -> Path:
    return bc.LOG_DIR.expanduser()


def latency_log_path(directory: Path, now: datetime) -> Path:
    return directory / f"latency_{now:%Y%m%d_%H%M%S}.csv"


def split_args(argv: list[str], *, by_macos: bool, directory: Path, now: datetime) -> tuple[list[str], str | None]:
    """(arguments for ``audio_translator.__main__.main``, the self-test mode or None).

    ``--self-test[=MODE]`` is the launcher's own and is removed, as is the ``-psn_…`` process number older macOS
    versions pass. Opened by macOS, the GUI also gets ``--latency-log`` with a new dated file, unless the
    arguments already name one."""
    args: list[str] = []
    mode = None
    for a in argv:
        if a == SELF_TEST or a.startswith(SELF_TEST + "="):
            mode = a.partition("=")[2] or "basic"
        elif not a.startswith("-psn_"):
            args.append(a)
    has_log = any(a == "--latency-log" or a.startswith("--latency-log=") for a in args)
    if by_macos and mode is None and "--cli" not in args and not has_log:
        args += ["--latency-log", str(latency_log_path(directory, now))]
    return args, mode


def ensure_utf8_locale(environ) -> bool:
    """Set ``LC_CTYPE=UTF-8`` when no locale variable is set at all; True when it did."""
    if any(environ.get(k) for k in ("LC_ALL", "LC_CTYPE", "LANG")):
        return False
    environ["LC_CTYPE"] = "UTF-8"
    return True


def rotate_log(path: Path, limit: int = bc.APP_LOG_MAX_BYTES) -> bool:
    """A log larger than ``limit`` becomes ``<name>.1`` (replacing the older one); True when it did."""
    try:
        if path.stat().st_size <= limit:
            return False
    except OSError:
        return False
    path.replace(path.with_name(path.name + ".1"))
    return True


def redirect_output(path: Path) -> None:
    """Point file descriptors 1 and 2 at ``path`` (appending), and sys.stdout / sys.stderr at them."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rotate_log(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    os.dup2(fd, 1)
    os.dup2(fd, 2)
    os.close(fd)
    sys.stdout = open(1, "w", encoding="utf-8", errors="backslashreplace", buffering=1, closefd=False)
    sys.stderr = open(2, "w", encoding="utf-8", errors="backslashreplace", buffering=1, closefd=False)
    faulthandler.enable(file=sys.stderr, all_threads=True)


def bundle_info() -> dict:
    """Version, build and commit: from the bundle's Info.plist, or from the repository outside a bundle."""
    if getattr(sys, "frozen", False):
        import plistlib

        try:
            with open(Path(sys.executable).resolve().parents[1] / "Info.plist", "rb") as f:
                return plistlib.load(f)
        except OSError:
            pass
    return {"CFBundleShortVersionString": bc.version(), "CFBundleVersion": bc.build_number(),
            "ATGitCommit": bc.git_commit()}


def header(info: dict, args: list[str], now: datetime) -> str:
    return (f"=== {now:%Y-%m-%d %H:%M:%S} {bc.APP_NAME} {info.get('CFBundleShortVersionString', '?')} "
            f"(build {info.get('CFBundleVersion', '?')}, {info.get('ATGitCommit', '?')}), "
            f"macOS {platform.mac_ver()[0] or '?'} {platform.machine()}, args {args}")


def _log_models() -> None:
    try:
        import self_test

        have, missing = self_test.models_line()
        print(f"models: có {', '.join(have) or '-'}; thiếu {', '.join(missing) or '-'}", flush=True)
    except Exception as exc:  # noqa: BLE001 - only a log line
        print(f"models: không kiểm được ({exc})", flush=True)


def show_error(log_path: Path) -> None:
    """A dialog for an exception out of main (only when opened by macOS: from Terminal the traceback shows)."""
    import subprocess

    text, info = "Audio Translator gặp lỗi và đã dừng.", f"Chi tiết nằm trong {log_path}"
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        app = QApplication.instance() or QApplication(sys.argv[:1])  # noqa: F841 (needed by the box)
        box = QMessageBox(QMessageBox.Icon.Critical, bc.APP_NAME, text)
        box.setInformativeText(info)
        open_logs = box.addButton("Mở thư mục nhật ký", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Đóng", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_logs:
            subprocess.run(["open", str(log_path.parent)], check=False)
    except Exception:  # noqa: BLE001 - Qt itself may be what failed
        script = f'display alert "{text}" message "{info}" as critical'
        subprocess.run(["osascript", "-e", script], check=False)


def main(argv: list[str] | None = None) -> int:
    now = datetime.now()
    by_macos = launched_by_macos()
    directory = log_dir()
    args, mode = split_args(list(sys.argv[1:] if argv is None else argv), by_macos=by_macos, directory=directory,
                            now=now)
    ensure_utf8_locale(os.environ)
    log_path = directory / bc.APP_LOG
    if mode is not None:
        import self_test

        return self_test.run(mode)
    if by_macos:
        try:
            redirect_output(log_path)
        except OSError:
            pass  # no log directory: the app still runs
        print(header(bundle_info(), args, now), flush=True)
        threading.Thread(target=_log_models, name="at-models-log", daemon=True).start()
    try:
        from audio_translator.__main__ import main as app_main

        return app_main(args)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        if by_macos:
            show_error(log_path)
        return 1


if __name__ == "__main__":
    # First of all: a multiprocessing helper (the resource tracker that tqdm's lock starts, …) is spawned as
    # this same executable with "-c from multiprocessing…"; without this it would open a second app.
    import multiprocessing

    multiprocessing.freeze_support()
    sys.exit(main())
