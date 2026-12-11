"""Replay recordings through a real session and compare two code trees (vi->en and en->vi must not change).

``run`` feeds clips to the real ``Orchestrator`` (Silero VAD, ModelManager + the pair's model, ASR
filter, restorer, glossary, Argos from the app's cache); only the devices and the TTS are fakes, and
Google raises (a fallback is visible). It writes the transcript and translation of every segment,
the session's configuration and the latency log. ``compare`` diffs two such runs.

* ``asr``: VIVOS test utterances (round-robin over speakers, sorted ids) as audio;
* ``mt``: the sentences of ``eval/data/mt_custom_vi_en.tsv`` through the same MT chain (scripted ASR,
  energy VAD on a tone).

``--pair en-vi`` replays English instead: FLEURS en test recordings as audio, the sentences of
``eval/data/mt_glossary_en_vi.tsv`` as text.

An ``asr`` run also writes ``decode_asr.tsv``: for every decoded window the hash of the audio given to
the recogniser, every attempt (temperature, tokens, average log-prob), the final temperature (the last
attempt) and the temperature of the attempt whose text was kept. They can differ: when every attempt
fails, faster-whisper keeps the best one and reports the last temperature. Temperature 0 is a beam
search; above 0 the text is sampled with a random seed, so it can differ between two runs of one tree.
``decodes A B …`` prints, for the clips whose text differs between the runs, those values per run.

The fake mic feeds only the queued frames, never filler silence: Silero scores 512-sample windows,
so extra 480-sample frames would shift them and the segments would differ between runs.

Same script, two trees (the import path decides which code runs)::

    PYTHONPATH=<main checkout>/src uv run --group eval python eval/session_replay.py run asr /tmp/replay/main
    PYTHONPATH=src uv run --group eval python eval/session_replay.py run asr /tmp/replay/branch
    uv run --group eval python eval/session_replay.py compare /tmp/replay/main /tmp/replay/branch
"""

from __future__ import annotations

import argparse
import collections
import csv
import filecmp
import hashlib
import json
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
FRAME = 480
FEED_PERIOD = 0.01  # 30 ms frames fed every 10 ms (3x real time)
# latency-log columns that are times (they differ between any two runs)
TIMING = {"wall_time", "health_max", "health_reason", "health_reasons", "speech_start", "speech_end", "segmented",
          "asr_start", "asr_end", "mt_start", "restored", "mt_end", "tts_start", "tts_end", "first_audio_out",
          "segment_ms", "asr_wait_ms", "asr_ms", "mt_wait_ms", "restore_ms", "mt_ms", "tts_wait_ms", "tts_ms",
          "playout_wait_ms", "e2e_ms"}


class InStream:
    def __init__(self, q, **kw):
        self.q, self.callback = q, kw["callback"]
        self.active, self._run, self.last_callback = False, False, None

    def start(self):
        self.active = self._run = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self._run:
            if self.q:
                self.callback(self.q.popleft().reshape(-1, 1), FRAME, None, None)
            time.sleep(FEED_PERIOD)

    def stop(self):
        self._run = False
        self.active = False

    def close(self):
        pass


class OutStream:
    def __init__(self, **kw):
        self.callback, self.channels = kw["callback"], kw["channels"]
        self.active, self._run = False, False

    def start(self):
        self.active = self._run = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self._run:
            self.callback(np.zeros((256, self.channels), dtype=np.float32), 256, None, None)
            time.sleep(0.002)

    def stop(self):
        self._run = False
        self.active = False

    def close(self):
        pass


class FakeTTS:
    def supports(self, lang):
        return True

    def synthesize(self, text):
        return np.full(2400, 0.1, dtype=np.float32), 24000


DECODE_COLUMNS = ["clip", "call", "window", "hotwords", "audio_sha1", "samples", "n_attempts", "attempts",
                  "final_temperature", "kept_temperature", "text"]


