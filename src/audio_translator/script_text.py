"""Text of the target language by script: spaces, length, placeholder boundaries (plan-pairs-vi-x.md §5).

Vietnamese, English and French put spaces between words; Korean puts them between word groups;
Chinese and Japanese put none. Every function leaves text of a spaced language exactly as it was, so
vi->en and en->vi do not change.
"""

from __future__ import annotations

import re

# Scripts written without spaces between words (``languages.Language.script``).
UNSPACED_SCRIPTS = frozenset({"han", "kana"})

# Han (with extension A and the compatibility block), hiragana, katakana, 々 and 〇.
_CJK_CHAR = "々〇぀-ヺー-ヿ㐀-䶿一-鿿豈-﫿\U00020000-\U0002fa1f"
# CJK punctuation and the full-width forms of ASCII punctuation (not the full-width letters/digits).
_CJK_PUNCT = "、-〄〈-〠・！-／：-＠［-｀｛-･‘’“”…"
_GAP = re.compile(rf"(?<=[{_CJK_CHAR}{_CJK_PUNCT}])[ \t　]+(?=[{_CJK_CHAR}{_CJK_PUNCT}])")
_UNIT = re.compile(rf"[{_CJK_CHAR}]|(?:(?![{_CJK_CHAR}])\w)+(?:[.,'’-](?:(?![{_CJK_CHAR}])\w)+)*")


def script_of(lang: str | None) -> str:
    from .languages import LANGUAGES

    row = LANGUAGES.get(lang or "")
    return row.script if row is not None else "latin"


def unspaced(lang: str | None) -> bool:
    return script_of(lang) in UNSPACED_SCRIPTS


def tidy_spaces(text: str, lang: str | None) -> str:
    """``text`` without the spaces a translation model or the joining of sentences left between two
    Han/kana characters or their punctuation ("谢谢。 我们 开始" -> "谢谢。我们开始"). Spaces next to a Latin
    word or a digit stay. A language with spaces: unchanged."""
    return _GAP.sub("", text) if unspaced(lang) else text


def count_units(text: str, lang: str | None) -> int:
    """Length of a sentence: words split on spaces; for Chinese and Japanese the number of characters,
    punctuation left out, a Latin word or a number counting as one ("我是HUST的学生" -> 6)."""
    return len(_UNIT.findall(text)) if unspaced(lang) else len(text.split())
