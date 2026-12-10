"""M5: machine translation behind an adapter protocol.

Backends:

* ``OfflineTranslator`` -- the Argos Translate ``vi→en`` model package run
  directly with CTranslate2 + SentencePiece (no ``argostranslate`` library).
* ``GoogleTranslator`` -- Google Translate via ``deep-translator`` (network).
* ``FallbackTranslator`` -- tries a primary backend, falls back per call.
* ``CT2MultilingualTranslator`` -- NLLB-200 / M2M100 (one model, many pairs)
  converted once to CTranslate2 (``scripts/convert_mt_model.py``), run with
  CTranslate2 + SentencePiece like the Argos backend.
* ``PivotTranslator`` -- two backends chained through a pivot language.

``supports(src, tgt)`` (app language codes, see ``languages.py``) says whether
a backend can translate a pair directly; ``plan_route`` picks a direct route
or, only when there is none, a pivot through English.
"""

from __future__ import annotations

import copy

import json
import re
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Protocol
from urllib.parse import urlparse

from .script_text import tidy_spaces


class Translator(Protocol):
    def translate(self, text: str) -> str: ...


def _mt_code(code: str, backend: str) -> str | None:
    from .languages import LANGUAGES

    lang = LANGUAGES.get(code)
    return lang.mt.get(backend) if lang else None


class GoogleTranslator:
    """Google Translate via ``deep-translator`` (network). ``source``/``target`` are app codes: Google's
    own code comes from the language table (Chinese is ``zh-CN``; it refuses ``zh``)."""

    def __init__(self, source: str = "vi", target: str = "en") -> None:
        from deep_translator import GoogleTranslator as _DT

        self._impl = _DT(source=_mt_code(source, "google") or source, target=_mt_code(target, "google") or target)

    @staticmethod
    def supports(src: str, tgt: str) -> bool:
        """Both app languages have a Google code in the language table (and differ)."""
        return src != tgt and _mt_code(src, "google") is not None and _mt_code(tgt, "google") is not None

    def translate(self, text: str) -> str:
        result = self._impl.translate(text)
        return (result or "").strip()


# ------------------------------------------------------------ Argos package
class PackageError(RuntimeError):
    """The offline translation package cannot be obtained or is invalid."""


_REQUIRED = (
    "metadata.json",
    "sentencepiece.model",
    "model/model.bin",
    "model/config.json",
    "model/shared_vocabulary.json",
)
# Packages of 2021 (en→ja, en→ko 1.1): a text vocabulary and no config.json, as CTranslate2 wrote
# them then; today's CTranslate2 still loads them.
_REQUIRED_OLD = (*_REQUIRED[:3], "model/shared_vocabulary.txt")


def _default_opener(url: str):
    import urllib.request

    # The package host rejects urllib's default "Python-urllib" User-Agent (HTTP 403).
    req = urllib.request.Request(url, headers={"User-Agent": "audio-translator/0.1"})
    return urllib.request.urlopen(req, timeout=60)


