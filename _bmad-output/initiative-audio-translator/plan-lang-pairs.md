---
title: 'Language-pair groundwork: one pair profile at session start, vi→en only, behaviour unchanged'
type: 'refactor + feature'
created: '2026-12-05'
status: 'built 2026-12-05 (decisions in §7)'
baseline_revision: '28c5960'
branch: 'feat/lang-pairs'
route: 'full'
risk: 'medium (touches session start: ASR, MT, glossary, restore, TTS)'
context: ['plan-multilingual-readiness.md §3']
---

## Intent

The supervisor has not chosen the language pairs yet. This step builds the shared groundwork of
`plan-multilingual-readiness.md` §3, so that a measured pair can later be added as data (a
`languages.py` row, a `PAIRS` entry, resource files) instead of code changes.

**No new pair, no new language row.** Vietnamese → English is the only pair, and it must behave
exactly as on `main`: same transcripts, same translations, same events, same log columns (one
column added at the end).

## Boundaries

**Always**
- One function, `languages.pair_profile(source, target)`, returns everything the pair decides. The
  orchestrator calls it once per session start and reads every per-pair value from the result.
- `Settings` keeps the user's choices (model selection, translator backend, restore mode, glossary
  on/off and extra file, voice). Their defaults stay what they are today, i.e. the vi→en values. A
  test checks that these defaults equal `pair_profile("vi", "en")`, so the two cannot drift apart.
- The front ends (GUI, CLI) offer only pairs marked **ready**. Today that is only vi→en. The GUI
  pair dropdown never lists a pair whose source and target are the same language.
- **Precedence at session start: the user's choice > the pair's configuration > the default.**
  A user choice is a CLI flag or a GUI control: `--model` / the model dropdown, `--translator` /
  the translator dropdown, `--glossary` / `--no-glossary`, `--restore`, `--ns` / the noise
  dropdown, `--asr-anti-stall` / the anti-stall box, `--asr-threads`. The pair profile never
  overrides one of them. The orchestrator reads the profile next to `Settings` and never writes it
  into `Settings` (a test checks that `Settings` is unchanged by a session start). What the pair
  decides is what no user control sets: the default ASR model and its fallback, whether `restore
  auto` restores, the blacklist and junk lists, the shipped glossary file, the Argos route, the
  backend codes, the voice. A user choice that the pair makes impossible is never silently
  replaced: an incompatible ASR model the user picked is refused with an error (§2); `--restore
  vibert-capu` on a non-Vietnamese source keeps today's warning and runs without restoration;
  `--translator offline` on a pair without an Argos route keeps today's warning and runs on Google.

**Never**
- No change to the filters that split words on spaces (`collapse_repeats`, `has_loop_tail`,
  `trim_truncated_tail`, `strip_cap_tail`, the ≥ 4-word blacklist rule, the glossary syllable
  rule, the log word counts). The configuration states that sources written in Chinese, Japanese
  or Korean script are not supported.
- No new library, no download, no change to measured thresholds (anti-stall caps, indicator, VAD,
  pre-roll). These stay global and remain vi-measured.
- No per-script tokenisation (§3 step 4) and no CJK glossary fix (Finding G). Both are left for
  the first pair that needs them.

## 1. Data structures (`languages.py`)

