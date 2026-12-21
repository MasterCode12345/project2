# PyInstaller spec of Audio Translator.app (plan-packaging.md). Build with the one command
#     uv run --group package python macos_app/build.py
# which sets AT_ICON (the .icns it draws) and signs the bundle afterwards.
#
# onedir + BUNDLE, arm64. Data files keep their place next to the code (PyInstaller links
# Contents/Frameworks/audio_translator to Contents/Resources/audio_translator), so every Path(__file__) of
# src/ reads them unchanged. PyInstaller signs ad-hoc here: given an identity it would also turn on the hardened
# runtime, which blocks the microphone without an entitlement; build.py signs with the certificate itself.
import os
import sys

from PyInstaller.utils.hooks import collect_data_files

HERE = os.path.dirname(os.path.abspath(SPEC))  # noqa: F821 (PyInstaller defines SPEC)
sys.path.insert(0, HERE)
import bundle_config as bc  # noqa: E402

datas = collect_data_files("audio_translator") + collect_data_files("faster_whisper")  # + silero_vad_v6.onnx

a = Analysis(  # noqa: F821
    [os.path.join(HERE, "launcher.py")],
    pathex=[str(bc.REPO / "src"), HERE],
    datas=datas,
    excludes=bc.EXCLUDED_MODULES,
)
a.binaries = [e for e in a.binaries if bc.keep_toc_entry(e)]
a.datas = [e for e in a.datas if bc.keep_toc_entry(e)]

pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [("X utf8", None, "OPTION")],  # UTF-8 mode: Finder gives the app no LANG
    exclude_binaries=True,
    name=bc.APP_NAME,
    console=False,
    target_arch=bc.ARCH,
    codesign_identity=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name=bc.APP_NAME)  # noqa: F821
app = BUNDLE(  # noqa: F821
    coll,
    name=f"{bc.APP_NAME}.app",
    icon=os.environ.get("AT_ICON") or None,
    bundle_identifier=bc.BUNDLE_ID,
    version=bc.version(),
    info_plist=bc.info_plist(bc.version(), bc.build_number(), bc.git_commit()),
)
