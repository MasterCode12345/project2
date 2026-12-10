"""M6: text-to-speech behind an adapter protocol."""

from __future__ import annotations

import asyncio
import contextlib
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Awaitable, Callable, NamedTuple, Protocol

import numpy as np


class Synthesizer(Protocol):
    def supports(self, lang: str) -> bool: ...

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        """Return (float32 mono PCM, sample_rate)."""
        ...


def decode_mp3(data: bytes, sample_rate: int = 24000) -> np.ndarray:
    import miniaudio

    decoded = miniaudio.decode(
        data, output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=sample_rate
    )
    return np.asarray(decoded.samples, dtype=np.float32)


TTS_POLICIES = ("off", "retry", "hedge")
# What to do with a segment whose requests all failed: "off" = drop it; "macos" = read it with a
# built-in macOS voice (MacSayTTS, offline) instead.
TTS_FALLBACKS = ("off", "macos")
# Which engine reads the translation: "edge" = Edge TTS (network); "macos" = a built-in macOS voice
# (MacSayTTS, offline: no request to the service, no policy, no backup voice). The macOS voice of
# each language is ``languages.Language.macos_voice``.
TTS_ENGINES = ("edge", "macos")


class NoAudio(RuntimeError):
    """The service answered without any audio."""


class FirstAudioTimeout(RuntimeError):
    """No audio within the deadline of the request (the request was cancelled)."""

    def __init__(self, seconds: float) -> None:
        super().__init__(f"no audio within {seconds:g} s")
        self.seconds = seconds


class CallTimeout(RuntimeError):
    """The request did not finish within its cap, audio started or not (it was cancelled)."""

    def __init__(self, seconds: float) -> None:
        super().__init__(f"not finished within {seconds:g} s")
        self.seconds = seconds


class SentenceTimeout(RuntimeError):
    """No running request had audio this long after the sentence's first request started (all of them were
    cancelled: the backup voice reads)."""

    def __init__(self, seconds: float) -> None:
        super().__init__(f"no audio from any request within {seconds:g} s")
        self.seconds = seconds


class Attempt(NamedTuple):
    """One request of a segment: what came of it, how long it ran, why it was sent, when."""

    outcome: str  # "ok", "NoAudioReceived", "timeout 2.5 s", "cap 5 s", "no audio 5 s", "cancelled", an error class
    ms: float
    kind: str = ""  # "" (the first request), "retry", "hedge", "fallback" (the backup voice)
    at_ms: float = 0.0  # when it was sent, after the first request started
    first_audio_ms: float | None = None  # its first audio, after it was sent; None = none came (benches)


class TTSFailed(RuntimeError):
    """Every request of a segment failed (or it was no longer wanted); ``attempts`` lists them."""

    def __init__(self, attempts: list[Attempt], last: BaseException) -> None:
        super().__init__(str(last))
        self.attempts = attempts
        self.last = last


def failure_label(exc: BaseException) -> str:
    """Short name of a TTS failure for the logs: ``NoAudioReceived``, ``timeout 2.5 s``, ``cap 5 s``…"""
    if isinstance(exc, FirstAudioTimeout):
        return f"timeout {exc.seconds:g} s"
    if isinstance(exc, CallTimeout):
        return f"cap {exc.seconds:g} s"
    if isinstance(exc, SentenceTimeout):
        return f"no audio {exc.seconds:g} s"
    if isinstance(exc, NoAudio) or type(exc).__name__ == "NoAudioReceived":
        return "NoAudioReceived"
    return type(exc).__name__


def is_no_audio(exc: BaseException | None) -> bool:
    """The service answered and closed without any audio (edge-tts ``NoAudioReceived``)."""
    return isinstance(exc, NoAudio) or type(exc).__name__ == "NoAudioReceived"


def retryable(exc: BaseException) -> bool:
    """A failure that another request can fix: the service answered with no audio (edge-tts
    ``NoAudioReceived``), sent none before the deadline, or did not finish within the cap.
    Network/configuration errors are not."""
    return isinstance(exc, (NoAudio, FirstAudioTimeout, CallTimeout)) or type(exc).__name__ == "NoAudioReceived"