```python
@dataclass(frozen=True)
class Language:                     # existing fields unchanged
    code, name, whisper, asr_model, edge_voice, fleurs, normalizer, bleu_tokenize, mt
    # new, with defaults so existing rows/tests keep working:
    asr_fallback: str | None = None # vi: "small" (used when PhoWhisper is not converted)
    script: str = "latin"           # see SOURCE_SCRIPTS
    restore: bool = False           # casing/punctuation restore wanted for this source (vi: True)
    hallucinations: str | None = None  # ghost-sentence list next to the code (vi: hallucinations_vi.txt)
    junk_tokens: str | None = None     # junk-token list (vi: junk_tokens_vi.txt, found on PhoWhisper)

# Scripts a SOURCE language may use. The ASR filters, the blacklist, the glossary syllable rule and
# the latency-log word counts split words on spaces: a source in Chinese (han), Japanese (kana/han)
# or Korean (hangul) script is NOT supported yet. A pair with such a source can never be ready.
SOURCE_SCRIPTS = ("latin",)

# ASR models that only know some languages (missing = multilingual Whisper).
ASR_MODEL_LANGUAGES = {"phowhisper-small": ("vi",), "phowhisper-medium": ("vi",)}
def asr_model_supports(model: str, lang: str) -> bool: ...

@dataclass(frozen=True)
class ArgosPackage:
    source: str; target: str        # app codes
    url: str                        # pinned version in the file name (translate-vi_en-1_9)
    size_mb: int                    # shown while downloading ("~66 MB", as today)

ARGOS_PACKAGES = {("vi", "en"): ArgosPackage("vi", "en", "https://argos-net.com/v1/translate-vi_en-1_9.argosmodel", 66)}

@dataclass(frozen=True)
class Pair:
    source: str; target: str
    ready: bool                     # measured, offered in GUI/CLI
    glossary: str | None = None     # shipped file; None = no shipped glossary
    tts_voice: str | None = None    # None = LANGUAGES[target].edge_voice
    evidence: tuple[str, ...] = ()  # results files that justify "ready"

PAIRS = {("vi", "en"): Pair("vi", "en", ready=True, glossary="glossary_vi_en.tsv",
                             evidence=("results/asr_fleurs_demand.csv", "results/mt_vi_en.csv",
                                       "results/mt_glossary_vi_en.csv"))}

@dataclass(frozen=True)
class PairProfile:                  # what pair_profile() returns; everything the pair decides
    source: str; target: str
    ready: bool; not_ready: str     # reason when not ready ("" when ready)
    whisper_language: str           # faster-whisper language= ("vi")
    asr_model: str                  # "phowhisper-small"
    asr_fallback: str | None        # "small"
    restore: bool                   # True = "auto": the converted restorer for the source, if any
    hallucinations: Path | None     # .../hallucinations_vi.txt (None = confidence thresholds only)
    junk_tokens: Path | None        # .../junk_tokens_vi.txt (None = off)
    glossary: Path | None           # .../glossary_vi_en.tsv
    argos_route: tuple[ArgosPackage, ...]   # 1 = direct, 2 = through English (PivotTranslator), () = none
    mt_codes: Mapping[str, tuple[str, str]] # argos/google/nllb/m2m100 -> (source code, target code)
    tts_voice: str                  # "en-US-AriaNeural"
    key: str                        # "vi-en" (latency-log column)

def pair_profile(source: str, target: str) -> PairProfile: ...
def ready_pairs() -> list[tuple[str, str]]: ...   # [("vi", "en")]
```

- **Argos route** comes from `ARGOS_PACKAGES` through the existing `translate.plan_route`:
  `direct`, else `pivot:en` (two packages, run by the existing `PivotTranslator`), else none.
  With no route, offline mode uses Google with a warning, as it already does when the package
  check fails.
- **Unlisted pair** (both languages known, not in `PAIRS`): the profile is built from the two
  language rows with `ready=False`. It is never offered in GUI/CLI. The orchestrator still runs it
  with a WARNING, so that a new pair can be measured before it is marked ready.
- **Unknown language code**: `ValueError`, so the session fails to start with a clear message.
- **Mutual checks at import, plus a test:** every `PAIRS` entry names known languages; a ready
  pair has a source script in `SOURCE_SCRIPTS`; a ready pair's ASR model supports its source.

## 2. Guarding against PhoWhisper on a non-Vietnamese source (approved)

Today, with a source other than `vi`, the app still loads PhoWhisper (`model_size` default) and
silently produces Vietnamese-looking garbage.

**Proposed rule.** If the user explicitly chose the incompatible model, refuse with a clear error.
If the model only comes from a default or from an earlier selection, switch to the pair's model
and warn.

