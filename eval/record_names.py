"""Record your own voice reading English sentences with proper names (plan-en-asr-hotwords.md §3, §16).

Two sets, two takes each (take 1 in list order, take 2 shuffled with a fixed seed):

* ``--set design`` (default; §3): 17 sentences with names (n01-n17) and 5 traps without names
  (t01-t05), 44 clips in ``~/gr2_manual/names_en/``. The name check (``--asr-hints verify``) was
  designed on these.
* ``--set verify`` (§16): fresh sentences to check it, written before any run on them: 8 with names in
  other contexts (v01-v08) and 4 traps (t06-t09) with words a check could take for a name ("heist",
  "train in", "a national university", "University of Science and Technology"), 24 clips in
  ``~/gr2_manual/names_en_verify/``.

The microphone is opened the way the app opens it (``sounddevice.InputStream``, 16 kHz, mono,
16-bit), so the clips sound like what the app hears in a call. Each folder gets ``manifest.tsv``; an
output folder inside the repo is refused (your voice never goes into git). A run records only the
clips still missing, so Ctrl+C at any time and run again to go on.

    uv run python eval/record_names.py --list-devices
    uv run python eval/record_names.py --input "MacBook Pro Microphone"
    uv run python eval/record_names.py --set verify --input "MacBook Pro Microphone"
    uv run python eval/record_names.py --input "..." --redo n07-2     # record one clip again
    uv run python eval/record_names.py --set verify --check          # what is recorded / missing

For each clip: Enter starts, say the sentence (wait about half a second first), Enter stops; then
Enter keeps it, p plays it back, r records it again.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
import threading
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT = Path("~/gr2_manual/names_en")
VERIFY_OUT = Path("~/gr2_manual/names_en_verify")
RATE = 16000
TAKES = 2
SEED = 0
MAX_SECONDS = 60.0  # a forgotten Enter stops by itself

# (id, text, names said). Names are the glossary's English terms (glossary_en_vi.tsv), except
# "Hanoi" (n17), which is not a glossary term: it checks how "Hanoi" / "Ha Noi" comes out (§6).
SENTENCES: list[tuple[str, str, tuple[str, ...]]] = [
    ("n01", "My name is Tran Trung Nghia.", ("Tran Trung Nghia",)),
    ("n02", "Tran Trung Nghia is a final-year student.", ("Tran Trung Nghia",)),
    ("n03", "Please send the report to Tran Trung Nghia before Friday.", ("Tran Trung Nghia",)),
    ("n04", "My supervisor is Tran Hai Anh.", ("Tran Hai Anh",)),
    ("n05", "Tran Hai Anh will review our project next week.", ("Tran Hai Anh",)),
    ("n06", "I had a meeting with Mr. Tran Hai Anh this morning.", ("Tran Hai Anh",)),
    ("n07", "I study at HUST.", ("HUST",)),
    ("n08", "HUST has a very large campus.", ("HUST",)),
    ("n09", "Many of my friends from HUST work in Japan.", ("HUST",)),
    ("n10", "SoICT has many laboratories.", ("SoICT",)),
    ("n11", "I am a student of SoICT.", ("SoICT",)),
    ("n12", "SoICT is part of HUST.", ("SoICT", "HUST")),
    ("n13", "Hanoi University of Science and Technology is the largest technical university in Vietnam.",
     ("Hanoi University of Science and Technology",)),
    ("n14", "I graduated from Hanoi University of Science and Technology last year.",
     ("Hanoi University of Science and Technology",)),
    ("n15", "Vietnam National University and Hanoi University of Science and Technology work together on "
            "this project.", ("Vietnam National University", "Hanoi University of Science and Technology")),
    ("n16", "My sister studies at Vietnam National University.", ("Vietnam National University",)),
    ("n17", "I live in Hanoi with my family.", ("Hanoi",)),
    # traps: no name; words a hint could pull towards one
    ("t01", "Who will host the meeting tomorrow?", ()),
    ("t02", "I love the hustle and bustle of the city.", ()),
    ("t03", "Social media is very popular among students.", ()),
    ("t04", "The science and technology museum opens at nine.", ()),
    ("t05", "Can you check the train schedule for me?", ()),
]
# The fresh set of §16, written before any run on it: names in other contexts, and traps whose words
# the name check finds near a term when Whisper writes them right (so they test pass 2 itself).
VERIFY_SENTENCES: list[tuple[str, str, tuple[str, ...]]] = [
    ("v01", "Tran Trung Nghia will present the demo on Monday.", ("Tran Trung Nghia",)),
    ("v02", "Could you forward this email to Tran Trung Nghia?", ("Tran Trung Nghia",)),
    ("v03", "Professor Tran Hai Anh approved our proposal yesterday.", ("Tran Hai Anh",)),
    ("v04", "I asked Tran Hai Anh about the deadline.", ("Tran Hai Anh",)),
    ("v05", "Our team from HUST won the robotics contest.", ("HUST",)),
    ("v06", "Tran Hai Anh teaches several courses at SoICT.", ("Tran Hai Anh", "SoICT")),
    ("v07", "Hanoi University of Science and Technology was founded in 1956.",
     ("Hanoi University of Science and Technology",)),
    ("v08", "Her brother works at Vietnam National University.", ("Vietnam National University",)),
    # traps: no name
    ("t06", "They watched a film about a bank heist.", ()),  # heist ~ HUST (sound key)
    ("t07", "I fell asleep on the train in the morning.", ()),  # train in ~ Tran Hai Anh
    ("t08", "She studies at a national university in Japan.", ()),  # ~ Vietnam National University
    ("t09", "I visited the University of Science and Technology in Hong Kong.", ()),  # ~ Hanoi University of …
]
SETS = {"design": (SENTENCES, DEFAULT_OUT), "verify": (VERIFY_SENTENCES, VERIFY_OUT)}
NOT_GLOSSARY = {"Hanoi"}  # names said that are not glossary terms
MANIFEST_COLUMNS = ["clip", "sentence", "take", "text", "names", "device", "recorded_at", "seconds",
                    "peak_dbfs", "rms_dbfs"]


def clip_plan(takes: int = TAKES, seed: int = SEED, sentences=None) -> list[dict]:
    """The clips in recording order: take 1 in list order, later takes shuffled (fixed seed).
    ``sentences``: a set's list (default: the design set)."""
    out = []
    for take in range(1, takes + 1):
        order = list(SENTENCES if sentences is None else sentences)
        if take > 1:
            random.Random(seed + take).shuffle(order)
        for sid, text, names in order:
            out.append({"clip": f"{sid}-{take}", "sentence": sid, "take": take, "text": text, "names": names})
    return out


