# Vendored from openai/whisper, commit 86098128c0b4f24f0e2aa2994de830614b474227,
# whisper/normalizers/__init__.py (MIT License, Copyright (c) 2022 OpenAI: see LICENSE in this folder).
# Used only by the benches, to score English WER as in the Whisper paper. Unchanged.
from .basic import BasicTextNormalizer as BasicTextNormalizer
from .english import EnglishTextNormalizer as EnglishTextNormalizer
