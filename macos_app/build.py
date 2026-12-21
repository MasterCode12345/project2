"""The one build command of Audio Translator.app and its .dmg (plan-packaging.md §10.1):

    uv run --group package python macos_app/build.py [--no-dmg] [--no-smoke] [--sign NAME]

1. checks the machine, 2. draws the icon, 3. runs PyInstaller with audio_translator.spec, 4. signs (the
"Audio Translator Dev" certificate when the login keychain has it, otherwise PyInstaller's ad-hoc signature stays)
and verifies, 5. checks what is inside, 6. runs the bundle's --self-test, 7. makes and checks the DMG,
8. prints sizes and the DMG's sha256. Writes build/ and dist/ only (both git-ignored).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bundle_config as bc  # noqa: E402

REPO = bc.REPO
BUILD = REPO / "build"
DIST = REPO / "dist"
SPEC = HERE / "audio_translator.spec"
README_TXT = HERE / "doc_truoc_khi_cai.txt"
README_IN_DMG = "Đọc trước khi cài.txt"
SMOKE_TIMEOUT_S = 120
CODESIGN_BATCH = 100  # paths per codesign call
MACHO_MAGIC = {
    bytes.fromhex(m) for m in ("cffaedfe", "cefaedfe", "feedfacf", "feedface", "cafebabe", "bebafeca")
}
CERT_GUIDE = "docs/build_app.md, mục \"Chứng chỉ tự tạo\""


class BuildError(Exception):
    pass


def step(n: int, title: str) -> None:
    print(f"\n[{n}/8] {title}", flush=True)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, **kw)


def app_path() -> Path:
    return DIST / f"{bc.APP_NAME}.app"


# ------------------------------------------------------------------ 1. machine
def check_machine() -> None:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise BuildError(f"cần macOS trên chip Apple, máy này là {platform.system()} {platform.machine()}")
    if sys.version_info[:2] != (3, 12):
        raise BuildError(f"cần Python 3.12 của .venv, đang chạy {platform.python_version()}")
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        raise BuildError("chưa có PyInstaller: chạy bằng  uv run --group package python macos_app/build.py") from None
    free_gb = shutil.disk_usage(REPO).free / 1e9
    if free_gb < 2:
        raise BuildError(f"ổ chỉ còn {free_gb:.1f} GB, cần khoảng 2 GB cho build/ và dist/")


# ------------------------------------------------------------------ 4. signing
_IDENTITY = re.compile(r'^\s*\d+\)\s+([0-9A-F]{40})\s+"([^"]+)"', re.M)


def parse_identities(text: str) -> list[tuple[str, str]]:
    """(sha-1, name) of every code-signing identity ``security find-identity -p codesigning`` lists, in order,
    each once. Without -v, so an untrusted self-signed certificate (CSSMERR_TP_NOT_TRUSTED) is listed too:
    codesign signs with it all the same."""
    seen: dict[str, str] = {}
    for sha, name in _IDENTITY.findall(text):
        seen.setdefault(sha, name)
    return list(seen.items())


def find_identity(name: str) -> list[str]:
    r = run(["security", "find-identity", "-p", "codesigning"], capture_output=True)
    return [sha for sha, n in parse_identities(r.stdout) if n == name]


def is_macho(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) in MACHO_MAGIC
    except OSError:
        return False


def signing_order(app: Path) -> tuple[list[Path], list[Path]]:
    """What to sign before the bundle itself, inside out: the loose Mach-O files (not inside a .framework, not
    the main executable, which the bundle's signature covers), then the .framework bundles. Symlinks are skipped:
    Contents/Frameworks and Contents/Resources link into each other."""
    main_exe = app / "Contents" / "MacOS" / bc.APP_NAME
    loose: list[Path] = []
    frameworks: list[Path] = []
    for root, dirs, files in os.walk(app):
        here = Path(root)
        for d in list(dirs):
            if (here / d).is_symlink():
                dirs.remove(d)
            elif d.endswith(".framework"):
                frameworks.append(here / d)
                dirs.remove(d)  # the framework is signed as one bundle
        for f in files:
            p = here / f
            if not p.is_symlink() and p != main_exe and is_macho(p):
                loose.append(p)
    return sorted(loose), sorted(frameworks)


def codesign(identity: str, paths: list[Path]) -> None:
    # No --options=runtime (hardened runtime would block the microphone without an entitlement) and no timestamp
    # (Apple's timestamp server only serves Apple certificates).
    for i in range(0, len(paths), CODESIGN_BATCH):
        r = run(["codesign", "--force", "--timestamp=none", "--sign", identity, *map(str, paths[i:i + CODESIGN_BATCH])],
                capture_output=True)
        if r.returncode != 0:
            hint = ""
            if "errSecInternalComponent" in r.stderr or "User interaction is not allowed" in r.stderr:
                hint = (" (keychain bị khóa hoặc đã bấm Từ chối ở hộp hỏi quyền dùng khóa; chạy lại từ Terminal "
                        f"trên máy, bấm \"Luôn cho phép\"; xem {CERT_GUIDE})")
            raise BuildError(f"codesign lỗi{hint}:\n{r.stderr.strip()}")


def sign_app(app: Path, identity: str) -> None:
    loose, frameworks = signing_order(app)
    codesign(identity, loose)
    codesign(identity, frameworks)
    codesign(identity, [app])
    print(f"  đã ký {len(loose)} file, {len(frameworks)} framework và app")


def signature_info(app: Path) -> str:
    """``codesign -dvv -r-`` output (details on stderr, the designated requirement on stdout)."""
    r = run(["codesign", "-dvv", "-r-", str(app)], capture_output=True)
    return r.stderr + r.stdout


def designated(info: str) -> str:
    """The designated requirement in ``signature_info`` ("cdhash …" for ad-hoc, which codesign prints as a
    comment because it is implicit)."""
    for ln in info.splitlines():
        if "designated =>" in ln:
            return ln.split("designated =>", 1)[1].strip()
    return ""


def check_signature(info: str, certificate: str | None) -> list[str]:
    """Problems in ``signature_info``. With a certificate the designated requirement must name the bundle id and
    the certificate (that is what keeps the microphone grant across builds), not this build's cdhash."""
    problems = []
    if f"Identifier={bc.BUNDLE_ID}" not in info:
        problems.append(f"Identifier không phải {bc.BUNDLE_ID}")
    if re.search(r"flags=0x[0-9a-f]+\([^)]*runtime", info):
        problems.append("hardened runtime đang bật (micro sẽ bị chặn)")
    if certificate is None:
        if "Signature=adhoc" not in info:
            problems.append("không phải chữ ký ad-hoc")
    else:
        if f"Authority={certificate}" not in info:
            problems.append(f"không có Authority={certificate}")
        dr = designated(info)
        if f'identifier "{bc.BUNDLE_ID}"' not in dr or "cdhash" in dr or "certificate" not in dr:
            problems.append(f"yêu cầu chữ ký không giữ được quyền micro: {dr or '(không có)'}")
    return problems


def verify_signature(app: Path) -> None:
    r = run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)], capture_output=True)
    if r.returncode != 0:
        raise BuildError(f"codesign --verify lỗi:\n{r.stderr.strip()}")