def check_out_dir(path: Path) -> Path:
    """The output folder, expanded; refused when it is inside the repo (recordings stay out of git)."""
    out = path.expanduser().resolve()
    if out == REPO or REPO in out.parents:
        raise SystemExit(f"Refusing to write recordings inside the repo ({out}); use e.g. {DEFAULT_OUT}")
    return out


def levels(pcm: np.ndarray, rate: int = RATE) -> dict:
    """Length, peak and RMS (dBFS) of a 16-bit clip, and what looks wrong with it."""
    x = pcm.astype(np.float64) / 32768.0
    seconds = pcm.size / rate
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    rms = float(np.sqrt(np.mean(x ** 2))) if x.size else 0.0
    db = lambda v: 20 * np.log10(v) if v > 0 else -120.0  # noqa: E731
    warnings = []
    if seconds < 1.0:
        warnings.append("rất ngắn (< 1 s): bấm Enter dừng sớm quá?")
    if peak < 10 ** (-30 / 20):
        warnings.append("rất nhỏ (đỉnh < -30 dBFS): nói gần micro hơn hoặc kiểm tra đúng micro")
    if int(np.sum(np.abs(pcm.astype(np.int32)) >= 32700)) > 10:
        warnings.append("bị vỡ tiếng (clipping): nói xa micro hơn hoặc giảm Input volume")
    return {"seconds": round(seconds, 2), "peak_dbfs": round(db(peak), 1), "rms_dbfs": round(db(rms), 1),
            "warnings": warnings}


