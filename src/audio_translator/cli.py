"""Command-line front end for the orchestrator."""

from __future__ import annotations

import argparse
import signal
import sys
import threading

from .asr import ASR_HINT_CHOICES, LOCAL_MODELS, convert_command
from .config import ANTI_STALL_PRESETS, Settings, glossary_settings, tts_voice_arg
from .denoise import NS_MODES
from .languages import ASR_MODEL_LANGUAGES, LANGUAGES, PAIRS, asr_model_supports, get_language, pair_profile, ready_pairs
from .model_manager import CATALOG, NOT_DOWNLOADED
from .models import ERROR, HEALTH, RESULT, STATUS, STOPPED, Event
from .restore import APP_RESTORERS
from .segmenter import VAD_BACKENDS
from .translate import MT_MODELS
from .tts import TTS_ENGINES, TTS_FALLBACKS, TTS_POLICIES


class ParserDefault(str):
    """A ``--model`` value that comes from the parser's default, not from the user: ``parse_args``
    replaces it by the pair's model, while a model the user typed is kept (or refused)."""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="audio-translator --cli",
                                description="Speech in one language -> speech in another, into a virtual mic "
                                            "(default: Vietnamese -> English; see --list-pairs)")
    p.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    d = Settings()
    p.add_argument("--source", default=d.source_lang, choices=list(LANGUAGES),
                   help=f"language spoken into the microphone (default: {d.source_lang}); only ready pairs run")
    p.add_argument("--target", default=d.target_lang, choices=list(LANGUAGES),
                   help=f"language spoken into the virtual mic (default: {d.target_lang})")
    p.add_argument("--list-pairs", action="store_true", help="list the language pairs and whether they are ready, and exit")
    p.add_argument("--input", default=None, help="input device name (substring); default: system mic")
    p.add_argument("--output", default="BlackHole", help="output device name (substring); default: BlackHole")
    p.add_argument("--list-models", action="store_true",
                   help="list Whisper models with size and download status, and exit")
    p.add_argument("--model", default=ParserDefault(d.model_size), choices=list(CATALOG),
                   help=f"Whisper model (default: the pair's model; vi->en: {d.model_size}, falling back to "
                        f"{d.asr_fallback_model} when not converted; see --list-models). A model that cannot "
                        "recognise the source language is refused")
    p.add_argument("--asr-prompt", default=None, metavar="TEXT",
                   help="Whisper initial prompt, e.g. a Vietnamese sentence with diacritics (default: none)")
    p.add_argument("--asr-hints", default=None, choices=list(ASR_HINT_CHOICES), help=ASR_HINTS_HELP)
    p.add_argument("--asr-filter", action=argparse.BooleanOptionalAction, default=Settings().asr_filter,
                   help="drop Whisper segments with low confidence or a known Vietnamese hallucination, "
                        "and write decoding loops once (default: on)")
    p.add_argument("--asr-threads", type=asr_threads_arg, default=Settings().asr_threads, metavar="N",
                   help=ASR_THREADS_HELP)
    p.add_argument("--asr-anti-stall", default="off", choices=list(ANTI_STALL_PRESETS),
                   help="experimental, default off: bounded decoding against ASR stalls (c4a: real-token cap, a "
                        "truncated attempt is retried; c4b: also a looping temperature-0 one); see plan-asr-anti-stall.md")
    p.add_argument("--glossary", default=None, metavar="PATH", nargs="?", const="", action="append",
                   help=GLOSSARY_HELP)
    p.add_argument("--no-glossary", dest="glossary_off", action="store_true", help="do not use the glossary")
    p.add_argument("--tts-voice", type=tts_voice_arg, default=None, metavar="NAME", help=TTS_VOICE_HELP)
    p.add_argument("--tts-policy", choices=list(TTS_POLICIES), default=None, help=TTS_POLICY_HELP)
    p.add_argument("--tts-call-timeout", type=tts_call_timeout_arg, default=None, metavar="S",
                   help=TTS_CALL_TIMEOUT_HELP)
    p.add_argument("--tts-sentence-timeout", type=tts_call_timeout_arg, default=None, metavar="S",
                   help=TTS_SENTENCE_TIMEOUT_HELP)
    p.add_argument("--tts-fallback", choices=list(TTS_FALLBACKS), default=None, help=TTS_FALLBACK_HELP)
    p.add_argument("--tts-engine", choices=list(TTS_ENGINES), default=None, help=TTS_ENGINE_HELP)
    p.add_argument("--translator", default=None, choices=["offline", "google", *MT_MODELS], help=TRANSLATOR_HELP)
    p.add_argument("--restore", default="auto", choices=list(APP_RESTORERS),
                   help="restore casing/punctuation of the transcript before translation: auto (default: a "
                        "converted model for the source language, else none), off, sent (capital + final "
                        "period), or vibert-capu (Vietnamese; scripts/convert_capu_model.py)")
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI options, with the language pair checked (only ready pairs run) and ``--model`` resolved:
    absent = the pair's model; a model that cannot recognise the source language is an error (an
    explicit choice is never replaced, plan-lang-pairs.md §2)."""
    p = build_parser()
    args = p.parse_args(argv)
    if args.list_pairs:
        return args
    if (args.source, args.target) not in ready_pairs():
        prof = pair_profile(args.source, args.target)
        ready = ", ".join(f"{s}->{t}" for s, t in ready_pairs())
        p.error(f"{args.source}->{args.target} is not a ready language pair ({prof.not_ready}); ready: {ready}")
    if isinstance(args.model, ParserDefault):  # not typed: the pair's model (vi->en: the same)
        args.model = pair_profile(args.source, args.target).asr_model
    elif not asr_model_supports(args.model, args.source):
        p.error(f"--model {args.model} cannot recognise '{args.source}' (it only knows "
                f"{', '.join(ASR_MODEL_LANGUAGES[args.model])}); choose a multilingual model "
                f"(e.g. {pair_profile(args.source, args.target).asr_model}) or leave --model out")
    return args


def tts_settings(args) -> dict:
    """Settings fields from ``--tts-voice``, ``--tts-policy``, ``--tts-call-timeout``,
    ``--tts-sentence-timeout``, ``--tts-fallback`` and ``--tts-engine`` (CLI and GUI)."""
    out = {}
    voice = getattr(args, "tts_voice", None)
    if voice:
        out["tts_voice"] = voice
    policy = getattr(args, "tts_policy", None)
    if policy is not None:
        out["tts_policy"] = policy
    cap = getattr(args, "tts_call_timeout", None)
    if cap is not None:
        out["tts_call_timeout_s"] = cap  # 0 = no cap (None would mean the pair's cap)
    limit = getattr(args, "tts_sentence_timeout", None)
    if limit is not None:
        out["tts_sentence_timeout_s"] = limit  # 0 = none
    fallback = getattr(args, "tts_fallback", None)
    if fallback is not None:
        out["tts_fallback"] = fallback
    engine = getattr(args, "tts_engine", None)
    if engine is not None:
        out["tts_engine"] = engine
    return out


def tts_call_timeout_arg(text: str) -> float:
    try:
        v = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number of seconds: {text!r}") from None
    if v < 0:
        raise argparse.ArgumentTypeError("must be >= 0 (0 = no cap)")
    return v


def print_pairs(out=None) -> int:
    out = out or sys.stdout
    print("Language pairs (--source/--target):", file=out)
    for (s, t) in PAIRS:
        prof = pair_profile(s, t)
        state = "ready" if prof.ready else f"not ready: {prof.not_ready}"
        voice = f"{prof.macos_voice} (macOS)" if prof.tts_engine == "macos" else prof.tts_voice
        print(f"  {s} -> {t}  {get_language(s).name} -> {get_language(t).name}  {state}  "
              f"[translator: {prof.translator}; voice: {voice}]", file=out)
    print("Chinese, Japanese and Korean are supported as targets only, not as the language spoken into the "
          "microphone.", file=out)
    return 0


TRANSLATOR_HELP = ("translation backend (default: the pair's, see --list-pairs): offline = Argos, google, or a "
                   "converted multilingual model (scripts/convert_mt_model.py); offline backends fall back to "
                   "google per segment")
ASR_THREADS_HELP = ("CPU threads of the Whisper model (default 0 = CTranslate2's own choice, 4); "
                    "the count used is in the latency log")
ASR_HINTS_HELP = ("proper names for Whisper, English sources only (default: the pair's, verify for en→vi): "
                  "verify = no hint, but a segment whose text is near a glossary name is recognised again with "
                  "that name, kept only when it passes a check; verify_all = the same with every name in that "
                  "hint (to try); hotwords = the glossary's English terms as a list, prompt = one sentence "
                  "using them (to try); with a hint every decoding attempt keeps the usual limit of 224 "
                  "tokens; off = none (plan-en-asr-hotwords.md)")
GLOSSARY_HELP = ("use the glossary of proper names of the pair (glossary_<source>_<target>.tsv); PATH adds your "
                 "own file (source<TAB>target per line, overrides identical terms). Repeatable. A file whose "
                 "first line is '# pair: en-vi' is used for that pair only; without it, for the pair the app "
                 "starts with")
TTS_VOICE_HELP = ("Edge voice of the translation, e.g. en-US-GuyNeural (default: the pair's voice: "
                  + ", ".join(f"{lang.edge_voice} for {lang.name}" for lang in LANGUAGES.values())
                  + "); used when it speaks the target language")
TTS_POLICY_HELP = ("default: the pair's (hedge wherever Edge reads). What to do when the speech service is slow or sends no audio (at most "
                   "two requests per sentence): off = one request; retry = cancel a request without audio after "
                   "2.5 s and send one more; hedge = after 2.5 s without audio send a second request next to the "
                   "first and use whichever finishes first (plan-pair-en-vi.md §5.1)")
TTS_CALL_TIMEOUT_HELP = ("default: the pair's (5 s). Cancel a speech request that has not finished after S "
                         "seconds, even once its audio has started (0 = no cap)")
TTS_SENTENCE_TIMEOUT_HELP = ("default: the pair's. When no speech request of a sentence has audio S seconds after the "
                             "first one was sent, the backup voice (--tts-fallback macos) reads at once (0 = wait for "
                             "every request's own cap)")
TTS_FALLBACK_HELP = ("default: the pair's (macos). macos = a sentence the speech service fails to read is read by "
                     "the built-in macOS voice of the target language (offline: "
                     + ", ".join(f"{lang.macos_voice} for {lang.name}" for lang in LANGUAGES.values())
                     + "), at once after the first 'no audio' answer; off = such a sentence is dropped")
TTS_ENGINE_HELP = ("default: the pair's (--list-pairs shows the voice of each pair). "
                   "macos = the built-in macOS voice of the target language reads every sentence (offline, fast, "
                   "no request to Edge); --tts-voice, --tts-policy, --tts-call-timeout, "
                   "--tts-sentence-timeout and --tts-fallback then do nothing. edge = Edge TTS (more natural, needs the network). A macOS "
                   "voice this Mac does not have: warned once, and Edge reads instead")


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
        src = str(ev.data.get("source_lang", "vi")).upper()
        tgt = str(ev.data.get("target_lang", "en")).upper()
        return (f"[seg {ev.segment_id}] {src}: {ev.data.get('source_text', '')}\n"
                f"          {tgt}: {ev.data.get('text', '')}\n"
                f"          latency (first_audio_out - speech_end): {lat_s}")
    if ev.kind == HEALTH:
        d = ev.data
        line = f"[đèn] {LIGHT_WORDS.get(d.get('level'), d.get('level'))}: {d.get('reason', '')}"
        others = d.get("others") or []
        return line + (f"  (cũng: {'; '.join(others)})" if others else "")
    return f"[{ev.kind}] {ev.message}"


def main(argv: list[str] | None = None, orchestrator_factory=None) -> int:
    args = parse_args(argv)
    if args.list_pairs:
        return print_pairs()
    if args.list_devices:
        return print_devices()
    if args.list_models:
        return print_models(args.model)

    from .orchestrator import Orchestrator

    settings = Settings(input_device=args.input, output_device=args.output, model_size=args.model,
                        source_lang=args.source, target_lang=args.target,
                        asr_initial_prompt=args.asr_prompt, asr_hints=args.asr_hints,
                        asr_filter=args.asr_filter, asr_threads=args.asr_threads,
                        **ANTI_STALL_PRESETS[args.asr_anti_stall],
                        **glossary_settings(args), **tts_settings(args),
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
        print(f"Speak {get_language(args.source).name}. Press Ctrl+C to stop.", flush=True)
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
