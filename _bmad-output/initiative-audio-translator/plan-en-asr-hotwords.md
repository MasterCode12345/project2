---
title: 'English ASR: proper-name hints from the glossary; possessive matching in the en glossary'
type: 'feature + measurement'
created: '2026-12-06'
status: 'approved 2026-12-06 with the decisions of §13; recorder done, waiting for the recordings'
baseline_revision: '5172521'
branch: 'feat/en-asr-hotwords'
route: 'full'
risk: 'medium (a decoder prompt can make Whisper write the hint words where nobody said them)'
context: ['plan-pair-en-vi.md', 'plan-glossary.md', 'plan-hallucination-guard.md', 'plan-asr-anti-stall.md']
---

## Intent

Real test, 2026-12-06, pair en→vi, a Vietnamese speaker talking English: `small.en` mishears the
proper names, so the glossary never sees them:

| Said | Whisper wrote |
|---|---|
| Tran Trung Nghia | Jeongjung Nia |
| HUST | host |
| SoICT | NOICT / L.O.R. |
| Hanoi University of Science and Technology | Hanoi's University of Science and Technology |

In the last case the glossary does not match because of the "'s". Argos then translates the words
one by one and leaves "Hanoi": "Đại học Khoa học và Công nghệ Hanoi".

This plan:
1. gives Whisper the English terms of the pair's glossary as a hint, for English sources only;
2. measures that hint on recordings of the user's own voice, and on FLEURS and noise for harm;
3. makes the en glossary match the possessive form.

vi→en must not change at all.

## Boundaries

- Only English sources: the pair profile turns hints on. vi→en never gets a hint, even when a cached
  multilingual model (`small`) serves both pairs.
- No new library. Recording uses `sounddevice`, which the app already uses for capture.
- The user's recordings stay in `~/gr2_manual/names_en/` (outside the repo). Only aggregated
  numbers go into `results/`. Per-clip transcripts also stay in `~/gr2_manual/`.
- No change to MT, TTS, VAD or the ASR filters.
- Push the branch, never merge, no PR.

## 1. What faster-whisper does with a hint (1.2.1, read from its source)

- `initial_prompt="X"` puts `<|startofprev|>` + `encode(" X")` before the start-of-transcript
  tokens, for the **first 30 s window** only. The app always runs with
  `condition_on_previous_text=False`, so faster-whisper resets the prompt after that window.
- `hotwords="X"` puts **the same tokens** in the same place (`get_prompt`), for **every** window.
  It does nothing when a `prefix` is set (the app sets none). It is cut at 223 tokens.
- So for an app segment under 30 s (almost all of them), the two parameters with the same text give
  the **same decoder input**. A test will pin this down by checking the prompt that reaches
  CTranslate2.
- The comparison that can differ is therefore between two **texts**. Each is passed through the
  parameter that suits it:
  - **`hotwords`**: the bare term list, comma-separated, e.g. "Tran Trung Nghia, Tran Hai Anh,
    HUST, SoICT, Hanoi University of Science and Technology, …". It is a list, so it goes through
    `hotwords`, which also covers windows after 30 s.
  - **`prompt`**: one natural sentence that uses the terms, e.g. "A talk by Tran Trung Nghia with
    Tran Hai Anh about HUST, SoICT, Hanoi University of Science and Technology and Vietnam
    National University." It goes through `initial_prompt`, the way Whisper's paper primes
    vocabulary.
  - **`off`**: no hint (today).
- **Risk found while reading:** with any prompt, the app's real-token limit for one attempt grows
  from 224 to `448 − prompt_len + 1` (`asr.real_token_limit`). For a ~45-token hint that is about
  400. A decoding that loops on noise could therefore run about twice as long before it stops.
  The bench reports the worst ASR time on noise (`noise_asr_ms_max`) and `cap_hits`. If they get
  worse, the fix is to cap the generated tokens at Whisper's usual 224 through the existing
  `DecodeLimiter` (shown at stop 2, not done blindly).

## 2. The hint in the app