def write_wav(path: Path, pcm: np.ndarray, rate: int = RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.ascontiguousarray(pcm, dtype="<i2").tobytes())
    tmp.replace(path)


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")


def read_manifest(out: Path) -> dict[str, dict]:
    p = out / "manifest.tsv"
    if not p.is_file():
        return {}
    with open(p, newline="", encoding="utf-8") as f:
        return {r["clip"]: r for r in csv.DictReader(f, delimiter="\t")}


def write_manifest(out: Path, rows: dict[str, dict]) -> None:
    p = out / "manifest.tsv"
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_COLUMNS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for clip in sorted(rows):
            w.writerow(rows[clip])
    tmp.replace(p)


def recorded(out: Path, clip: str, manifest: dict[str, dict]) -> bool:
    return clip in manifest and (out / f"{clip}.wav").is_file()


class Recorder:
    """The microphone, opened like the app's capture (16 kHz, mono, int16); ``start``/``stop``."""

    def __init__(self, device: int | None, stream_factory=None) -> None:
        self.device = device
        self._factory = stream_factory
        self._blocks: list[np.ndarray] = []
        self._stream = None
        self._lock = threading.Lock()

    def _callback(self, indata, frames, time_info, status) -> None:
        with self._lock:
            self._blocks.append(np.array(indata[:, 0] if np.ndim(indata) == 2 else indata, dtype=np.int16))

    def start(self) -> None:
        factory = self._factory
        if factory is None:
            import sounddevice as sd

            factory = sd.InputStream
        self._blocks = []
        self._stream = factory(device=self.device, samplerate=RATE, channels=1, dtype="int16", blocksize=480,
                               callback=self._callback)
        self._stream.start()

    def stop(self) -> np.ndarray:
        stream, self._stream = self._stream, None
        if stream is not None:
            for op in (stream.stop, stream.close):
                try:
                    op()
                except Exception:  # noqa: BLE001 - the device may be gone
                    pass
        with self._lock:
            blocks, self._blocks = self._blocks, []
        return np.concatenate(blocks) if blocks else np.zeros(0, dtype=np.int16)

    def seconds(self) -> float:
        with self._lock:
            return sum(b.size for b in self._blocks) / RATE


def play(pcm: np.ndarray) -> None:
    import sounddevice as sd

    sd.play(pcm, RATE)
    sd.wait()


def record_one(item: dict, rec: Recorder, ask, show, player) -> np.ndarray | None:
    """One clip: None = skipped. Raises KeyboardInterrupt on q."""
    while True:
        a = ask("  Enter = bắt đầu ghi · s = bỏ qua · q = thoát: ").strip().lower()
        if a == "q":
            raise KeyboardInterrupt
        if a == "s":
            return None
        rec.start()
        try:
            ask("  ● Đang ghi… nói câu trên, xong thì bấm Enter: ")
        finally:
            pcm = rec.stop()
        if pcm.size > MAX_SECONDS * RATE:
            pcm = pcm[: int(MAX_SECONDS * RATE)]
        lv = levels(pcm)
        show(f"  {lv['seconds']:.1f} s · đỉnh {lv['peak_dbfs']:.1f} dBFS · RMS {lv['rms_dbfs']:.1f} dBFS")
        for w in lv["warnings"]:
            show(f"  ⚠ {w}")
        while True:
            b = ask("  Enter = giữ · p = nghe lại · r = ghi lại: ").strip().lower()
            if b == "p":
                player(pcm)
                continue
            if b == "r":
                break
            return pcm


