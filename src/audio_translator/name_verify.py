"""Verified two-pass name hint for English sources (``--asr-hints verify``, plan-en-asr-hotwords.md §16).

Pass 1 recognises a segment without a hint, as always. Only when its text holds a phrase **near** a
glossary term that the glossary does not already find (``near_terms``: the same sound key, or letters
nearly the same) is the segment recognised again with a name hint (pass 2): only the near terms
(``scope="near"``, the app's) or the whole ``prompt`` hint (``"all"``, measured by the benches).
Pass 2 is kept only when (``judge``):

1. it is not empty;
2. it holds every triggered term (compared by the target, so an alias counts);
3. it keeps every term pass 1 already had, as often (``lost_terms``; plan §18): live test, segment 5,
   "Chun-Hai Aang teaches us SOICT" -> "Tran Hai Anh teaches us S.O.I.C.T." lost SoICT;
4. any other term new in pass 2 replaces, at the same place, a pass-1 phrase whose sound key is close
   (``EXTRA_KEY_RATIO``): "SOICD is part of Boost." -> "SoICT is part of HUST.";
5. the words outside every term are nearly unchanged (``REST_RATIO``).

Otherwise pass 1 stays. The thresholds were set on the design recordings (§15); the fresh recordings
of §16 check them.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from .asr import HINT_TOKEN_CAP, Prompting, fit_hint

VERIFY_SCOPES = ("near", "all")
MIN_KEY = 4  # a sound key shorter than this ("CVn" = "Tran", "John", "chain") never triggers
LETTER_RATIO = 0.85  # letters of the phrase vs the term (difflib), when the keys differ
REST_RATIO = 0.80  # words outside the terms, pass 1 vs pass 2: "nearly unchanged"
EXTRA_KEY_RATIO = 0.75  # another new term: sound key of the pass-1 phrase it replaces vs its own
MIN_EXTRA_KEY = 3

_DIGRAPHS = (("ngh", "n"), ("ng", "n"), ("gh", "g"), ("ph", "f"), ("th", "t"), ("tr", "C"), ("ch", "C"),
             ("zh", "C"), ("sh", "s"), ("ck", "k"))
_ONE = str.maketrans({"j": "C", "c": "k", "q": "k", "z": "s", "x": "s", "d": "t", "b": "p", "g": "k", "v": "f"})


def sound_key(word: str) -> str:
    """A rough sound key for English letters spelling Vietnamese names and abbreviations: vowels -> V,
    "tr"/"ch"/"j" -> C, voiced -> voiceless, h silent after the first letter, repeats collapsed.
    "Tran" and "Chan" -> CVn, "Nghia" and "nia" -> nV, "HUST" and "host" -> hVst, "SoICT" and "SOICD" -> sVkt."""
    w = re.sub(r"[^a-z]", "", word.lower())
    for a, b in _DIGRAPHS:
        w = w.replace(a, b)
    w = w.translate(_ONE)
    out: list[str] = []
    for i, ch in enumerate(w):
        c = "V" if ch in "aeiouy" else ch
        if c == "h" and i > 0:
            continue
        if c == "w" and i > 0:
            c = "V"
        if not out or out[-1] != c:
            out.append(c)
    return "".join(out)


def phrase_key(words: list[str]) -> str:
    """Sound key of the words written together ("Tran Hai Anh" = "Chanhayang" = CVnVn)."""
    return sound_key("".join(words))


def tokens(text: str) -> list[str]:
    """Words of ``text``, spelled-out capitals joined ("S.O.I.C.T" -> "SOICT")."""
    out: list[str] = []
    run: list[str] = []
    for w in re.findall(r"[A-Za-z0-9']+", text.replace(".", " ")) + [""]:
        if len(w) == 1 and w.isalpha() and w.isupper():
            run.append(w)
            continue
        if run:
            out.append("".join(run))
            run = []
        if w:
            out.append(w)
    return out


@dataclass(frozen=True)
class Trigger:
    entry: object  # glossary.Entry
    span: tuple[int, int]  # word span in ``tokens(pass 1)``
    phrase: str  # those words

    @property
    def label(self) -> str:
        """``term<-phrase``, e.g. "Tran Trung Nghia<-Chanchung Nia" (latency log)."""
        return f"{self.entry.source}<-{self.phrase}"


def near_terms(text: str, glossary) -> list[Trigger]:
    """One trigger per target term that ``text`` holds a near form of but not the term itself (pass 1
    already right: no trigger). Entries are tried in file order, so a term's own spelling comes before
    its aliases; phrases of 1 to (term words + 1) words (Whisper may write a name in fewer words,
    "Chanchungia")."""
    have = {e.target for _a, _b, e in glossary.find(text)}
    words = tokens(text)
    out: list[Trigger] = []
    for e in glossary.entries:
        if e.target in have:
            continue
        tw = e.source.split()
        tkey, tletters = phrase_key(tw), "".join(tw).lower()
        best = None
        for n in range(1, len(tw) + 2):
            for i in range(0, len(words) - n + 1):
                span = words[i:i + n]
                letters = "".join(span).lower()
                if (len(tkey) >= MIN_KEY and phrase_key(span) == tkey) or (
                        len(tletters) >= 4 and SequenceMatcher(None, letters, tletters).ratio() >= LETTER_RATIO):
                    best = (i, i + n)
                    break
            if best:
                break
        if best:
            out.append(Trigger(e, best, " ".join(words[best[0]:best[1]])))
            have.add(e.target)
    return out


@dataclass(frozen=True)
class Verdict:
    accepted: bool
    reason: str = ""  # "" when kept; "empty", "term_missing: X", "other_term: X" or "rest_changed: 0.72"


def _term_spans(text: str, found) -> list[tuple[int, int]]:
    """Word spans (in ``tokens(text)``) of the glossary matches ``found`` in ``text``."""
    spans = []
    for a, b, _e in found:
        before = len(tokens(text[:a]))
        spans.append((before, before + len(tokens(text[a:b]))))
    return spans


def _rest(words: list[str], spans: list[tuple[int, int]]) -> list[str]:
    drop = {i for a, b in spans for i in range(a, b)}
    return [w.lower() for i, w in enumerate(words) if i not in drop]


def _replaced_near(w1: list[str], w2: list[str], span2: tuple[int, int], term: str) -> tuple[int, int] | None:
    """The pass-1 word span that pass 2's ``span2`` (a term) replaces at the same place, when its sound key
    is close to the term's; None otherwise (an inserted term, or one replacing unrelated words)."""
    sm = SequenceMatcher(None, [w.lower() for w in w1], [w.lower() for w in w2], autojunk=False)
    tkey = phrase_key(term.split())
    a, b = span2
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "replace" and j1 < b and a < j2:
            key = phrase_key(w1[i1:i2])
            if len(key) >= MIN_EXTRA_KEY and SequenceMatcher(None, key, tkey).ratio() >= EXTRA_KEY_RATIO:
                return i1, i2
    return None