| Where the model comes from | Behaviour |
|---|---|
| CLI `--model phowhisper-small` given explicitly with `--source` ≠ vi | argparse error before start: "phowhisper-small only recognises Vietnamese; use a multilingual model (small, medium, …) for 'en'" |
| CLI without `--model` | `--model` default becomes "the pair's model" (vi→en: phowhisper-small, as today) |
| GUI model dropdown, user picks a model the current source does not support | `select_model` refuses (ERROR event, dropdown returns to the selected model: existing refusal path) |
| Session start: the selected model (default/leftover) does not support the source | The session uses the pair's model (then its fallback if not converted), with a WARNING naming both models; `data={"model_language_fallback": True, ...}`. Shown in the GUI banner and the log; the latency log records the model that really ran. `_selected` is not changed (same as today's "not converted" fallback). |
| `Settings.asr_fallback_model` does not support the source | The pair's fallback is used instead. `None` still means "no fallback", as today. |

**Why not only an error:** the pair and the model are chosen in two separate controls. A model
chosen for one pair would then block starting another, and the user would have to change two
things. **Why not only an automatic switch:** it would override a model the user typed on the
command line.

Today, with vi→en the only ready pair, none of these paths can be reached from the GUI or CLI.
They are covered by tests that add an extra pair temporarily (monkeypatch).

## 3. Files changed

| File | Change |
|---|---|
| `src/audio_translator/languages.py` | §1: new `Language` fields (vi row filled: fallback `small`, restore on, the two list files; en row: no lists, restore off), `SOURCE_SCRIPTS`, `ASR_MODEL_LANGUAGES`, `ArgosPackage`/`ARGOS_PACKAGES`, `Pair`/`PAIRS`, `PairProfile`, `pair_profile`, `ready_pairs`, `asr_model_supports`, validation. Docstring: the app now reads this table. |
| `src/audio_translator/config.py` | `argos_vi_en_url` removed (it moves to `ARGOS_PACKAGES`; only `eval/mt_bench.py` read it). The comments on `source_lang`/`target_lang`/`model_size`/`tts_voice` say that they are user choices and that the pair profile supplies the defaults. Default values unchanged. |
| `src/audio_translator/asr.py` | `filter_from_settings(settings, profile=None)`: blacklist and junk lists from the profile files (None → empty). Without a profile the vi files are used, as today, so the benches are unchanged. `WhisperASR.set_language(language, segment_filter)`: a cached model gets the session's language and filter, the same way `set_decoding` already gives it the decoding options. No change to the space-split filters. |
| `src/audio_translator/orchestrator.py` | `_start_session`: `self._profile = pair_profile(s.source_lang, s.target_lang)` (no new event for a ready pair, so vi→en emits exactly the events it did; a WARNING if the pair is not ready). ASR: language guard (§2), then the existing "not converted" fallback; `_make_recognizer` uses the profile's language and filter; `set_language` on the model that really runs. `select_model` refuses an incompatible model. MT: `_prepare_translator` follows `argos_route`, either direct (one package) or `PivotTranslator` (two packages, Argos codes from the profile). The download message uses the package size. `_offline_tr` is cached per route, so changing the pair reloads it. Glossary: the profile's file. Restore: `Settings.restore == "auto"` follows `profile.restore`. TTS: `EdgeTTS(profile voice)`, unless `Settings.tts_voice` already fits the target (vi→en: the same voice). The RESULT message uses the profile's codes (`VI:` / `EN:` unchanged), and RESULT data gains `source_lang`/`target_lang`. Latency-log session field `pair`. |
| `src/audio_translator/glossary.py` | `Glossary.load(source, target, user_path, shipped=...)`: the shipped file comes from the profile; the default stays `glossary_<src>_<tgt>.tsv`. |
| `src/audio_translator/latency_log.py` | `LATE_SESSION_FIELDS = ["asr_threads", "pair"]`: the new column goes after every existing one, so old logs are still read, and rows appended to an old log keep its columns in place. `text_vi`/`text_en`/`n_words_*` keep their names; the docstring says they hold the source/target text. |
| `src/audio_translator/cli.py` | `--source`/`--target` (default `vi`/`en`; a not-ready or unknown pair gives an argparse error listing the ready pairs), `--list-pairs` (every `PAIRS` entry with ready / not ready and the reason). `--model` default = the pair's model, and the explicit-contradiction error of §2. `format_event` labels come from the event's languages (`VI:`/`EN:` unchanged). "Speak Vietnamese." comes from the language name (unchanged for vi). |
| `src/audio_translator/gui.py`, `gui_strings.py` | `lang_label` replaced by `pair_combo` (QComboBox in the same place in the control row). Items = `ready_pairs()`, text from `gui_strings.LANG_NAMES` ("Tiếng Việt → Tiếng Anh"). Disabled unless stopped (`_apply_state`), with a tooltip saying it can only be changed while stopped. Choosing an item sets `source_lang`/`target_lang` in the orchestrator's settings at once (only possible while stopped), so the next session and `select_model` see it. The GUI `parse_args` does not get `--source/--target` (one ready pair). |
| `eval/mt_bench.py` | `default_argos_package()` reads `ARGOS_PACKAGES[("vi","en")]` instead of `Settings.argos_vi_en_url`. |
| `README.md`, `README.en.md` | The GUI row description (the pair dropdown replaces the label); the CLI flags `--source/--target/--list-pairs`; one paragraph on the pair table, "ready" status, the CJK-source limit and the PhoWhisper guard. |
| `tests/…` | §5. |