def format_attempts(attempts) -> str:
    """``"NoAudioReceived 2894 ms; retry ok 931 ms"`` / ``"cancelled 3410 ms; hedge@2500 ok 912 ms"``
    (latency log ``detail``)."""
    parts = []
    for a in (Attempt(*x) for x in attempts):
        tag = "hedge@%.0f " % a.at_ms if a.kind == "hedge" else (f"{a.kind} " if a.kind else "")
        parts.append(f"{tag}{a.outcome} {a.ms:.0f} ms")
    return "; ".join(parts)


def extra_requests(attempts) -> int:
    """Requests sent to the service after the first one (retries and hedges; not the backup voice)."""
    return sum(1 for a in (Attempt(*x) for x in attempts) if a.kind in ("retry", "hedge"))


def used_fallback(attempts) -> bool:
    """The segment was read by the backup voice."""
    return any(a.kind == "fallback" and a.outcome == "ok" for a in (Attempt(*x) for x in attempts))


# --------------------------------------------------------------- the policies
# fetch(on_first_audio) -> awaitable bytes: one request to the service; on_first_audio() is called
# when its first audio chunk arrives.
Fetch = Callable[[Callable[[], None]], Awaitable[bytes]]


class _Request:
    def __init__(self, fetch: Fetch, cap_s: float | None, kind: str, at_ms: float, clock) -> None:
        self.first = asyncio.Event()
        self.first_ms: float | None = None
        self.kind, self.at_ms, self.clock, self.t0 = kind, at_ms, clock, clock()
        self.task = asyncio.ensure_future(self._run(fetch, cap_s))
        self.attempt: Attempt | None = None

    @staticmethod
    async def _bounded(coro, cap_s):
        if cap_s is None:
            return await coro
        try:
            async with asyncio.timeout(cap_s) as cm:
                return await coro
        except TimeoutError:
            if cm.expired():
                raise CallTimeout(cap_s) from None
            raise

    def _on_first_audio(self) -> None:
        self.first_ms = self.ms()
        self.first.set()

    async def _run(self, fetch: Fetch, cap_s: float | None) -> bytes:
        data = await self._bounded(fetch(self._on_first_audio), cap_s)
        if not data:
            raise NoAudio("edge-tts returned no audio")
        return data

    def ms(self) -> float:
        return (self.clock() - self.t0) * 1000.0

    def record(self, outcome: str) -> Attempt:
        self.attempt = Attempt(outcome, self.ms(), self.kind, self.at_ms, self.first_ms)
        return self.attempt

    async def cancel(self, outcome: str = "cancelled") -> None:
        if not self.task.done():
            self.task.cancel()
            with contextlib.suppress(BaseException):
                await self.task
            self.record(outcome)


