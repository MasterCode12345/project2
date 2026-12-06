---
title: 'English → Vietnamese pair: measure, configure, mark ready; switch pairs while running'
type: 'feature + measurement'
created: '2026-12-05'
status: 'approved 2026-12-05 (decisions in §11); stop 2 approved 2026-12-06 (§12), en→vi ready'
baseline_revision: 'd6c82b9'
branch: 'feat/pair-en-vi'
route: 'full'
risk: 'medium (new pair, a live pair switch, a second ASR model resident)'
context: ['plan-lang-pairs.md', 'plan-multilingual-readiness.md §2 (en → vi)', 'plan-hallucination-guard.md',
          'plan-first-word-preroll.md', 'plan-glossary.md', 'plan-mt-eval.md']
---

## Intent

Add the English → Vietnamese pair and mark it **ready**, using the groundwork of
`plan-lang-pairs.md`. The scenario stays one-way: the user speaks **English** into the microphone,
and the other side hears **Vietnamese** through the virtual mic.

The work has **two stops**:
1. **This plan** (now).
2. **The measurement tables** (§9), shown to you before the default ASR model is chosen and before
   en→vi is marked ready.

Until stop 2 is approved, `PAIRS[("en","vi")]` exists with `ready=False`. The orchestrator can run
it (for the benches), but neither the GUI nor the CLI offers it. **Stop 2 was approved on
2026-12-06; en→vi is ready (§12).**

vi→en must not change: the golden comparison against `main` is rerun (§8).

## Boundaries

**Always**
- Measure before choosing a default: fixed seeds, the same corpus subsets as the Vietnamese
  benches, and every number traceable to a file in `results/`.
- Every English-source resource is per language or per pair: `hallucinations_en.txt`, no junk
  list, restore off, `glossary_en_vi.tsv`. Nothing Vietnamese is ever applied to an English source.
- The precedence rule of `plan-lang-pairs.md` holds: user choice > pair > default.

**Never**
- No change to vi→en output (§8). No new library. No download over 1 GB.
- No "Thank you." / "Okay." style phrase is blocked by its text alone (§2.3).
- No incoming-call translation (the other direction of audio); that is a separate project.

**Downloads** (all under 1 GB; sizes checked 2026-12-05):

| What | Size | Where |
|---|---|---|
| FLEURS `en_us` test audio (`google/fleurs`, CC-BY-4.0) | 290 MB | `~/data/fleurs_en/test/` (the `test.tsv` is already there) |
| `small.en` (`Systran/faster-whisper-small.en`, already CTranslate2, no conversion) | ≈ 485 MB | Hugging Face cache |
| Argos `translate-en_vi-1_9` | 68 MB | `~/.cache/audio-translator/argos/` (first session, or the bench) |

`small` and `large-v3-turbo` are already cached. Google MT and Edge TTS need the network, as before.

## 1. English ASR: candidates, measurement, rule

**Candidates.**
- `small`: multilingual, cached.
- `small.en`: English only. Added to `model_manager.CATALOG` (485 MB) and to
  `ASR_MODEL_LANGUAGES` as `("en",)`, so the guard refuses it for a Vietnamese source.
- `large-v3-turbo`: cached; a reference point only.

**Bench changes (`eval/asr_bench.py`).**
- `--language` (default `vi`) sets the Whisper language and the normaliser
  (`languages.normalize`).
- The app filter takes its lists from `pair_profile(language, …)`. Today they are hard-wired to
  `vi` and `normalize_vi`.
- New column `asr_ms_p50`. The `--corpus fleurs` loader already reads any FLEURS `test.tsv`.