def lost_terms(found1, found2) -> list[str]:
    """Terms of pass 1 (glossary matches ``found1``) that pass 2 (``found2``) no longer has, compared by
    target and counted: each lost occurrence once, in pass-1 order, by its pass-1 spelling."""
    left = Counter(e.target for _a, _b, e in found2)
    lost = []
    for _a, _b, e in found1:
        if left[e.target] > 0:
            left[e.target] -= 1
        else:
            lost.append(e.source)
    return lost


def judge(pass1: str, pass2: str, triggers: list[Trigger], glossary) -> Verdict:
    """Keep pass 2? See the module docstring for the five rules, checked in order. Reasons: ``empty``,
    ``term_missing: …``, ``term_lost: …``, ``other_term: …``, ``rest_changed: 0.xx``."""
    if not pass2.strip():
        return Verdict(False, "empty")
    found1, found2 = glossary.find(pass1), glossary.find(pass2)
    have1, have2 = {e.target for _a, _b, e in found1}, {e.target for _a, _b, e in found2}
    want = {t.entry.target for t in triggers}
    missing = [t.entry.source for t in triggers if t.entry.target not in have2]
    if missing:
        return Verdict(False, "term_missing: " + "; ".join(missing))
    lost = lost_terms(found1, found2)
    if lost:
        return Verdict(False, "term_lost: " + "; ".join(lost))
    w1, w2 = tokens(pass1), tokens(pass2)
    spans1 = [t.span for t in triggers] + _term_spans(pass1, found1)
    spans2 = _term_spans(pass2, found2)
    for (_a, _b, e), span in zip(found2, spans2):
        if e.target in have1 or e.target in want:
            continue
        near = _replaced_near(w1, w2, span, e.source)
        if near is None:
            return Verdict(False, f"other_term: {e.source}")
        spans1.append(near)
    r1, r2 = _rest(w1, spans1), _rest(w2, spans2)
    ratio = SequenceMatcher(None, r1, r2, autojunk=False).ratio() if (r1 or r2) else 1.0
    if ratio < REST_RATIO:
        return Verdict(False, f"rest_changed: {ratio:.2f}")
    return Verdict(True)