async def _wait_first_audio(req: _Request, seconds: float) -> bool:
    """Wait until ``req`` has audio or is done, at most ``seconds``; False when neither came."""
    if req.first.is_set() or req.task.done():
        return True
    first = asyncio.ensure_future(req.first.wait())
    try:
        await asyncio.wait({req.task, first}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
    finally:
        first.cancel()
    return req.first.is_set() or req.task.done()


async def run_policy(fetch: Fetch, *, policy: str, first_audio_timeout_s: float = 2.5,
                     call_timeout_s: float | None = None, keep_going: Callable[[], bool] = lambda: True,
                     clock: Callable[[], float] = time.monotonic, no_audio_ends: bool = False,
                     sentence_timeout_s: float | None = None) -> tuple[bytes, list[Attempt]]:
    """One segment's speech under ``policy`` (at most two requests); raises ``TTSFailed``.

    * ``off``: one request (bounded by ``call_timeout_s`` when set);
    * ``retry``: a request without audio after ``first_audio_timeout_s`` is cancelled; a
      ``retryable`` failure (that one, ``NoAudioReceived``, the cap) is followed by one more request;
    * ``hedge``: at ``first_audio_timeout_s`` without audio a second request is sent **next to** the
      first, which keeps running; the first one to finish with audio wins and the other is
      cancelled. A ``retryable`` failure of the only request sends the second one at once.

    Every request is bounded by ``call_timeout_s`` on its own, from its own start (None: edge-tts's
    own timeouts only). Without ``sentence_timeout_s`` the segment as a whole has no cap: at most
    2 x ``call_timeout_s`` for ``retry``, and for ``hedge`` when the first request stalls after its
    first audio (both requests run one after the other: 10 s seen on 2026-12-10).

    ``sentence_timeout_s`` (set when a backup voice is ready): from that moment after the first request
    started, the segment goes on only while a running request already has audio. With none, every request
    is cancelled at once (``SentenceTimeout``): the backup voice reads. A request that would follow a failed
    one is only sent when ``first_audio_timeout_s`` is left before the limit, else the backup voice reads
    at once (a request that stalled after its first audio fails at its cap, 5 s: too late for another).

    ``keep_going()`` is asked before a second request: False = the segment is no longer wanted.

    ``no_audio_ends`` (set when a backup voice is ready): the first ``NoAudioReceived`` ends the
    segment's requests at once (any other one is cancelled), so the backup voice reads without
    waiting for a second request; on 2026-12-06 the second request saved 0 of 55 HoaiMy sentences
    in ``retry`` and in ``hedge``. Slow requests are still hedged at ``first_audio_timeout_s``."""
    if policy not in TTS_POLICIES:
        raise ValueError(f"unknown TTS policy {policy!r} (choose from {', '.join(TTS_POLICIES)})")
    t_start = clock()
    reqs: list[_Request] = []
    last: BaseException | None = None

    def launch(kind: str) -> _Request:
        r = _Request(fetch, call_timeout_s, kind, (clock() - t_start) * 1000.0 if reqs else 0.0, clock)
        reqs.append(r)
        return r

    def attempts() -> list[Attempt]:
        return [r.attempt or r.record("cancelled") for r in reqs]

    def settle(r: _Request):
        """Record a finished request; its audio, or None (failure kept in ``last``)."""
        nonlocal last
        try:
            data = r.task.result()
        except Exception as exc:  # noqa: BLE001 - every failure is recorded, the segment decides
            last = exc
            r.record(failure_label(exc))
            return None
        r.record("ok")
        return data

    def left() -> float | None:
        """Seconds until the sentence's limit; None = no limit."""
        return None if sentence_timeout_s is None else sentence_timeout_s - (clock() - t_start)

    def in_time(need: float = 0.0) -> bool:
        """More than ``need`` seconds are left before the sentence's limit."""
        return sentence_timeout_s is None or left() > need

    async def give_up() -> TTSFailed:
        exc = SentenceTimeout(sentence_timeout_s)
        for r in reqs:
            await r.cancel(failure_label(exc))
        return TTSFailed(attempts(), exc)

    def first_audio_wait() -> float:
        return first_audio_timeout_s if sentence_timeout_s is None else max(0.0, min(first_audio_timeout_s, left()))

    can_add = policy != "off"
    first = launch("")
    if policy == "retry":
        if not await _wait_first_audio(first, first_audio_wait()):
            if not in_time():
                raise await give_up()
            await first.cancel(failure_label(FirstAudioTimeout(first_audio_timeout_s)))
            last = FirstAudioTimeout(first_audio_timeout_s)
        else:
            await asyncio.wait({first.task})
            data = settle(first)
            if data is not None:
                return data, attempts()
        if not (retryable(last) and keep_going()) or (no_audio_ends and is_no_audio(last)):
            raise TTSFailed(attempts(), last)
        if not in_time(first_audio_timeout_s):
            raise await give_up()
        second = launch("retry")
        if not await _wait_first_audio(second, first_audio_wait()):
            if not in_time():
                raise await give_up()
            await second.cancel(failure_label(FirstAudioTimeout(first_audio_timeout_s)))
            raise TTSFailed(attempts(), FirstAudioTimeout(first_audio_timeout_s))
        await asyncio.wait({second.task})
        data = settle(second)
        if data is not None:
            return data, attempts()
        raise TTSFailed(attempts(), last)

    if policy == "hedge" and not await _wait_first_audio(first, first_audio_wait()):
        if in_time() and keep_going():
            launch("hedge")
            can_add = False
    while True:
        active = [r for r in reqs if r.attempt is None]
        if not active:
            raise TTSFailed(attempts(), last if last is not None else RuntimeError("not wanted any more"))
        if sentence_timeout_s is None or any(r.first.is_set() for r in active):
            done, _ = await asyncio.wait({r.task for r in active}, return_when=asyncio.FIRST_COMPLETED)
        else:  # nobody has audio yet: wait for that too, until the sentence's limit
            firsts = {asyncio.ensure_future(r.first.wait()) for r in active}
            done, _ = await asyncio.wait({r.task for r in active} | firsts, timeout=max(0.0, left()),
                                         return_when=asyncio.FIRST_COMPLETED)
            for f in firsts:
                f.cancel()
            if not done:
                raise await give_up()
        for r in [r for r in active if r.task in done]:
            data = settle(r)
            if data is not None:
                for other in reqs:
                    await other.cancel()
                return data, attempts()
            if no_audio_ends and is_no_audio(last):  # the backup voice reads at once
                for other in reqs:
                    await other.cancel()
                raise TTSFailed(attempts(), last)
        still = [r for r in reqs if r.attempt is None]
        if not still and can_add and retryable(last) and keep_going():
            if not in_time(first_audio_timeout_s):  # e.g. the first one stalled after its audio, until its cap
                raise await give_up()
            launch("hedge" if policy == "hedge" else "retry")
            can_add = False


def _run_now(coro):
    """``asyncio.run`` that returns as soon as ``coro`` does. ``asyncio.run`` also waits for the loop's helper
    threads, and the name lookup of a request runs in one: with the network half down, a sentence given up
    after 5 s still waited for a lookup that took 12 s. Here the lookup ends on its own, unheard."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        try:
            rest = asyncio.all_tasks(loop)
            for task in rest:
                task.cancel()
            if rest:
                loop.run_until_complete(asyncio.gather(*rest, return_exceptions=True))
            loop.run_until_complete(loop.shutdown_asyncgens())
        finally:
            loop.close()


def synthesize_with_policy(synth: Synthesizer, text: str, *, policy: str = "off",
                           first_audio_timeout_s: float = 2.5, call_timeout_s: float | None = None,
                           keep_going: Callable[[], bool] = lambda: True,
                           clock: Callable[[], float] = time.monotonic, fallback: Synthesizer | None = None,
                           sentence_timeout_s: float | None = None):
    """``((pcm, rate), attempts)`` of ``text``; raises ``TTSFailed``.

    ``policy="off"`` without a cap is exactly today's single ``synth.synthesize(text)``. Otherwise a
    synthesizer with ``fetch(text, on_first_audio)`` + ``decode(data)`` (``EdgeTTS``) runs
    ``run_policy``; a plain one gets the same at-most-two-requests rule without deadlines.

    ``fallback`` (e.g. ``MacSayTTS``): when every request failed and the segment is still wanted, it
    reads the text instead (one more ``Attempt`` of kind ``fallback``). With a fallback, the first
    ``NoAudioReceived`` ends the requests at once (``run_policy(no_audio_ends=True)``), and so does
    ``sentence_timeout_s`` without audio (ignored without a fallback: giving up would lose the
    sentence). If the fallback fails too, ``TTSFailed`` keeps the service's last failure as ``last``."""
    t_start = clock()
    try:
        return _synthesize(synth, text, policy=policy, first_audio_timeout_s=first_audio_timeout_s,
                           call_timeout_s=call_timeout_s, keep_going=keep_going, clock=clock,
                           no_audio_ends=fallback is not None,
                           sentence_timeout_s=sentence_timeout_s if fallback is not None else None)
    except TTSFailed as fail:
        if fallback is None or not keep_going():
            raise
        t0 = clock()
        try:
            out = fallback.synthesize(text)
        except Exception as exc:  # noqa: BLE001 - the backup voice failed too: the segment is dropped
            raise TTSFailed([*fail.attempts, Attempt(failure_label(exc), (clock() - t0) * 1000.0, "fallback",
                                                     (t0 - t_start) * 1000.0)], fail.last) from exc
        return out, [*fail.attempts, Attempt("ok", (clock() - t0) * 1000.0, "fallback", (t0 - t_start) * 1000.0)]


def _synthesize(synth: Synthesizer, text: str, *, policy: str, first_audio_timeout_s: float,
                call_timeout_s: float | None, keep_going: Callable[[], bool], clock: Callable[[], float],
                no_audio_ends: bool = False, sentence_timeout_s: float | None = None):
    if policy not in TTS_POLICIES:
        raise ValueError(f"unknown TTS policy {policy!r} (choose from {', '.join(TTS_POLICIES)})")
    fetch = getattr(synth, "fetch", None)
    if (policy != "off" or call_timeout_s is not None or sentence_timeout_s is not None) and fetch is not None:
        data, attempts = _run_now(run_policy(
            lambda on_first: fetch(text, on_first), policy=policy, first_audio_timeout_s=first_audio_timeout_s,
            call_timeout_s=call_timeout_s, keep_going=keep_going, clock=clock, no_audio_ends=no_audio_ends,
            sentence_timeout_s=sentence_timeout_s))
        return synth.decode(data), attempts
    attempts: list[Attempt] = []
    last: BaseException | None = None
    for k in range(1 if policy == "off" else 2):
        if k and not keep_going():
            break
        t0 = clock()
        try:
            out = synth.synthesize(text)
        except Exception as exc:  # noqa: BLE001 - any synthesizer error drops the segment
            attempts.append(Attempt(failure_label(exc), (clock() - t0) * 1000.0, "retry" if k else ""))
            last = exc
            if not retryable(exc) or (no_audio_ends and is_no_audio(exc)):
                break
            continue
        attempts.append(Attempt("ok", (clock() - t0) * 1000.0, "retry" if k else ""))
        return out, attempts
    raise TTSFailed(attempts, last if last is not None else RuntimeError("not wanted any more"))


class EdgeTTS:
    """Microsoft Edge neural voices via ``edge-tts`` (network, MP3 output)."""

    def __init__(self, voice: str = "en-US-AriaNeural", sample_rate: int = 24000) -> None:
        self.voice = voice
        self.sample_rate = sample_rate

    def supports(self, lang: str) -> bool:
        return self.voice.lower().startswith(lang.lower() + "-")

    async def fetch(self, text: str, on_first_audio: Callable[[], None] | None = None) -> bytes:
        """One request: the MP3 bytes of ``text`` (``on_first_audio()`` at the first chunk)."""
        import edge_tts

        buf = bytearray()
        try:
            async for chunk in edge_tts.Communicate(text, self.voice).stream():
                if chunk.get("type") == "audio":
                    if not buf and on_first_audio is not None:
                        on_first_audio()
                    buf += chunk["data"]
        except Exception as exc:
            if type(exc).__name__ == "NoAudioReceived":
                raise NoAudio(str(exc)) from exc
            raise
        return bytes(buf)

    async def _fetch(self, text: str) -> bytes:
        return await self.fetch(text)

    def decode(self, data: bytes) -> tuple[np.ndarray, int]:
        return decode_mp3(data, self.sample_rate), self.sample_rate

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        data = asyncio.run(self._fetch(text))
        if not data:
            raise NoAudio("edge-tts returned no audio")
        return self.decode(data)


# --------------------------------------------------------------- macOS voices (offline)
class SayError(RuntimeError):
    """The macOS ``say`` command failed, timed out or wrote no audio."""


_VOICE_LINE = re.compile(r"^(?P<name>.+?)\s+(?P<locale>[a-z]{2,3}_[A-Za-z0-9]+)\s+#")


def parse_say_voices(listing: str) -> list[tuple[str, str]]:
    """``say -v '?'`` output -> ``[(name, locale)]``, e.g. ``("Linh (Tiếng Việt (Việt Nam))", "vi_VN")``."""
    out = []
    for line in listing.splitlines():
        m = _VOICE_LINE.match(line)
        if m:
            out.append((m.group("name").strip(), m.group("locale")))
    return out


def read_wav_pcm16(path: Path) -> tuple[np.ndarray, int]:
    """A 16-bit PCM WAV file -> (float32 mono, rate); several channels are averaged."""
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise SayError(f"expected 16-bit PCM, got {8 * w.getsampwidth()}-bit")
        rate, channels, data = w.getframerate(), w.getnchannels(), w.readframes(w.getnframes())
    pcm = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    if not pcm.size:
        raise SayError("say wrote no audio")
    return pcm.astype(np.float32, copy=False), rate


class MacSayTTS:
    """A built-in macOS voice through the ``say`` command: offline, no new library.

    The text goes into a UTF-8 file (``say -f``, so no text is ever read as an option), ``say``
    writes 16-bit little-endian PCM WAV at the voice's own rate (22.05 kHz for Linh and Samantha),
    read back with ``wave``; the playout resamples it to the device rate as it does Edge's 24 kHz.
    ``run`` is ``subprocess.run`` (tests pass a fake).

    ``locale`` (``fr_FR``): only the voice of that region counts, and it is called by its full listed
    name (``say_name``, found by ``check``). The multilingual voices need it: ``say -v Eddy`` alone
    is the US English one, also for French text, and the full name is translated by macOS
    ("Eddy (Tiếng Pháp (Pháp))"). None = any region of ``lang``, called by the bare name."""

    def __init__(self, voice: str = "Linh", lang: str = "vi", *, command: str = "say", timeout_s: float = 10.0,
                 run: Callable[..., subprocess.CompletedProcess] | None = None, locale: str | None = None,
                 say_name: str | None = None) -> None:
        self.voice, self.lang, self.command, self.timeout_s = voice, lang, command, timeout_s
        self.locale = locale
        self.say_name = say_name
        self._run = run or subprocess.run

    def supports(self, lang: str) -> bool:
        return lang.lower() == self.lang.lower()

    def voices(self) -> list[tuple[str, str]]:
        """The voices ``say`` has, ``[(name, locale)]``; raises ``SayError``."""
        try:
            r = self._run([self.command, "-v", "?"], capture_output=True, text=True, timeout=self.timeout_s)
        except (OSError, subprocess.SubprocessError) as exc:
            raise SayError(f"{self.command}: {exc}") from exc
        if r.returncode != 0:
            raise SayError(f"{self.command} -v ? exited with {r.returncode}")
        return parse_say_voices(r.stdout or "")

    def check(self) -> str | None:
        """None when ``say`` has ``voice`` for ``lang``, else why not (shown in the technical log)."""
        try:
            found = self.voices()
        except SayError as exc:
            return f"the macOS 'say' command is not available ({exc})"
        for name, locale in found:
            if name != self.voice and not name.startswith(self.voice + " ("):
                continue
            if self.locale is not None and locale == self.locale:
                self.say_name = name
                return None
            if self.locale is None and locale.split("_")[0] == self.lang:
                return None
        return f"macOS has no '{self.voice}' voice for '{self.locale or self.lang}'"

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        if self.locale is not None and self.say_name is None:
            why = self.check()
            if why is not None:
                raise SayError(why)
        with tempfile.TemporaryDirectory(prefix="audio-translator-say-") as d:
            src, out = Path(d) / "text.txt", Path(d) / "speech.wav"
            src.write_text(text, encoding="utf-8")
            cmd = [self.command, "-v", self.say_name or self.voice, "-f", str(src), "-o", str(out), "--file-format=WAVE",
                   "--data-format=LEI16"]
            try:
                r = self._run(cmd, capture_output=True, text=True, timeout=self.timeout_s)
            except subprocess.TimeoutExpired:
                raise SayError(f"say: not finished within {self.timeout_s:g} s") from None
            except (OSError, subprocess.SubprocessError) as exc:
                raise SayError(f"say: {exc}") from exc
            if r.returncode != 0:
                raise SayError(f"say exited with {r.returncode}: {(r.stderr or '').strip()[:200]}")
            if not out.is_file() or out.stat().st_size == 0:
                raise SayError("say wrote no audio")
            return read_wav_pcm16(out)