**Runs** (the app's front end: Silero, filter on, prompt off, beam 5, int8, 4 threads, seed 0):
- FLEURS en: 100 utterances, `clean` + DEMAND ch01 at 10 and 5 dB, for the three candidates.
  → `results/asr_fleurs_en_demand.csv`
- **Latency reference, the same run on the same machine (M6):** PhoWhisper-small on FLEURS vi,
  100 utterances, clean. → `results/asr_fleurs_vi_ref_m6.csv`

**Rule (yours).** Keep the candidates whose clean ASR p50 per segment is ≤ 1.2 × PhoWhisper-small's
p50; among those, choose the lowest clean WER. The 10 and 5 dB WER only break a tie within
0.5 points. RTF is reported next to p50 because English and Vietnamese FLEURS utterances do not
have the same length. **The table goes to you before the choice is fixed.**

**Known limitation of the English WER.** Whisper writes "100%" where FLEURS writes "one hundred
percent". The `en` normaliser does not convert numbers, so the absolute English WER is pessimistic.
Every model is scored the same way, so the ranking is fair. No new library, e.g. Whisper's
`EnglishTextNormalizer`, is added for this.

## 2. Pipeline for an English source

1. **Restore: off** (the `en` row already has `restore=False`). Check: 10 transcripts of the chosen
   model on FLEURS en (from `--segments-out`), listed in §9 to show that Whisper already writes
   casing and final punctuation.
2. **Junk tokens: none** (`en` row `junk_tokens=None`). "ofc" is a real word in English.
3. **Ghost sentences** (`src/audio_translator/hallucinations_en.txt`).
   - **Collection, exactly as for Vietnamese:** `scripts/collect_hallucinations.py` gets
     `--language en`, runs on the same disjoint noise (MUSAN noise outside the benches' seed-0
     sample + MUSAN music, 200 files, 3 levels), models `small` and `small.en`.
     → `results/hallucination_candidates_en.tsv`
   - **Two kinds of entries** (rule fixed before the list is chosen):
     - **Text-only (A).** At least 4 words, seen in at least 2 noise files, and a phrase nobody
       says in a call: channel and video formulas ("subscribe to the channel", "thanks for watching
       this video", "see you in the next video", subtitle and transcription credits). Matched as
       today: whole words inside the segment.
     - **Conditional (B).** Short generic phrases that people really say ("Thank you.", "Okay.",
       "Bye."). Dropped **only** when the **whole** segment is that phrase **and** its
       `no_speech_prob` ≥ a threshold. Never matched inside a longer segment. Format: a third
       column `no_speech>=0.NN` (the ≥ 4-word rule does not apply to these lines). This is a small
       addition to `SegmentFilter` and `load_blacklist`. With no conditional lines (the `vi` file),
       the filter behaves exactly as today.
   - **Choosing the B threshold**, before looking at the result: the lowest value above which no
     *real* short phrase is dropped. Real short phrases are hard to find in FLEURS (read
     sentences), so a "must keep" set is built: 8 short phrases ("Thank you.", "Okay.", "Yes.",
     "Bye.", …) × 2 Edge TTS English voices, clean and at 10/5 dB DEMAND. Synthesised speech, not a
     meeting: the limitation is stated in §9, and `docs/manual_test.md` scenario (i) checks the
     same phrases with a real voice.
   - **Measured** with `asr_bench`, filters `off` / `on without list` / `on with list`:
     - `ghost_texts` on the noise-only clips (FLEURS en, DEMAND and MUSAN-bench noise, 10/5 dB);
     - the "must keep" set: phrases lost;
     - FLEURS en clean: WER and the segments dropped by the list (must be 0).
4. **Pre-roll 600 ms and Silero are unchanged; only checked.**
   - `eval/preroll_bench.py` gets `--language en` (normaliser and `first_word_lost` from
     `languages.normalize`).
   - FLEURS en, `clean` and DEMAND 10 dB, pre-rolls 300 and 600, the chosen model.
     → `results/preroll_fleurs_en_demand.csv`
   - `first_lost` is reported next to FLEURS vi (13 % clean at 600 ms).

## 3. English → Vietnamese translation

- **Argos `en→vi` 1.9, direct,** is the offline default:
  `ARGOS_PACKAGES[("en","vi")] = ArgosPackage("en", "vi", ".../translate-en_vi-1_9.argosmodel", 68)`.
- **`eval/mt_bench.py --src en --tgt vi`.**
  - Source: FLEURS en audio. References: FLEURS vi `test.tsv`, by FLoRes id.
  - 100 pairs, seed 0.
  - Backends: Argos, NLLB-600M, M2M100-418M, and Google if it is not blocked.
  - Conditions: `text` (reference source, for scale) and **`asr_seg`** (the app path: Silero +
    segmenter + filter + the chosen ASR model; each segment translated on its own). `asr_seg` is
    the decision row.
  - `asr_seg` uses the **pair profile's** filter lists. Today the bench takes the vi lists.
  - New columns `p50_latency_ms` (next to mean and p95) and `chrf`, `bleu` per row as today; BLEU
    `13a` on Vietnamese (syllables are space-separated).
  - → `results/mt_en_vi.csv`, samples in `results/mt_en_vi_samples.tsv`.
- **Translation time p50/p95 per segment** comes from the same rows.

## 4. Glossary, English → Vietnamese

- **`src/audio_translator/glossary_en_vi.tsv`**: the vi→en table reversed, one canonical Vietnamese
  name per English name.

  | English term | Vietnamese |
  |---|---|
  | Hanoi University of Science and Technology | Đại học Bách khoa Hà Nội |
  | School of Information and Communication Technology | Trường Công nghệ Thông tin và Truyền thông |
  | Vietnam National University | Đại học Quốc gia |
  | Tran Hai Anh | Trần Hải Anh |
  | Tran Trung Nghia | Trần Trung Nghĩa |

  Notes on the table:
  - **"Vietnam National University, Hanoi"** has a comma, so the glossary cannot hold it as one
    term (no punctuation in terms, and matching never crosses punctuation). The entry is the
    3-word part; the ", Hanoi" that follows is left to MT ("…, Hà Nội"). The output is shown in §9.
  - **Your call:** "SoICT" and "HUST" are 1-word abbreviations, so they need `short_ok`. I propose
    adding them only if you want them.
- **`eval/data/mt_glossary_en_vi.tsv`**: the reviewed vi→en set reversed. `src` becomes the reviewed
  English reference, `ref` the original Vietnamese, `expect` the Vietnamese names; the generic
  sentences stay. It is reviewed because both sides were reviewed (2026-11-16).
- **`eval/glossary_bench.py`** gets `--src/--tgt`: the set, the custom set and the glossary come
  from the pair. Run Argos en→vi (plus NLLB, M2M, Google for reference) with every placeholder form.
  → `results/mt_glossary_en_vi.csv`
- **Decision rule:** keep `zqx` if, with Argos en→vi, placeholder survival is 100 % on the term
  sentences, nothing leaks, and the sentences without a term are identical to the plain
  translation. Otherwise choose the form that meets all three with the best term accuracy, and set
  it for this pair only. For that, `Pair.glossary_placeholder` is a new field: None = the global
  `Settings.glossary_placeholder` (`zqx`), so vi→en is unchanged.
- **"A sentence without a term is translated exactly as with the glossary off"** is already a
  bench column (`no_term_identical`). It must be 100 %.

## 5. Vietnamese voice and `--tts-voice`

- **Candidates:** the two Edge `vi-VN` voices, HoaiMy (female) and NamMinh (male).
- **Measured** with `eval/tts_bench.py --voice …` (5 sessions × 6 calls, Vietnamese sentences
  from FLEURS vi): first-call and later-call latency.
  → `results/tts_edge_vi_m6.csv`
- **Proposed default: HoaiMy,** unless the bench shows it clearly slower:
  - it is already the `vi` row's voice, so no pair override is needed;
  - it matches the female English default (Aria) in style.

  The quality choice is yours: `docs/manual_test.md` scenario (i) has you listen to both on the
  same 5 sentences, with English names and numbers in them.
- **Measured 2026-12-05** (`results/tts_edge_vi_m6.csv`, 10 sessions × 6 calls, the voices
  alternating): HoaiMy 28/30 calls succeeded, later calls p50 927 ms, one call of 15.7 s;
  **NamMinh: not used, because 17/30 of its calls failed** (`NoAudioReceived`; a retry probe of
  30 sentences: 6/30 on the first try, 14/30 within three tries, 8.1 s median when it worked).
  **HoaiMy is the default Vietnamese voice: decided by the user on 2026-12-06 after listening to
  the two samples** (`results/voice_samples_vi/`).
- **`--tts-voice NAME`** (CLI and GUI launch) sets `Settings.tts_voice`. Under the existing rule, a
  voice is used for the pair whose target language it speaks; for another pair, the pair's voice
  is used. A voice that is not of the form `xx-YY-…Neural` is refused at parse time.
  `--list-voices` is not added (it would need the network).

## 5.1 Edge TTS reliability (asked 2026-12-05, before marking en→vi ready)

HoaiMy failed 2/30 calls and one call took 15.7 s. Both pairs share the TTS path, so the work
applies to both. Separate commit on `feat/pair-en-vi`, after the English ASR bench.

1. **Causes** (`eval/tts_probe.py`): every call's DNS, connection and WebSocket messages, timed
   from the open connection; a failed or slow call is classed `dns` / `connect` / `server_no_audio`
   (answered, then `turn.end` with no audio) / `server_closed` / `server_slow` (first audio late).
   Rate dependence: the same sentences back to back, 5 s apart (as in a call) and 30 s apart, in
   rotating blocks, HoaiMy and Aria alternating. Text dependence: the sentences that failed, and
   variants of them, several times.
2. **What the app does today:** a failed call drops the segment (`playout.skip` keeps the order;
   latency log `dropped` / `tts_error`; a WARNING in the technical log), the light stays green,
   and nothing bounds a slow call except edge-tts's own timeouts (connect 10 s, receive 60 s): the
   TTS worker is serial, so every later sentence waits behind it.
   **Probe results (2026-12-05).** Every failure was on the service side: DNS 1–33 ms and connection
   380–490 ms were normal; the service answered (`turn.start` ~90 ms), then closed the connection
   abnormally (code 1006) ~2.4 s later without audio, once only after 297 s. Slow successes: HoaiMy
   synthesis 4.4–13.3 s to the first audio; Aria 3.6–4.7 s, all from DNS lookups of 3.1–4.1 s. The
   service appears to keep what it synthesised: a sentence said once comes back in ~0.8 s, so the
   first spacing run (sentences already sent) showed no failures at any spacing; it is rerun with
   sentences never sent before (VIVOS train for Vietnamese, FLEURS en 26–40 words for English).
3. **Policies** (`tts.run_policy`; `Settings.tts_policy` = `off` / `retry` / `hedge`, at most two
   requests per segment; **everything off until the user approves the numbers**):
   - `retry` (b): no first audio within `tts_first_audio_timeout_s` = **2.5 s** (decided
     2026-12-06; normal requests: first audio p99 1.25 s, max 1.7 s) → the request is cancelled
     and one more is sent; `NoAudioReceived` and the cap also lead to one more request;
   - `hedge` (c): at 2.5 s without audio a second request is sent **next to** the first, which is
     not cancelled; the first to finish with audio wins, the other is cancelled; a failure of the
     only request sends the second one at once;
   - `tts_call_timeout_s` caps **every request on its own**, counted from that request's start,
     audio started or not (asked 2026-12-06: never hang like the 297 s request); there is **no cap
     for the sentence as a whole**. Worst case per sentence, from the start of its TTS, with 2.5 s
     and 5 s: `retry` 10 s (two requests whose audio started then stalled; 5 s when neither sends
     audio: 2.5 + 2.5); `hedge` 7.5 s (the second request is sent at 2.5 s and keeps its whole 5 s;
     sent at once after an early failure of the first, it has 5 s from then); `off` with the cap
     5 s. Proposed **5 s**: normal requests finish within 2.0 s (p99
     1.65 s) and stream audio for at most 0.52 s (1.85 s in slow ones), so 2.5 s to the first audio
     + 2.5 s of stream cuts nothing the first-audio rule keeps. Default None (edge-tts's own
     timeouts);
   - every request failed → the segment is dropped at once: latency log `tts_error` with every
     request in `detail`, the WARNING in the technical log, and the light yellow for
     `indicator_tts_hold_s` with "Không tạo được giọng đọc"; `playout.skip` keeps the order;
   - errors another request cannot fix (network unreachable…) are not repeated;
   - the requests run in the TTS worker for the same segment, so the order by `segment_id` is kept;
     no second request for a segment whose session is no longer current.
   The yellow light on a TTS drop applies under every policy. `--tts-policy` and
   `--tts-call-timeout` (CLI and GUI launch) set them.
4. **The four side by side** (`eval/tts_retry_bench.py`): (a) `off` as today, (b) `retry`,
   (c) `hedge`, (d) `hedge` + the macOS backup voice (5 below); (b), (c), (d) with the 5 s cap;
   Aria and HoaiMy alternating, the arms taking turns, each segment a sentence never sent before
   (55 per arm and voice: FLEURS en has 222 unsent sentences of ≤ 25 words for four arms). Per
   arm: segments lost, of those the ones where a request reached the cap, segments the service
   failed (`failed`: lost, or read by the backup voice in (d)), segments read by the backup voice,
   TTS time p50/p95/max, segments played in more than 5 s (for (a): what a cap would have cut),
   extra requests to the service. Shown to the user before any policy is turned on by default.
   (e), the macOS voice as the engine (6 below), runs after, alone (`--arms e`): it says exactly
   (d)'s sentences (the Argos translations are made again, the same), so (d) and (e) compare on
   the same texts; `say` is local, a sentence said before is no easier.
5. **The macOS backup voice (asked 2026-12-06,** after HoaiMy failed 16/18 calls with new
   sentences the night before; the user listened to macOS's Vietnamese voice Linh and found it
   good). Everything off until the numbers are approved.
   - `tts.MacSayTTS`: the `say` command, no new library. The text goes into a UTF-8 file
     (`say -f`, so a text is never read as an option), `say` writes 16-bit PCM WAV
     (`--file-format=WAVE --data-format=LEI16`, the voice's own rate: 22.05 kHz mono for Linh,
     Samantha, Daniel), read back with `wave`; the playout resamples it to the device rate
     (`playout.to_device_format`, soxr) as it does Edge's 24 kHz. `check()` asks `say -v '?'` once
     per voice.
   - `Settings.tts_fallback` = `off` / `macos` (`--tts-fallback`, CLI and GUI launch), voice
     `Settings.tts_macos_voice` or `tts.MACOS_VOICES` of the target language: **Linh** for
     Vietnamese, **Samantha** for English. Way (d) = `--tts-policy hedge --tts-fallback macos`.
   - When every request to the service failed and the segment is still wanted, the macOS voice
     reads it: the latency log row is `played` with `detail` "tts …; fallback ok N ms; backup voice
     Linh (macOS)", and an INFO line in the technical log names the voice. No light: the sentence is
     heard. If `say` fails too, the segment is dropped as before (`tts_error`, yellow light).
     A voice macOS does not have gives one WARNING at the start and the session runs without it.
   - Measured as an engine of its own (`eval/macos_tts_bench.py`): time to make the audio p50/p95
     on short and long sentences, failures, the format, the resampling to 48 kHz.
6. **`--tts-engine {edge, macos}`, minimal (asked 2026-12-06 to measure way (e); default `edge`).**
   `Settings.tts_engine = "macos"` reads every segment with the macOS voice of the target language
   (`Settings.tts_macos_voice` or `MACOS_VOICES`: Linh / Samantha), no request to Edge, so a pair
   runs fully offline with Argos. The voice is checked once at the session start; a voice macOS
   does not have stops the start with an ERROR ("macOS voice unavailable"). `tts_policy`, the cap
   and `tts_fallback` do nothing with it (one `say` call per segment); a `say` failure drops the
   segment as an Edge failure does (`tts_error`, yellow light). Not done (proposals for stop 2):
   the engine per pair (one setting for both pairs today), a control in the GUI, a flag for the
   macOS voice.
   English voices macOS has offline (`say -v '?'`, this machine): Samantha (en_US), Daniel (en_GB),
   Karen (en_AU), Moira (en_IE), Tessa (en_ZA), Rishi / Aman / Tara (en_IN), Kathy, Fred, Ralph,
   Junior (en_US, older voices), Eddy / Flo / Reed / Sandy / Shelley / Rocko / Grandma / Grandpa
   (en_US and en_GB); the others are novelty or sound-effect voices (Bad News, Bells, Zarvox…).
   Better-sounding "Enhanced" / "Premium" voices are an optional download in System Settings and
   are not assumed.
7. **Rule for (d) as the en→vi default:** if HoaiMy loses more than 5 % of new sentences today
   (way (a)), the table says so and (d) is proposed as the default for en→vi.
8. **Text form check (asked 2026-12-06).** The spacing rerun sent VIVOS prompts rebuilt from upper
   case without punctuation, and HoaiMy sent no audio for most of them; the four-way bench
   therefore gives HoaiMy the app's own Argos en→vi translations of new FLEURS en sentences (what
   en→vi would really say). Then, alone, `eval/tts_textform.py` + `tts_probe.py texts` send HoaiMy
   four interleaved groups of 20: (A) VIVOS sentences that failed in the probe, restored by
   vibert-capu (casing + punctuation, as the app restores Vietnamese ASR text); (B) new VIVOS
   sentences in the probe's form; (C) the failed ones again unchanged; (D) new VIVOS restored.
   A vs C and D vs B change only the form. If the form is the cause, a normalisation of the text
   before TTS is proposed (not done without approval).
   **Result (2026-12-06 16:08–16:19, `results/tts_textform.csv`, one request each, 5 s apart):**
   HoaiMy failed (A) 19/20 restored vs (C) 17/20 unchanged on the same sentences, and (D) 14/20
   restored vs (B) 17/20 on new ones; restored 33/40 vs probe form 34/40 (Fisher p = 1.0; A vs C
   p = 0.61, D vs B p = 0.45). Every failure is the same: the service answers, then closes the
   connection ~2.4 s later without audio (`NoAudioReceived`, `server_closed`); the 13 that worked
   took 3.8–12.0 s. The four-way bench's Argos translations (cased, punctuated, the app's own
   en→vi text) failed 45/55 in way (a). **The form of the text is not the cause**: no
   normalisation before TTS is proposed.