# ------------------------------------------------------------------ 5. contents
def missing_data_files(app: Path, package_dir: Path = bc.PACKAGE_DIR) -> list[str]:
    """Package data files (and Silero's model) that are not at their place in Contents/Resources."""
    res = app / "Contents" / "Resources"
    wanted = [Path("audio_translator") / p.relative_to(package_dir) for p in bc.package_data_files(package_dir)]
    wanted.append(Path("faster_whisper") / "assets" / "silero_vad_v6.onnx")
    return [str(w) for w in wanted if not (res / w).is_file()]


def plist_problems(plist: dict, expected: dict) -> list[str]:
    problems = [f"{k} = {plist.get(k)!r}, cần {v!r}" for k, v in expected.items() if plist.get(k) != v]
    if "NSRequiresAquaSystemAppearance" in plist:
        problems.append("có NSRequiresAquaSystemAppearance (chế độ tối sẽ không theo hệ thống)")
    if not plist.get("CFBundleIconFile"):
        problems.append("không có CFBundleIconFile")
    return problems


def forbidden_paths(app: Path) -> list[str]:
    found = []
    for root, dirs, files in os.walk(app):
        for name in dirs + files:
            rel = str((Path(root) / name).relative_to(app))
            if any(f in rel for f in bc.FORBIDDEN_IN_APP):
                found.append(rel)
    return sorted(found)


def dangling_symlinks(app: Path) -> list[str]:
    out = []
    for root, dirs, files in os.walk(app):
        for name in dirs + files:
            p = Path(root) / name
            if p.is_symlink() and not p.exists():
                out.append(str(p.relative_to(app)))
    return sorted(out)


_RPATH_QT = re.compile(r"@rpath/(Qt\w+)\.framework/")


