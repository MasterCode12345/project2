"""The macOS bundle (plan-packaging.md): its configuration, launcher and self-test. PyInstaller is not needed."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MACOS_APP = ROOT / "macos_app"


def _load(name: str, file: str | None = None):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, MACOS_APP / f"{file or name}.py")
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


# ------------------------------------------------------------------ make_icon
make_icon = _load("make_icon")


def test_icon_has_the_ten_sizes_iconutil_expects():
    names = [make_icon.iconset_name(n, scale) for n, scale in make_icon.SIZES]
    assert names == [f"icon_{n}x{n}{suffix}.png" for n in (16, 32, 128, 256, 512) for suffix in ("", "@2x")]


def test_icon_is_the_channel_blue_with_white_bubbles_on_a_transparent_canvas():
    from PySide6.QtGui import QColor

    from audio_translator.gui_theme import THEMES

    assert make_icon.ACCENT == THEMES["dark"]["accent"]
    img = make_icon.draw(256)
    assert (img.width(), img.height()) == (256, 256)
    assert img.pixelColor(0, 0).alpha() == 0  # outside the rounded square
    assert img.pixelColor(65, 100) == QColor("#FFFFFF")  # inside the back bubble
    bottom, accent = img.pixelColor(75, 220), QColor(make_icon.ACCENT)
    assert max(abs(bottom.red() - accent.red()), abs(bottom.green() - accent.green()),
               abs(bottom.blue() - accent.blue())) <= 8


@pytest.mark.skipif(sys.platform != "darwin", reason="iconutil is macOS only")
def test_make_icns_writes_an_icns(tmp_path):
    icns = make_icon.make_icns(tmp_path)
    assert icns == tmp_path / "AppIcon.icns" and icns.read_bytes()[:4] == b"icns"
    assert len(list((tmp_path / "AppIcon.iconset").glob("*.png"))) == 10


# ------------------------------------------------------------------ build
build = _load("macos_build", "build")
MACHO = bytes.fromhex("cffaedfe") + b"\0" * 28
SECURITY_OUT = """Policy: Code Signing
  Matching identities
  1) 0123456789ABCDEF0123456789ABCDEF01234567 "Audio Translator Dev" (CSSMERR_TP_NOT_TRUSTED)
  2) FEDCBA9876543210FEDCBA9876543210FEDCBA98 "Apple Development: someone (X1)"
     2 identities found

  Valid identities only
  1) FEDCBA9876543210FEDCBA9876543210FEDCBA98 "Apple Development: someone (X1)"
     1 valid identities found