class DecodeProbe:
    """Records faster-whisper's decoding attempts from outside (no change to the code under test)."""

    def __init__(self) -> None:
        self.clip, self.rows = "", []
        self._call, self._window, self._audio, self._undo = 0, 0, ("", 0, ""), []

    def install(self) -> None:
        from faster_whisper import WhisperModel

        from audio_translator.asr import WhisperASR

        probe, segs, gen = self, WhisperASR.transcribe_segments, WhisperModel.generate_with_fallback

        def transcribe_segments(self, audio, sample_rate, *a, **kw):
            probe._call, probe._window = probe._call + 1, 0
            prompting = a[0] if a else kw.get("prompting")
            hot = getattr(self._prompting if prompting is None else prompting, "hotwords", None)
            probe._audio = (hashlib.sha1(audio.tobytes()).hexdigest()[:12], len(audio), "yes" if hot else "no")
            return segs(self, audio, sample_rate, *a, **kw)

        def generate_with_fallback(self, encoder_output, prompt, tokenizer, options):
            attempts, inner = [], self.model

            class Tap:
                def __getattr__(self, name):
                    return getattr(inner, name)

                def generate(self, *a, **kw):
                    out = inner.generate(*a, **kw)
                    attempts.append((float(kw.get("sampling_temperature", 0.0) or 0.0), out[0]))
                    return out

            self.model = Tap()
            try:
                out = gen(self, encoder_output, prompt, tokenizer, options)
            finally:
                self.model = inner
            probe.add(attempts, out, tokenizer)
            return out

        WhisperASR.transcribe_segments, WhisperModel.generate_with_fallback = transcribe_segments, generate_with_fallback
        self._undo = [(WhisperASR, "transcribe_segments", segs), (WhisperModel, "generate_with_fallback", gen)]

    def uninstall(self) -> None:
        for owner, name, value in self._undo:
            setattr(owner, name, value)
        self._undo = []

    def add(self, attempts, out, tokenizer) -> None:
        self._window += 1
        sha, samples, hot = self._audio
        told = []
        for t, r in attempts:
            n = len(r.sequences_ids[0])
            told.append(f"{t:.1f}:{n}:{r.scores[0] * n / (n + 1):.3f}")
        kept = next((t for t, r in attempts if r is out[0]), None)
        text = " ".join(tokenizer.decode(out[0].sequences_ids[0]).split())
        self.rows.append(dict(zip(DECODE_COLUMNS, [
            self.clip, self._call, self._window, hot, sha, samples, len(attempts), " ".join(told),
            f"{out[2]:.1f}", "" if kept is None else f"{kept:.1f}", text])))

    def write(self, path: Path) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, DECODE_COLUMNS, delimiter="\t")
            w.writeheader()
            w.writerows(self.rows)


class NoGoogle:
    def translate(self, text):
        raise RuntimeError("Google must not be used in a replay")


class ScriptedASR:
    next = ""

    def load(self):
        pass

    def transcribe(self, audio, rate):
        return self.next


def energy_vad(frame: bytes, rate: int) -> bool:
    x = np.frombuffer(frame, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(x * x))) > 500.0


def vivos_clips(vivos: Path, n: int) -> list[str]:
    by_spk = collections.defaultdict(list)
    for line in (vivos / "prompts.txt").read_text(encoding="utf-8").splitlines():
        uid = line.split(" ", 1)[0]
        by_spk[uid.split("_")[0]].append(uid)
    spks = sorted(by_spk)
    for s in spks:
        by_spk[s].sort()
    out, i = [], 0
    while len(out) < n and i < max(len(v) for v in by_spk.values()):
        for s in spks:
            if i < len(by_spk[s]) and len(out) < n:
                out.append(by_spk[s][i])
        i += 1
    return out


def read_wav(vivos: Path, uid: str) -> np.ndarray:
    with wave.open(str(vivos / "waves" / uid.split("_")[0] / f"{uid}.wav")) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def frames_of(pcm: np.ndarray) -> list[np.ndarray]:
    pcm = np.concatenate([pcm, np.zeros((-len(pcm)) % FRAME, dtype=np.int16)])
    return [pcm[i:i + FRAME].copy() for i in range(0, len(pcm), FRAME)]


def silence(seconds: float) -> list[np.ndarray]:
    return [np.zeros(FRAME, dtype=np.int16) for _ in range(int(seconds * 1000 / 30))]


