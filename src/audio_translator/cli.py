"""Command-line front end for the orchestrator."""

from __future__ import annotations

import argparse
import signal
import sys
import threading

from .asr import LOCAL_MODELS, convert_command
from .config import ANTI_STALL_PRESETS, Settings, glossary_settings
from .denoise import NS_MODES
from .model_manager import CATALOG, NOT_DOWNLOADED
from .models import ERROR, HEALTH, RESULT, STATUS, STOPPED, Event
from .restore import APP_RESTORERS
from .segmenter import VAD_BACKENDS
from .translate import MT_MODELS


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="audio-translator --cli",
                                description="Vietnamese speech -> English speech into a virtual mic")
    p.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    p.add_argument("--input", default=None, help="input device name (substring); default: system mic")
    p.add_argument("--output", default="BlackHole", help="output device name (substring); default: BlackHole")
    p.add_argument("--list-models", action="store_true",
                   help="list Whisper models with size and download status, and exit")
    p.add_argument("--model", default=Settings().model_size, choices=list(CATALOG),
                   help=f"Whisper model (default: {Settings().model_size}, falling back to "
                        f"{Settings().asr_fallback_model} when not converted; see --list-models)")
    p.add_argument("--asr-prompt", default=None, metavar="TEXT",
                   help="Whisper initial prompt, e.g. a Vietnamese sentence with diacritics (default: none)")
    p.add_argument("--asr-filter", action=argparse.BooleanOptionalAction, default=Settings().asr_filter,
                   help="drop Whisper segments with low confidence or a known Vietnamese hallucination, "
                        "and write decoding loops once (default: on)")
    p.add_argument("--asr-threads", type=asr_threads_arg, default=Settings().asr_threads, metavar="N",
                   help=ASR_THREADS_HELP)
    p.add_argument("--asr-anti-stall", default="off", choices=list(ANTI_STALL_PRESETS),
                   help="experimental, default off: bounded decoding against ASR stalls (c4a: real-token cap, a "
                        "truncated attempt is retried; c4b: also a looping temperature-0 one); see plan-asr-anti-stall.md")
    p.add_argument("--glossary", default=None, metavar="PATH", nargs="?", const="",
                   help="use the glossary of proper names (glossary_vi_en.tsv); PATH adds your own file "
                        "(source<TAB>English per line, overrides identical terms)")
    p.add_argument("--no-glossary", dest="glossary_off", action="store_true", help="do not use the glossary")
    p.add_argument("--translator", default="offline", choices=["offline", "google", *MT_MODELS],
                   help="translation backend: offline = Argos (default), google, or a converted multilingual "
                        "model (scripts/convert_mt_model.py); offline backends fall back to google per segment")
    p.add_argument("--restore", default="auto", choices=list(APP_RESTORERS),
                   help="restore casing/punctuation of the transcript before translation: auto (default: a "
                        "converted model for the source language, else none), off, sent (capital + final "
                        "period), or vibert-capu (Vietnamese; scripts/convert_capu_model.py)")
    d = Settings()
    p.add_argument("--latency-log", default=d.latency_log, metavar="PATH",
                   help="append one CSV row per segment (stage timestamps and ms, end-to-end latency, "
                        "texts, drop reason) to PATH; summarise with eval/latency_report.py (default: off)")
    p.add_argument("--vad", default=d.vad_backend, choices=list(VAD_BACKENDS),
                   help=f"voice activity detector (default: {d.vad_backend})")
    p.add_argument("--silero-threshold", type=_unit_float, default=d.silero_threshold,
                   help=f"Silero speech probability to start speech, 0..1 (default: {d.silero_threshold})")
    p.add_argument("--pre-roll-ms", type=_pre_roll_ms, default=d.pre_roll_ms, metavar="MS",
                   help=f"audio kept before the start vote fires, 30..3000 ms (default: {d.pre_roll_ms}; the "
                        "vote itself always needs 5 voiced frames of the last 300 ms)")
    p.add_argument("--ns", default=d.ns_mode, choices=list(NS_MODES),
                   help="noise suppression before VAD/ASR (experimental; default: off)")
    p.add_argument("--ns-mix", type=_unit_float, default=d.ns_mix,
                   help=f"observation-adding weight of the raw signal, 0..1 (default: {d.ns_mix})")
    p.add_argument("--ns-gate-db", type=_gate_db, default=d.ns_gate_snr_db,
                   help=f"skip suppression above this input SNR in dB, or 'none' to always "
                        f"suppress (default: {d.ns_gate_snr_db})")
    return p


ASR_THREADS_HELP = ("CPU threads of the Whisper model (default 0 = CTranslate2's own choice, 4); "
                    "the count used is in the latency log")