9. **Asked 2026-12-06, after the first numbers of the four ways:** for (d), the TTS time of every
   segment including the wait for Edge to fail before Linh reads (p50/p95/max), and the en→vi
   end-to-end estimate with (d) as the default; way (e) = `--tts-engine macos` for the Vietnamese
   output, compared with (d) on time and segments heard; the two-pair latency bench
   (`eval/pair_latency_bench.py --en-vi-tts d,e`: each round vi→en as today, then the same en→vi
   recordings once with (d) and once with (e)); a proposed default per pair.

## 6. GUI, the model dropdown, the user glossary, switching pairs while running

1. **Pair dropdown.** It lists vi→en and en→vi once en→vi is ready (stop 2).
2. **Model dropdown.** It shows only the models that recognise the source language
   (`asr_model_supports`) and refreshes when the pair changes.
   - **The orchestrator remembers the selection per source language** (`select_model` stores it
     for the current source; `selected_model` returns the one for the current source, by default
     `Settings.model_size` if it fits, else the pair's model).
   - So switching vi→en → en→vi → vi→en gives back PhoWhisper-small without a warning; the
     "leftover model" warning of `plan-lang-pairs.md` §2 stays for code/CLI paths only.
3. **Which pair a user `--glossary` file applies to.** Proposal:
   - An optional first line `# pair: en-vi` declares the pair. A file with a header is used only
     for that pair. For another pair it is skipped, with an INFO event that says so.
   - A file without a header applies to the pair the app was **launched** with (`--source/--target`
     on the CLI; vi→en in the GUI, which has no pair flag). That is exactly today's behaviour for
     existing files.
   - `--glossary` may be given more than once, e.g. one file per pair.
   - Why a header rather than a file-name rule: the name stays free, and the pair is visible
     inside the file.
4. **Switching the pair while running: recommended, done with the existing stop/start.**
   - **New `Orchestrator.switch_pair(source, target)`:**
     1. Refuses unless STOPPED or RUNNING. While STARTING/STOPPING the dropdown is disabled anyway.
     2. If RUNNING: `stop()`, which is synchronous today. The session id ends, the playout is
        cleared, the queues are drained, and every in-flight item of the old session is dropped by
        the existing `session_id` checks.
     3. Sets `source_lang`/`target_lang`.
     4. If it was running, `start()` again with the same devices.

     Nothing new is needed to discard the old session's results. That is what `stop()` already
     guarantees, and the existing tests cover it (`test_stop_mid_flight_discards_old_session`).
   - **No reload on each switch:**
     - ASR: the model LRU already keeps 2 models (`max_loaded_models=2`), i.e. PhoWhisper-small
       and the English model.
     - Argos: `_offline_tr` becomes a small cache per route (at most 3 routes, LRU), instead of one
       route. Each package is ≈ 150 MB RAM.
     - NLLB/M2M: one loaded model per name, shared by every pair (`CT2MultilingualTranslator` gets
       a per-pair view of the same loaded model), instead of a reload of ≈ 1 GB on a switch.
     - The restorer and the glossary are already cached or cheap.
   - **Measured RAM with both pairs used:** PhoWhisper-small + `small` or `small.en` (≈ 0.9 GB
     each) + two Argos packages (0.3 GB) + vibert-capu (0.14 GB) ≈ 2.3 GB, well inside 8 GB.
     Reported in §9 from a real switch (peak RSS).
   - **GUI:**
     - The dropdown is enabled in STOPPED and RUNNING, disabled in STARTING/STOPPING.
     - A change while running calls `switch_pair`.
     - The translation pane gets a divider line ("— Anh → Việt —") so the earlier sentences are
       not read as the new pair's.
     - The model dropdown refreshes.
     - The status line shows the restart.
   - **Risk, and why it is acceptable:**
     - The first switch to a pair loads its ASR model, ~1–2 s with a cached model: the status line
       says "Đang tải model…" as at any start.
     - A switch during STARTING is not possible (dropdown disabled).
     - If the new start fails (e.g. the device was unplugged), it fails as any start does: red
       banner, state STOPPED.
   - **Fallback position:** if the tests in §7 cannot be made reliable, keep "only while stopped"
     and report why.

## 7. Tests (new)

- **Tables:**
  - `PAIRS[("en","vi")]` is consistent;
  - its profile: `small`/`small.en`, restore off, no junk, `hallucinations_en.txt`,
    `glossary_en_vi.tsv`, direct Argos `translate-en_vi-1_9`, voice `vi-VN-HoaiMyNeural`;
  - `small.en` is English only;
  - after stop 2, `ready_pairs() == [("vi","en"), ("en","vi")]`.
- **Conditional ghost entries:**
  - dropped only as the whole segment with high `no_speech_prob`;
  - kept inside a longer segment;
  - kept with low `no_speech_prob`;
  - the `vi` file parses as before.
- **Glossary:**
  - the `# pair:` header (used, skipped with INFO);
  - a file without a header applies to the launch pair;
  - repeated `--glossary`;
  - a per-pair placeholder form.
- **Switching** (fakes):
  - vi→en ↔ en→vi six times while running;
  - a clip of the old session held in TTS (gated) while switching never comes out as a RESULT;
  - every RESULT carries the current session id and pair;
  - the two ASR models are loaded once each and the two Argos routes prepared once each;
  - the model selection comes back per language;
  - the dropdown is locked in STARTING/STOPPING;
  - a divider is added.
- **CLI:**
  - `--source en --target vi` (after stop 2);
  - `--tts-voice` (kept when it fits the target, refused when malformed);
  - `--model small.en` refused for a vi source.
- **Benches:** `--language en` / `--src en --tgt vi` smoke paths (toy data, offline), as the
  existing bench tests do.

## 8. vi→en unchanged

- **Golden comparison against `main` (d6c82b9),** as last time: 50 VIVOS clips and the 25
  `mt_custom` sentences; transcripts, translations, session configuration and latency-log columns
  must be identical.
  - The replay harness becomes `eval/session_replay.py`, committed this time, because it is also
    used for the latency comparison below. It uses only the public `Orchestrator` API plus two
    read-only counters that both trees have.
  - It feeds only queued frames, the fix found last time.
- **Processing latency of the two pairs:** `session_replay.py` with real Edge TTS.
  - Runs: 50 FLEURS en clips through en→vi, and 50 FLEURS vi clips through vi→en, interleaved in
    batches of 10 to spread network drift over both.
  - Latency log → `eval/latency_report.py` → `processing_ms` (e2e − playout wait) p50/p95 per
    pair.
  - **Proposed bar for "equivalent":** en→vi p50 ≤ 1.2 × vi→en p50, and P95 reported.
- **Full test suite;** any changed assertion reported as last time.

## 9. Stop 2: tables shown before choosing and marking ready

1. **ASR (FLEURS en):** WER clean / 10 dB / 5 dB, p50, p95, RTF for `small`, `small.en`,
   `large-v3-turbo`, and the PhoWhisper-small FLEURS vi reference p50/RTF; the model the rule
   picks.
2. **Ghosts:**
   - `ghost_texts` on the noise-only clips, before / after the list;
   - the "must keep" phrases lost;
   - FLEURS en clean segments dropped by the list;
   - the proposed list itself, with the B threshold.
3. **Restore off:** the 10 sample transcripts.
4. **Pre-roll:** `first_lost` and WER, 300 vs 600 ms, en next to vi.
5. **MT en→vi:** BLEU / chrF (`text` and `asr_seg`), p50 / p95 ms per backend.
6. **Glossary en→vi:** per form, term accuracy before/after, placeholder survival, leaks,
   `no_term_identical`.
7. **Voice:** HoaiMy vs NamMinh latency and failures; the TTS failure causes and the retry
   policy before/after (§5.1).
8. **Latency:** processing p50/p95 en→vi vs vi→en, and RAM with both pairs used.
9. **Golden comparison** vs `main`.

**Readiness criteria (yours):**
- English WER and en→vi BLEU fully reported;
- processing latency equivalent to vi→en (bar above);
- no leaked placeholder;
- with the list, no more ghosts on noise-only clips than without it, and no real speech lost.

After your approval: `ready=True` and the chosen default model in the `en` row, then docs, tests,
push.

### 9.1 Results (M6, 2026-12-05/06)

**1. ASR, FLEURS en, 100 utterances, seed 0** (`results/asr_fleurs_en_demand.csv`; WER raw / after
Whisper's English normaliser, %; ms per segment, 4 threads):

| Model | clean | DEMAND 10 dB | DEMAND 5 dB | p50 | p95 | RTF |
|---|---|---|---|---|---|---|
| `small.en` | 7.01 / **6.43** | 8.97 / 8.46 | 12.11 / 11.58 | 1079 | 1371 | 0.154 |
| `small` | 7.56 / 6.92 | 9.70 / 9.14 | 11.98 / 11.54 | 1100 | 1455 | 0.161 |
| `large-v3-turbo` | 6.06 / 5.48 | 6.56 / – | 9.70 / – | 5015 | 5297 | 0.699 |

PhoWhisper-small on FLEURS vi, same run and machine: p50 1151 ms (a second run 1214 ms), so the
bound is 1.2 × 1151 = 1381 ms. `large-v3-turbo` is out (4.4×). Clean normalised WER: `small.en`
6.43 vs `small` 6.92, a 0.49-point gap, within the 0.5 tie band; the noise mean breaks the tie:
`small.en` 10.02 vs `small` 10.34. **The rule picks `small.en`.**

**2. Ghosts** (`results/asr_fleurs_en_{musan,demand}_filters.csv`, filters off / thresholds only
(`nolist`) / thresholds + `hallucinations_en.txt` (`on`); 100 noise-only clips per cell).

| Noise | Model | SNR | off | nolist | on |
|---|---|---|---|---|---|
| MUSAN (bench sample) | `small.en` | clean / 10 / 5 | 0 / 0 / 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| MUSAN | `small` | clean / 10 / 5 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| DEMAND | `small.en` | 10 | 20 = 13 + 7 | 15 = 11 + 4 | 15 = 11 + 4 |
| DEMAND | `small.en` | 5 | 21 = 17 + 4 | 16 = 15 + 1 | 16 = 15 + 1 |
| DEMAND | `small` | 10 | 18 = 14 + 4 | 14 = 12 + 2 | 13 = 12 + 1 |
| DEMAND | `small` | 5 | 20 = 17 + 3 | 19 = 16 + 3 | 19 = 16 + 3 |

- DEMAND cells are "texts = **background speech** + ghosts" (`eval/background_speech.py`,
  `results/asr_fleurs_en_demand_filters_background.tsv`): a text is background speech when
  `medium`, run on the same noise excerpt without scaling, heard at least 4 words and at least half
  of the text's words. All of it is in OMEETING.wav (people talking in a meeting room): an English
  model writes down what they say. **Limitation:** that is not a ghost and no ghost list can stop
  it (it would need "listen only to the user"); the split depends on `medium`'s own transcript.
- What the list removed: DEMAND `small` 10 dB a "Thank you." ghost (rule B, `no_speech` ≥ 0.15);
  DEMAND `small` 5 dB the "I'll see you in the next video." part of an OMEETING segment (rule A);
  MUSAN `small` 10 dB a "You" Whisper had added after a real sentence (WER 9.38 → 9.34). The
  thresholds did most of the work (DEMAND 18–21 → 14–19).
- Real speech: **0 FLEURS segments changed by the list** in any cell (clean, MUSAN 10/5,
  DEMAND 10/5, both models); clean WER identical with and without the list (7.01 / 7.56).
- "Must keep" short phrases (`eval/short_phrase_bench.py`, 8 phrases × 2 Edge voices × clean /
  DEMAND 10 / 5 dB = 48 clips per model, OMEETING left out because its speech is not the phrase):
  **0 / 48 lost** with the list for both models; highest `no_speech_prob` of a real phrase 0.105
  (`small.en`), 0.077 (`small`), under the B threshold 0.15; "Thank you." said for real ≤ 0.049.
- On the bench's MUSAN sample the English models make almost no ghosts once Silero gates the
  noise (1 ghost in the six MUSAN cells with the filter off), so the list cannot show much there; it was built
  from 200 other MUSAN files where the formulas it holds come back again and again
  (`results/hallucination_candidates_en.tsv`).

**3. Restore off: 10 transcripts** (`small.en`, FLEURS en clean, `results/asr_fleurs_en_demand_segments.tsv`):
9 of 10 segments have casing and final punctuation as written; one, the first half of a sentence
the segmenter cut (clip 6), is lower case without punctuation ("you can use bota bota morris cycle
taxi to get around goma the normal local price is 500"). Over all clean segments: `small.en`
10 / 118 have no punctuation at all, `small` 4 / 117. There is no English restorer; MT reads them
as they are (the `asr_seg` BLEU of §9.1-5 includes them).

**4. Pre-roll, FLEURS en, `small.en`** (`results/preroll_fleurs_en_demand.csv`):

| Cell | first word lost: best / 300 / **600** | WER 300 → **600** |
|---|---|---|
| clean | 3 / 6 / **3 %** | 6.65 → **6.56** |
| DEMAND 10 dB | 3 / 9 / **8 %** | 8.33 → **8.33** |

FLEURS vi with PhoWhisper at 600 ms: 13 % clean, 18–21 % DEMAND. At 10 dB, 2 of the 8 "lost"
first words are OMEETING speech written before the sentence ("on recording a office blogging
is…"), not a lost word. 600 ms stays.

**5. MT en→vi, FLEURS en → vi, 100 sentences, seed 0** (`results/mt_en_vi.csv`; BLEU / chrF,
cased; `asr_seg` = `small.en` through the app's segmenter, source WER 7.88 %; ms per call on M6):

| Backend | text | asr_seg | p50 / p95 ms (text) | p50 / p95 ms (asr_seg) |
|---|---|---|---|---|
| **Argos 1.9** (app default) | 32.96 / 52.50 | 27.88 / 48.64 | 117 / 213 | 103 / 182 |
| NLLB-600M | 39.29 / 57.03 | 32.49 / 52.54 | 577 / 1060 | 492 / 903 |
| M2M100-418M | 32.49 / 51.67 | 27.10 / 48.00 | 472 / 986 | 413 / 750 |
| Google | – | – | – | – |

Google answered "too many requests" from the warm-up call at all three tries on 2026-12-06
(16:40, 17:31, 17:36; a block on its side): not measurable today; its two rows in
`results/mt_en_vi.csv` are that failure (`n_failed` 100 / 118). NLLB is 6.3 BLEU better on text (4.6 on `asr_seg`) at ~5× the time;
Argos stays the default, as for vi→en.

**6. Glossary en→vi** (`results/mt_glossary_en_vi.csv`, 17:24–17:31; the first run crashed on a
bug of the bench's own `--src/--tgt` change, the set loop overwriting the source language with a
list of sentences, vi→en broken the same way: fixed, regression test
`test_glossary_bench_measures_the_pair_it_is_given`). 32 sentences of `mt_glossary_en_vi.tsv`, 23
with terms, 29 terms; form `zqx` (the app's):

| Backend | term accuracy before → after | placeholders back | fallbacks | leaks | no-term identical | BLEU glossary set |
|---|---|---|---|---|---|---|
| **Argos** | 0.207 → **1.000** | 23/23 | 0 | 0 | 9/9, custom 24/24, FLEURS 100/100 | 30.25 → 52.12 (reviewed set, §12: 31.10 → 52.87) |
| NLLB-600M | 0.241 → 1.000 | 23/23 | 0 | 0 | same | 35.25 → 47.57 |
| M2M100-418M | 0.241 → 0.931 | 21/23 | 2 | 0 | same | 29.87 → 47.29 |
| Google | not measurable (blocked) | | | | | |

The decision rule holds: **keep `zqx` for en→vi** (Argos 100 % survival, no leak, every
no-term sentence identical; FLEURS BLEU unchanged at 32.96). Other forms with Argos: `x` also
100 %, `bracket` 0.655, `under` / `inline` 0.207 (every term sentence falls back). Five reference
rows of the set are not reviewed yet: `h01`–`h03`, `n04`, `n05`.

**7. Voice (§5.1).** Four ways, 55 new sentences per voice and way, 15:20–16:08, 3 s apart
(`results/tts_policies_m6.csv`; ms of the segments heard; `lost_cap` = lost or read by the backup
after a request reached the cap):

| Voice | Way | lost | lost_cap | failed | backup | p50 | p95 | max |
|---|---|---|---|---|---|---|---|---|
| Aria | a off | 0 | 0 | 0 | 0 | 1400 | 2020 | 3190 |
| Aria | b retry | 0 | 0 | 0 | 0 | 1394 | 2140 | 2239 |
| Aria | c hedge | 0 | 0 | 0 | 0 | 1577 | 2262 | 2714 |
| Aria | d hedge + Samantha | 0 | 0 | 0 | 0 | 1429 | 2036 | 2567 |
| HoaiMy | a off | **45 (81.8 %)** | 0 | 45 | 0 | 10740 | 20404 | 24227 |
| HoaiMy | b retry | 55 (100 %) | 0 | 55 | 0 | – | – | – |
| HoaiMy | c hedge | 54 (98.2 %) | 21 | 54 | 0 | 4603 | 4603 | 4603 |
| HoaiMy | d hedge + Linh | **0** | 21 | 55 | **55** | **6005** | **8046** | 8198 |
| Aria's sentences | e macOS Samantha | 0 | – | – | – | 735 | 761 | 919 |
| HoaiMy's sentences | **e macOS Linh** | **0** | – | – | – | **493** | **515** | 523 |

- HoaiMy loses **81.8 %** of new sentences with one request (rule 7: far above 5 %); the ten it
  read took 10.7 s (p50). Every failure: answered, then closed ~2.4 s later without audio.
- (d) saves every sentence but its time is the wait for Edge to fail: the first request fails
  (`NoAudioReceived` ~2.4 s) or reaches the 5 s cap, the second fails or reaches its cap, then
  Linh reads in 487 ms (p50; p95 670). Before the backup: NoAudio + hedge NoAudio 34, NoAudio +
  hedge cap 11, cap + hedge NoAudio 9, cap + cap 1.
- (e) says exactly (d)'s sentences (110/110 texts identical) without asking Edge: Linh 0/55 lost,
  p50 0.49 s; Samantha 0/55, p50 0.74 s, faster than Aria's 1.4 s.
- macOS voices as an engine (`results/tts_macos_m6.csv`, 30 short + 30 long per voice, warm calls):
  Linh 432 / 471 ms (p50 short / long, 22–30 words), Samantha 698 / 741, Daniel 548 / 589; 0 of 180
  failed; first call of a voice 433–675 ms. `say` writes 22.05 kHz mono 16-bit (the voices' native
  format, AIFF big-endian, written as WAV little-endian); to 48 kHz stereo in 0.3–2.9 ms, every
  clip the expected length.
- Text form (§5.1-8): not the cause.

**8. Latency, two pairs in one session** (`results/pair_latency_m6/`, `--en-vi-tts d,e`, 4 rounds ×
10 FLEURS recordings, real time; each round vi→en as today (Aria, one request), then the same en→vi
recordings with (d) and with (e); processing = e2e − playout wait; 2026-12-06 16:48–17:24):

| Pair | heard | backup | TTS p50 / p95 / max | processing p50 / p95 / mean | ≤ 1.2 × vi→en p50 (3899) |
|---|---|---|---|---|---|
| vi→en (Aria) | 103 | 0 | 1178 / 1821 / 2220 | 3249 / 10059 / 4020 | – |
| en→vi (d) HoaiMy + Linh | 48 | 42 | 6038 / 8021 / 8225 | **8012** / 10365 / 8434 | **no** (2.5×) |
| en→vi (e) Linh | 48 | – | 458 / 520 / 682 | **2258** / 2735 / 2290 | **yes** (0.69×) |

- Stage p50 en→vi: segment 674–680 ms, ASR `small.en` 1014–1016, MT 86–87, TTS as above.
- vi→en p95 10 s: five PhoWhisper ASR stalls of 8–12 s (the known stall; `--asr-anti-stall` is off
  by default), not the TTS.
- (d) as the default for en→vi, estimated: processing without TTS ≈ 1.8 s (e: 2258 − 458) + (d)'s
  TTS 6.0 / 8.0 s ≈ 7.8 s p50, measured 8.0 / 10.4 s; on a day HoaiMy answers it would be ≈ 3 s.
- RAM (peak RSS of the process, both pairs' models loaded): 1092 MB with vi→en only, **2070 MB**
  once en→vi had run; switching pairs 0.05–0.06 s after the first time (1.08 s).

**9. Golden comparison vs `main`** (`eval/session_replay.py`, modes mt and asr, main at d6c82b9 vs
this branch): **SAME** — transcripts, translations and configs identical, latency logs with the
same columns and no non-timing difference.

**10. Proposals (as shown at stop 2; approved with changes on 2026-12-06, see §12):**
- **en→vi default voice: Linh (`tts_engine = "macos"` for this pair)**, HoaiMy optional; when
  HoaiMy is chosen, way (d) (hedge, 5 s cap per request, Linh as backup) so that no sentence is
  lost. Rule 7 asked for (d) as the en→vi default since HoaiMy loses 81.8 % > 5 %; (e) beats (d)
  on every number (0 lost both, TTS 0.49 vs 6.0 s p50, processing 2.26 vs 8.0 s), so (e) is
  proposed instead. A Mac without Linh would need a rule (proposed: warn and use Edge HoaiMy with
  (d)).
- **vi→en: keep Aria, with way (d) and Samantha as backup** (`hedge`, cap 5 s, `macos`): Aria lost
  nothing in 220 requests today and (d) cost nothing (p50 1429 vs 1400 ms, no extra request,
  no backup read), so it is insurance for the days Edge fails. Samantha (en-US) keeps the accent
  of Aria; Daniel (en-GB) is 0.15 s faster.
- **Needed to do this (after approval):** the engine and policy per pair (a field of the pair
  table, user choice still first), a GUI control or at least the flags per pair, and the rule for
  a missing macOS voice. Possible later: in (d), go to the backup right after a first
  `NoAudioReceived` (the second request saved 0/55 HoaiMy sentences in (b) and (c)), which would
  bring (d)'s wait from ~6 s to ~2.9 s.
- **ASR `small.en`, Argos en→vi, glossary form `zqx`, pre-roll 600 ms, the English list** as
  measured above.
- Tests: 604 passed (fresh clone 603 + 1 skipped). Existing tests changed on this branch: the
  model catalog test, the `asr_threads` columns, the frontends model list, the pair-combination
  lock in `test_lang_pairs.py`, the English filter lists in two `test_lang_pairs.py` assertions,
  and `tests/conftest.py` (a fixture that collects Qt windows on the main thread after each GUI
  test, 2026-12-06).

## 10. Files

| File | Change |
|---|---|
| `languages.py` | `en` row: `asr_model` (stop 2), `asr_fallback`, `hallucinations="hallucinations_en.txt"`; `ASR_MODEL_LANGUAGES["small.en"]`; `ARGOS_PACKAGES[("en","vi")]`; `PAIRS[("en","vi")]` (glossary, `ready` after stop 2); `Pair.glossary_placeholder`. |
| `hallucinations_en.txt`, `glossary_en_vi.tsv` | New resource files. |
| `asr.py` | Conditional blacklist entries (`no_speech>=`), whole-segment match. |
| `model_manager.py` | `small.en` in `CATALOG`. |
| `glossary.py` | `# pair:` header; several user files. |
| `orchestrator.py` | Selection per source language, `switch_pair`, Argos cache per route, shared NLLB/M2M, pair placeholder form, a user glossary per pair. |
| `translate.py` | `CT2MultilingualTranslator` per-pair view of one loaded model. |
| `cli.py`, `gui.py`, `gui_strings.py`, `gui_widgets.py` | `--tts-voice`, repeated `--glossary`; dropdown live switch, model filtering, divider line, Vietnamese names "Tiếng Anh → Tiếng Việt". |
| `eval/asr_bench.py`, `eval/preroll_bench.py`, `eval/mt_bench.py`, `eval/glossary_bench.py`, `scripts/collect_hallucinations.py` | Language / pair flags; p50 columns. |
| `eval/session_replay.py` | New: replay clips through a real session (golden comparison, pair latency). |
| `eval/data/mt_glossary_en_vi.tsv` | Reversed reviewed set. |
| `README.md`, `README.en.md`, `docs/manual_test.md` | en→vi results, the pair switch, new flags; scenario (i) English speaker + listening to the two voices; scenario (j) switching pairs during a call (old results never come out, the model is not reloaded), with unplugging a device. |
| `tests/test_pair_en_vi.py` (+ bench smoke tests) | §7. |

## 11. Decisions (approved 2026-12-05)

1. **ASR rule approved,** plus: English WER is scored after Whisper's `EnglishTextNormalizer` (as in
   the Whisper paper), applied to the reference and the hypothesis. Both the raw WER (`en`
   normaliser) and the normalised WER are reported, and **the decision uses the normalised
   one**. The normaliser is vendored from `openai/whisper` (MIT, pinned commit) into
   `eval/whisper_normalizers/`. It needs `regex`, which the `eval` group already has through
   sacrebleu; `more_itertools.windowed` is replaced by a local equivalent. No new dependency.
2. **Two-tier ghost list and the TTS-made "must keep" set approved.** The user checks the same
   phrases with a real voice (manual test).
3. **Reversed glossary approved,** plus `HUST` → Đại học Bách khoa Hà Nội and `SoICT` → Trường Công
   nghệ Thông tin và Truyền thông with `short_ok`. A test checks that they never match inside
   another word.
4. **HoaiMy proposed;** two sample files (HoaiMy, NamMinh, the same 2–3 sentences) go to the user
   before the choice is final.
5. **`# pair:` header rule for `--glossary` approved.**
6. **Live pair switching approved,** with:
   - the old session's translation that is playing stops at once, and nothing more of it is played;
   - while a switch is in progress the pair dropdown is locked, and reopened when it is done;
   - the first switch to a pair whose model is not loaded shows "Đang tải model…" and a grey light
     until it is ready;
   - the translation pane gets a divider line, and the latency log records the new session with
     the new pair;
   - tests switch while a segment is being decoded and while a translation is playing: nothing of
     the old session comes out.
7. **Latency bar approved:** en→vi processing (e2e − playout_wait) p50 ≤ 1.2 × vi→en, the two pairs
   interleaved in the same period, several rounds (TTS depends on the network).
8. **The three downloads approved** (done: FLEURS en 647 test recordings, `small.en`, Argos en→vi 1.9).

Stop 2 (§9) comes before `ready=True` and the default model. Push the branch, no merge.

## 12. Stop 2 decisions (approved 2026-12-06) and what was done

1. **ASR English: `small.en`** (the `en` row's `asr_model`). The English ghost list is kept. No
   restore for English sources. Pre-roll 600 ms.
2. **MT en→vi: Argos by default.** NLLB hơn 4,6 BLEU trên chữ ASR, chậm thêm khoảng 0,45 s, chọn
   được bằng `--translator nllb-600m` (NLLB is 4.6 BLEU better on ASR text, about 0.45 s slower,
   available with `--translator nllb-600m`). Checked for en→vi through the app's own path
   (CLI args → Settings → `Orchestrator._prepare_translator`): the CT2 model loads, no Google
   fallback, 240–320 ms per sentence.
3. **Glossary form `zqx` kept.** The user reviewed h01–h03, n04, n05 of
   `eval/data/mt_glossary_en_vi.tsv`; n05's reference became "Lối sống cày cuốc rất phổ biến trong
   giới sinh viên."; all five are `reviewed=yes`. The glossary bench was rerun on the reviewed set
   (`results/mt_glossary_en_vi.csv`): only the reference-based scores of the glossary set moved (Argos `zqx` BLEU 30.25 → 52.12 became 31.10 → 52.87; chrF by 0.1–0.3 for every backend); term accuracy, placeholders kept and leaks are unchanged.
4. **Speech:**
   - en→vi: the macOS engine, voice Linh, way (e). When the user chooses HoaiMy (the cloud voice),
     way (d).
   - vi→en: Aria with way (d), Samantha as the backup.
   - In (d), the backup reads right after the first `NoAudioReceived` (`tts.run_policy(no_audio_ends=True)`,
     on whenever a backup voice is set); the hedge stays at 2.5 s for slow requests, and the cap
     at 5 s per request. Measured again with HoaiMy (`eval/tts_retry_bench.py --arms d`, 30 fresh
     VIVOS sentences, 2026-12-06 21:11, `results/tts_d_first_noaudio_m6.csv`): 0 lost, 29/30 read
     by Linh, TTS p50 / p95 / max **3486 / 6333 / 6843 ms** (before: 6005 / 8046 / 8198). That day
     HoaiMy's `NoAudioReceived` came at ~2.9 s, after the 2.5 s hedge deadline, so the hedge was
     still sent and then cancelled at once; in 8/30 the first request hung to the 5 s cap and the
     sentence took 5.8–6.8 s. (e) stays far faster (0.49 s), hence the en→vi default.
5. **Done after approval:**
   - Engine and policy per pair in `languages.PAIRS` (`Pair.tts_engine`, `tts_policy`,
     `tts_call_timeout_s`, `tts_fallback`; `EDGE_WITH_BACKUP`), the macOS voice per language
     (`Language.macos_voice`: vi Linh, en Samantha; `tts.MACOS_VOICES` removed). `check_tables`
     checks them. The `Settings` speech fields are now `None` = the pair's value (cap `0` = no
     cap); the user's choice (CLI flag, GUI control) still comes first.
   - `Orchestrator._components` resolves a `SpeechPlan` once per session (engine, voice, policy,
     first-audio deadline, cap, backup), used by the TTS worker, and logs it as one INFO line
     `Speech: …`.
   - GUI: "Giọng đọc" in Cài đặt, with "Giọng máy tính (offline, nhanh)" (`macos`) and "Giọng
     cloud (tự nhiên hơn, cần mạng)" (`edge`). It starts at the selected pair's default (or at
     `--tts-engine`), follows the pair until the user picks one, and the pick then holds for
     every pair; locked while running.
   - A Mac without Linh: one warning per run, then HoaiMy with (d) minus the backup (the backup
     is Linh too). Without Samantha: one warning, Aria without a backup. The GUI shows both in the
     yellow banner. (Before: a missing macOS engine voice stopped the session.)
   - en→vi `ready=True`, with its evidence files.
6. **Tests:** 620 passed (fresh clone 619 + 1 skipped); 16 new (`test_tts_retry.py`: the first `NoAudioReceived` ends the requests under each policy, the hedge still at 2.5 s, per-pair defaults, the user's choice first, missing Linh, missing Samantha, the `Speech:` line, vi→en reading with Samantha at once, en→vi with Linh and no Edge; `test_pair_en_vi.py`: the speech checks of the pair table and four GUI voice-selector tests). Existing tests changed by this step (beyond the six listed in §9.1-10):
   - `tests/test_tts_retry.py`: the old default test (one plain call) now sets `off` / no cap / no
     backup explicitly; the CLI test expects `--tts-call-timeout 0` → `0.0` (not `None`); the
     backup test expects one request then the backup (no hedge after `NoAudioReceived`); the app
     backup test expects requests `[EN<một>, EN<hai>]`; "off by default" / "edge by default"
     became "the pair's by default"; the engine test expects a warning and Edge (not a
     `RuntimeError`) for a missing voice; "the macos engine without its voice does not start"
     became "warns once and speaks with Edge"; the pair-bench test expects cap `0.0`.
   - `tests/test_lang_pairs.py`: `ready_pairs()` now lists en→vi; the `zh` test language copies the
     en row with `asr_model="small"` (`small.en` cannot recognise zh); the English fallback model
     is `small.en`; the "not ready" CLI test uses vi→fr; the dropdown tests count the en→vi item.
   - `tests/test_languages.py`: the en row's model is `small.en` (plus a check of the macOS voices).
   - `tests/test_pair_en_vi.py`: the `en_vi_ready` fixture is gone (en→vi is ready);
     `test_en_vi_profile` checks `small.en` and the speech fields.
   - `tests/conftest.py`: an autouse fake `say` (Linh and Samantha; no test runs the real one), and
     the harness keeps the old one-request speech (`off`, no cap, no backup) unless a test sets
     them.
7. **Golden comparison vs `main`** (`eval/session_replay.py`, modes mt and asr, main at d6c82b9 vs this branch with the new defaults, 2026-12-06 21:04–21:11): **SAME**. Transcripts (51 + 25 lines), translations and configs identical; latency logs with the same columns and no non-timing difference. vi→en now speaks with way (d) (hedge 2.5 s, cap 5 s, Samantha as backup); the replay's voice never fails, so the backup never ran and nothing else changed.