Not touched: `translate.py` (the `PivotTranslator`, `plan_route` and `OfflineTranslator` already
in it are reused as they are), `restore.py`, `tts.py`, `segmenter.py`, `health.py`, `denoise.py`,
the other benches, and every resource file.

## 4. How "behaviour unchanged" is checked

1. **Unit tests.** All 480 existing tests pass. **Two existing assertions change, because they
   check exactly what this step was asked to change:**
   - `tests/test_frontends.py:124`: `w.lang_label.text() == "Tiếng Việt → Tiếng Anh"` becomes
     `w.pair_combo.currentText() == "Tiếng Việt → Tiếng Anh"` (the label is now a dropdown; same text).
   - `tests/test_asr_threads.py:118` (found while building): it asserted that `asr_threads` is the
     *last* log column; the `pair` column now goes after it, as asked. It now asserts
     `COLUMNS[-2:] == ["asr_threads", "pair"]` with the text columns right before (same intent:
     late columns after every older one).

   No other existing test changes. In particular `test_offline_happy_path_makes_no_google_call` (no WARNING at all on
   vi→en) and the latency-log tests stay as they are.
2. **Golden comparison against `main`** (a script in the scratchpad, not committed, using only
   the public `Orchestrator` API, so the same file runs on both trees). `main` runs in a `git
   worktree`, with `PYTHONPATH` pointing at its `src`; the script prints `audio_translator.__file__`
   to show which tree it ran. Devices and TTS are fakes. Everything else is real and as the app
   runs it: Silero VAD, ModelManager + phowhisper-small (converted on this machine), ASR filter,
   vibert-capu (`restore=auto`), the glossary, and Argos from the cache. The Google factory raises,
   so a fallback cannot happen unnoticed and nothing goes to the network.
   - **ASR + full chain:** 50 VIVOS test utterances, taken round-robin over the 19 speakers in
     sorted id order, so the selection is fixed. Each clip is fed as 30 ms frames with 1 s of
     silence before and after, and the script waits for every segment's outcome before the next
     clip. Output TSV: clip id, segment, transcript, translation, drop reason.
   - **MT chain:** the 25 sentences of `eval/data/mt_custom_vi_en.tsv`. A scripted ASR returns
     each sentence, so this exercises restore → glossary → Argos exactly as `_mt_worker` does.
     Output TSV: id, translation.
   - **Session configuration:** the model that ran, the restorer, the number of blacklist phrases
     and a hash of them, the junk tokens, the number of glossary terms, the Argos package dir, the
     voice (the TTS object built without injection).
   - **Noise floor first:** `main` is run twice. If `main` differs from itself on some clip, that
     clip cannot be used for the comparison and is reported.
   - **Pass:** the branch output is byte-identical to `main` on all three files.
