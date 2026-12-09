---
title: 'English ASR: proper-name hints from the glossary; possessive matching in the en glossary'
type: 'feature + measurement'
created: '2026-12-06'
status: 'done (2026-12-10): verify is the en→vi default (§16.7); live test and dotted abbreviations (§17); term_lost rule (§18)'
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

## 14. Results (stop 3, 2026-12-06): neither hint passes; the default stays `off`

All runs: `small.en`, Silero, the English ASR filter (`on` = the app's), seed 0, one at a time on M6.
The user's recordings (44 clips, 36 glossary-name occurrences) stay in `~/gr2_manual/names_en`; only
totals are in `results/`.

**Files:**
- `results/asr_names_en.csv`: the recordings (`eval/names_bench.py`). It comes from a second run that
  added the trap-word column; its transcripts are identical to the first run's, and its times
  differ by up to 8 % (`off` p50: 904 → 979 ms).
- `results/asr_fleurs_en_demand_hints.csv` (+ `_segments.tsv`): FLEURS en + DEMAND. This file is two
  runs with the same code and seed: the `off`/`hotwords` rows, then `prompt`/`prompt_nocap`. The first
  run was stopped at `hotwords_nocap` once hotwords was ruled out, so FLEURS has no cap check for
  hotwords.
- `results/asr_fleurs_en_musan_hints.csv`: FLEURS en + MUSAN 10 / 5 dB. MUSAN "clean" is digital
  silence, so there is no noise segment and nothing to measure.
- `results/short_phrases_en_small.en_hints.csv`: the short-phrase bench.
- `results/asr_names_two_pass_sim.csv`: the two-pass estimate (§15).

### 14.1 Rule of §5 / §13

| # | Criterion | off | hotwords | prompt |
|---|---|---|---|---|
| 1 | Names found, recordings as recorded (of 36) | 16 (44.4 %) | 28 (77.8 %, **+33.3**) | 30 (83.3 %, **+38.9**) |
| 1 | Names found, recordings + DEMAND 10 dB | 10 (27.8 %) | 27 (75.0 %, **+47.2**) | 29 (80.6 %, **+52.8**) |
| 2 | FLEURS WER (Whisper-normalised), clean | 6.43 | 7.19 (**+0.76**) ✗ | 7.06 (**+0.63**) ✗ |
| 2 | FLEURS WER, DEMAND 10 dB | 8.46 | 9.86 (**+1.40**) ✗ | 9.28 (**+0.82**) ✗ |
| 3 | Ghosts on noise only, DEMAND 10 / 5 dB | 15 / 16 | 21 / 25 ✗ | 9 / 9 |
| 3 | Ghosts on noise only, MUSAN 10 / 5 dB | 0 / 0 | 0 / 0 | 0 / 0 |
| 3 | Hint echoes (ghost holding a hint word), DEMAND 10 / 5 | 0 / 0 | **10 / 11** ✗ | 0 / 0 |
| 4 | ASR p50 per segment, FLEURS clean / DEMAND 10 dB | 1132 / 1139 ms | +7.2 % / **+10.4 %** ✗ | +5.4 % / +2.3 % |
| 4 | ASR p50 per clip, recordings clean / 10 dB | 979 / 985 ms | +4.4 % / +4.7 % | +4.6 % / +4.3 % |
| 5 | Glossary names in the 10 trap clips | 0 | 0 | 0 |
| 5 | Name words ("Tran") in the trap clips, clean / 10 dB | 0 / 0 | 2 / 1 | 2 / 1 |
| 5 | False names in the 34 name clips, clean / 10 dB | 0 / 0 | 1 / 1 | 2 / 2 |
| 5 | Hint terms inserted into FLEURS speech, DEMAND clean / 10 / 5 | 0 / 0 / 0 | **4 / 6 / 4** ✗ | **2 / 2 / 0** ✗ |
| 5 | Same, MUSAN 10 / 5 | 0 / 0 | **7 / 9** ✗ | **1 / 1** ✗ |
| 6 | Worst ASR time on a noise-only segment, DEMAND 10 / 5 dB | 1229 / 2246 ms | **4083 / 5894** ✗ | **5140 / 8379** ✗ |
| 6 | Same, MUSAN 5 dB (the only noise segment) | 959 ms | 1088 ms | **5394** ✗ |
| 6 | Speech segments reaching the token limit (`cap_hits`) | 0 | 0 | 0 |
| 6 | Worst ASR time per clip, recordings clean / 10 dB | 5.1 / 6.1 s | 2.1 / 4.4 s | 2.1 / 3.0 s |

Both modes clear criterion 1 by far. Both fail 2, 5 and 6; hotwords also fails 3 and 4.

**Hotwords** makes Whisper recite the list:
- on noise it writes "Hanoi University of Science and Technology, Vietnam National University,
  Tran Hai Anh" (10 such ghosts at 10 dB);
- in one clean FLEURS sentence, a 0.66 s segment became that list too (without a hint Whisper heard
  "Thank you." there and the filter dropped it).

**Prompt** echoes nothing on noise with the filter on, and even has fewer ghosts. With the filter off
it echoes 5 times at DEMAND 5 dB ("A talk by Tran Hai Anh with Tran Hai Anh."). It still puts names
into FLEURS speech at every level: "Hanoi University, located in Flagstaff, Arizona.", "Tran Hai Anh
with Tran Hai Anh", "Hanoi University of Vietnam National University of Vietnam National University
of Vietnam".

**Prompt's worst stall** (8.4 s, DEMAND 5 dB) is a temperature ladder of five attempts of 88–134
tokens each. The 224-token cap does not reach it: without the cap the same segment takes 9.7 s.

**Also seen on the recordings:**
- **"train" → "Tran":** t05 ("Can you check the train schedule for me?") becomes "Tran schedule" in
  both takes, with both hints. This is not a glossary term (one word), so it does not count as a
  false name; the trap-word column (`hint_words_traps`) shows it.
- **A wrong person (prompt):** in n02-2 Whisper wrote "Tran Hai Anh" where "Tran Trung Nghia" was
  said.
- **Probably said:** the other "false name" (n03-1, both hints) is likely real speech. That clip is
  11.6 s and seems to start with "My supervisor is Tran Hai Anh" before its own sentence. To
  confirm, listen to it.
- **"Tran Trung Nghia" is never matched:** Whisper writes "Trung" as "Chung" in every mode.
- **n04 without a hint:** "My supervisor is Tran Hai Anh." comes out empty in both takes. Whisper is
  unsure at every temperature ("My Super Vio is Chantai Aang", average log-prob −1.16), and the ASR
  filter drops it below −1.
- **Short phrases:** with a hint, "Okay." is written "OK." (4/48 hotwords, 5/48 prompt). The bench's
  word rule counts that as lost, but the text is kept and translated. No name word appears, and
  0/48 are lost without a hint.

### 14.2 Token cap (§13.2)

Rule check on `small.en` with the 41-token hotwords prompt: a cap of N gives exactly N real tokens
(10, 20, 40), as with no prompt.

Transcripts with and without the cap:

| Data | hotwords | prompt |
|---|---|---|
| Recordings, clean and 10 dB | 44/44 and 44/44 identical | 44/44 and 44/44 identical |
| FLEURS + DEMAND (sentences) | not run (ruled out first) | clean 100/100, 10 dB 100/100, 5 dB 99/100 |

The one difference at 5 dB is a temperature-0.2 retry where neither run came near 224 tokens.

### 14.3 Possessive matching (§6): kept

**Recordings, no hint:** names found 12 → **16** clean and 7 → **10** at 10 dB. This is n13, n14-2
and n15-1, where Whisper wrote "Hanoi's University of …". With a hint: +2 / +1. False names: 0 more.

**FLEURS:** 0 segments change (any mode). The en glossary matches no FLEURS reference.

**Tests:** 13 false-match cases.

The en→vi glossary MT bench was run again; see §14.5.

### 14.4 "Ha Noi"

Whisper never wrote "Ha Noi" in two words: 0 of the 8 clips with Hanoi, in every mode and condition.
So no `Ha Noi` entry is added (§13.4). n17 "I live in Hanoi with my family." is translated with
"Hà Nội" in 2/2 clips in every mode.

### 14.5 Golden comparison and glossary bench

**Glossary bench en→vi** (Argos, `zqx`, with the possessive form): identical to
`results/mt_glossary_en_vi.csv`. 100 % terms, 23/23 placeholders kept, 0 leaks, untouched 9/9,
24/24 and FLEURS 100/100, every BLEU/chrF the same (FLEURS 32.96), all 24 argos/zqx sample
translations identical; only times differ.

**Golden comparison vs main** (`eval/session_replay.py`, main = 5172521, run one after the other on
2026-12-06): `asr.tsv` (50 VIVOS utterances through a real vi→en session), `mt.tsv` (the
mt_custom sentences), `config_asr.json` and `config_mt.json` are **identical**. The latency logs have
the same rows and old columns; the only addition is the `asr_hint` column (`off` on every row),
and nothing else differs except timings. Verdict: SAME.

## 15. Estimate: a verified two-pass hint (not built; for the user's decision)

### Rule (thresholds fixed before reading any FLEURS output)

1. **Pass 1:** no hint, as now.
2. **Trigger:** pass 1 holds a phrase near a glossary term that the glossary does not already find.
   "Near" means one of:
   - the same sound key: vowels → V, tr/ch/j → C, voiced → voiceless, h silent inside a word,
     repeats collapsed; the key has ≥ 4 characters ("Chanchung Nia" = "Tran Trung Nghia" = CVnCVnV,
     "host" = "HUST" = hVst, "SOICD" = "SoICT" = sVkt);
   - letters ≥ 0.85 alike (difflib).

   The phrase is checked as 1 to (term words + 1) words.
3. **Pass 2:** recognise that segment again with the hint.
4. **Accept pass 2** only if all of these hold:
   - it holds that very term;
   - it holds no other new term;
   - the words outside the term are ≥ 0.80 alike;

   otherwise keep pass 1.

### How it was estimated (`eval/two_pass_sim.py`)

No new Whisper run. For the same segment and seed, the `off` transcript is pass 1 and the hint
mode's transcript (with the cap) is pass 2. Extra time = pass 2's own ASR time.

### Results

| Data | Pass 2 | Triggered | Accepted | Names found | False names | WER | ASR p50 |
|---|---|---|---|---|---|---|---|
| Recordings, clean (44 clips) | prompt | 13 | 9 | 16 → **25** (+25.0) | 0 → 0 | 21.7 → 16.0 | 979 → 1041 ms (+6.3 %) |
| Recordings, 10 dB | prompt | 17 | 12 | 10 → **22** (+33.3) | 0 → 0 | 30.9 → 25.4 | 984 → 1109 ms (+12.7 %) |
| Recordings, clean | hotwords | 13 | 8 | 16 → 24 | 0 → 0 | 21.7 → 17.1 | +6.3 % |
| Recordings, 10 dB | hotwords | 17 | 12 | 10 → 22 | 0 → 0 | 30.9 → 25.1 | +12.7 % |
| FLEURS + DEMAND clean / 10 / 5 (366 speech segments) | either | 0 / 0 / 0 | 0 | – | – | unchanged | unchanged |
| FLEURS noise-only (31 ghost texts) | either | 0 | 0 | – | – | – | – |

- **Traps:** t01 "host" triggers in both takes; pass 2 keeps "host", so it is rejected. The others
  ("train", "social", "hustle") do not trigger.
- **Rejected passes 2** (4 clean, 5 at 10 dB; `prompt`):
  - n01, both takes and both conditions: pass 2 writes "Tran Chung Nghia", not the term;
  - t01 (trap): pass 2 keeps "host";
  - n12-1 at 10 dB: pass 2 fixes both "SoICT" and "Boost" → "HUST". Both are right, but the "no
    other new term" rule rejects it.
- **The two false names of `prompt` never happen:** pass 1 of n02-2 and n03-1 holds nothing near a
  term, so pass 2 never runs there.
- **Estimator fix:** the first version masked the terms pass 1 already held only in pass 2's rest,
  so n15-1 at 10 dB ("Vietnam National University of panels University…") was rejected. The rest
  now leaves them out on both sides. This is a fix to how the rule is computed, not a threshold
  change: 10 dB went 11 → 12 accepted (names 21 → 22); nothing else moved.
- **Extra time:** about 1.0 s per triggered segment (1007–1022 ms), because the second decode runs
  after the first.
  - In a call this lands only on sentences that sound like a name.
  - The recordings' p50 rises because 13–17 of their 44 clips are such sentences; FLEURS' p50 does
    not move.
- **Sensitivity:** with looser thresholds (key ≥ 3 characters, letters ≥ 0.75), FLEURS triggers 5 / 5 /
  6 segments, still 0 accepted, at about 1.3–1.6 s each.

### Limits

- **The trigger is not tested on fresh data.** The sound key was designed while looking at a few of
  these recordings' mistakes, so the recording gains are optimistic. FLEURS is an independent
  check, but only for false triggers.
- **Pass 2 was simulated with the full hint (7 terms).** A real pass 2 could pass only the near
  term; that was not measured.
- **Pass 2 is reused, not re-run:** it is the `prompt` run's text for the same audio and segmenter.
  A real pass 2 with the same hint should give the same text, but that was not checked.

## 16. Decisions of 2026-12-09 and the verified two-pass hint (`--asr-hints verify`)

### 16.1 Decisions (the user, 2026-12-09)

1. Direct hints (`hotwords`, `prompt`): the default stays `off`; the flag is for trials only (§14).
2. Possessive matching: kept.
3. **Build the verified two-pass hint** as `--asr-hints verify`, default `off` until it passes the
   check of 16.5:
   - pass 2 gives Whisper only the terms near pass 1's text; also measure pass 2 with all terms;
   - pass 2 is kept when it holds the triggered term(s) and the rest is nearly unchanged; another
     new term is allowed when it is also near a phrase of pass 1 (n12: SoICT and HUST);
   - no pass 2 while the ASR queue is backed up (the light is already yellow or red for backlog);
   - the latency log says which segment ran pass 2, whether it was kept, and why.
4. **Alternative spellings in the glossary:** several English spellings may point to one Vietnamese
   term. Add "Tran Chung Nghia" → "Trần Trung Nghĩa" (Whisper writes "Trung" as "Chung" in every
   recording). Propose the shipped table or a user `--glossary` file; check for false matches.
5. **Check on fresh data** not used for the design: about 12 new sentences in `record_names.py`
   (about 8 with names in other contexts, 4 new traps), saved to another folder, recorded by the user.
   Criteria to turn `verify` on by default, on the new set:
   - names found +15 points or more;
   - 0 new false names;
   - FLEURS: 0 segments where pass 2 is kept;
   - ghost sentences do not increase;
   - FLEURS ASR p50 +10 % at most.

   Otherwise it stays `off`, the conclusion goes into this plan, and this direction stops.
6. **Measure only:** how many of the user's real recordings the ASR filter drops (n04:
   avg_logprob < −1), as a limit of Vietnamese speakers speaking English.