def _check_package(pkg: Path, source: str, target: str) -> None:
    for rel in _REQUIRED_OLD if (pkg / _REQUIRED_OLD[-1]).is_file() else _REQUIRED:
        if not (pkg / rel).is_file():
            raise PackageError(f"package is missing {rel}")
    try:
        meta = json.loads((pkg / "metadata.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PackageError(f"unreadable metadata.json: {exc}") from exc
    if not isinstance(meta, dict) or meta.get("from_code") != source or meta.get("to_code") != target:
        got = f"{meta.get('from_code')}→{meta.get('to_code')}" if isinstance(meta, dict) else "?"
        raise PackageError(f"package is {got}, expected {source}→{target}")


def ensure_argos_package(
    cache_dir: str | Path,
    url: str,
    opener: Callable[[str], Any] | None = None,
    *,
    source: str = "vi",
    target: str = "en",
    on_download: Callable[[], None] | None = None,
) -> Path:
    """Return the directory of the installed Argos package, downloading it once.

    The archive is downloaded and extracted inside ``cache_dir`` in a temporary
    directory, verified (zip integrity, required files, ``from_code``/``to_code``)
    and only then renamed into place, so a failure never leaves a partial package.
    ``on_download`` is called once before a download starts (not when cached).
    Raises ``PackageError`` on any failure.
    """
    cache = Path(cache_dir).expanduser()
    name = Path(urlparse(url).path).stem or "package"  # translate-vi_en-1_9
    final = cache / name
    # Temp dirs left by an install killed mid-way (daemon thread, app quit).
    if cache.is_dir():
        for stale in cache.glob(".download-*"):
            shutil.rmtree(stale, ignore_errors=True)
    if final.is_dir():
        try:
            _check_package(final, source, target)
            return final
        except PackageError:
            shutil.rmtree(final, ignore_errors=True)  # broken install: fetch again

    try:
        cache.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".download-", dir=cache))
    except OSError as exc:
        raise PackageError(f"cannot create cache directory {cache}: {exc}") from exc
    try:
        archive = tmp / "package.zip"
        if on_download is not None:
            on_download()
        try:
            with (opener or _default_opener)(url) as resp, open(archive, "wb") as f:
                shutil.copyfileobj(resp, f, 1 << 20)
        except Exception as exc:
            raise PackageError(f"download of {url} failed: {exc}") from exc

        extract = tmp / "extract"
        try:
            with zipfile.ZipFile(archive) as zf:
                bad = zf.testzip()
                if bad is not None:
                    raise PackageError(f"corrupt archive (bad entry {bad})")
                for member in zf.namelist():
                    p = PurePosixPath(member)
                    if p.is_absolute() or ".." in p.parts:
                        raise PackageError(f"unsafe path in archive: {member}")
                zf.extractall(extract)
        except zipfile.BadZipFile as exc:
            raise PackageError(f"corrupt archive: {exc}") from exc

        # Argos packages hold one top-level directory; accept a flat layout too.
        entries = [p for p in extract.iterdir() if not p.name.startswith("__MACOSX")]
        root = entries[0] if len(entries) == 1 and entries[0].is_dir() else extract
        _check_package(root, source, target)

        try:
            root.rename(final)
        except OSError:
            if final.is_dir():  # a concurrent install won the race
                _check_package(final, source, target)
            else:
                raise
        return final
    except PackageError:
        raise
    except Exception as exc:
        raise PackageError(f"cannot install translation package: {exc}") from exc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------ offline backend
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text: str) -> list[str]:
    """Sentences of a translator's *input*: Vietnamese, or English (also the middle step of a pivot).
    Chinese and Japanese end marks (。！？, no space after) are not split: they are never an input."""
    return [s for s in (p.strip() for p in _SENTENCE_END.split(text.strip())) if s]


def _ct2_factory(model_dir: str):
    import ctranslate2

    return ctranslate2.Translator(model_dir, device="cpu", compute_type="int8")


def _spm_factory(model_file: str):
    import sentencepiece

    return sentencepiece.SentencePieceProcessor(model_file=model_file)


# Directions decoded exactly as they were measured first (plan-mt-eval.md, plan-pair-en-vi.md).
_PLAIN_DECODING = frozenset({("vi", "en"), ("en", "vi")})
_UNKNOWN = re.compile(r"\s?(?:<unk>|⁇)")


def _clean(piece: str, plain: bool, target: str | None) -> str:
    """A decoded sentence: no unknown-token mark left (never shown or spoken), spaces as the script has them."""
    if not plain:
        piece = _UNKNOWN.sub("", piece)
    return tidy_spaces(" ".join(piece.split()), target)