def asr_threads_arg(text: str) -> int:
    """``--asr-threads`` (CLI and GUI)."""
    from .asr import parse_asr_threads

    try:
        return parse_asr_threads(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _pre_roll_ms(text: str) -> int:
    try:
        v = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None
    if not 30 <= v <= 3000:
        raise argparse.ArgumentTypeError(f"must be between 30 and 3000 ms, got {v}")
    return v


def _unit_float(text: str) -> float:
    try:
        v = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not 0.0 <= v <= 1.0:
        raise argparse.ArgumentTypeError(f"must be between 0 and 1, got {v}")
    return v


def _gate_db(text: str) -> float | None:
    if text.strip().lower() == "none":
        return None
    try:
        return float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a number of dB or 'none', got {text!r}") from None


def print_devices(out=sys.stdout) -> int:
    from .devices import list_devices

    try:
        ins, outs = list_devices("input"), list_devices("output")
    except Exception as exc:
        print(f"Cannot query audio devices: {exc}", file=sys.stderr)
        return 1
    print("Input devices:", file=out)
    for d in ins:
        print(f"  [{d.index}] {d.name} ({d.max_channels} ch, {d.samplerate:.0f} Hz)", file=out)
    print("Output devices:", file=out)
    for d in outs:
        print(f"  [{d.index}] {d.name} ({d.max_channels} ch, {d.samplerate:.0f} Hz)", file=out)
    if not any("blackhole" in d.name.lower() for d in outs):
        print("\nBlackHole not found. Install it with: brew install blackhole-2ch", file=out)
    return 0


def print_models(selected: str | None = None, manager=None, out=None) -> int:
    from .model_manager import ModelManager

    out = out or sys.stdout
    mgr = manager or ModelManager(lambda name: None)  # factory unused: nothing is loaded here
    print("Whisper models:", file=out)
    to_convert = []
    for m in mgr.models():
        mark = "*" if m.name == selected else " "
        print(f" {mark} {m.name:<17} ~{m.size_label:>7}  {m.status}", file=out)
        if m.name in LOCAL_MODELS and m.status == NOT_DOWNLOADED:
            to_convert.append(m.name)
    print("Not-downloaded hub models are fetched on first use. * = --model", file=out)
    for name in to_convert:
        print(f"'{name}' must be converted once first: {convert_command(name)}", file=out)
    return 0


LIGHT_WORDS = {"green": "XANH", "yellow": "VÀNG", "red": "ĐỎ"}


def format_event(ev: Event) -> str:
    if ev.kind == RESULT:
        lat = ev.data.get("latency")
        lat_s = f"{lat:.2f} s" if lat is not None else "n/a"
        return (f"[seg {ev.segment_id}] VI: {ev.data.get('source_text', '')}\n"
                f"          EN: {ev.data.get('text', '')}\n"
                f"          latency (first_audio_out - speech_end): {lat_s}")
    if ev.kind == HEALTH:
        d = ev.data
        line = f"[đèn] {LIGHT_WORDS.get(d.get('level'), d.get('level'))}: {d.get('reason', '')}"
        others = d.get("others") or []
        return line + (f"  (cũng: {'; '.join(others)})" if others else "")
    return f"[{ev.kind}] {ev.message}"


def main(argv: list[str] | None = None, orchestrator_factory=None) -> int:
    args = build_parser().parse_args(argv)
    if args.list_devices:
        return print_devices()
    if args.list_models:
        return print_models(args.model)

    from .orchestrator import Orchestrator

    settings = Settings(input_device=args.input, output_device=args.output, model_size=args.model,
                        asr_initial_prompt=args.asr_prompt, asr_filter=args.asr_filter, asr_threads=args.asr_threads,
                        **ANTI_STALL_PRESETS[args.asr_anti_stall],
                        **glossary_settings(args),
                        vad_backend=args.vad, silero_threshold=args.silero_threshold, pre_roll_ms=args.pre_roll_ms,
                        translator=args.translator,
                        restore=args.restore, latency_log=args.latency_log,
                        ns_mode=args.ns, ns_mix=args.ns_mix, ns_gate_snr_db=args.ns_gate_db)
    done = threading.Event()
    failed = []

    def on_event(ev: Event) -> None:
        if ev.kind == HEALTH and not ev.data.get("changed", True):
            return  # the light did not change (live numbers only): print on changes only
        print(format_event(ev), flush=True)
        if ev.kind == ERROR:
            failed.append(ev.message)
        if ev.kind == STATUS and ev.data.get("state") == STOPPED:
            done.set()

    orch = (orchestrator_factory or Orchestrator)(settings, on_event=on_event)
    interrupts = []

    def on_sigint(*_):
        interrupts.append(1)
        if len(interrupts) > 1:  # second Ctrl+C: give up waiting (e.g. during model load)
            raise KeyboardInterrupt
        print("Stopping…", flush=True)
        threading.Thread(target=orch.stop, daemon=True).start()

    prev = signal.signal(signal.SIGINT, on_sigint)
    try:
        orch.start()
        print("Speak Vietnamese. Press Ctrl+C to stop.", flush=True)
        while not done.wait(0.2):
            pass
    except KeyboardInterrupt:
        return 130
    finally:
        signal.signal(signal.SIGINT, prev)
        orch.shutdown()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