3. **Latency log.** Both runs write `--latency-log`. Ignoring wall time, timestamps and durations,
   every `main` column has identical values, and the branch has exactly one more column, last:
   `pair=vi-en`. `eval/latency_report.py` reads a `main` log, a branch log, and a `main` log with
   branch rows appended (mixed header).

## 5. New tests

- `test_languages.py`:
  - `pair_profile("vi","en")` equals today's constants: phowhisper-small / small, restore on,
    `asr.BLACKLIST_PATH`, `asr.JUNK_TOKENS_PATH`, `glossary_path("vi","en")`, one Argos package
    with today's URL, voice en-US-AriaNeural, codes vie_Latn/eng_Latn, vi/en, vi/en.
  - The `Settings` defaults equal that profile.
  - `ready_pairs() == [("vi","en")]`.
  - An unknown code raises; an unlisted pair is not ready and says why.
  - `PAIRS` validation: an unsupported source script cannot be ready, and a ready pair's ASR model
    must support its source.
  - `asr_model_supports`.
  - The route from a fake package table: direct, `pivot:en`, none.
- `test_orchestrator.py`:
  - Source `en` with phowhisper-small selected runs the pair's model, with the WARNING.
  - `select_model("phowhisper-small")` with source `en` is refused.
  - A cached model gets `set_language` when the pair changes between sessions.
  - Pivot wiring with fake packages: two `prepare` calls with the right codes, the text goes
    through both legs, Google is used for a failing segment.
  - The offline cache follows the route.
  - The voice comes from the profile when `Settings.tts_voice` does not fit the target.
  - A not-ready pair emits a WARNING; a ready one does not.
  - The latency log gets `pair=vi-en` as its last column.
- `test_frontends.py`:
  - The pair dropdown lists only ready pairs (a monkeypatched not-ready pair is hidden), defaults
    to "Tiếng Việt → Tiếng Anh", is locked unless stopped, and writes `source_lang`/`target_lang`.
  - CLI: `--source/--target` default to vi/en; a not-ready pair is an error; `--list-pairs`
    output; an explicit `--model phowhisper-small` with a non-vi pair (monkeypatched ready) is an
    error; the `--model` default follows the pair.
- Precedence (§7.5): `--translator nllb-600m --no-glossary` through `cli.main` (a fake orchestrator
  factory captures the `Settings`) and through a real orchestrator session (NLLB factory called
  with `("nllb-600m","vi","en")`, no Argos `prepare` call, no glossary wrapper); `Settings`
  unchanged by a session start; `--restore off` / `--model small` kept on vi→en.
- Argos vi→en package (§7.3): URL, version 1.9 in the file name, the cache directory
  `~/.cache/audio-translator/argos/translate-vi_en-1_9`, the orchestrator's `prepare` call
  receives exactly that URL and `Settings.translation_cache_dir`, and
  `mt_bench.default_argos_package()` returns that directory.
- GUI: no same-language pair is ever listed.
- `test_latency_log.py`: `COLUMNS[:-1]` is the old column list and `COLUMNS[-1] == "pair"`;
  `latency_report` reads a log without the column.
- `test_asr.py`: `filter_from_settings` without a profile uses the vi lists; a profile without
  lists gives an empty blacklist and no junk tokens; `set_language`.
- `test_glossary.py`: `Glossary.load` with `shipped=None` uses only the user file.

## 6. Order of work