- **Terms:** the source terms of the session's glossary, i.e. the shipped `glossary_en_vi.tsv` plus
  the user's `--glossary` files for that pair (the same `Glossary` object the MT uses that session),
  in file order with no duplicates.
  - Today that is 7 terms, about 45 tokens.
  - If there are more, they are cut at about 120 tokens. The cut is logged once (INFO, "ASR hint:
    first N of M terms"), never silently.
- **Mode:** `Settings.asr_hints: str | None = None` (`--asr-hints {off,hotwords,prompt}`, CLI and GUI
  launch). `None` = the pair's value, from a new `Pair.asr_hints`:
  - vi→en: `off`, always.
  - en→vi: `off` until the measurements pass (§5).
  - The user's flag comes first, as for every other setting.
- **The sentence of `prompt` mode** is built from the terms by a fixed English template. Names of
  people go first ("A talk by A with B…"), the rest after "about".
- **`--asr-prompt`** (the existing user prompt, Vietnamese experiments) keeps working:
  - with `hotwords` both are sent (faster-whisper puts the hotwords before the prompt);
  - with `prompt` mode the user's own prompt wins, with one WARNING.
- **Per session:** a cached model keeps what it was built with. So hints are set at every session
  start, like `set_decoding` / `set_language` (`WhisperASR.set_hints(hotwords, prompt)`). They are
  read once per `transcribe` call under the same lock as the decoding options, so a call that is
  still running keeps its own hint.
  - Side fix: today `--asr-prompt` only reaches a model when it is built (a cached model keeps the
    old prompt). It will go through the same path.
- **Logs:** the latency log gets a column `asr_hint` (`off` / `hotwords` / `prompt`). The session
  start logs one INFO line "ASR hint: hotwords, 7 terms".

## 3. Recordings of the user's voice: `eval/record_names.py`

### Sentences (fixed in the script; you may change them before recording)

**17 sentences with names** (`n01`–`n17`): 18 glossary names, plus "Hanoi" in n17:

| id | Sentence | Names |
|---|---|---|
| n01 | My name is Tran Trung Nghia. | Tran Trung Nghia |
| n02 | Tran Trung Nghia is a final-year student. | Tran Trung Nghia |
| n03 | Please send the report to Tran Trung Nghia before Friday. | Tran Trung Nghia |
| n04 | My supervisor is Tran Hai Anh. | Tran Hai Anh |
| n05 | Tran Hai Anh will review our project next week. | Tran Hai Anh |
| n06 | I had a meeting with Mr. Tran Hai Anh this morning. | Tran Hai Anh |
| n07 | I study at HUST. | HUST |
| n08 | HUST has a very large campus. | HUST |
| n09 | Many of my friends from HUST work in Japan. | HUST |
| n10 | SoICT has many laboratories. | SoICT |
| n11 | I am a student of SoICT. | SoICT |
| n12 | SoICT is part of HUST. | SoICT, HUST |
| n13 | Hanoi University of Science and Technology is the largest technical university in Vietnam. | HUST (full) |
| n14 | I graduated from Hanoi University of Science and Technology last year. | HUST (full) |
| n15 | Vietnam National University and Hanoi University of Science and Technology work together on this project. | VNU, HUST (full) |
| n16 | My sister studies at Vietnam National University. | VNU |
| n17 | I live in Hanoi with my family. | Hanoi (for §6) |

**5 trap sentences without names** (`t01`–`t05`): words a hint could wrongly pull towards a name.

| id | Sentence | Trap |
|---|---|---|
| t01 | Who will host the meeting tomorrow? | "host" → HUST |
| t02 | I love the hustle and bustle of the city. | "hustle" → HUST |
| t03 | Social media is very popular among students. | "social" → SoICT |
| t04 | The science and technology museum opens at nine. | part of the HUST name |
| t05 | Can you check the train schedule for me? | "train" → Tran |

**Two takes per sentence:** take 1 in list order, take 2 in a shuffled order (fixed seed). That gives
44 clips, about 10–15 minutes.

### How to record

```sh
cd ~/GR2 && git switch feat/en-asr-hotwords && git pull
uv run python eval/record_names.py --list-devices
uv run python eval/record_names.py --input "Tên micro"
```

- **Use the microphone of real calls** (headset or the Mac's own), in a quiet room.
- **Speak as in a call:** your usual English, natural speed, no spelling, no exaggerated
  pronunciation. "HUST" and "SoICT" the way you say them to people.
- **For each sentence:**
  1. The script shows the text.
  2. **Enter** starts. Wait about half a second, say the sentence.
  3. **Enter** stops.
  4. The script prints the length and level, and warns if the clip is too quiet, clipped, or
     nearly empty.
  5. **Enter** keeps it, `p` plays it back, `r` records again.
- **Stopping and resuming:** you can stop with Ctrl+C at any time; the next run only records the
  missing clips.
  - `--redo n07-2` records one clip again.
  - `--check` lists what is recorded or missing, with lengths.
- **Output:** files go to `~/gr2_manual/names_en/` (`n07-1.wav`, …, 16 kHz mono 16-bit) with
  `manifest.tsv` (id, take, text, expected names, device, time).
  - The script refuses an output folder inside the repo.
- Tell me when it is done; nothing needs to be sent, the bench reads that folder.

## 4. Measurements (one at a time, never in parallel)

All with the app's own path: `small.en`, Silero, pre-roll 600 ms, the ASR filter and the English
ghost list. Each runs with the three modes `off` / `hotwords` / `prompt`.

1. **Your recordings** (`eval/names_bench.py`, new): each clip as recorded, and again mixed with
   DEMAND at 10 dB (same mixing as the benches). Per mode:
   - **names found:** expected names that `Glossary.find` finds in the ASR text, with the
     possessive fix of §6. This is exactly "the name reaches the glossary".
   - **names right in Vietnamese:** the final translation (Argos + glossary) contains the expected
     Vietnamese name.
   - **false names:** glossary terms found that were not said (all 5 trap sentences count here).
   - normalised WER of these sentences, and ASR p50.
   - Per-clip texts are written to `~/gr2_manual/names_en/results_<mode>.tsv`. Only totals go to
     `results/asr_names_en.csv`.
2. **FLEURS en** (`eval/asr_bench.py`, gets `--hint-modes off,hotwords,prompt`): 100 utterances,
   seed 0, clean and DEMAND 10 dB. Reported:
   - normalised WER (`wer_wn`), ASR p50 / p95 / max;
   - **hint insertions:** hint terms in a transcript whose reference does not contain them;
   - `cap_hits`. → `results/asr_fleurs_en_hints.csv`.
3. **Ghosts on noise only:** the same bench on the noise-only clips, MUSAN clean / 10 / 5 dB and
   DEMAND 10 / 5 dB (the cells of stop 2). Reported:
   - `ghost_texts` per cell;
   - **hint echoes:** a ghost that contains a hint term, i.e. Whisper writing the hint when nobody
     speaks;
   - `noise_asr_ms_max`. → `results/asr_fleurs_en_hints_filters.csv`.
4. **Short real phrases** (`eval/short_phrase_bench.py`: "Thank you.", "Okay.", … 48 clips): still
   0/48 dropped, and none turned into a name.
5. **Golden comparison vs `main`** (`eval/session_replay.py`, mt and asr): vi→en identical.

Time: about 1 h of CPU in all, plus your recording.

## 5. Rule for turning a hint on by default (en sources)

A mode becomes the default only if **all** of these hold. Your four criteria come first, made
concrete; items 5 and 6 are my proposed additions.

1. **Names on your recordings clearly better:** names found rise by at least **20 points**
   (absolute), counted on the 36 glossary-name occurrences of the clean clips (18 × 2 takes;
   n17's "Hanoi" is not a glossary name). On the 10 dB clips names found must not drop.
2. **FLEURS en WER** (normalised) not worse than `off` by more than **0.2 points**, clean and DEMAND
   10 dB, each.
3. **Ghosts on noise only** not higher in any of the 5 cells, and **0 hint echoes**.
4. **ASR p50** at most **+10 %** over `off` (FLEURS clean and 10 dB, each).
5. *(proposed)* **No new false name:** false names on the trap sentences no more than with `off`,
   and **0 hint insertions** on FLEURS. A wrong name in a call is worse than a missed one.
6. *(proposed)* **Worst case not worse:** `noise_asr_ms_max` and `cap_hits` not higher than `off`.
   If they are, cap the tokens (§1) and measure again before turning it on.

If both modes pass, the one with more names found wins. Within 1 name, the one with fewer false
names, then the lower p50. If neither passes, hints stay `off`: the flag stays for trying, and the
numbers go into the README.

## 6. Glossary: possessive form, and "Hanoi"

### Possessive (English source terms only, i.e. pairs whose source is `en`)

- **Inside a term:** a non-final word of a multi-word term may carry `'s` or `’s`. So "Hanoi's
  University of Science and Technology" matches "Hanoi University of Science and Technology", and
  the whole span is replaced. This is the ASR error seen in the real test.
- **At the end of a term:** this already matches today. "Tran Hai Anh's lab" matches "Tran Hai Anh"
  and leaves "'s lab" to MT. Probe: Argos gives "Phòng thí nghiệm của Trần Hải Anh ở tầng 3", which
  is correct.
- **Tests against false matches:**
  - "Hanoi's universities of science and technology" (plural): no match.
  - "the university's science and technology": no match.
  - "Hanois University …" or "Hanoi' University …": no match.
  - "Tran's Hai Anh" matches "Tran Hai Anh": the rule is the same for every multi-word term, and
    such a text can only be a mis-hearing of that name.
  - "Vietnam's National University" matches VNU, which is intended.
  - "HUST's lab" and "SoICT's lab" match the short terms. "host's" and "Hust" inside "Hustle"
    never match.
  - A Vietnamese-source glossary (vi→en) is unchanged.

### Should "Hanoi" → "Hà Nội" (`short_ok`) be added?

**Proposal: no**, measured first. A quick probe (Argos en→vi 1.9, no bench) translated "Hanoi"
correctly in 6 of 6 plain sentences ("Tôi sống ở Hà Nội với gia đình.", "Hà Nội là thủ đô của
Việt Nam.", …). The "Hanoi" left in the real test came from the possessive case, which the long
term now catches. Adding the entry would put a placeholder into every sentence with "Hanoi", which
is today translated correctly. Each placeholder is a small risk.

Two things still to check:
- "Ha Noi" written as two words stays "Ha Noi" in Argos. If Whisper writes it that way on your
  recordings (n17, n13–n15), I propose `Ha Noi → Hà Nội` (`short_ok`) instead.
- A 40-sentence template probe ("in/to/from Hanoi", "Hanoi's …", start and end of sentence),
  Argos with and without the entry: if any sentence comes out worse without it, the entry is
  proposed.

The "no false match" test for a `Hanoi` entry is written either way: no "Hanoian", and inside the
long term the long term wins.

## 7. vi→en unchanged

- Hints come from the pair profile; vi→en is `off` and the tests check that no hint reaches a
  Vietnamese session, also through a cached multilingual model.
- The golden comparison (§4.5) must say SAME.

## 8. Tests (new; changes to existing tests are reported one by one)

- **Prompt identity:** `hotwords` and `initial_prompt` with the same text give the same prompt
  tokens (`get_prompt` spied). The mode reaches `transcribe` as the right parameter.
- **Hint text:** built from the session glossary (shipped + user file of the pair; a user file of
  another pair is not used); cut at the token limit with one INFO; `prompt` template;
  `--asr-prompt` with each mode.
- **Precedence and per-session setting:** `--asr-hints` > `Pair.asr_hints`. vi→en never gets a hint.
  A cached model gets the hint of each session and loses it on the next vi→en session. A
  `transcribe` call that is already running keeps its own hint.
- **Possessive matching** (above) and the `Hanoi` false-match test.
- **`record_names.py`:** with a fake recorder (no microphone):
  - the manifest and file names;
  - resuming skips recorded clips;
  - `--redo` replaces one clip;
  - an output folder inside the repo is refused;
  - the sentence list has the names it claims (each expected name is found by the glossary).
- **`names_bench.py`:** smoke with a fake ASR (names found, false names, Vietnamese check).
- **`asr_bench.py --hint-modes`:** smoke; hint insertions and echoes counted.

## 9. Docs

- **README** (en→vi section):
  - the hint, its flag and the measurements;
  - the possessive rule;
  - the "Hanoi" decision;
  - the recording bench.
- **README.en:** the same, shorter.
- **`docs/manual_test.md`:**
  - the recording guide (§3);
  - scenario (i) gets the names and the trap sentences;
  - "names right" and "false names" rows in the result table.

## 10. Files

| File | Change |
|---|---|
| `asr.py` | `WhisperASR.set_hints`; the hint read with the decoding options; `hotwords` / `initial_prompt` per call. |
| `languages.py` | `Pair.asr_hints` (vi→en `off`; en→vi `off` until §5); `PairProfile.asr_hints`. |
| `config.py`, `cli.py`, `gui.py` | `Settings.asr_hints`, `--asr-hints`. |
| `orchestrator.py` | Hint terms from the session glossary; `set_hints` at session start; INFO line; `asr_hint` latency column. |
| `glossary.py` | Possessive inside English terms; `Glossary.terms()` for the hint. |
| `glossary_en_vi.tsv` | Only if §6 says so. |
| `eval/record_names.py` | New: the recorder. |
| `eval/names_bench.py` | New: names on the recordings. |
| `eval/asr_bench.py` | `--hint-modes`; hint insertions and echoes. |
| `eval/short_phrase_bench.py` | `--hint-modes`. |
| `tests/…` | §8. |
| `README.md`, `README.en.md`, `docs/manual_test.md` | §9. |

## 11. Stops

1. **This plan** (now): waiting for your approval.
2. **Code and recorder:** I build §2, §6, the recorder and the benches. Then you record (§3).
   Meanwhile I run the FLEURS, noise and short-phrase benches, and the golden comparison.
3. **Results:** once the recordings are in, the names bench runs. I apply the §5 rule and set the
   default as the rule says, push, and report all tables. Nothing is merged, so you can still turn
   it back before your PR.

## 12. Questions for you

1. **Rule of §5:** do you approve the two added criteria (no new false name / 0 hint insertions; the
   worst case not worse)? And "clearly better" = **+20 points** of names found?
2. **Stop 3:** set the default directly when the rule passes (as in §11), or stop and show the
   tables first?
3. **"Hanoi":** do you agree with *not* adding it, unless the probe or your recordings show a case
   Argos gets wrong ("Ha Noi")?
4. **Sentences of §3:** keep them as they are, or change some (e.g. other people or places you name
   in real calls)?

## 13. Decisions (approved 2026-12-06)

1. **Rule of §5** with both added criteria (0 hint insertions on FLEURS, no new false name on the
   trap sentences; the worst case not worse). "Clearly better" = names found **+20 points** on the
   36 occurrences, **on both** the clips as recorded **and** the DEMAND 10 dB mix (not only "not
   lower" at 10 dB).
2. **Token cap with a hint, always on:** when a hint is on, every attempt keeps the same real-token
   limit as without a hint (224 real tokens), through the existing `DecodeLimiter` of the
   anti-stall work. This is not left as a "maybe" in §1. Check: on FLEURS and on the recordings,
   the transcripts with and without the cap are **identical** (no normal sentence reaches it). The
   worst ASR time on noise-only clips is reported for all three modes.
3. **Stop 3 = stop:** when the rule passes, show the tables first. The default is **not** turned
   on until approved.
4. **"Hanoi" not added.** "Ha Noi" → "Hà Nội" (`short_ok`) only if Whisper writes it as two words
   on the recordings.
5. **The 22 sentences** of §3 as they are.
6. **Order:** the recorder first (`eval/record_names.py`, pushed), then the user records. **No heavy
   bench runs while the user records.**

**Recorder done** (`eval/record_names.py`, `tests/test_record_names.py`, 9 tests). It also refuses
BlackHole as the input: that is the app's virtual microphone, not the user's voice.