@dataclass(frozen=True)
class VerifyResult:
    text: str  # the text to use
    outcome: str = ""  # "" (no trigger), "accepted", "rejected" or "skipped"
    reason: str = ""  # why rejected or skipped
    terms: str = ""  # the triggers, "; "-joined ``term<-phrase``
    hint: str = ""  # pass 2's hint
    ms: float = 0.0  # pass 2's ASR time
    other: str = ""  # the text of the pass not used


class NameVerifier:
    """The session's name check: ``run(pass-1 text, recognize)`` decides whether to run pass 2
    (``recognize(Prompting)`` -> text) and which text to keep."""

    def __init__(self, glossary, *, scope: str = "near", count_tokens=None, clock=time.perf_counter) -> None:
        if scope not in VERIFY_SCOPES:
            raise ValueError(f"unknown verify scope {scope!r} (expected one of {', '.join(VERIFY_SCOPES)})")
        self.glossary = glossary
        self.scope = scope
        self._count = count_tokens or (lambda text: -(-len(text or "") // 3))
        self._clock = clock

    def hint(self, triggers: list[Trigger]) -> str | None:
        """Pass 2's ``prompt`` hint: the triggered terms (their non-alias spelling), or every term."""
        if self.scope == "all":
            terms = self.glossary.terms()
        else:
            terms = list(dict.fromkeys(self.glossary.canonical(t.entry) for t in triggers))
        return fit_hint(terms, "prompt", self._count)[0]

    def run(self, text1: str, recognize, busy=None) -> VerifyResult:
        """``busy()`` -> why pass 2 must not run now ("" = it may)."""
        triggers = near_terms(text1, self.glossary) if text1.strip() else []
        if not triggers:
            return VerifyResult(text1)
        terms = "; ".join(t.label for t in triggers)
        why = busy() if busy is not None else ""
        if why:
            return VerifyResult(text1, "skipped", f"busy: {why}", terms)
        hint = self.hint(triggers)
        if not hint:
            return VerifyResult(text1, "skipped", "no hint", terms)
        t0 = self._clock()
        text2 = (recognize(Prompting(initial_prompt=hint, token_cap=HINT_TOKEN_CAP)) or "").strip()
        ms = (self._clock() - t0) * 1000.0
        v = judge(text1, text2, triggers, self.glossary)
        if v.accepted:
            return VerifyResult(text2, "accepted", "", terms, hint, ms, other=text1)
        return VerifyResult(text1, "rejected", v.reason, terms, hint, ms, other=text2)