class OfflineTranslator:
    """Argos ``vi→en`` package run with CTranslate2 + SentencePiece, fully offline."""

    def __init__(
        self,
        package_dir: str | Path,
        *,
        beam_size: int = 4,
        translator_factory: Callable[[str], Any] = _ct2_factory,
        tokenizer_factory: Callable[[str], Any] = _spm_factory,
    ) -> None:
        self.package_dir = Path(package_dir)
        self.beam_size = beam_size
        self._ct2_factory = translator_factory
        self._spm_factory = tokenizer_factory
        self._model = None
        self._sp = None
        self._lock = threading.Lock()
        meta = self._meta()
        self.target = meta.get("to_code")  # Argos code; None without a readable metadata.json
        # A character the target vocabulary lacks (the Q of "ZQX1" in en→zh) is copied from the source
        # instead of written "<unk>"; vi→en and en→vi keep their decoding.
        self._plain = self.target is None or (meta.get("from_code"), self.target) in _PLAIN_DECODING

    def _meta(self) -> dict:
        try:
            meta = json.loads((self.package_dir / "metadata.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return meta if isinstance(meta, dict) else {}

    def supports(self, src: str, tgt: str) -> bool:
        """The installed package translates exactly ``src``→``tgt`` (its ``metadata.json``)."""
        meta = self._meta()
        a, b = _mt_code(src, "argos"), _mt_code(tgt, "argos")
        return a is not None and b is not None and meta.get("from_code") == a and meta.get("to_code") == b

    def load(self) -> None:
        with self._lock:
            if self._model is None:
                sp = self._spm_factory(str(self.package_dir / "sentencepiece.model"))
                self._model = self._ct2_factory(str(self.package_dir / "model"))
                self._sp = sp

    def translate(self, text: str) -> str:
        sentences = split_sentences(text)
        if not sentences:
            return ""
        self.load()
        batch = [self._sp.encode(s, out_type=str) for s in sentences]
        extra = {} if self._plain else {"replace_unknowns": True}
        results = self._model.translate_batch(batch, beam_size=self.beam_size, **extra)
        out = []
        for r in results:
            tokens = r.hypotheses[0] if r.hypotheses else []
            piece = _clean("".join(tokens).replace("▁", " "), self._plain, self.target)
            if piece:
                out.append(piece)
        return tidy_spaces(" ".join(out), self.target)


# ------------------------------------------------- multilingual CT2 models
# name -> (Hugging Face repo, pinned revision, family). The family picks the
# language-code column in languages.py and the language-token format.
MT_MODELS: dict[str, tuple[str, str, str]] = {
    "nllb-600m": ("facebook/nllb-200-distilled-600M", "f8d333a098d19b4fd9a8b18f94170487ad3f821d", "nllb"),
    "m2m100-418m": ("facebook/m2m100_418M", "55c2e61bbf05dfb8d7abccdc3fae6fc8512fd636", "m2m100"),
}
MT_MODELS_DIR = Path("~/.cache/audio-translator/models")
SPM_FILE = "sentencepiece.bpe.model"


def mt_model_dir(name: str, root: Path | None = None) -> Path:
    return (root or MT_MODELS_DIR).expanduser() / f"{name}-ct2"


def mt_convert_command(name: str) -> str:
    return f"uv run --with transformers --with torch --with sentencepiece --with accelerate python scripts/convert_mt_model.py {name}"


def _lang_token(family: str, code: str) -> str | None:
    """NLLB uses its code as the token (``vie_Latn``); M2M100 wraps it (``__vi__``)."""
    c = _mt_code(code, family)
    if c is None:
        return None
    return c if family == "nllb" else f"__{c}__"


class CT2MultilingualTranslator:
    """A converted NLLB-200 / M2M100 model translating ``source``→``target`` offline.

    Source tokens are ``[<src lang>] + pieces + ["</s>"]`` and decoding is forced
    to start with the target language token, which is removed from the output.
    """

    def __init__(
        self,
        name: str,
        source: str = "vi",
        target: str = "en",
        *,
        root: Path | None = None,
        beam_size: int = 4,
        translator_factory: Callable[[str], Any] = _ct2_factory,
        tokenizer_factory: Callable[[str], Any] = _spm_factory,
    ) -> None:
        if name not in MT_MODELS:
            raise ValueError(f"Unknown translation model '{name}' (use one of {', '.join(MT_MODELS)})")
        self.name = name
        self.family = MT_MODELS[name][2]
        if not self.supports_family(self.family, source, target):
            raise ValueError(f"{name} has no language code for {source}→{target} in languages.py")
        self.source, self.target = source, target
        self.model_dir = mt_model_dir(name, root)
        self.beam_size = beam_size
        self._src_tok = _lang_token(self.family, source)
        self._tgt_tok = _lang_token(self.family, target)
        self._ct2_factory = translator_factory
        self._spm_factory = tokenizer_factory
        self._model = None
        self._sp = None
        self._lock = threading.Lock()

    @staticmethod
    def supports_family(family: str, src: str, tgt: str) -> bool:
        return src != tgt and _lang_token(family, src) is not None and _lang_token(family, tgt) is not None

    def supports(self, src: str, tgt: str) -> bool:
        return self.supports_family(self.family, src, tgt)

    def load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            missing = [f for f in ("model.bin", SPM_FILE) if not (self.model_dir / f).is_file()]
            if missing:
                raise RuntimeError(f"Translation model '{self.name}' is not converted yet (missing "
                                   f"{', '.join(missing)} in {self.model_dir}). Run: {mt_convert_command(self.name)}")
            sp = self._spm_factory(str(self.model_dir / SPM_FILE))
            self._model = self._ct2_factory(str(self.model_dir))
            self._sp = sp

    def for_pair(self, source: str, target: str) -> "CT2MultilingualTranslator":
        """The same loaded model translating ``source``→``target`` (loads it first if needed): a
        language-pair switch costs no reload of ~1 GB (the view shares the model and the tokenizer)."""
        if not self.supports_family(self.family, source, target):
            raise ValueError(f"{self.name} has no language code for {source}→{target} in languages.py")
        self.load()
        view = copy.copy(self)  # shares _model, _sp and _lock
        view.source, view.target = source, target
        view._src_tok = _lang_token(self.family, source)
        view._tgt_tok = _lang_token(self.family, target)
        return view

    def translate(self, text: str) -> str:
        sentences = split_sentences(text)
        if not sentences:
            return ""
        self.load()
        batch = [[self._src_tok, *self._sp.encode(s, out_type=str), "</s>"] for s in sentences]
        # NLLB's vocabulary lacks many Chinese characters: without disable_unk 17 of 60 FLEURS sentences
        # held "<unk>" (plan-pairs-vi-x.md). vi→en and en→vi keep their decoding.
        plain = (self.source, self.target) in _PLAIN_DECODING
        extra = {} if plain else {"disable_unk": True}
        results = self._model.translate_batch(batch, target_prefix=[[self._tgt_tok]] * len(batch),
                                              beam_size=self.beam_size, **extra)
        out = []
        for r in results:
            tokens = list(r.hypotheses[0]) if r.hypotheses else []
            if tokens and tokens[0] == self._tgt_tok:
                tokens = tokens[1:]
            piece = _clean("".join(tokens).replace("▁", " "), plain, self.target)
            if piece:
                out.append(piece)
        return tidy_spaces(" ".join(out), self.target)


class FallbackTranslator:
    """Use ``primary``; on an exception use ``fallback`` for that call only."""

    def __init__(self, primary: Translator, fallback: Translator | Callable[[], Translator],
                 on_fallback: Callable[[BaseException], None] | None = None) -> None:
        self.primary = primary
        self._fallback = fallback
        self._on_fallback = on_fallback

    @property
    def fallback(self) -> Translator:
        # A zero-arg factory is resolved on first use (no Google client unless needed).
        if not hasattr(self._fallback, "translate"):
            self._fallback = self._fallback()
        return self._fallback

    def translate(self, text: str) -> str:
        try:
            return self.primary.translate(text)
        except Exception as exc:
            if self._on_fallback is not None:
                self._on_fallback(exc)
            return self.fallback.translate(text)


class PivotTranslator:
    """``first`` (src→pivot) then ``second`` (pivot→tgt): used only when no direct model exists."""

    def __init__(self, first: Translator, second: Translator, pivot: str = "en") -> None:
        self.first, self.second, self.pivot = first, second, pivot

    def translate(self, text: str) -> str:
        middle = self.first.translate(text)
        return self.second.translate(middle) if middle.strip() else ""


def plan_route(supports: Callable[[str, str], bool], src: str, tgt: str, pivot: str = "en") -> str | None:
    """``"direct"`` if ``supports(src, tgt)``; else ``"pivot:<pivot>"`` if both legs are supported; else None."""
    if src == tgt:
        raise ValueError(f"source and target are the same language ({src})")
    if supports(src, tgt):
        return "direct"
    if pivot not in (src, tgt) and supports(src, pivot) and supports(pivot, tgt):
        return f"pivot:{pivot}"
    return None
