"""Glossary of proper names for MT: protect terms with placeholders, fall back safely.

* ``glossary_<src>_<tgt>.tsv`` (shipped) + optional user files (``--glossary PATH``, repeatable): one
  entry per line ``source<TAB>target[<TAB>flags]``; ``#`` comments. A source term needs >= 3 syllables
  (Vietnamese is written syllable by syllable) unless flagged ``short_ok``. A user file adds to
  the shipped one and overrides an identical source term. Its first line may be ``# pair: en-vi``:
  the file is then used for that pair only (``read_pair_header``); without it, for the pair the app
  was launched with (plan-pair-en-vi.md §6.3).
* Matching (``Glossary.find``): Unicode NFC, case-insensitive, tone marks kept, whole words,
  longest term first, never across punctuation. An English-source glossary also matches the
  possessive form inside a term: a word before the last may carry 's or ’s ("Hanoi's University of
  Science and Technology", how Whisper often writes it), and the whole span is the term
  (plan-en-asr-hotwords.md §6). After the last word nothing changes: "HUST's" matches "HUST" and
  leaves "'s" to MT, as before. It also matches an abbreviation of the table (one word of 3 or more
  letters with 2 or more capitals: HUST, SoICT) written with a dot after each letter, "H.U.S.T." or
  "S.O.I.C.T", as Whisper sometimes writes them. The span ends at the last letter, so a final dot
  stays in the sentence. Two-letter forms ("U.S.", "a.m.") are never read this way
  (plan-en-asr-hotwords.md §17).
* Several source spellings may point to one target. One flagged ``alias`` in column 3 (e.g. "Tran
  Chung Nghia", how Whisper writes "Tran Trung Nghia") is matched and translated like any entry but
  is never given to Whisper as a name hint (``terms``); ``canonical`` gives the spelling to hint
  instead (plan-en-asr-hotwords.md §16).
* ``GlossaryTranslator`` wraps a translator: a sentence without a term goes to it unchanged; one
  with terms is translated with placeholders, which must each come back exactly once, and are
  then replaced by the target terms. Otherwise the sentence is translated again without the
  glossary (a "fallback"). No placeholder ever reaches the output.
* A target in Han, kana or Hangul is written without spaces around the placeholder ("我是ZQX1的学生"):
  ``latin_target=False`` bounds it by ASCII letters and digits instead of ``\\w``, and reads
  full-width forms (ＺＱＸ１) as ASCII (plan-pairs-vi-x.md §4).

plan-glossary.md.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

GLOSSARY_DIR = Path(__file__).parent
MIN_SYLLABLES = 3
SHORT_OK = "short_ok"
ALIAS = "alias"  # another spelling of a term: matched, never a name hint


def glossary_path(source: str, target: str) -> Path:
    return GLOSSARY_DIR / f"glossary_{source}_{target}.tsv"


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


_PAIR_HEADER = re.compile(r"#\s*pair\s*:\s*(.*?)\s*$", re.IGNORECASE)
_PAIR_VALUE = re.compile(r"([a-z]{2,3})\s*[-→>]+\s*([a-z]{2,3})", re.IGNORECASE)


def read_pair_header(path: Path) -> tuple[str, str] | None:
    """The pair of a user glossary file's ``# pair: en-vi`` header (its first non-blank line), or None
    without one. A header that names no pair raises ``GlossaryError`` (the file is then skipped)."""
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        m = _PAIR_HEADER.fullmatch(line)
        if m is None:
            return None
        v = _PAIR_VALUE.fullmatch(m.group(1))
        if v is None or v.group(1).lower() == v.group(2).lower():
            raise GlossaryError(f"{path}:{n}: '# pair:' needs two language codes, e.g. '# pair: en-vi'")
        return v.group(1).lower(), v.group(2).lower()
    return None


@dataclass(frozen=True)
class Entry:
    source: str  # NFC
    target: str
    origin: str  # "file:line"
    alias: bool = False  # another spelling of a term (column 3 ``alias``): never a name hint


class GlossaryError(ValueError):
    pass


def parse(path: Path, *, strict: bool) -> tuple[list[Entry], list[str]]:
    """Entries of ``path`` and the problems found (``file:line: why``). ``strict`` raises on the
    first problem (the shipped file); otherwise bad lines are skipped and reported (a user file)."""
    entries, problems = [], []
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = nfc(raw).rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cols = [c.strip() for c in line.split("\t")]
        where = f"{path}:{n}"
        why = None
        if len(cols) < 2 or not cols[0] or not cols[1]:
            why = "needs 'source<TAB>target'"
        else:
            flags = {f.strip().lower() for f in (cols[2] if len(cols) > 2 else "").split(",") if f.strip()}
            if len(cols[0].split()) < MIN_SYLLABLES and SHORT_OK not in flags:
                why = (f"'{cols[0]}' has fewer than {MIN_SYLLABLES} syllables "
                       f"(generic words are refused; add '{SHORT_OK}' in column 3 to keep it)")
            elif not re.search(r"\w", cols[0]) or re.search(r"[.,;:!?]", cols[0]):
                why = f"'{cols[0]}' must be words only (no punctuation)"
        if why:
            if strict:
                raise GlossaryError(f"{where}: {why}")
            problems.append(f"{where}: {why}")
            continue
        entries.append(Entry(" ".join(cols[0].split()), cols[1], where, alias=ALIAS in flags))
    return entries, problems


# Possessive ending a word inside an English term: ' or ’ then s, before the next word.
_POSSESSIVE = r"(?:['’]s)?"
# Glossaries whose terms are written in these languages also match the possessive form and the
# dotted form of an abbreviation.
POSSESSIVE_LANGUAGES = frozenset({"en"})
ABBREV_MIN_LETTERS = 3  # "U.S.", "a.m.", "e.g." are never read as a term
ABBREV_MIN_CAPITALS = 2


def dotted(word: str) -> str | None:
    """Regex of ``word`` written with a dot between its letters ("H.U.S.T", a final dot not included),
    for an abbreviation of the table: one word of letters only, at least ``ABBREV_MIN_LETTERS``
    letters and ``ABBREV_MIN_CAPITALS`` capitals (HUST, SoICT); None for any other word. Not inside a
    longer dotted run: no letter-dot before it, no dot-letter after it ("X.H.U.S.T", "H.U.S.T.S")."""
    if (len(word) < ABBREV_MIN_LETTERS or not word.isalpha()
            or sum(c.isupper() for c in word) < ABBREV_MIN_CAPITALS):
        return None
    return r"(?<!\w\.)" + r"\.".join(map(re.escape, word)) + r"(?!\.\w)"


class Glossary:
    def __init__(self, entries: list[Entry], *, possessive: bool = False) -> None:
        by_key: dict[str, Entry] = {}
        for e in entries:  # later entries (the user file) override identical source terms
            by_key[e.source.casefold()] = e
        self.entries = list(by_key.values())
        self.possessive = possessive
        # longest first (syllables, then characters): the alternation tries them in this order
        ordered = sorted(self.entries, key=lambda e: (-len(e.source.split()), -len(e.source)))
        self._target = {e.source.casefold(): e for e in ordered}
        self._ordered = ordered
        if ordered and possessive:
            # one named group per term: the match says which term it is, also when a possessive was
            # skipped ("Hanoi's University of …") or the term has an apostrophe of its own
            gap = _POSSESSIVE + r"[ \t]+"
            alts = "|".join(f"(?P<t{i}>" + gap.join(map(re.escape, e.source.split()))
                            + (f"|{d}" if (d := dotted(e.source)) else "") + ")"
                            for i, e in enumerate(ordered))
            self._re = re.compile(rf"(?<!\w)(?:{alts})(?!\w)", re.IGNORECASE)
        elif ordered:
            alts = "|".join(r"[ \t]+".join(map(re.escape, e.source.split())) for e in ordered)
            self._re = re.compile(rf"(?<!\w)(?:{alts})(?!\w)", re.IGNORECASE)
        else:
            self._re = None

    @classmethod
    def load(cls, source: str, target: str, user_path=None, *,
             shipped: Path | None | str = "auto") -> tuple["Glossary", list[str]]:
        """Shipped file (strict) + user files (lenient), later files overriding earlier ones. A missing
        user path raises ``FileNotFoundError``.

        ``user_path``: one path or a list of paths, added as given (the caller picks the files of the
        pair, ``read_pair_header``). ``shipped``: the pair's file (``languages.PairProfile.glossary``;
        None = no shipped glossary); "auto" = ``glossary_<source>_<target>.tsv``."""
        if isinstance(shipped, str):
            shipped = glossary_path(source, target)
        entries = parse(shipped, strict=True)[0] if shipped is not None and shipped.is_file() else []
        problems: list[str] = []
        paths = [user_path] if isinstance(user_path, (str, Path)) else list(user_path or ())
        for raw in paths:
            if not raw:
                continue
            p = Path(raw).expanduser()
            if not p.is_file():
                raise FileNotFoundError(f"Glossary file not found: {p}")
            user, found = parse(p, strict=False)
            entries += user
            problems += found
        return cls(entries, possessive=source in POSSESSIVE_LANGUAGES), problems

    def __len__(self) -> int:
        return len(self.entries)

    def terms(self) -> list[str]:
        """The source terms in file order (shipped file first, then the user's new ones), each once,
        aliases left out: the ASR name hint (plan-en-asr-hotwords.md §2)."""
        return [e.source for e in self.entries if not e.alias]

    def canonical(self, entry: Entry) -> str:
        """The spelling to give Whisper for ``entry``: its own, or for an alias the first non-alias
        spelling of the same target (the alias itself when it has none)."""
        if not entry.alias:
            return entry.source
        return next((e.source for e in self.entries if e.target == entry.target and not e.alias), entry.source)

    def find(self, text: str) -> list[tuple[int, int, Entry]]:
        """(start, end, entry) of each term in ``text`` (NFC), left to right, longest first, no overlap."""
        if self._re is None:
            return []
        out = []
        for m in self._re.finditer(nfc(text)):
            if self.possessive:
                entry = self._ordered[int(m.lastgroup[1:])]
            else:
                entry = self._target[" ".join(m.group(0).split()).casefold()]
            out.append((m.start(), m.end(), entry))
        return out


# Placeholder forms (plan-glossary.md); "inline" puts the target term itself in the source.
FORMS = {
    "x": lambda k: f"X{k}",
    "zqx": lambda k: f"ZQX{k}",
    "bracket": lambda k: f"[{k}]",
    "under": lambda k: f"__T{k}__",
}
INLINE = "inline"
# Anything that still looks like one of our placeholders after restoring: never let it out.
_RESIDUE = {
    "x": re.compile(r"(?<![\w-])X\d+(?!\w)"),
    "zqx": re.compile(r"ZQX|ZQ\s*X", re.IGNORECASE),
    "bracket": re.compile(r"\[\s*\d+|\d+\s*\]"),  # also half of one: "[1"
    "under": re.compile(r"__|(?<![\w])T\d+__"),
    INLINE: None,
}
# The same for a target in Han, kana or Hangul (text folded by _FULLWIDTH): those letters are \w too, so
# only ASCII ones bound a placeholder; any remains of ZQX and an unknown-token mark count as well.
_A = "A-Za-z0-9_"
_RESIDUE_CJK = {
    "x": re.compile(rf"(?<![{_A}-])X\s?\d+(?![{_A}])|<unk>"),
    "zqx": re.compile(r"Z\s?Q|Q\s?X|Z\s?<unk>|<unk>\s?X", re.IGNORECASE),
    "bracket": re.compile(r"[\[【]\s*\d+|\d+\s*[\]】]"),
    "under": re.compile(rf"__|(?<![{_A}])T\d+__|_T\d|<unk>"),
    INLINE: None,
}
# Full-width ASCII (Ａ, １, ＿, ［) -> ASCII, one character for one: positions stay the same.
_FULLWIDTH = {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}


def protect(text: str, found: list[tuple[int, int, Entry]], form: str) -> tuple[str, list[tuple[str, Entry]]]:
    """``text`` with each found term replaced by its placeholder; (placeholder, entry) pairs."""
    text = nfc(text)
    out, pos, slots = [], 0, []
    for k, (a, b, e) in enumerate(found, 1):
        ph = e.target if form == INLINE else FORMS[form](k)
        out += [text[pos:a], ph]
        slots.append((ph, e))
        pos = b
    out.append(text[pos:])
    return "".join(out), slots


def _restore_cjk(translated: str, slots: list[tuple[str, Entry]], form: str) -> str | None:
    """``restore`` for a target in Han, kana or Hangul script."""
    folded = translated.translate(_FULLWIDTH)
    spans = []
    for ph, e in slots:
        hits = list(re.finditer(re.escape(ph) if form == "bracket" else rf"(?<![{_A}]){re.escape(ph)}(?![{_A}])",
                                folded, re.IGNORECASE if form == INLINE else 0))
        if len(hits) != 1:
            return None
        spans.append((hits[0].start(), hits[0].end(), e.target))
    spans.sort()
    kept, out, pos = [], [], 0
    for a, b, target in spans:
        if a < pos:  # one inline term inside another: not two placeholders
            return None
        kept.append(folded[pos:a])
        out += [translated[pos:a], target]
        pos = b
    kept.append(folded[pos:])
    residue = _RESIDUE_CJK.get(form)
    # looked for in the model's own text only, joined by a line break: a term never hides or makes one
    if residue is not None and residue.search("\n".join(kept)):
        return None
    return "".join([*out, translated[pos:]])


def restore(translated: str, slots: list[tuple[str, Entry]], form: str, *, latin_target: bool = True) -> str | None:
    """The translation with placeholders replaced by target terms, or None when any placeholder is
    missing, repeated or deformed (the caller then falls back)."""
    if not latin_target:
        return _restore_cjk(translated, slots, form)
    out = translated
    for ph, e in slots:
        pat = re.compile(rf"(?<!\w){re.escape(ph)}(?!\w)" if form != "bracket" else re.escape(ph),
                         re.IGNORECASE if form == INLINE else 0)
        hits = pat.findall(out)
        if len(hits) != 1:
            return None
        out = pat.sub(lambda _m, t=e.target: t, out, count=1)
    residue = _RESIDUE.get(form)
    if residue is not None and residue.search(out):
        return None
    return out


class GlossaryTranslator:
    """Wraps a translator with the glossary. ``last`` = what the last call did: "" (no term), the
    source terms used (``;``-joined), or ``"fallback"``. ``stats`` counts calls."""

    def __init__(self, inner, glossary: Glossary, form: str = "x", *, latin_target: bool = True) -> None:
        if form not in FORMS and form != INLINE:
            raise ValueError(f"unknown placeholder form {form!r}")
        self.inner = inner
        self.glossary = glossary
        self.form = form
        self.latin_target = latin_target
        self.last = ""
        self.stats = {"calls": 0, "with_terms": 0, "fallbacks": 0}

    def __getattr__(self, name):  # load(), supports(), … of the wrapped translator
        return getattr(self.inner, name)

    def translate(self, text: str) -> str:
        self.stats["calls"] += 1
        found = self.glossary.find(text)
        if not found:
            self.last = ""
            return self.inner.translate(text)  # unchanged input: identical output
        self.stats["with_terms"] += 1
        protected, slots = protect(text, found, self.form)
        result = restore(self.inner.translate(protected) or "", slots, self.form, latin_target=self.latin_target)
        if result is None:
            self.stats["fallbacks"] += 1
            self.last = "fallback"
            return self.inner.translate(text)
        self.last = ";".join(dict.fromkeys(e.source for _ph, e in slots))
        return result