def run(out: Path, rec: Recorder, device_name: str, *, redo: set[str] = frozenset(), takes: int = TAKES,
        ask=input, show=print, player=play, now=lambda: datetime.now().isoformat(timespec="seconds"),
        sentences=None) -> int:
    """Record every missing clip (and the ``redo`` ones). Returns the number of clips saved."""
    out.mkdir(parents=True, exist_ok=True)
    plan = clip_plan(takes, sentences=sentences)
    known = {p["clip"] for p in plan}
    unknown = set(redo) - known
    if unknown:
        raise SystemExit(f"--redo: unknown clip(s) {', '.join(sorted(unknown))} (e.g. n07-2)")
    manifest = read_manifest(out)
    todo = [p for p in plan if p["clip"] in redo or not recorded(out, p["clip"], manifest)]
    show(f"Thư mục: {out} · micro: {device_name} · cần ghi {len(todo)}/{len(plan)} file")
    saved = 0
    try:
        for k, item in enumerate(todo, 1):
            show("")
            show(f"[{k}/{len(todo)}] {item['clip']} (lần {item['take']}/{takes})")
            show(f"    {item['text']}")
            pcm = record_one(item, rec, ask, show, player)
            if pcm is None:
                continue
            write_wav(out / f"{item['clip']}.wav", pcm)
            lv = levels(pcm)
            manifest[item["clip"]] = {
                "clip": item["clip"], "sentence": item["sentence"], "take": item["take"], "text": item["text"],
                "names": ";".join(item["names"]), "device": device_name, "recorded_at": now(),
                "seconds": lv["seconds"], "peak_dbfs": lv["peak_dbfs"], "rms_dbfs": lv["rms_dbfs"]}
            write_manifest(out, manifest)
            saved += 1
    except KeyboardInterrupt:
        rec.stop()
        show("")
        show("Đã dừng. Chạy lại lệnh này để ghi tiếp những file còn thiếu.")
    left = sum(not recorded(out, p["clip"], manifest) for p in plan)
    show(f"Đã lưu {saved} file; còn thiếu {left}/{len(plan)}.")
    return saved


def check(out: Path, takes: int = TAKES, show=print, sentences=None) -> int:
    """List what is recorded and what is missing; returns the number missing."""
    manifest = read_manifest(out)
    missing = 0
    plan = clip_plan(takes, sentences=sentences)
    for p in plan:
        row = manifest.get(p["clip"])
        if recorded(out, p["clip"], manifest):
            warn = levels(read_wav(out / f"{p['clip']}.wav"))["warnings"]
            show(f"  ok      {p['clip']:6s} {float(row['seconds']):5.1f} s  {row['peak_dbfs']:>6s} dBFS"
                 f"{'  ⚠ ' + '; '.join(warn) if warn else ''}")
        else:
            missing += 1
            show(f"  THIẾU   {p['clip']:6s} {p['text']}")
    show(f"{len(plan) - missing}/{len(plan)} file đã ghi trong {out}")
    return missing


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--list-devices", action="store_true", help="list the input devices and exit")
    p.add_argument("--input", default=None, help="input device (name or part of it; default: the system's)")
    p.add_argument("--set", dest="set_name", choices=list(SETS), default="design",
                   help="design = the 44 clips of §3 (default); verify = the 24 fresh clips of §16")
    p.add_argument("--out", type=Path, default=None,
                   help=f"output folder (default {DEFAULT_OUT}, or {VERIFY_OUT} with --set verify)")
    p.add_argument("--redo", action="append", default=[], metavar="CLIP", help="record a clip again, e.g. n07-2")
    p.add_argument("--check", action="store_true", help="list recorded and missing clips")
    args = p.parse_args(argv)

    sys.path.insert(0, str(REPO / "src"))
    if args.list_devices:
        from audio_translator.devices import list_devices

        for d in list_devices("input"):
            print(f"  {d.name}  ({d.max_channels} kênh, {d.samplerate:.0f} Hz)")
        return 0
    sentences, default_out = SETS[args.set_name]
    out = check_out_dir(args.out or default_out)
    if args.check:
        return 1 if check(out, sentences=sentences) else 0
    from audio_translator.devices import resolve_device

    dev = resolve_device(args.input, "input")
    if "blackhole" in dev.name.lower():
        raise SystemExit(f"'{dev.name}' is the app's virtual microphone, not yours: choose your real "
                         "microphone with --input (see --list-devices)")
    run(out, Recorder(dev.index), dev.name, redo=set(args.redo), sentences=sentences)
    return 0


if __name__ == "__main__":
    sys.exit(main())