def qt_link_problems(app: Path) -> list[str]:
    """Every @rpath Qt library that a PySide6 module, plugin or Qt library links to must be one that is kept."""
    pyside = app / "Contents" / "Frameworks" / "PySide6"
    lib = pyside / "Qt" / "lib"
    problems = []
    for p in sorted(pyside.rglob("*")):
        if p.is_symlink() or not p.is_file() or not is_macho(p):
            continue
        r = run(["otool", "-L", str(p)], capture_output=True)
        for name in sorted(set(_RPATH_QT.findall(r.stdout))):
            if name not in bc.QT_FRAMEWORKS_KEPT or not (lib / f"{name}.framework").is_dir():
                problems.append(f"{p.relative_to(app)} cần {name}")
    return problems


def check_contents(app: Path, expected_plist: dict) -> None:
    plist = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    icon = app / "Contents" / "Resources" / str(plist.get("CFBundleIconFile", ""))
    problems = (
        [f"thiếu file dữ liệu {m}" for m in missing_data_files(app)]
        + [f"Info.plist: {p}" for p in plist_problems(plist, expected_plist)]
        + ([] if icon.is_file() else [f"không có file icon {icon.name}"])
        + [f"không được có trong app: {f}" for f in forbidden_paths(app)]
        + [f"liên kết hỏng: {s}" for s in dangling_symlinks(app)]
        + qt_link_problems(app)
    )
    if problems:
        raise BuildError("nội dung app chưa đúng:\n  " + "\n  ".join(problems))
    n = len(bc.package_data_files()) + 1
    print(f"  đủ {n} file dữ liệu, Info.plist đúng, không có thư viện bị loại, không có liên kết hỏng")


# ------------------------------------------------------------------ 6. smoke
def smoke(app: Path) -> None:
    exe = app / "Contents" / "MacOS" / bc.APP_NAME
    # A session of its own: on timeout the whole group goes (a child left behind would keep the bundle busy).
    proc = subprocess.Popen([str(exe), "--self-test"], start_new_session=True)
    try:
        code = proc.wait(timeout=SMOKE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        raise BuildError(f"--self-test quá {SMOKE_TIMEOUT_S} s") from None
    if code != 0:
        raise BuildError(f"--self-test trả mã {code}")


# ------------------------------------------------------------------ 7. DMG
def stage_dmg(app: Path, staging: Path) -> None:
    """The DMG's folder: the app, a link to /Applications, "Đọc trước khi cài.txt" (UTF-8 with BOM, so TextEdit
    reads the Vietnamese right whatever its encoding setting)."""
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    run(["ditto", str(app), str(staging / app.name)], check=True)
    (staging / "Applications").symlink_to("/Applications")
    (staging / README_IN_DMG).write_text(README_TXT.read_text(encoding="utf-8"), encoding="utf-8-sig")


def make_dmg(app: Path, version: str) -> Path:
    staging = BUILD / "dmg"
    stage_dmg(app, staging)
    verify_signature(staging / app.name)
    dmg = DIST / bc.dmg_name(version)
    run(["hdiutil", "create", "-volname", bc.APP_NAME, "-srcfolder", str(staging), "-fs", "HFS+",
         "-format", "ULFO", "-ov", "-quiet", str(dmg)], check=True)
    run(["hdiutil", "verify", "-quiet", str(dmg)], check=True)
    check_mounted_dmg(dmg, app.name)
    shutil.rmtree(staging)
    return dmg


def check_mounted_dmg(dmg: Path, app_name: str) -> None:
    """Mounts the DMG read-only (not in Finder) and checks what a user will see in it."""
    mount = BUILD / "dmg-mount"
    mount.mkdir(parents=True, exist_ok=True)
    run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-quiet", "-mountpoint", str(mount), str(dmg)],
        check=True)
    try:
        # HFS+ keeps names decomposed (NFD): compare composed.
        names = sorted(_nfc(p.name) for p in mount.iterdir() if not p.name.startswith("."))
        want = sorted(_nfc(n) for n in (app_name, "Applications", README_IN_DMG))
        if names != want:
            raise BuildError(f"DMG chứa {names}, cần {want}")
        verify_signature(mount / app_name)
    finally:
        run(["hdiutil", "detach", "-quiet", str(mount)], check=False)


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


