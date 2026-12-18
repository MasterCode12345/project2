"""The macOS bundle (plan-packaging.md): its configuration, launcher and self-test. PyInstaller is not needed."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MACOS_APP = ROOT / "macos_app"


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, MACOS_APP / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # launcher and self_test import bundle_config by name, as in the frozen app
    spec.loader.exec_module(mod)
    return mod


bc = _load("bundle_config")


# ------------------------------------------------------------------ bundle_config
def test_bundle_id_is_the_qsettings_domain_of_the_theme_choice():
    from audio_translator import gui_theme

    assert bc.BUNDLE_ID == f"com.{gui_theme.PREFS_ORG}.{gui_theme.PREFS_APP}" == "com.audio-translator.gui"


def test_info_plist_keys():
    plist = bc.info_plist("0.1.0", "131", "abc1234")
    assert plist["CFBundleIdentifier"] == bc.BUNDLE_ID
    assert plist["CFBundleName"] == plist["CFBundleDisplayName"] == "Audio Translator"
    assert plist["CFBundleShortVersionString"] == "0.1.0" and plist["CFBundleVersion"] == "131"
    assert plist["ATGitCommit"] == "abc1234"
    assert plist["LSMinimumSystemVersion"] == "14.0"
    assert plist["NSMicrophoneUsageDescription"].strip()
    assert plist["NSAppSleepDisabled"] is True
    assert "NSRequiresAquaSystemAppearance" not in plist  # "Theo hệ thống" follows dark mode


def test_version_is_the_pyproject_version_and_names_the_dmg():
    import tomllib

    want = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert bc.version() == want
    assert bc.dmg_name(want) == f"AudioTranslator-{want}-arm64.dmg"


def test_every_resource_the_app_reads_is_a_collected_data_file():
    from audio_translator import gui_theme, languages

    collected = {p.resolve() for p in bc.package_data_files()}
    wanted = {gui_theme.FONT_DIR / name for name in
              ("BeVietnamPro-Regular.ttf", "BeVietnamPro-Medium.ttf", "BeVietnamPro-SemiBold.ttf", "OFL.txt")}
    for lang in languages.LANGUAGES.values():
        wanted |= {languages.RESOURCE_DIR / n for n in (lang.hallucinations, lang.junk_tokens) if n}
    for pair in languages.PAIRS.values():
        if pair.glossary:
            wanted.add(languages.RESOURCE_DIR / pair.glossary)
    assert {p.resolve() for p in wanted} <= collected
    assert len(wanted) == 13  # 3 fonts + OFL, 6 glossaries, 3 lists (plan §4)
    assert not [p for p in collected if p.suffix in (".py", ".pyc")]


def test_keep_entry_leaves_out_unused_qt():
    keep = bc.keep_entry
    assert keep("PySide6/Qt/lib/QtCore.framework/Versions/A/QtCore")
    assert keep("PySide6/Qt/lib/QtDBus.framework/Resources/Info.plist")
    assert not keep("PySide6/Qt/lib/QtQml.framework/Versions/A/QtQml")
    assert not keep("PySide6/Qt/lib/QtPdf.framework")
    assert keep("PySide6/Qt/plugins/platforms/libqcocoa.dylib")
    assert keep("PySide6/Qt/plugins/styles/libqmacstyle.dylib")
    for plugin in ("platforms/libqoffscreen.dylib", "imageformats/libqpdf.dylib", "iconengines/libqsvgicon.dylib",
                   "platforminputcontexts/libqtvirtualkeyboardplugin.dylib"):
        assert not keep(f"PySide6/Qt/plugins/{plugin}")
    assert not keep("PySide6/Qt/translations/qtbase_vi.qm")
    for other in ("audio_translator/glossary_vi_en.tsv", "faster_whisper/assets/silero_vad_v6.onnx",
                  "_sounddevice_data/portaudio-binaries/libportaudio.dylib", "PySide6/QtWidgets.abi3.so",
                  "certifi/cacert.pem"):
        assert keep(other)


def test_a_symlink_into_a_left_out_library_is_left_out_too():
    assert not bc.keep_toc_entry(("QtQml", "PySide6/Qt/lib/QtQml.framework/Versions/A/QtQml", "SYMLINK"))
    assert bc.keep_toc_entry(("QtCore", "PySide6/Qt/lib/QtCore.framework/Versions/A/QtCore", "SYMLINK"))
    assert bc.keep_toc_entry(("audio_translator/x.tsv", "/src/x.tsv", "DATA"))


def test_forbidden_libraries_are_never_kept():
    for name in ("QtWebEngineCore", "QtPdf", "QtQml", "QtQuick", "QtVirtualKeyboard"):
        assert not bc.keep_entry(f"PySide6/Qt/lib/{name}.framework/Versions/A/{name}")
        assert any(name.startswith(f) for f in bc.FORBIDDEN_IN_APP)
    assert {"PySide6.QtQml", "PySide6.QtWebEngineCore", "lxml", "tkinter"} <= set(bc.EXCLUDED_MODULES)


def test_spec_uses_the_shared_configuration():
    spec = (MACOS_APP / "audio_translator.spec").read_text(encoding="utf-8")
    for needle in ("bc.keep_toc_entry", "bc.EXCLUDED_MODULES", "bc.info_plist", "bc.BUNDLE_ID", '"X utf8"',
                   'collect_data_files("audio_translator")', 'collect_data_files("faster_whisper")',
                   "codesign_identity=None", "launcher.py"):
        assert needle in spec, needle


def test_build_outputs_are_ignored_by_git():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert "build/" in ignored and "dist/" in ignored


# ------------------------------------------------------------------ launcher
launcher = _load("launcher")
self_test = _load("self_test")
NOW = __import__("datetime").datetime(2026, 12, 19, 9, 5, 7)
LOGS = Path("/logs")


def test_launched_by_macos_means_launchd_is_the_parent():
    assert launcher.launched_by_macos(1)
    assert not launcher.launched_by_macos(4242)


def test_opened_by_macos_the_gui_gets_a_new_dated_latency_log():
    args, mode = launcher.split_args([], by_macos=True, directory=LOGS, now=NOW)
    assert args == ["--latency-log", "/logs/latency_20261219_090507.csv"] and mode is None
    args, _ = launcher.split_args(["--translator", "google"], by_macos=True, directory=LOGS, now=NOW)
    assert args[:2] == ["--translator", "google"] and args[2] == "--latency-log"


@pytest.mark.parametrize("argv", [["--latency-log", "/x.csv"], ["--latency-log=/x.csv"], ["--cli", "--list-devices"]])
def test_no_latency_log_added_when_one_is_given_or_for_the_cli(argv):
    assert launcher.split_args(argv, by_macos=True, directory=LOGS, now=NOW) == (argv, None)


def test_from_terminal_the_arguments_stay_as_given():
    assert launcher.split_args(["--ns", "logmmse"], by_macos=False, directory=LOGS, now=NOW) == (["--ns", "logmmse"], None)


def test_self_test_and_psn_arguments_are_the_launchers_own():
    assert launcher.split_args(["--self-test"], by_macos=True, directory=LOGS, now=NOW) == ([], "basic")
    assert launcher.split_args(["--self-test=net"], by_macos=False, directory=LOGS, now=NOW) == ([], "net")
    args, mode = launcher.split_args(["-psn_0_12345"], by_macos=True, directory=LOGS, now=NOW)
    assert "-psn_0_12345" not in args and mode is None


def test_utf8_locale_only_when_there_is_none():
    env: dict = {}
    assert launcher.ensure_utf8_locale(env) and env == {"LC_CTYPE": "UTF-8"}
    for given in ({"LANG": "vi_VN.UTF-8"}, {"LC_ALL": "C"}, {"LC_CTYPE": "UTF-8"}):
        env = dict(given)
        assert not launcher.ensure_utf8_locale(env) and env == given


def test_app_log_is_rotated_once_too_large(tmp_path):
    log = tmp_path / "app.log"
    assert not launcher.rotate_log(log, limit=10)  # missing
    log.write_text("short")
    assert not launcher.rotate_log(log, limit=10) and log.exists()
    (tmp_path / "app.log.1").write_text("older")
    log.write_text("x" * 11)
    assert launcher.rotate_log(log, limit=10)
    assert not log.exists() and (tmp_path / "app.log.1").read_text() == "x" * 11


def test_redirect_output_sends_python_and_native_output_to_the_log(tmp_path):
    import subprocess

    log = tmp_path / "logs" / "app.log"
    code = ("import os, sys; sys.path.insert(0, sys.argv[1]); import launcher, pathlib;"
            "launcher.redirect_output(pathlib.Path(sys.argv[2])); print('python stdout');"
            "print('python stderr', file=sys.stderr); os.write(2, b'native fd 2\\n'); sys.stdout.flush()")
    r = subprocess.run([sys.executable, "-c", code, str(MACOS_APP), str(log)], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout == "" and r.stderr == ""
    assert log.read_text().splitlines() == ["python stdout", "python stderr", "native fd 2"]


def test_header_names_version_build_commit_and_arguments():
    line = launcher.header({"CFBundleShortVersionString": "0.1.0", "CFBundleVersion": "131", "ATGitCommit": "abc1234"},
                           ["--latency-log", "/x.csv"], NOW)
    assert line.startswith("=== 2026-12-19 09:05:07 Audio Translator 0.1.0 (build 131, abc1234), macOS ")
    assert line.endswith("args ['--latency-log', '/x.csv']")


def test_self_test_mode_runs_the_checks_and_nothing_else(monkeypatch):
    seen = []
    monkeypatch.setattr(self_test, "run", lambda mode: seen.append(mode) or 7)
    monkeypatch.setattr(launcher, "redirect_output", lambda path: pytest.fail("no redirect in self-test mode"))
    assert launcher.main(["--self-test=net"]) == 7 and seen == ["net"]


def test_an_exception_out_of_main_is_logged_and_returns_1(monkeypatch, capsys):
    import audio_translator.__main__ as app

    def boom(argv):
        raise RuntimeError("start failed")

    monkeypatch.setattr(app, "main", boom)
    monkeypatch.setattr(launcher, "launched_by_macos", lambda ppid=None: False)
    monkeypatch.setattr(launcher, "show_error", lambda path: pytest.fail("no dialog from Terminal"))
    assert launcher.main(["--cli"]) == 1
    assert "RuntimeError: start failed" in capsys.readouterr().err


def test_freeze_support_runs_before_main():
    text = (MACOS_APP / "launcher.py").read_text(encoding="utf-8")
    block = text[text.index('if __name__ == "__main__":'):]
    assert block.index("multiprocessing.freeze_support()") < block.index("sys.exit(main())")


# ------------------------------------------------------------------ self_test
def test_channel_models_are_the_seven_of_the_six_channels():
    assert self_test.channel_models() == [
        ("asr", "phowhisper-small"), ("restore", "vibert-capu"), ("argos", "translate-vi_en-1_9"),
        ("asr", "small.en"), ("argos", "translate-en_vi-1_9"), ("mt", "nllb-600m"), ("mt", "m2m100-418m")]


def test_models_present_or_missing_in_the_cache_folders(tmp_path):
    models, argos = tmp_path / "models", tmp_path / "argos"
    for name in ("phowhisper-small", "nllb-600m"):
        (models / f"{name}-ct2").mkdir(parents=True)
        (models / f"{name}-ct2" / "model.bin").write_bytes(b"")
    (argos / "translate-vi_en-1_9").mkdir(parents=True)
    (argos / "translate-vi_en-1_9" / "metadata.json").write_text("{}")
    where = dict(models_root=models, argos_root=argos, hf_cached=lambda name: name == "small.en")
    have, missing = self_test.models_line(**where)
    assert have == ["phowhisper-small", "translate-vi_en-1_9", "small.en", "nllb-600m"]
    assert missing == ["vibert-capu", "translate-en_vi-1_9", "m2m100-418m"]
    with pytest.raises(ValueError):
        self_test.model_present("tts", "x", **where)


def _checks(*results):
    def make(r):
        def fn():
            if isinstance(r, BaseException):
                raise r
            return r
        return fn
    return [(f"c{i}", make(r)) for i, r in enumerate(results)]


def test_run_reports_each_check_and_fails_on_an_error(monkeypatch):
    import io

    monkeypatch.setattr(self_test, "CHECKS", _checks("fine", self_test.Skip("no model"), AssertionError("broken")))
    out = io.StringIO()
    assert self_test.run("basic", out=out) == 1
    lines = out.getvalue().splitlines()
    assert lines[0].startswith("OK     c0: fine")
    assert lines[1].startswith("BỎ QUA c1: no model")
    assert lines[2].startswith("LỖI    c2: AssertionError: broken")
    assert lines[3].startswith("LỖI: 3 mục, 1 lỗi")


def test_run_passes_with_skips_and_net_adds_the_network_checks(monkeypatch):
    import io

    monkeypatch.setattr(self_test, "CHECKS", _checks("fine", self_test.Skip("not in a bundle")))
    monkeypatch.setattr(self_test, "NET_CHECKS", _checks("edge ok"))
    out = io.StringIO()
    assert self_test.run("basic", out=out) == 0 and "XONG: 2 mục, 0 lỗi" in out.getvalue()
    out = io.StringIO()
    assert self_test.run("net", out=out) == 0 and "XONG: 3 mục, 0 lỗi" in out.getvalue()
    assert self_test.run("other", out=io.StringIO()) == 2


def test_bundle_paths_check_is_skipped_outside_the_bundle(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    with pytest.raises(self_test.Skip):
        self_test.check_bundle_paths()
