"""Central language table and language-pair table.

* ``LANGUAGES``: one ``Language`` row per app language code: the code each MT backend expects, the
  Whisper language, the preferred ASR model and its fallback, the default Edge TTS voice, the FLEURS
  config, the text normaliser, the sacrebleu BLEU tokenizer, the script, whether casing/punctuation
  restoration is wanted, and the ghost-sentence / junk-token lists of that language as a source.
* ``PAIRS``: one ``Pair`` per (source, target): ready or not, the shipped glossary, a voice override,
  and how the translation is spoken (engine, Edge request policy, cap, backup voice).
* ``ARGOS_PACKAGES``: the Argos package of each direction (URL with the pinned version).
* ``pair_profile(source, target)``: everything the pair decides, read once at session start.

Adding a measured pair is data: a ``Language`` row per new language (and, for a new script, a
normaliser in ``NORMALIZERS`` and a matching ``bleu_tokenize``), a ``PAIRS`` entry, its resource
files, and its Argos packages. Chinese, Japanese and Korean are supported as targets
(plan-pairs-vi-x.md); as sources they are not yet: see ``SOURCE_SCRIPTS``.

Precedence at session start (plan-lang-pairs.md): the user's choice (CLI flag or GUI control,
i.e. a ``Settings`` field) > the pair profile > the default. The profile only supplies what no
user control sets, and is never written into ``Settings``.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

RESOURCE_DIR = Path(__file__).parent  # the per-language lists and glossaries ship next to the code

# Scripts a SOURCE language may be written in. The ASR filters (collapse_repeats, has_loop_tail,
# trim_truncated_tail, strip_cap_tail), the blacklist (>= 4 words), the glossary syllable rule and the
# latency-log word counts all split words on spaces: a source in Chinese (han), Japanese (kana/han)
# or Korean (hangul) script is NOT supported yet, and a pair with such a source can never be ready.
SOURCE_SCRIPTS = ("latin",)


@dataclass(frozen=True)
class Language:
    code: str  # the app's code (ISO 639-1)
    name: str
    whisper: str  # faster-whisper ``language=``
    asr_model: str  # preferred catalog model for this language
    edge_voice: str  # default Edge TTS voice when this is the target
    fleurs: str  # google/fleurs config
    normalizer: str  # key into NORMALIZERS
    bleu_tokenize: str  # sacrebleu ``tokenize=`` when this is the target
    mt: Mapping[str, str] = field(default_factory=dict)  # MT backend -> that backend's code
    asr_fallback: str | None = None  # catalog model used when ``asr_model`` is not converted
    script: str = "latin"  # latin | han | kana | hangul: see SOURCE_SCRIPTS and script_text.py
    restore: bool = False  # casing/punctuation restoration wanted when this is the source (restore auto)
    hallucinations: str | None = None  # ghost-sentence list (RESOURCE_DIR); None = confidence thresholds only
    junk_tokens: str | None = None  # junk-token list (RESOURCE_DIR); None = off
    macos_voice: str | None = None  # built-in macOS voice (``say``, offline) when this is the target
    # Region of that voice (``fr_FR``): another region is refused (fr_CA, zh_TW) and the voice is called by
    # its full listed name, since ``say -v Eddy`` alone is the US English one. None = any region, bare name.
    macos_locale: str | None = None


def _strip_punct(text: str, keep: str = "") -> str:
    """NFC, lowercase, every punctuation/symbol char not in ``keep`` -> space, collapse spaces."""
    text = unicodedata.normalize("NFC", text).lower()
    text = "".join(" " if unicodedata.category(c)[0] in "PS" and c not in keep else c for c in text)
    return " ".join(text.split())


def normalize_vi(text: str) -> str:
    """Lowercase, drop punctuation/symbols, keep tone marks (same as eval/denoise_bench.normalize_vi)."""
    return _strip_punct(text)


def normalize_en(text: str) -> str:
    """Lowercase, drop punctuation/symbols; apostrophes inside a word stay (``don't``, ``Addenbrooke's``)."""
    text = unicodedata.normalize("NFC", text).replace("’", "'")
    words = _strip_punct(text, keep="'").split()
    return " ".join(w for w in (w.strip("'") for w in words) if w)


def normalize_unspaced(text: str) -> str:
    """Chinese, Japanese: full-width forms folded (NFKC), lowercase, no punctuation, no spaces."""
    return "".join(_strip_punct(unicodedata.normalize("NFKC", text)).split())


NORMALIZERS: dict[str, Callable[[str], str]] = {
    "vi": normalize_vi, "en": normalize_en, "unspaced": normalize_unspaced,
    "plain": _strip_punct,  # lowercase, punctuation to spaces: French, Korean
}

LANGUAGES: dict[str, Language] = {
    lang.code: lang
    for lang in (
        # PhoWhisper-small: FLEURS WER 16.7 % vs 27.3 % for Whisper small (results/asr_fleurs_demand.csv);
        # the lists were measured on Vietnamese (hallucinations: MUSAN, junk tokens: PhoWhisper output).
        Language("vi", "Vietnamese", whisper="vi", asr_model="phowhisper-small",
                 edge_voice="vi-VN-HoaiMyNeural", fleurs="vi_vn", normalizer="vi", bleu_tokenize="13a",
                 mt={"argos": "vi", "google": "vi", "nllb": "vie_Latn", "m2m100": "vi", "madlad": "<2vi>"},
                 asr_fallback="small", restore=True,
                 hallucinations="hallucinations_vi.txt", junk_tokens="junk_tokens_vi.txt", macos_voice="Linh"),
        # English as a source (plan-pair-en-vi.md, approved 2026-12-06): small.en (FLEURS en WER 6.43 %
        # vs 6.92 % for small, within the speed bound; results/asr_fleurs_en_demand.csv). Whisper writes
        # casing and punctuation itself, so no restorer; no junk list ("ofc" is an English word); its
        # own ghost-sentence list.
        Language("en", "English", whisper="en", asr_model="small.en",
                 edge_voice="en-US-AriaNeural", fleurs="en_us", normalizer="en", bleu_tokenize="13a",
                 mt={"argos": "en", "google": "en", "nllb": "eng_Latn", "m2m100": "en", "madlad": "<2en>"},
                 hallucinations="hallucinations_en.txt", macos_voice="Samantha"),
        # Targets only (plan-pairs-vi-x.md): the ASR fields are the multilingual default, never measured.
        Language("fr", "French", whisper="fr", asr_model="small",
                 edge_voice="fr-FR-YvetteNeural", fleurs="fr_fr", normalizer="plain", bleu_tokenize="13a",
                 mt={"argos": "fr", "google": "fr", "nllb": "fra_Latn", "m2m100": "fr", "madlad": "<2fr>"},
                 macos_voice="Thomas", macos_locale="fr_FR"),
        # Simplified Chinese: NLLB zho_Hans, Google zh-CN ("zh" is refused), Argos zh (zt = traditional).
        Language("zh", "Chinese (simplified)", whisper="zh", asr_model="small",
                 edge_voice="zh-CN-XiaoxiaoNeural", fleurs="cmn_hans_cn", normalizer="unspaced", bleu_tokenize="zh",
                 mt={"argos": "zh", "google": "zh-CN", "nllb": "zho_Hans", "m2m100": "zh", "madlad": "<2zh>"},
                 script="han", macos_voice="Tingting", macos_locale="zh_CN"),
        # BLEU of Japanese and Korean counts characters ("char"): no MeCab in the project.
        Language("ja", "Japanese", whisper="ja", asr_model="small",
                 edge_voice="ja-JP-NanamiNeural", fleurs="ja_jp", normalizer="unspaced", bleu_tokenize="char",
                 mt={"argos": "ja", "google": "ja", "nllb": "jpn_Jpan", "m2m100": "ja", "madlad": "<2ja>"},
                 script="kana", macos_voice="Kyoko", macos_locale="ja_JP"),
        Language("ko", "Korean", whisper="ko", asr_model="small",
                 edge_voice="ko-KR-SunHiNeural", fleurs="ko_kr", normalizer="plain", bleu_tokenize="char",
                 mt={"argos": "ko", "google": "ko", "nllb": "kor_Hang", "m2m100": "ko", "madlad": "<2ko>"},
                 script="hangul", macos_voice="Yuna", macos_locale="ko_KR"),
    )
}

# ASR models that only know some languages; a model not listed is multilingual Whisper.
# PhoWhisper (asr.LOCAL_MODELS) is Whisper fine-tuned on Vietnamese only.
ASR_MODEL_LANGUAGES: dict[str, tuple[str, ...]] = {
    "phowhisper-small": ("vi",),
    "phowhisper-medium": ("vi",),
    "small.en": ("en",),  # Whisper's English-only model
}


def asr_model_supports(model: str, lang: str) -> bool:
    """``model`` can recognise ``lang`` (False only for a model limited to other languages)."""
    langs = ASR_MODEL_LANGUAGES.get(model)
    return langs is None or lang in langs


@dataclass(frozen=True)
class ArgosPackage:
    source: str  # app codes
    target: str
    url: str  # the version is pinned in the file name (translate-vi_en-1_9); its stem is the cache dir
    size_mb: int  # shown while downloading


# One package per direction. Argos only has packages to and from English: another pair goes through
# English with two packages (translate.plan_route + PivotTranslator).
ARGOS_PACKAGES: dict[tuple[str, str], ArgosPackage] = {
    ("vi", "en"): ArgosPackage("vi", "en", "https://argos-net.com/v1/translate-vi_en-1_9.argosmodel", 66),
    ("en", "vi"): ArgosPackage("en", "vi", "https://argos-net.com/v1/translate-en_vi-1_9.argosmodel", 68),
    # second legs of vi->fr/zh/ja/ko (the Japanese and Korean ones are of 2021, in the older layout)
    ("en", "fr"): ArgosPackage("en", "fr", "https://argos-net.com/v1/translate-en_fr-1_9.argosmodel", 65),
    ("en", "zh"): ArgosPackage("en", "zh", "https://argos-net.com/v1/translate-en_zh-1_9.argosmodel", 71),
    ("en", "ja"): ArgosPackage("en", "ja", "https://argos-net.com/v1/translate-en_ja-1_1.argosmodel", 120),
    ("en", "ko"): ArgosPackage("en", "ko", "https://argos-net.com/v1/translate-en_ko-1_1.argosmodel", 121),
}


@dataclass(frozen=True)
class Pair:
    source: str
    target: str
    ready: bool  # measured: offered in the GUI and the CLI
    glossary: str | None = None  # shipped glossary (RESOURCE_DIR); None = none
    tts_voice: str | None = None  # None = LANGUAGES[target].edge_voice
    evidence: tuple[str, ...] = ()  # results files that justify ``ready``
    note: str = ""  # why it is not ready
    glossary_placeholder: str | None = None  # placeholder form for this pair; None = Settings.glossary_placeholder
    # How the translation is spoken (a user choice in Settings overrides each one): "edge" (Edge TTS,
    # network) or "macos" (the target language's macOS voice, offline); for Edge, the request policy
    # (tts.TTS_POLICIES), the cap of every request (None = none) and the backup voice ("macos" = the
    # target language's macOS voice reads a sentence Edge could not).
    tts_engine: str = "edge"
    tts_policy: str = "off"
    tts_call_timeout_s: float | None = None
    tts_sentence_timeout_s: float | None = None  # no audio this long after the first request: the backup voice
    tts_fallback: str = "off"
    # Proper-name hint for Whisper from the glossary's source terms (asr.ASR_HINT_CHOICES: off, hotwords,
    # prompt, verify, verify_all; plan-en-asr-hotwords.md). English sources only; Settings.asr_hints
    # overrides it.
    asr_hints: str = "off"
    # Translation backend (a user choice, Settings.translator, overrides it): "offline" (Argos), "google" or
    # a translate.MT_MODELS name. A model that is not converted: the pair's Argos route, with a WARNING.
    translator: str = "offline"


# Source languages that may get the ASR name hint (plan-en-asr-hotwords.md: measured on English only;
# vi->en never gets one).
HINT_SOURCES = frozenset({"en"})

# Speech (approved 2026-12-06, plan-pair-en-vi.md §9.1-10): Edge with way (d) = hedge at 2.5 s, a 5 s
# cap per request, the macOS voice as backup (it reads at once after the first NoAudioReceived).
# Since 2026-12-11 a limit of 5.5 s for the whole sentence without audio = 2.5 s (second request) + 3.0 s (p99 of a
# request's first audio): it cut 0 of 750 sentences Edge could read (plan-pairs-vi-x.md §15).
# vi->en: Aria + Samantha as backup (Aria lost 0 of 220 requests; (d) cost nothing when Edge answers).
# en->vi: the macOS voice Linh as the engine (Edge's HoaiMy lost 81.8 % of new sentences; Linh 0 %,
# 0.49 s p50); HoaiMy when the user chooses the cloud voice, then with (d).
EDGE_WITH_BACKUP = {"tts_policy": "hedge", "tts_call_timeout_s": 5.0, "tts_sentence_timeout_s": 5.5,
                    "tts_fallback": "macos"}

PAIRS: dict[tuple[str, str], Pair] = {
    ("vi", "en"): Pair("vi", "en", ready=True, glossary="glossary_vi_en.tsv",
                       evidence=("results/asr_fleurs_demand.csv", "results/mt_vi_en.csv",
                                 "results/mt_glossary_vi_en.csv", "results/tts_policies_m6.csv"),
                       tts_engine="edge", **EDGE_WITH_BACKUP),
    # English speaker -> Vietnamese listeners (plan-pair-en-vi.md, stop 2 approved 2026-12-06). Name
    # check "verify" (plan-en-asr-hotwords.md §16.6-16.7, approved 2026-12-09): passed every criterion
    # on the fresh recordings.
    ("en", "vi"): Pair("en", "vi", ready=True, glossary="glossary_en_vi.tsv", asr_hints="verify",
                       evidence=("results/asr_fleurs_en_demand.csv", "results/asr_fleurs_en_demand_filters.csv",
                                 "results/mt_en_vi.csv", "results/mt_glossary_en_vi.csv",
                                 "results/tts_policies_m6.csv", "results/tts_engine_macos_m6.csv",
                                 "results/pair_latency_m6/summary.json", "results/asr_names_en_verify.csv",
                                 "results/asr_fleurs_en_demand_verify.csv", "results/asr_fleurs_en_musan_verify.csv"),
                       tts_engine="macos", **EDGE_WITH_BACKUP),
    # Vietnamese speaker -> French, Chinese, Japanese, Korean listeners (plan-pairs-vi-x.md, stop 2 approved
    # 2026-12-10). One way. Translator: the best chrF; zh: three equal ones, M2M100 because Argos adds text
    # nobody said. zh has the placeholder form "x": Argos (the route when M2M100 is not converted) loses "zqx" in
    # 22 of 60 sentences and takes "[1]" for a footnote; M2M100 keeps both.
    # Speech: Edge with way (d), except fr: with Edge it goes over 1.2 times vi->en's latency (1.25; zh 1.07,
    # ja 1.08, ko 1.10), with Thomas it is 1.04.
    **{("vi", t): Pair("vi", t, ready=True, glossary=f"glossary_vi_{t}.tsv",
                       evidence=(f"results/mt_vi_{t}.csv", "results/mt_vi_x_compare.csv", f"results/mt_glossary_vi_{t}.csv",
                                 "results/tts_edge_pairs_m6.csv", "results/tts_macos_pairs_m6.csv",
                                 "results/pair_latency_six_edge_new_m6/summary.json",
                                 "results/pair_latency_six_macos_m6/summary.json", "results/tts_first_audio_m6.csv"),
                       translator=mt, glossary_placeholder=form, tts_engine=engine, **EDGE_WITH_BACKUP)
       for t, mt, form, engine in (("fr", "nllb-600m", None, "macos"), ("zh", "m2m100-418m", "x", "edge"),
                                   ("ja", "m2m100-418m", None, "edge"), ("ko", "m2m100-418m", None, "edge"))},
}


@dataclass(frozen=True)
class PairProfile:
    """Everything the language pair decides for a session (``pair_profile``)."""

    source: str
    target: str
    ready: bool
    not_ready: str  # why it is not ready; "" when ready
    whisper_language: str  # faster-whisper ``language=``
    asr_model: str  # the pair's ASR model (used when the user chose none, or chose one that cannot work)
    asr_fallback: str | None  # used when asr_model is a local model that is not converted
    restore: bool  # ``restore auto``: the converted restorer of the source language, if any
    hallucinations: Path | None  # ghost-sentence list; None = confidence thresholds only
    junk_tokens: Path | None  # junk-token list; None = off
    glossary: Path | None  # shipped glossary; None = none
    argos_route: tuple[ArgosPackage, ...]  # 1 package = direct, 2 = through English, () = none (Google)
    mt_codes: Mapping[str, tuple[str, str]]  # backend -> (source code, target code)
    tts_voice: str
    glossary_placeholder: str | None = None  # the pair's placeholder form; None = Settings.glossary_placeholder
    # speech (Pair): engine, Edge request policy and cap, backup voice; the target's macOS voice
    tts_engine: str = "edge"
    tts_policy: str = "off"
    tts_call_timeout_s: float | None = None
    tts_sentence_timeout_s: float | None = None
    tts_fallback: str = "off"
    macos_voice: str | None = None
    asr_hints: str = "off"  # the pair's ASR name hint (Pair.asr_hints)
    translator: str = "offline"  # the pair's translation backend (Pair.translator)
    macos_locale: str | None = None  # region of macos_voice (Language.macos_locale)
    target_script: str = "latin"  # Language.script of the target

    @property
    def key(self) -> str:
        """``vi-en``: the latency-log ``pair`` column."""
        return f"{self.source}-{self.target}"


def _resource(name: str | None) -> Path | None:
    return None if name is None else RESOURCE_DIR / name


def _argos_route(source: str, target: str) -> tuple[ArgosPackage, ...]:
    from .translate import plan_route

    if source == target:
        return ()
    route = plan_route(lambda a, b: (a, b) in ARGOS_PACKAGES, source, target)
    if route == "direct":
        return (ARGOS_PACKAGES[(source, target)],)
    if route is not None:  # "pivot:en"
        pivot = route.split(":", 1)[1]
        return (ARGOS_PACKAGES[(source, pivot)], ARGOS_PACKAGES[(pivot, target)])
    return ()


def pair_profile(source: str, target: str) -> PairProfile:
    """The configuration of ``source``→``target``. A pair not in ``PAIRS`` (both languages known) is
    built from the two language rows and is not ready. Raises ``ValueError`` for an unknown code."""
    src, tgt = get_language(source), get_language(target)
    pair = PAIRS.get((source, target))
    reasons = []
    if source == target:
        reasons.append("source and target are the same language")
    if pair is None:
        reasons.append(f"{source}→{target} is not in languages.PAIRS")
    elif not pair.ready:
        reasons.append(pair.note or "not measured yet")
    if src.script not in SOURCE_SCRIPTS:
        reasons.append(f"a source in {src.script} script is not supported (the ASR filters split words on spaces)")
    if pair is not None:
        glossary = _resource(pair.glossary)
    else:  # an unlisted pair still gets a glossary file that follows the naming rule
        conventional = RESOURCE_DIR / f"glossary_{source}_{target}.tsv"
        glossary = conventional if conventional.is_file() else None
    return PairProfile(
        source=source, target=target, ready=not reasons, not_ready="; ".join(reasons),
        whisper_language=src.whisper, asr_model=src.asr_model, asr_fallback=src.asr_fallback,
        restore=src.restore, hallucinations=_resource(src.hallucinations), junk_tokens=_resource(src.junk_tokens),
        glossary=glossary, argos_route=_argos_route(source, target),
        mt_codes={b: (src.mt[b], tgt.mt[b]) for b in src.mt if b in tgt.mt},
        tts_voice=(pair.tts_voice if pair is not None and pair.tts_voice else tgt.edge_voice),
        glossary_placeholder=pair.glossary_placeholder if pair is not None else None,
        tts_engine=pair.tts_engine if pair is not None else "edge",
        tts_policy=pair.tts_policy if pair is not None else "off",
        tts_call_timeout_s=pair.tts_call_timeout_s if pair is not None else None,
        tts_sentence_timeout_s=pair.tts_sentence_timeout_s if pair is not None else None,
        tts_fallback=pair.tts_fallback if pair is not None else "off",
        macos_voice=tgt.macos_voice,
        asr_hints=pair.asr_hints if pair is not None else "off",
        translator=pair.translator if pair is not None else "offline",
        macos_locale=tgt.macos_locale, target_script=tgt.script,
    )


def ready_pairs() -> list[tuple[str, str]]:
    """The pairs the GUI and the CLI offer, in table order (never a same-language pair)."""
    return [k for k, p in PAIRS.items() if p.ready and k[0] != k[1] and pair_profile(*k).ready]


def check_tables(languages: Mapping[str, Language] | None = None, pairs: Mapping[tuple[str, str], Pair] | None = None,
                 packages: Mapping[tuple[str, str], ArgosPackage] | None = None) -> None:
    """Raise ``ValueError`` on an inconsistent table (run at import; the tests pass broken tables)."""
    languages = LANGUAGES if languages is None else languages
    pairs = PAIRS if pairs is None else pairs
    packages = ARGOS_PACKAGES if packages is None else packages
    for code, lang in languages.items():
        for model in (lang.asr_model, lang.asr_fallback):
            if model is not None and not asr_model_supports(model, code):
                raise ValueError(f"languages: {code}: ASR model '{model}' does not recognise '{code}'")
        for name in (lang.hallucinations, lang.junk_tokens):
            if name is not None and not (RESOURCE_DIR / name).is_file():
                raise ValueError(f"languages: {code}: missing resource file {name}")
    for (s, t), pair in pairs.items():
        if (pair.source, pair.target) != (s, t):
            raise ValueError(f"PAIRS[{s!r}, {t!r}] holds {pair.source}→{pair.target}")
        if s not in languages or t not in languages:
            raise ValueError(f"PAIRS: {s}→{t} names an unknown language")
        if s == t:
            raise ValueError(f"PAIRS: {s}→{t}: source and target are the same language")
        if pair.ready and languages[s].script not in SOURCE_SCRIPTS:
            raise ValueError(f"PAIRS: {s}→{t} cannot be ready: a {languages[s].script} source is not supported")
        if pair.glossary is not None and not (RESOURCE_DIR / pair.glossary).is_file():
            raise ValueError(f"PAIRS: {s}→{t}: missing glossary file {pair.glossary}")
        if pair.tts_voice is not None and not pair.tts_voice.lower().startswith(t + "-"):
            raise ValueError(f"PAIRS: {s}→{t}: voice {pair.tts_voice} does not speak '{t}'")
        from .tts import TTS_ENGINES, TTS_FALLBACKS, TTS_POLICIES

        if (pair.tts_engine not in TTS_ENGINES or pair.tts_policy not in TTS_POLICIES
                or pair.tts_fallback not in TTS_FALLBACKS
                or any(v is not None and v <= 0 for v in (pair.tts_call_timeout_s, pair.tts_sentence_timeout_s))):
            raise ValueError(f"PAIRS: {s}→{t}: unknown speech setting ({pair.tts_engine}, {pair.tts_policy}, "
                             f"{pair.tts_call_timeout_s}, {pair.tts_sentence_timeout_s}, {pair.tts_fallback})")
        if "macos" in (pair.tts_engine, pair.tts_fallback) and languages[t].macos_voice is None:
            raise ValueError(f"PAIRS: {s}→{t}: speech uses the macOS voice but '{t}' has none")
        from .translate import MT_MODELS

        if pair.translator not in ("offline", "google", *MT_MODELS):
            raise ValueError(f"PAIRS: {s}→{t}: unknown translator '{pair.translator}'")
        from .asr import ASR_HINT_CHOICES

        if pair.asr_hints not in ASR_HINT_CHOICES:
            raise ValueError(f"PAIRS: {s}→{t}: unknown ASR hint mode '{pair.asr_hints}'")
        if pair.asr_hints != "off" and s not in HINT_SOURCES:
            raise ValueError(f"PAIRS: {s}→{t}: ASR name hints are for {', '.join(sorted(HINT_SOURCES))} sources only")
        if pair.glossary_placeholder is not None:
            from .glossary import FORMS, INLINE

            if pair.glossary_placeholder not in (*FORMS, INLINE):
                raise ValueError(f"PAIRS: {s}→{t}: unknown glossary placeholder form '{pair.glossary_placeholder}'")
    for (s, t), pkg in packages.items():
        if (pkg.source, pkg.target) != (s, t) or s not in languages or t not in languages:
            raise ValueError(f"ARGOS_PACKAGES[{s!r}, {t!r}] is inconsistent ({pkg.source}→{pkg.target})")


def get_language(code: str) -> Language:
    try:
        return LANGUAGES[code]
    except KeyError:
        raise ValueError(f"Unknown language '{code}' (known: {', '.join(sorted(LANGUAGES))})") from None


def mt_code(code: str, backend: str) -> str | None:
    """The code ``backend`` uses for app language ``code``; None if the backend does not list it."""
    return get_language(code).mt.get(backend)


def normalize(text: str, code: str) -> str:
    return NORMALIZERS[get_language(code).normalizer](text)


check_tables()