"""


def test_identities_include_an_untrusted_self_signed_certificate_once_each():
    assert build.parse_identities(SECURITY_OUT) == [
        ("0123456789ABCDEF0123456789ABCDEF01234567", "Audio Translator Dev"),
        ("FEDCBA9876543210FEDCBA9876543210FEDCBA98", "Apple Development: someone (X1)"),
    ]
    assert build.parse_identities("  0 identities found") == []


def _write(path: Path, data: bytes = b"data") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_signing_goes_inside_out_and_skips_links(tmp_path):
    app = tmp_path / "Audio Translator.app"
    c = app / "Contents"
    _write(c / "MacOS" / "Audio Translator", MACHO)  # signed with the bundle
    loose = [_write(c / "Frameworks" / "av" / "_core.so", MACHO), _write(c / "Frameworks" / "libpython3.12.dylib", MACHO),
             _write(c / "Resources" / "stray.dylib", MACHO)]
    _write(c / "Frameworks" / "notes.txt")
    _write(c / "Frameworks" / "fake.so", b"#!/bin/sh")
    fw = c / "Frameworks" / "PySide6" / "Qt" / "lib" / "QtCore.framework"
    _write(fw / "Versions" / "A" / "QtCore", MACHO)
    (c / "Frameworks" / "QtCore").symlink_to("PySide6/Qt/lib/QtCore.framework/Versions/A/QtCore")
    (c / "Frameworks" / "res").symlink_to("../Resources", target_is_directory=True)
    files, frameworks = build.signing_order(app)
    assert files == sorted(loose)
    assert frameworks == [fw]


AD_HOC_INFO = """Identifier=com.audio-translator.gui
CodeDirectory v=20400 size=24273 flags=0x2(adhoc) hashes=752+3 location=embedded
Signature=adhoc
# designated => cdhash H"12cd9e7bcce23d812801b3536388c537bc7c09cd"
"""
CERT_INFO = """Identifier=com.audio-translator.gui
CodeDirectory v=20400 size=24273 flags=0x0(none) hashes=752+3 location=embedded
Authority=Audio Translator Dev
designated => identifier "com.audio-translator.gui" and certificate leaf = H"0123456789abcdef0123456789abcdef01234567"
"""


def test_designated_requirement_in_both_forms():
    assert build.designated(AD_HOC_INFO) == 'cdhash H"12cd9e7bcce23d812801b3536388c537bc7c09cd"'
    assert build.designated(CERT_INFO).startswith('identifier "com.audio-translator.gui" and certificate leaf')
    assert build.designated("Identifier=x") == ""


def test_signature_checks():
    assert build.check_signature(AD_HOC_INFO, None) == []
    assert build.check_signature(CERT_INFO, "Audio Translator Dev") == []
    # signed with the certificate but the requirement is this build's hash: the mic grant would not last
    assert any("quyền micro" in p for p in build.check_signature(
        CERT_INFO.replace(build.designated(CERT_INFO), 'cdhash H"00"'), "Audio Translator Dev"))
    assert any("Authority" in p for p in build.check_signature(AD_HOC_INFO, "Audio Translator Dev"))
    assert any("ad-hoc" in p for p in build.check_signature(CERT_INFO, None))
    assert any("hardened runtime" in p for p in build.check_signature(
        AD_HOC_INFO.replace("flags=0x2(adhoc)", "flags=0x10002(adhoc,runtime)"), None))
    assert any("Identifier" in p for p in build.check_signature(AD_HOC_INFO.replace(bc.BUNDLE_ID, "Python"), None))


def test_missing_data_files_names_what_is_not_in_resources(tmp_path):
    app = tmp_path / "Audio Translator.app"
    res = app / "Contents" / "Resources"
    data = bc.package_data_files()
    for p in data[1:]:
        _write(res / "audio_translator" / p.relative_to(bc.PACKAGE_DIR))
    _write(res / "faster_whisper" / "assets" / "silero_vad_v6.onnx")
    assert build.missing_data_files(app) == [str(Path("audio_translator") / data[0].relative_to(bc.PACKAGE_DIR))]
    (res / "faster_whisper" / "assets" / "silero_vad_v6.onnx").unlink()
    assert str(Path("faster_whisper/assets/silero_vad_v6.onnx")) in build.missing_data_files(app)


def test_plist_problems():
    expected = bc.info_plist("0.1.0", "133", "abc1234")
    good = {**expected, "CFBundleIconFile": "AppIcon.icns", "CFBundleExecutable": "Audio Translator"}
    assert build.plist_problems(good, expected) == []
    assert build.plist_problems({**good, "LSMinimumSystemVersion": "10.13"}, expected) == [
        "LSMinimumSystemVersion = '10.13', cần '14.0'"]
    assert len(build.plist_problems({**good, "NSRequiresAquaSystemAppearance": True}, expected)) == 1
    assert build.plist_problems({k: v for k, v in good.items() if k != "CFBundleIconFile"}, expected) == [
        "không có CFBundleIconFile"]


def test_forbidden_libraries_and_dangling_links_are_found(tmp_path):
    app = tmp_path / "Audio Translator.app"
    fw = app / "Contents" / "Frameworks"
    _write(fw / "PySide6" / "Qt" / "lib" / "QtCore.framework" / "QtCore", MACHO)
    assert build.forbidden_paths(app) == [] and build.dangling_symlinks(app) == []
    _write(fw / "PySide6" / "Qt" / "lib" / "QtQml.framework" / "QtQml", MACHO)
    _write(fw / "lxml" / "etree.so", MACHO)
    (fw / "QtPdf").symlink_to("PySide6/Qt/lib/QtPdf.framework/Versions/A/QtPdf")
    found = build.forbidden_paths(app)
    assert "Contents/Frameworks/lxml" in found and "Contents/Frameworks/QtPdf" in found
    assert any(f.endswith("QtQml.framework") for f in found)
    assert build.dangling_symlinks(app) == ["Contents/Frameworks/QtPdf"]


@pytest.mark.skipif(sys.platform != "darwin", reason="ditto is macOS only")
def test_dmg_folder_has_the_app_a_link_to_applications_and_the_readme(tmp_path):
    app = tmp_path / "dist" / "Audio Translator.app"
    _write(app / "Contents" / "MacOS" / "Audio Translator", MACHO)
    (app / "Contents" / "Frameworks").mkdir()
    (app / "Contents" / "Frameworks" / "res").symlink_to("../Resources", target_is_directory=True)
    staging = tmp_path / "dmg"
    _write(staging / "old.txt")  # left over from an earlier build
    build.stage_dmg(app, staging)
    assert sorted(p.name for p in staging.iterdir()) == sorted(["Applications", "Audio Translator.app", build.README_IN_DMG])
    assert (staging / "Applications").is_symlink() and str((staging / "Applications").readlink()) == "/Applications"
    assert (staging / "Audio Translator.app" / "Contents" / "Frameworks" / "res").is_symlink()
    raw = (staging / build.README_IN_DMG).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert raw[3:].decode("utf-8") == build.README_TXT.read_text(encoding="utf-8")


def test_readme_in_the_dmg_matches_the_app():
    text = build.README_TXT.read_text(encoding="utf-8")
    assert "~/Library/Logs/Audio Translator/" in text and str(bc.LOG_DIR) == "~/Library/Logs/Audio Translator"
    assert f"macOS {bc.MIN_MACOS.split('.')[0]} trở lên" in text
    assert f"tccutil reset Microphone {bc.BUNDLE_ID}" in text and f"defaults delete {bc.BUNDLE_ID}" in text
    assert '"Mở thư mục nhật ký"' in text and "Mở thư mục nhật ký" in (MACOS_APP / "launcher.py").read_text()
    assert "brew install blackhole-2ch" in text


def test_loading_build_imports_neither_pyinstaller_nor_qt():
    """build.py checks for PyInstaller itself (to print how to run it) and draws the icon only when building."""
    import subprocess

    code = ("import importlib.util, sys; s = importlib.util.spec_from_file_location('b', sys.argv[1]); "
            "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); "
            "print(sorted(n for n in sys.modules if n.split('.')[0] in ('PyInstaller', 'PySide6', 'make_icon')))")
    r = subprocess.run([sys.executable, "-c", code, str(MACOS_APP / "build.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"