# ------------------------------------------------------------------ 8. report
def du_mb(path: Path) -> float:
    r = run(["du", "-sk", str(path)], capture_output=True, check=True)
    return int(r.stdout.split()[0]) / 1024


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ main
def build(args: argparse.Namespace) -> int:
    t0 = time.monotonic()
    step(1, "Kiểm máy")
    check_machine()
    version, build_no, commit = bc.version(), bc.build_number(), bc.git_commit()
    print(f"  {bc.APP_NAME} {version} (build {build_no}, commit {commit}), Python {platform.python_version()}, "
          f"macOS {platform.mac_ver()[0]}")
    if commit.endswith("+"):
        print("  lưu ý: thư mục làm việc còn thay đổi chưa commit (ATGitCommit có dấu +)")
    certificate = None
    if args.sign != "-":
        found = find_identity(args.sign)
        if found:
            certificate = found[0]
            if len(found) > 1:
                print(f"  lưu ý: có {len(found)} chứng chỉ tên \"{args.sign}\"; dùng {certificate[:8]}…, "
                      "nên xóa bớt để quyền micro không đổi giữa các lần build")
        elif args.sign != bc.SIGN_IDENTITY:
            raise BuildError(f"không thấy chứng chỉ ký mã \"{args.sign}\" trong keychain")
        else:
            print(f"  chưa có chứng chỉ \"{bc.SIGN_IDENTITY}\": ký ad-hoc (mỗi lần build lại, macOS hỏi lại quyền "
                  f"micro); cách tạo: {CERT_GUIDE}")

    step(2, "Vẽ icon")
    from make_icon import make_icns

    icns = make_icns(BUILD / "icon")
    print(f"  {icns.relative_to(REPO)}")

    step(3, "PyInstaller")
    env = dict(os.environ, AT_ICON=str(icns))
    run([sys.executable, "-m", "PyInstaller", str(SPEC), "--noconfirm", "--clean", "--log-level=WARN",
         "--distpath", str(DIST), "--workpath", str(BUILD / "pyinstaller")], check=True, cwd=REPO, env=env)
    shutil.rmtree(DIST / bc.APP_NAME, ignore_errors=True)  # the onedir folder BUNDLE copied from
    app = app_path()
    print(f"  {app.relative_to(REPO)}")

    step(4, "Ký và kiểm chữ ký")
    if certificate:
        print(f"  ký bằng \"{args.sign}\" ({certificate[:8]}…); nếu macOS hỏi quyền dùng khóa: nhập mật khẩu máy, "
              "bấm \"Luôn cho phép\"")
        sign_app(app, certificate)
    elif args.sign == "-":
        sign_app(app, "-")
    else:
        print("  giữ chữ ký ad-hoc của PyInstaller")
    verify_signature(app)
    info = signature_info(app)
    problems = check_signature(info, args.sign if certificate else None)
    if problems:
        raise BuildError("chữ ký chưa đúng: " + "; ".join(problems))
    print(f"  codesign --verify --deep --strict: được\n  yêu cầu chữ ký: {designated(info)}")

    step(5, "Kiểm nội dung")
    check_contents(app, bc.info_plist(version, build_no, commit))

    step(6, "Smoke test (--self-test của app)")
    if args.no_smoke:
        print("  bỏ qua (--no-smoke)")
    else:
        smoke(app)

    step(7, "DMG")
    dmg = None
    if args.no_dmg:
        print("  bỏ qua (--no-dmg)")
    else:
        dmg = make_dmg(app, version)
        print(f"  {dmg.relative_to(REPO)}: hdiutil verify được, app trong DMG có chữ ký hợp lệ")

    step(8, "Kết quả")
    print(f"  {app.relative_to(REPO)}: {du_mb(app):.0f} MB")
    if dmg:
        print(f"  {dmg.relative_to(REPO)}: {dmg.stat().st_size / 1e6:.1f} MB\n  sha256 {sha256(dmg)}")
    print(f"  xong sau {time.monotonic() - t0:.0f} s")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=f"Build {bc.APP_NAME}.app và file .dmg")
    p.add_argument("--no-dmg", action="store_true", help="không tạo DMG")
    p.add_argument("--no-smoke", action="store_true", help="không chạy --self-test của app")
    p.add_argument("--sign", default=bc.SIGN_IDENTITY, metavar="NAME",
                   help=f"tên chứng chỉ ký mã (mặc định \"{bc.SIGN_IDENTITY}\", không có thì ad-hoc); "
                        "\"-\" = ký lại ad-hoc")
    args = p.parse_args(argv)
    try:
        return build(args)
    except BuildError as e:
        print(f"\nLỖI: {e}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as e:
        print(f"\nLỖI: lệnh {' '.join(map(str, e.cmd))} trả mã {e.returncode}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