1. `languages.py` + its tests.
2. `asr.py`, `glossary.py`, `latency_log.py` + their tests.
3. Orchestrator wiring + its tests; the full suite after each part.
4. CLI and GUI + their tests.
5. The golden comparison against `main` (§4.2, §4.3), with the numbers reported.
6. README / README.en, then the full suite.
7. Commit, push `feat/lang-pairs` (no PR, no merge).

## 7. Decisions (approved 2026-12-05)

1. **§2 rule approved:** an explicit incompatible model is refused with an error; a default or
   leftover model is switched to the pair's model with a warning naming both models; the latency
   log records the model that really ran.
2. **Not-ready pairs:** the GUI and CLI refuse them; the orchestrator runs them with a WARNING so a
   bench can measure a new pair. `test_auto_restore_without_a_model_is_silent[en]` (en→en) stays
   unchanged. The GUI pair dropdown never lists a same-language pair.
3. **`Settings.argos_vi_en_url` removed**, moved to `ARGOS_PACKAGES`; `eval/mt_bench.py` follows.
   The vi→en package keeps exactly its URL, its version (1.9) and its cache directory
   (`~/.cache/audio-translator/argos/translate-vi_en-1_9`), so a machine that already has it never
   downloads it again. A test checks all three, and that `mt_bench` finds the same directory.
4. **Push the branch only**, no PR, no merge (the user opens and merges the PR).
5. **Precedence** user choice > pair > default, as in Boundaries. Test: vi→en with `--translator
   nllb-600m` and `--no-glossary` keeps both choices (NLLB runs, no Argos package is prepared, no
   glossary wraps the translator), checked through the CLI and through the orchestrator.

## 8. Next steps (not in this step; the design leaves room for them)

- **The model dropdown should only show models that fit the source language of the selected
  pair.** Room left: `asr_model_supports(model, lang)` and `ASR_MODEL_LANGUAGES` are the data the
  dropdown will filter on; `select_model` already refuses an incompatible model, so filtering is
  a GUI-only change (`_list_models` + refresh when the pair changes).
- **Which pair the user's `--glossary` file applies to.** Today `Settings.glossary_path` is added
  to whatever pair the session runs, which is right while vi→en is the only pair. Room left:
  `Glossary.load(source, target, user_path, shipped=...)` already receives the pair, so the user
  file can later be tied to one pair (for example a header line `# pair: vi-en` or a per-pair
  setting) without changing the orchestrator.

## 9. Results (2026-12-05)

**Tests:** 522 passed (`uv run --group eval pytest -q`): the 480 existing tests (two assertions
changed, §4.1) plus 42 in `tests/test_lang_pairs.py`.

**Golden comparison against `main` (28c5960)**, as in §4.2. The script ran each tree from its own
`src`, checked through `audio_translator.__file__`.

| Compared | main run 1 vs main run 2 (noise floor) | main run 1 vs branch |
|---|---|---|
| 50 VIVOS clips → 51 segments, all played (transcript + translation) | identical | identical |
| 25 `mt_custom_vi_en` sentences (restore → glossary → Argos) | identical | identical |
| Session configuration (model `phowhisper-small`, language `vi`, 9 blacklist phrases with the same hash, junk `unk`/`ofc`, `vibert-capu`, 8 glossary terms `zqx`, Argos dir `…/argos/translate-vi_en-1_9`, voice `en-US-AriaNeural`, no warning) | identical | identical |
| Latency log, non-timing columns | identical | identical; one extra column, last: `pair` = `vi-en` |

Google was never called (its factory raised), and nothing was dropped or overflowed.

**`eval/latency_report.py`** runs (exit 0) on:
- a `main` log;
- a branch log;
- a `main` log with branch rows appended (102 rows read).

`main`'s own report also reads a branch log.

**A harness problem found and fixed on the way.** The first round gave different ASR output even
between two `main` runs: segment lengths differed by 30–90 ms. The cause was the fake mic, which
sent filler silence between clips for as long as the wait lasted. Silero scores 512-sample windows
over 480-sample frames, so the number of filler frames shifted its windows. Once the fake mic sent
only the queued frames, every run was identical. The app code was not involved.