def fleurs_clips(root: Path, n: int) -> list[tuple[str, np.ndarray]]:
    """The first recording of each of the first ``n`` sentence ids of a FLEURS ``test.tsv``."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import denoise_bench as db

    seen, out = set(), []
    for line in (root / "test.tsv").read_text(encoding="utf-8").splitlines():
        cols = line.split("\t")
        if cols[0] not in seen and len(out) < n:
            seen.add(cols[0])
            pcm = np.clip(np.rint(db.read_wav(root / "test" / cols[1])), -32768, 32767).astype(np.int16)
            out.append((cols[1], pcm))
    return out


def run(mode: str, out_dir: Path, vivos: Path, n_clips: int, pair: str = "vi-en",
        fleurs_en: Path = Path("~/data/fleurs_en")) -> int:
    import audio_translator
    from audio_translator.config import Settings
    from audio_translator.devices import DeviceInfo
    from audio_translator.models import ERROR, INFO, RESULT, RUNNING, WARNING
    from audio_translator.orchestrator import Orchestrator

    out_dir.mkdir(parents=True, exist_ok=True)
    print("audio_translator from", audio_translator.__file__, flush=True)
    q = collections.deque()
    events, outcomes, lock = [], {}, threading.Lock()

    def on_event(ev):
        with lock:
            events.append(ev)
            if ev.segment_id is not None and ev.kind in (RESULT, INFO, WARNING, ERROR):
                outcomes.setdefault(ev.segment_id, []).append(ev)

    def resolver(name, kind):
        return DeviceInfo(0, "Fake Mic", 16000.0, 1) if kind == "input" else DeviceInfo(1, "BlackHole 2ch", 48000.0, 2)

    kw = dict(input_stream_factory=lambda **k: InStream(q, **k), output_stream_factory=lambda **k: OutStream(**k),
              device_resolver=resolver, on_event=on_event, synthesizer=FakeTTS(),
              google_translator_factory=lambda s, t: NoGoogle())
    # the fake mic stays quiet between clips: the device watchdog must not take that for an unplugged mic
    source, target = pair.split("-")
    s = Settings(latency_log=str(out_dir / f"latency_{mode}.csv"), device_watchdog_s=1e6, source_lang=source,
                 target_lang=target)
    asr = None
    if mode == "mt":
        asr = ScriptedASR()
        kw.update(asr=asr, vad_factory=lambda aggr: energy_vad)
    probe = DecodeProbe()
    if mode == "asr":
        probe.install()
    orch = Orchestrator(s, **kw)
    assert orch.start(None, "BlackHole")
    t0 = time.monotonic()
    while orch.state != RUNNING:
        if orch.state == "stopped" or time.monotonic() - t0 > 300:
            print("\n".join(f"{e.kind}: {e.message}" for e in events))
            raise SystemExit("session did not start")
        time.sleep(0.05)

    if mode == "asr" and source == "en":
        items = [(uid, frames_of(pcm)) for uid, pcm in fleurs_clips(fleurs_en.expanduser(), n_clips)]
    elif mode == "asr":
        items = [(uid, frames_of(read_wav(vivos, uid))) for uid in vivos_clips(vivos, n_clips)]
    else:
        sentences = "mt_custom_vi_en.tsv" if source == "vi" else "mt_glossary_en_vi.tsv"
        rows = [line.split("\t") for line in (REPO / "eval/data" / sentences).read_text(encoding="utf-8")
                .splitlines() if line and not line.startswith("#") and not line.startswith("id\t")]
        tone = [(8000 * np.sin(2 * np.pi * 220 * (np.arange(FRAME) + i * FRAME) / 16000)).astype(np.int16)
                for i in range(15)]
        items = [((r[0], r[3]), tone) for r in rows]

    lines = []
    for item, frames in items:
        uid = item if mode == "asr" else item[0]
        if mode == "mt":
            asr.next = item[1]
        start_seg = orch._seg_counter
        probe.clip = uid
        q.extend(silence(1.0) + frames + silence(1.2))
        t0 = time.monotonic()
        while True:
            time.sleep(0.05)
            if q or orch._frames_q.qsize():
                continue
            time.sleep(0.3)  # let the segment worker finish the last frame
            n = orch._seg_counter
            with lock:
                done = [sid for sid in range(start_seg + 1, n + 1) if sid in outcomes]
            if len(done) == n - start_seg:
                time.sleep(0.2)
                break
            if time.monotonic() - t0 > 180:
                lines.append(f"{uid}\tTIMEOUT")
                break
        with lock:
            for k, sid in enumerate(range(start_seg + 1, orch._seg_counter + 1), 1):
                for ev in outcomes.get(sid, []):
                    if ev.kind == RESULT:
                        lines.append(f"{uid}\t{k}\tplayed\t{ev.data['source_text']}\t{ev.data['text']}")
                    else:
                        lines.append(f"{uid}\t{k}\t{ev.kind}\t{ev.message}")
            if orch._seg_counter == start_seg:
                lines.append(f"{uid}\t0\tno_segment")
        print(lines[-1][:150], flush=True)

    # the session's configuration, read while it still runs
    rec = orch._asr
    filt = getattr(rec, "segment_filter", None)
    off = orch._offline_tr
    off = off[1] if isinstance(off, tuple) else off
    mt = orch._mt
    conf = {
        "model_running": orch._pinned,
        "asr_language": getattr(rec, "language", None),
        "blacklist_n": len(filt.blacklist) if filt else None,
        "blacklist_sha1": hashlib.sha1("\n".join(filt.blacklist).encode()).hexdigest() if filt else None,
        "junk_tokens": list(filt.junk_tokens) if filt else None,
        "restorer": orch._restorer_model[0] if orch._restorer_model else None,
        "glossary_terms": len(mt.glossary) if mt is not None else None,
        "glossary_form": getattr(mt, "form", None),
        "argos_package_dir": str(getattr(off, "package_dir", None)),
        "stats": orch.stats(),
    }
    orch.stop()
    orch.wait_until_stopped(10)
    orch.shutdown()
    o2 = Orchestrator(Settings(source_lang=source, target_lang=target), asr=ScriptedASR(), translator=NoGoogle())
    try:
        o2._components()
    except TypeError:  # since feat/lang-pairs the pair profile is passed
        from audio_translator.languages import pair_profile
        o2._components(pair_profile(source, target))
    conf["tts_voice"] = o2._synth.voice
    conf["speech"] = str(getattr(o2, "_speech", None))
    conf["warnings_without_segment"] = [e.message for e in events if e.kind == WARNING and e.segment_id is None]
    (out_dir / f"{mode}.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if mode == "asr":
        probe.uninstall()
        probe.write(out_dir / "decode_asr.tsv")
    (out_dir / f"config_{mode}.json").write_text(json.dumps(conf, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(conf, ensure_ascii=False))
    return 0


def decodes(runs: list[Path]) -> int:
    """The clips whose transcript or translation is not the same in every run, with their attempts."""
    text, deco = {}, {}
    for d in runs:
        by = collections.defaultdict(list)
        for line in (d / "asr.tsv").read_text(encoding="utf-8").splitlines():
            by[line.split("\t")[0]].append(line)
        text[d] = by
        with open(d / "decode_asr.tsv", newline="", encoding="utf-8") as f:
            rows = collections.defaultdict(list)
            for r in csv.DictReader(f, delimiter="\t"):
                rows[r["clip"]].append(r)
        deco[d] = rows
    clips = list(dict.fromkeys(c for d in runs for c in text[d]))
    differ = [c for c in clips if len({tuple(text[d][c]) for d in runs}) > 1]
    retried = [c for c in clips if any(float(r["final_temperature"]) > 0 for d in runs for r in deco[d][c])]
    audio = [c for c in clips if len({tuple(r["audio_sha1"] for r in deco[d][c] if r["window"] == "1") for d in runs}) > 1]
    print(f"{len(clips)} clips, {len(runs)} runs: {len(differ)} with a different text {differ}; "
          f"{len(retried)} decoded again at a temperature > 0 in some run {retried}; "
          f"{len(audio)} where the recogniser got different audio {audio}")
    for c in dict.fromkeys(differ + retried):
        print(f"== {c}{' (text differs)' if c in differ else ''}")
        for d in runs:
            for r in deco[d][c]:
                print(f"  {d.name:16} call {r['call']} window {r['window']} audio {r['audio_sha1']} "
                      f"attempts {r['n_attempts']} [{r['attempts']}] final T {r['final_temperature']} "
                      f"kept T {r['kept_temperature']} | {r['text'][-60:]}")
    return 0


def _rows(p: Path):
    with open(p, newline="", encoding="utf-8") as f:
        r = list(csv.reader(f))
    return r[0], r[1:]


def compare(a: Path, b: Path) -> int:
    """0 when the transcripts, translations, configurations and non-timing latency columns are the
    same (columns ``b`` adds at the end are listed, not compared)."""
    same_all = True
    for name in ("asr.tsv", "mt.tsv", "config_asr.json", "config_mt.json"):
        fa, fb = a / name, b / name
        if not fa.exists() and not fb.exists():
            continue
        same = fa.exists() and fb.exists() and filecmp.cmp(fa, fb, shallow=False)
        same_all &= same
        n = len(fa.read_text(encoding="utf-8").splitlines()) if fa.exists() else 0
        print(f"  {name:16} {'IDENTICAL' if same else 'DIFFERENT'} ({n} lines)")
        if not same and fa.exists() and fb.exists():
            la, lb = fa.read_text(encoding="utf-8").splitlines(), fb.read_text(encoding="utf-8").splitlines()
            for x, y in [(x, y) for x, y in zip(la, lb) if x != y][:10]:
                print("    -", x, "\n    +", y)
            if len(la) != len(lb):
                print(f"    lines: {len(la)} vs {len(lb)}")
    for mode in ("asr", "mt"):
        pa, pb = a / f"latency_{mode}.csv", b / f"latency_{mode}.csv"
        if not (pa.exists() and pb.exists()):
            continue
        ha, ra = _rows(pa)
        hb, rb = _rows(pb)
        extra = hb[len(ha):]
        prefix_ok = hb[:len(ha)] == ha
        keep = [i for i, c in enumerate(ha) if c not in TIMING]
        diffs = [(k, ha[i], x[i], y[i]) for k, (x, y) in enumerate(zip(ra, rb)) for i in keep if x[i] != y[i]]
        extra_vals = {c: sorted({y[len(ha) + j] for y in rb}) for j, c in enumerate(extra)}
        ok = prefix_ok and not diffs and len(ra) == len(rb)
        same_all &= ok
        print(f"  latency_{mode}: rows {len(ra)} vs {len(rb)}; old columns in place: {prefix_ok}; "
              f"added columns: {extra_vals}; non-timing differences: {len(diffs)}")
        for d in diffs[:10]:
            print("    ", d)
    print("SAME" if same_all else "DIFFERENT")
    return 0 if same_all else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="replay through a real session")
    r.add_argument("mode", choices=["asr", "mt"])
    r.add_argument("out_dir", type=Path)
    r.add_argument("--vivos-dir", type=Path, default=Path("~/data/vivos/test"), help="VIVOS test dir")
    r.add_argument("--clips", type=int, default=50)
    r.add_argument("--pair", choices=["vi-en", "en-vi"], default="vi-en")
    r.add_argument("--fleurs-en", type=Path, default=Path("~/data/fleurs_en"), help="recordings of --pair en-vi")
    c = sub.add_parser("compare", help="diff two runs (0 = same)")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)
    d = sub.add_parser("decodes", help="the decoding attempts of the clips that differ between several asr runs")
    d.add_argument("runs", type=Path, nargs="+")
    args = p.parse_args(argv)
    if args.cmd == "decodes":
        return decodes(args.runs)
    if args.cmd == "run":
        return run(args.mode, args.out_dir, args.vivos_dir.expanduser(), args.clips, args.pair, args.fleurs_en)
    return compare(args.a, args.b)


if __name__ == "__main__":
    sys.exit(main())
