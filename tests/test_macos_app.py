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