### 16.2 Design

**`name_verify.py`** (new) holds the rules; the app and the benches share it:
- `near_terms`: §15's trigger, unchanged thresholds (sound key ≥ 4 characters equal, or letters ≥ 0.85).
  - Phrases of 1 to (term words + 1) words.
  - A term the glossary already finds in pass 1 does not trigger.
  - One trigger per Vietnamese term.
- **Pass 2 hint:** a `prompt` sentence (the better of the two direct modes), with a scope:
  - `near` (the app's): only the triggered terms, each in its first non-alias spelling;
  - `all` (bench only): the shipped `prompt` hint with every term.

  Whichever wins on the new set is what the app uses.
- **Pass 2 decoding:** a per-call prompt (`WhisperASR.transcribe(…, prompting=…)`), with the 224-token
  cap. Pass 1 has no hint, so `off` and `verify` decode pass 1 identically.
- **Judge.** Pass 2 is kept only when:
  1. it is not empty;
  2. every triggered term (by its Vietnamese form) is in it;
  3. every other term new in pass 2 is "near a phrase of pass 1". This means its words replace a
     pass-1 phrase at the same place (word alignment, difflib opcode `replace`), and the sound keys
     are ≥ 0.75 alike ("Boost" pVst vs "HUST" hVst = 0.75). This threshold comes from n12-1 (design
     data); the new set tests it;
  4. the rest (words outside every term, masked on both sides) is ≥ 0.80 alike.

  Reasons: `empty`, `term_missing`, `other_term`, `rest_changed`.
- **Busy:** pass 2 is skipped while the indicator's backlog rule would be yellow or red, using the same
  thresholds (`health.backlog_level`):
  - another segment waits for ASR (≥ `indicator_queue_warn`), or
  - pass 1 took longer than `indicator_asr_warn_s` (3 s).
- **ASR filter and indicator:** the dropped list and temperature of the pass that is used. The "unclear"
  check uses pass 1's time only, so pass 2 never makes the light yellow by itself.
- **Latency log:** five per-segment columns after every other column:
  - `asr_verify` = `accepted` / `rejected` / `skipped` / empty;
  - `asr_verify_reason`;
  - `asr_verify_terms` (`term<-phrase`);
  - `asr_verify_ms` (pass 2);
  - `asr_verify_other` (the text of the pass not used).
- **Session:**
  - `verify` with `--asr-prompt` is refused like `prompt` (one WARNING);
  - non-English sources: off;
  - INFO `ASR hint: verify, N terms`; one INFO per pass 2 (kept / rejected and why).

**Glossary aliases.** Column 3 takes the flag `alias`. An alias:
- is matched like any entry (and translated to its Vietnamese term);
- is never given to Whisper as a hint (`Glossary.terms()` leaves it out, so the shipped hint texts do
  not change);
- maps to its target's first non-alias spelling in a pass-2 hint.

Proposal: put `Tran Chung Nghia` in the **shipped** `glossary_en_vi.tsv`, next to `Tran Trung
Nghia`:
- the name is already in the shipped table;
- the alias is a three-word name that ordinary English never contains;
- a user file would leave the default setup without it.

False matches are checked on FLEURS (references and every hint-mode transcript), the trap clips and
the glossary MT bench.

**Benches:**
- `HINT_BENCH_MODES` gains `verify` (near) and `verify_all`.
- `asr_bench` / `names_bench` run pass 1 and pass 2 through `asr_bench.VerifyASR`, which wraps the
  same `NameVerifier`.
- New columns: triggered, kept, extra ms; on noise-only clips, triggered and kept.
- `names_bench` also counts clips the ASR filter cut (`filter_clips`: a segment dropped;
  `filter_empty`: nothing left), with the reasons in the per-clip TSV (outside the repo).

**Fresh set:** `record_names.py --set verify` → `~/gr2_manual/names_en_verify/`:
- `v01`–`v08`: names in new contexts;
- `t06`–`t09`: new traps;
- two takes each, 24 clips.

The sentences are written before any run on them. `names_bench --clips-dir` reads either set.

### 16.3 Results on the design recordings and FLEURS (2026-12-09)

Same setup as §14: `small.en`, Silero, the app's filter, seed 0, one bench at a time on M6.

**Design recordings** (`results/asr_names_en_verify_design.csv`). They were used to choose the rule,
so this is a code check, not the decision:

| clean / DEMAND 10 dB | off | `verify` (near terms) | `verify_all` (7 terms) |
|---|---|---|---|
| Names found (of 36) | 16 / 10 | 27 / 25 (+31 / +42 points) | 27 / 26 (+31 / +44 points) |
| False names (34 name clips + 10 traps) | 0 / 0 | 0 / 0 | 0 / 0 |
| Clips with pass 2 / kept | – | 13 / 11, 17 / 15 | 13 / 11, 17 / 15 |
| Trap clips with pass 2 / kept | – | 2 / 0, 2 / 0 | 2 / 0, 2 / 0 |
| Pass 2 mean ASR time | – | 964 / 969 ms | 977 / 986 ms |
| ASR p50 per clip | 927 / 956 ms | 1021 / 1085 ms | 1006 / 1065 ms |
| WER (normalised) | 21.7 / 30.9 | 15.4 / 23.1 | 14.9 / 23.7 |

- **Rejections.** Every rejection is the trap t01 ("Who will host the meeting tomorrow?"), with
  `term_missing: HUST`. Every name clip that ran pass 2 was kept.
- **The near hint fixes "Trung".** `A talk about Tran Trung Nghia.` gives "My name is Tran Trung
  Nghia." on all 4 n01 clips. With all 7 terms, Whisper still writes "Tran Chung Nghia", which is kept
  only because of the alias.
- **The two scopes differ on one clip, n12-1 at 10 dB:**
  - pass 1: "SOICD is part of Boost.";
  - only "SOICD" triggers, because "Boost" is not near HUST;
  - `near`: "SoICT is part of Boost.";
  - `all`: "SoICT is part of HUST". The extra term replaces "Boost" in place, so the n12 rule keeps it.
- **Still missed (9 clean / 11 at 10 dB).** Pass 1 has no phrase near enough, so pass 2 never runs:
  - "Chen Chung here/near" (n02, n03);
  - "MitoChanHang", "Little China", "Shanghai Aang" (n06);
  - "from whose" for HUST (n09);
  - n04 emptied by the ASR filter (16.4).
- **Run-to-run variation.** On n03-1 (clean), pass 1 of the `verify` run differs from the `off` run:
  the unsure opening came out "My spovio is 정하안" instead of being dropped by the filter. Pass 2 did
  not run on it. This is the sampling fallback (temperature > 0), which varies now and then despite the
  seed.

**FLEURS** (100 sentences per condition, filter on; `results/asr_fleurs_en_{demand,musan}_verify.csv`):

| noise | mode | WER wn | ASR p50 (ms) | pass 2 (speech / noise-only) | kept | ghosts |
|---|---|---|---|---|---|---|
| DEMAND clean / 10 / 5 dB | off | 6.43 / 8.46 / 11.58 | 1145 / 1122 / 1147 | – | – | 0 / 15 / 16 |
| | `verify` | same | 1189 / 1223 / 1187 | 0 / 0 | 0 | same |
| | `verify_all` | same | 1215 / 1209 / 1189 | 0 / 0 | 0 | same |
| MUSAN 10 / 5 dB | off | 8.78 / 12.49 | 1160 / 1171 | – | – | 0 / 0 |
| | `verify` | 8.78 / 12.67 | 1162 / 1180 | 0 / 0 | 0 | 0 / 0 |
| | `verify_all` | 8.78 / 12.49 | 1185 / 1198 | 0 / 0 | 0 | 0 / 0 |

- **No trigger.** No FLEURS segment triggers pass 2. On DEMAND every segment's text equals `off`, at
  every SNR.
- **MUSAN 5 dB, `verify`.** The WER differs by one segment (clip 64), from the same sampling variation;
  pass 2 did not run there. `off` returned empty text after 6 attempts, `verify` "F-T-I-O-L." after 3.
- **p50.** It rises by 0.2–9 % although pass 2 never ran. The only extra work is `near_terms`: median
  4.4 ms, at most 14 ms per segment over the 1873 FLEURS transcripts, under 1 % of the ASR time. The
  rest is run-to-run timing variation.

**Criteria of 16.1(5) that FLEURS can already answer:**
- 0 segments with pass 2 kept: yes;
- ghosts not increased: yes, same at every SNR;
- p50 at most +10 %: yes (worst +9.0 %, DEMAND 10 dB `verify`, mostly timing noise).

**Alias false-match check** (decision 4; the entry is in the shipped table, rationale in 16.2):
- 0 matches in the 647 FLEURS en references and in about 9,500 FLEURS transcripts (every segment file
  of the hint benches);
- in the recordings it matches only clips that say the name (n01–n03), never a trap;
- glossary bench en→vi (Argos, `zqx`) with the alias: identical (100 % terms, 23/23 placeholders,
  0 leaks, FLEURS BLEU 32.96).

**Golden comparison vs main** (5172521, after the verify code): `asr.tsv`, `mt.tsv` and both configs
are identical. The latency logs only add `asr_hint` = `off` and the five empty `asr_verify*` columns.
Verdict: SAME.

### 16.4 Limit: the ASR filter drops Vietnamese speakers' English (decision 6, measured only)

- **Name recordings** (44 clips, `off`):
  - the filter drops text from 3 clips clean and 2 at 10 dB;
  - nothing is left of 2 and 1 of them, so those sentences are not translated;
  - every drop is `avg_logprob` < −1;
  - every drop is the sentence "My supervisor is Tran Hai Anh" (n04-1, n04-2, and the spoken opening
    of n03-1). Whisper hears "My superior is Chantai Ain.", "My spovio is chun hai aan", …
- **The user's real en→vi app sessions** (latency logs of 2026-12-06, 13 segments): 0 segments
  emptied. The log records only segments with nothing left, not a partial drop.
- **`verify` cannot help here:** an empty pass 1 has nothing to check.
- **Nothing changed.** Lowering the threshold for English sources would keep these sentences, but it
  is the same rule that removes ghost sentences on noise. It needs its own measurement.

### 16.5 The check on fresh recordings (pending: the user records)

- **Set:** `record_names.py --set verify` → `~/gr2_manual/names_en_verify/`, 12 sentences × 2 takes
  (v01–v08 names in new contexts, t06–t09 new traps), written before any run on them.
- **Bench:**
  `names_bench.py --clips-dir ~/gr2_manual/names_en_verify --noise-dir ~/data/demand_ch01 --snrs clean,10 --hint-modes off,verify,verify_all --out results/asr_names_en_verify.csv`
- **Decision.** `verify` becomes the default only if the new set gives:
  - names found +15 points or more;
  - 0 new false names;

  and the FLEURS criteria above still hold. The scope the app uses is the better of `near` and `all`.
  Otherwise it stays `off`, the conclusion goes here, and this direction stops.

### 16.6 Results on the fresh recordings (2026-12-09): every criterion passes; the default waits for the user

The user recorded 24/24 clips (`--check` clean). The bench was run once, as written in 16.5
(`results/asr_names_en_verify.csv`). The 18 name occurrences are 8 sentences, v06 with two names.

| clean / DEMAND 10 dB | off | `verify` (near) | `verify_all` |
|---|---|---|---|
| Names found (of 18) | 5 / 5 | **13 / 9** (+44 / +22 points) | **12 / 10** (+39 / +28 points) |
| False names (16 name clips + 8 traps) | 0 / 0 | 0 / 0 | 0 / 0 |
| Name clips with pass 2 / kept | – | 8 / 8, 7 / 4 | 8 / 7, 7 / 5 |
| Trap clips with pass 2 / kept | – | 6 / 0, 6 / 0 | 6 / 0, 6 / 0 |
| Pass 2 mean ASR time | – | 968 / 992 ms | 1036 / 1023 ms |
| ASR p50 per clip | 873 / 900 ms | 1843 / 1867 ms | 1956 / 1908 ms |
| WER (normalised) | 30.1 / 33.0 | 18.9 / 28.2 | 20.9 / 27.7 |
| ASR filter: clips with a drop / emptied | 0 / 0, 1 / 1 | same | same |

**Criteria (16.1 (5)):**

| criterion | `verify` | `verify_all` |
|---|---|---|
| names found +15 points or more | +44 / +22 ✓ | +39 / +28 ✓ |
| 0 new false names | 0 ✓ | 0 ✓ |
| FLEURS: 0 segments with pass 2 kept | 0 ✓ | 0 ✓ |
| ghost sentences not increased | same ✓ | same ✓ |
| FLEURS ASR p50 at most +10 % | DEMAND +3.8 / +9.0 / +3.5 %, MUSAN +0.2 / +0.8 % ✓ | +6.1 / +7.8 / +3.7 %, +2.2 / +2.3 % ✓ |

- **Traps.** 6 of 8 trap clips run pass 2 in each condition, and all are rejected with
  `term_missing`:
  - t07 "the train in" → Tran Hai Anh;
  - t08 "a national university" → Vietnam National University;
  - t09 "University of Science and Technology" → the HUST full name.

  Pass 2 kept the sentence as said, except t09-2 at 10 dB with `verify`: "…in Holland." became
  "…in Hanoi.". It was rejected because the full term is missing. t06 ("bank heist") never
  triggers.
- **Name clips rejected** (10 dB; v06-2 clean with `verify_all`), all `rest_changed`:
  - `verify`: v03-1 (0.50), v03-2 (0.36), v04-1 (0.55);
  - `verify_all`: v03-1 (0.67), v04-1 (0.73);
  - `verify_all`, v06-2 clean (0.60).

  Pass 2 had the right name each time. Twice it also fixed other words ("that's the day" →
  "yesterday", "dead lie" → "delay"), and once it made them worse ("our proper sources today"). The
  rest rule is conservative.
- **Still missed, no trigger:**
  - "Shanchungya", "Chen Xunghia", "Tanchoonya" (v01-2, v02);
  - "Christian Haying / Hang" (v04-2);
  - "his / whose" for HUST (v05-2).
- **ASR filter (16.4).** v06-2 at 10 dB is emptied (`avg_logprob`: "Chinaang teaches several course at
  adult ICT"). Over the two sets that makes clean 3/68 clips with a drop and 2/68 emptied; at 10 dB
  3/68 and 2/68.
- **Latency of a triggered sentence.** Pass 2 adds about 1 s to each triggered segment, so the per-clip
  p50 doubles on this set: 14 of 24 clips trigger, by design. FLEURS triggers nothing. In a call the
  cost falls on sentences that sound like a glossary name, including ordinary ones ("the train in",
  "a national university"), where it buys nothing.
- **Near or all.** It is a tie: 22 names each over both conditions, and 74 vs 75 over both sets.
  - `near` writes "Tran Trung Nghia" itself; `all` relies on the alias.
  - `near` has the shorter prompt and a slightly faster pass 2.
  - `near` gives Whisper fewer other names to insert.

  The recommendation is `near`, the app's current scope.

**Decision pending (the user):** make `verify` (scope `near`) the default `--asr-hints` for English
sources, or keep it `off`. Answered in 16.7.

### 16.7 Decision (the user, 2026-12-09): `verify` is the en→vi default

1. **Defaults.**
   - `verify` (pass 2 hints the near terms only) is the en→vi pair's `asr_hints` (`languages.PAIRS`).
     The fresh-set and FLEURS verify results are added to the pair's evidence.
   - `verify_all` stays a choice to try: `--asr-hints verify_all` (`asr.VERIFY_MODES` maps each mode to
     its scope; the `asr_verify_scope` setting is gone).
   - `hotwords` / `prompt` stay to try.
   - vi→en stays `off`, and the table refuses any hint for a Vietnamese source.
2. **Backlog: confirmed, with session tests.** Pass 2 is skipped while `health.backlog_level` is not
   green, the indicator's own rule (`test_name_verify.py`):
   - `test_no_pass_2_while_segments_wait_for_asr[1-yellow / 2-red]`: in a running en→vi session,
     pass 1 of segment 1 is held until 1 / 2 more segments wait and the light shows yellow / red for
     backlog.
     - Every segment that finds another one waiting logs `skipped`, `busy: N queued`, and keeps
       pass 1.
     - The last one, with the queue empty, runs pass 2. It is the only pass-2 prompt.
   - `test_no_pass_2_after_a_slow_pass_1`: pass 1 longer than `indicator_asr_warn_s` gives `skipped`
     with `busy: pass 1 … s`.
   - Stable over 8 repeated runs.
3. **The alias stays in the shipped table.** It is the fallback when pass 2 does not run (backlog),
   is rejected, or pass 1 already wrote "Chung".
4. **`--asr-prompt` with the pair's default.** The user's own prompt replaces `verify` with an INFO, not
   a WARNING: the user did not choose `verify`. A `verify` chosen with `--asr-hints` still warns.
5. **Checks.**
   - Full pytest: 723 passed.
   - Golden comparison vs main (5172521), vi→en replay: `asr.tsv`, `mt.tsv`, `config_asr.json` and
     `config_mt.json` are identical. Both latency logs have the same rows; they only gain `asr_hint` =
     `off` and the five `asr_verify*` columns, empty on every row. Verdict: SAME.
6. **Docs.**
   - README / README.en: the default and the limits:
     - about 1 s more on a triggered sentence;
     - no fix while the queue is backed up;
     - the ASR filter empties 2/68 recordings (16.4).
   - `docs/manual_test.md` (i) step 9: the English proper-name scenario with the default.

**Existing tests changed for this step (reported):**
- `tests/test_asr_hints.py`:
  - `test_en_vi_prompt_session_and_the_pair_default_off` → `…_default_verify`. The pair's default
    session now logs `ASR hint: verify, 7 terms`, and pass 1 still has no hint.
  - `test_pairs_have_hints_off_and_the_table_refuses_a_vietnamese_hint` →
    `test_pair_hint_defaults_and_the_table_refuses_a_vietnamese_hint`. en→vi is now `verify`; it also
    checks `verify_all` and refuses `verify` for vi→en.
  - `test_vi_en_without_the_flag_logs_nothing_about_hints`: also asserts no verifier.
- `tests/test_name_verify.py`: `test_cli_takes_verify` → `test_cli_takes_verify_and_verify_all`, since
  `Settings.asr_verify_scope` is gone. The fake model's `transcribe` calls the `during` hook.

Both files were added on this branch.

## 17. Live test of the default (2026-12-09) and dotted abbreviations in the en glossary

### 17.1 Live test (the user, `~/gr2_manual/latency_en_vi_20261209_2325.csv`)

`docs/manual_test.md` (i) step 9, with the default `verify`, the author's voice and microphone. The
session has 15 en→vi segments:
- 9 sentences with names, 11 name mentions;
- 6 trap segments (segment 12 holds two traps).

| | count |
|---|---|
| pass 2 ran / kept / rejected / skipped (busy) | 6 / 3 / 3 / 0 |
| kept, all right | "SOICD" → SoICT, "Chun-Hai Aang" → Tran Hai Anh, "Zhenhai Aang" → Tran Hai Anh |
| rejected, all traps (`term_missing`) | "host" (×2, one with "train in"), "University of Science and Technology" (Hong Kong) |
| names inserted into traps | 0 |
| names found: pass 1 / after pass 2 / re-scored with 17.2 | 3 / 5 / 6 of 11 |
| name mentions that never trigger | 5 of 11: "Janshun Gia", "a post", "Chantai Aang", "Shanghai Ain", "Chennai AIM" |
| pass 2 ASR time, median (range) | 925 ms (837–1464) |
| ASR per segment, median: triggered / not | 1.87 s / 0.87 s |
| e2e, median: triggered / not / all | 3.0 s / 2.0 s / 2.1 s (the user read 2.2 s) |
| step 7, "My supervisor is Tran Hai Anh." emptied by the ASR filter | 0 / 3 |

**Segment 12** is red because the sentence was long: 15 s, forced cut. It was not red for backlog, so
pass 2 ran there, as designed.

**Limit (decision: not loosened).** A name is fixed only when pass 1 writes it close enough. With
`small.en` and a Vietnamese speaker, 5 of 11 live mentions are too far from the term to trigger:
- the sound key differs;
- the letters are under 0.85 alike.

The bench showed the same ("Chen Chung here", "Christian Hang", "from whose").

**Finding: a kept pass 2 lost a term.** Segment 5:
- pass 1: "Chun-Hai Aang teaches us SOICT" (SoICT found);
- pass 2: "Tran Hai Anh teaches us S.O.I.C.T." Before 17.2 the glossary did not match "S.O.I.C.T.",
  so the translation lost SoICT while gaining Tran Hai Anh.

The judge checks the triggered terms and new terms, not that pass 2 keeps the terms pass 1 already
had. 17.2 fixes this case. In the benches, 0 of the 76 kept pass-2 texts lose a pass-1 term, with or
without 17.2. A rule `term_lost` (reject a pass 2 that drops a pass-1 term) was proposed; the user approved it
on 2026-12-10 (§18).

### 17.2 Dotted abbreviations (the user, 2026-12-09)

**Rule.** An English-source glossary matches an abbreviation of the table written with a dot between
its letters as the plain form: "S.O.I.C.T." = SOICT = SoICT, "H.U.S.T" = HUST. It is built as one more
alternative inside the term's group in `Glossary` (`glossary.dotted`).
- **Abbreviation:** one word, letters only, at least 3 letters (`ABBREV_MIN_LETTERS`), at least 2
  capitals (`ABBREV_MIN_CAPITALS`). This covers HUST and SoICT; names like "Minh" and two-letter forms
  like "US" are left out.
- **No longer run:** no letter-dot just before the match, no dot-letter just after it. "X.H.U.S.T" and
  "H.U.S.T.S" do not match.
- **Span:** the match ends at the last letter. A final dot stays in the sentence, where it may be its
  full stop: "I study at H.U.S.T." → "… Đại học Bách khoa Hà Nội.".
- **Not read as a term:** "U.S.", "a.m.", "e.g.", "D.C.", "U.S.A.", "H. U. S. T." (spaces).
- **Scope:** Vietnamese glossaries do not get the rule.

**Checks.** Glossary matches with and without the rule, over every English text at hand:

| source | texts | changed |
|---|---|---|
| FLEURS en references | 647 | 0 (dotted runs present: "A.D." ×4, "U.S." ×2) |
| FLEURS en transcripts, every segment file | 11,429 | 0 ("U.S." ×3, "A.I." ×2, "A.S.U.S.") |
| glossary bench en→vi sentences | 33 | 0, so the MT glossary bench cannot change |
| design recordings, every mode | 607 | 2: n12-2 `off`, clean and 10 dB, "S.O.I.C.T is part of HUST." |
| fresh recordings, every mode | 141 | 0 |
| en→vi app logs (source text and the other pass) | 34 | 1: live segment 5 |

**Re-scored stored transcripts** (no new Whisper run):
- design set `off`: 16 → 17 clean, 10 → 11 at 10 dB;
- `verify` / `verify_all` unchanged, because n12-2's pass 2 already wrote SoICT;
- fresh set and FLEURS unchanged.

So the decision of 16.6–16.7 holds: it was made on the fresh set.

**Tests** (new):
- `tests/test_asr_hints.py`:
  - `test_a_dotted_abbreviation_matches_like_the_plain_one`;
  - `test_dotted_forms_never_make_a_false_match` (16 cases);
  - `test_dotted_matching_takes_only_abbreviations_of_three_letters_or_more`;
  - `test_a_vietnamese_glossary_takes_no_dotted_form`;
  - `test_the_glossary_translator_replaces_a_dotted_abbreviation`.
- `tests/test_name_verify.py`: `test_a_dotted_abbreviation_counts_as_the_term`.

No existing test changed.

**Results.**
- Full pytest: 744 passed.
- Golden comparison vs main (5172521), vi→en replay: `asr.tsv`, `mt.tsv` and both configs are
  identical. The latency logs only add `asr_hint` = `off` and empty `asr_verify*`. Verdict: SAME.

## 18. Rule `term_lost` (the user, 2026-12-10)

**Rule.** Pass 2 must keep every term pass 1 already had, as often, compared by target (an alias
counts as its term). Otherwise it is rejected with `term_lost: <pass-1 spelling>; …`.
- `name_verify.lost_terms` does the check.
- It is checked third, after `empty` and `term_missing`, before `other_term` and `rest_changed`.
- The reason goes to `asr_verify_reason` in the latency log and to the `name check rejected (…)` INFO
  line.
- It tightens the judge; nothing else changes.

**Tests (new, `tests/test_name_verify.py`):**
- `test_judge_rejects_a_pass_2_that_loses_a_term_of_pass_1`, 4 cases. Live segment 5 is rebuilt
  without the dotted form: pass 2 writes SoICT as "S O I C T" or "so ICT", which the glossary cannot
  match. One case counts occurrences (one of two HUST lost); one loses two terms, one of them an
  alias.
- `test_judge_keeps_a_term_written_another_way_for_the_same_target`: an alias in pass 1 with the
  canonical spelling in pass 2, and the dotted form, are both kept.
- `test_lost_terms_counts_by_target`.
- `test_a_session_rejects_a_pass_2_that_loses_a_term_and_logs_why`: a running en→vi session with a
  fake Whisper that does segment 5 without dots. Pass 1 stays. The INFO line and the latency log
  (`asr_verify` = `rejected`, `asr_verify_reason` = `term_lost: SoICT`, the other pass's text) say
  why.

No existing test changed.

**Re-judged stored texts** (no Whisper run). Every stored pass 2 is judged with and without the rule,
using the current glossary (dotted form on):

| set, mode | pass 2 kept, clean / 10 dB: without → with | names found, clean / 10 dB: without → with |
|---|---|---|
| design, `verify` | 10 / 14 → 10 / 14 | 27 / 25 → 27 / 25 (of 36) |
| design, `verify_all` | 10 / 14 → 10 / 14 | 27 / 26 → 27 / 26 (of 36) |
| fresh, `verify` | 8 / 4 → 8 / 4 | 13 / 9 → 13 / 9 (of 18) |
| fresh, `verify_all` | 7 / 5 → 7 / 5 | 12 / 10 → 12 / 10 (of 18) |
| live test (current matching) | 3 → 3 | 6 → 6 (of 11) |
| live test (matching of that day, no dotted form) | 3 → 2 (segment 5: `term_lost: SoICT`) | 5 → 5 (of 11): SoICT kept, Trần Hải Anh not |

- **No recording changes.** The design set keeps 10 / 14 pass-2 texts, not 11 / 15 as measured in
  16.3. The difference is n12-2: it now finds "S.O.I.C.T" in pass 1, so pass 2 does not run.
- **FLEURS** never ran pass 2, so nothing changes there.

**Checks.**
- Full pytest: 751 passed.
- Golden comparison vs main (5172521), vi→en replay: `asr.tsv`, `mt.tsv` and both configs are
  identical. The latency logs only add `asr_hint` = `off` and empty `asr_verify*`. Verdict: SAME.
