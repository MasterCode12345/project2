---
title: 'Vietnamese → French, Chinese (simplified), Japanese, Korean: measure, configure, mark ready'
type: 'feature + measurement'
created: '2026-12-10'
status: 'approved 2026-12-10 (stop 1 passed, decisions in §12); measured, waiting at stop 2 (§14); nothing is ready yet'
baseline_revision: '7d98131'
branch: 'feat/pairs-vi-x'
route: 'full'
risk: 'medium (four targets, three of them not in Latin script; a per-pair translator default)'
context: ['plan-pair-en-vi.md', 'plan-lang-pairs.md', 'plan-glossary.md', 'plan-mt-eval.md',
          'plan-mt-multilingual-models.md']
---

## Intent

Add vi→fr, vi→zh (simplified), vi→ja and vi→ko, and mark **ready** the ones that meet the criteria (§8).
One-way as today: the user speaks Vietnamese, the other side hears the target language. The
Vietnamese recognition side (PhoWhisper-small, Silero, pre-roll, filters, vibert-capu) is not touched.

Two stops: **(1)** this plan; **(2)** the number tables (§9), before any default is fixed and before any
`ready=True`. Until then the four pairs exist in `PAIRS` with `ready=False`: the benches can run them,
the GUI and the CLI do not offer them.

**Never:** a change to vi→en or en→vi output (§7); a new runtime library; a placeholder in the
translation or in the speech; a pair marked ready without its numbers in `results/`; a merge.

## 1. Configuration of each pair (candidates; the numbers decide)

| | vi→fr | vi→zh | vi→ja | vi→ko |
|---|---|---|---|---|
| Argos, through English | vi_en 1.9 + en_fr 1.9 (65 MB) | vi_en + en_zh 1.9 (71 MB) | vi_en + en_ja 1.1 (120 MB) | vi_en + en_ko 1.1 (121 MB) |
| NLLB-600M / M2M100 code | `fra_Latn` / `fr` | `zho_Hans` / `zh` | `jpn_Jpan` / `ja` | `kor_Hang` / `ko` |
| Google code (fallback) | `fr` | **`zh-CN`** | `ja` | `ko` |
| FLEURS config; ids shared with vi | `fr_fr`; 329 | `cmn_hans_cn`; 346 | `ja_jp`; 318 | `ko_kr`; 268 |
| BLEU tokenizer | `13a` | `zh` | `char` | `char` |
| Edge voice | fr-FR-YvetteNeural | zh-CN-XiaoxiaoNeural | ja-JP-NanamiNeural | ko-KR-SunHiNeural |
| macOS voice (locale) | Thomas (fr_FR) | Tingting (zh_CN) | Kyoko (ja_JP) | Yuna (ko_KR) |
| Script; spaces between words | latin; yes | han; no | kana; no | hangul; yes |

- Edge voices: the female general/news voice of each language, like Aria. The list was read from the
  service on 2026-12-10; a male voice exists for each language if the first one fails.
- NLLB-600M and M2M100-418M are already converted on this machine. To download: the four Argos packages
  (about 377 MB) and the four FLEURS `test.tsv` (1.5 MB, text only).
- **New: a translator default per pair.** Today `Settings.translator = "offline"` is one value for all
  pairs. It becomes `None` = the pair's (`Pair.translator`, `"offline"` for vi→en and en→vi), with the
  usual precedence: user > pair > default. The GUI's "Bộ dịch" box follows the pair until the user
  picks one, as "Giọng đọc" does. The latency log records the translator really used.
- If a pair's default is NLLB or M2M100 and it is not converted on that machine, the session uses the
  pair's Argos route, with one warning and the conversion command. It does not go to Google.
- The loaded vi→en Argos leg is shared between routes (today each route would load its own copy).

## 2. Translation (`eval/mt_bench.py`)

- **Data:** FLEURS vi audio, references by the same id. 233 ids exist in all six languages; every pair
  uses the same 100 of them (seed 0), so pairs compare on the same sentences and the ASR runs once.
- **Input: what the app translates.** Recording → Silero → segmenter (pre-roll 600) → PhoWhisper-small →
  filter → vibert-capu; each segment is translated on its own. This `asr_seg` + restore row decides.
  The `text` row (perfect transcript) is for scale. A new ASR cache file is used: the old one was made
  before the 600 ms pre-roll and its key does not record the pre-roll.
- **Backends:** Argos through English, NLLB-600M direct, M2M100-418M direct; Google as a reference only
  when it is not blocked.
- **Scores:** chrF2 (sacrebleu default: character 6-grams, whitespace ignored) decides for all four.
  BLEU: fr `13a`; zh sacrebleu's `zh` (each Han character is a token); ja and ko `char` (each character
  is a token). `ja-mecab`/`ko-mecab` need new libraries, so they are not used. **Character BLEU is not
  comparable with word BLEU**; each table says which one it is.
- **Choosing:** the highest chrF wins. Paired bootstrap over the sentences (1000 resamples, seed 0): if
  the 95 % interval of the difference contains 0, the two are equal and the faster one is taken.
- Also reported: translation ms p50/p95 per segment; empty or cut translations (length ratio below
  0.5 of the median); for zh, traditional characters in the output (M2M100 has one code for both).
- → `results/mt_vi_{fr,zh,ja,ko}.csv` and `_samples.tsv`.

## 3. Speech

1. **Edge reliability** (`eval/tts_retry_bench.py`, arm `a`, one plain request): 30 sentences per voice
   never sent before, the pair's own translations, 3 s apart, the four voices and Aria taking turns
   (Aria shows whether the service itself is bad that day). Failure rate, p50/p95/max.
   - 30 sentences are few: one failure is 3.3 %, two are 6.7 %. A voice with 1 or 2 failures gets 30 more
     before the 5 % rule is applied.
2. **macOS voices** (`eval/macos_tts_bench.py`): 30 short and 30 long sentences for Thomas, Jacques,
   Tingting, Kyoko, Yuna; 10 + 10 for the multilingual ones. Time p50/p95, failures, 10 s timeout.
   - "Reads a long sentence to the end" is checked by machine: the audio is transcribed with Whisper
     `small` in that language and compared with the text (character error rate, last words present).
   - The standard voice stays unless another one is clearly better: no more errors, and at least 30 %
     faster. You listen to the samples of the finalists.
   - Quick probe, 10 short sentences, machine otherwise idle (p50): Jacques 354 ms, Tingting 646,
     Thomas 668, Yuna 709, Kyoko 972. Long sentences (p50): 419 to 1175 ms, all finished.
3. **Two facts about the multilingual voices**
   - `say -v Eddy` alone reads with the **US English** voice, also for French text (checked: identical
     audio). The app must pass the full name, and that name is translated by macOS ("Eddy (Tiếng Pháp
     (Pháp))"), so it is looked up by locale at run time. `MacSayTTS.check` also accepts any region
     today: fr_CA for `fr`, the Taiwanese Meijia for `zh`. Both are fixed with a locale per language.
   - **Reed has no fr_FR voice on this Mac**, only fr_CA. It is left out for French.
4. **Engine and failure handling per pair**
   - Edge fails more than 5 % → the macOS voice is the engine, as in en→vi.
   - Otherwise Edge is the engine, as in vi→en: hedge at 2.5 s, 5 s cap, macOS voice as backup.
   - Edge is fine but the pair is over the latency limit → the macOS voice, before a weaker
     translator (decision 2).
   - Segments lost must be 0. The macOS engine has no backup today; if `say` fails even once in the
     benches, Edge is added as its backup.

## 4. Glossary

**Probe (20 term sentences, NLLB and M2M100, not the final numbers):** the placeholder survives; our own
check does not see it.

| Placeholders intact, `zqx` | fr | zh | ja | ko |
|---|---|---|---|---|
| Today's rule (`\w` boundaries), NLLB / M2M100 | 20 / 20 | 0 / 4 | 0 / 1 | 3 / 2 |
| ASCII boundaries, NLLB / M2M100 | 20 / 20 | 17 / 20 | 20 / 20 | 20 / 20 |

In "我是ZQX1的学生", `是` and `的` count as word characters, so `restore()` finds no placeholder and
every sentence falls back. No leak, but the glossary would never work.

1. **Fix:** for a target not in Latin script, a placeholder is bounded by ASCII letters and digits only.
   Latin targets keep today's rule, so vi→en and en→vi do not change.
2. **Leak check** for these targets: full-width forms (ＺＱＸ１) are normalised first, and the `x` and
   `under` forms, whose check has the same `\w` hole, use the ASCII rule too. A missing, repeated or
   deformed placeholder → the sentence is translated again without the glossary, as today.
3. **Measure** (`eval/glossary_bench.py`) every form with each pair's chosen translator: survival,
   leaks, term accuracy, sentences without a term unchanged (must be 100 %), FLEURS chrF before/after.
4. **Rule:** `zqx` if survival is at least 95 % with 0 leaks; else the best other form; below 80 % for
   every form, the glossary is off for that pair, with the reason in `PAIRS` and the README. In
   between, it stays on and the fallback rate is reported (a fallback costs a second translation).
5. **Tables** `glossary_vi_{fr,zh,ja,ko}.tsv` (decision 1). A school has its name in the target language only
   with a verified source, noted above the entry: the school's own page, or that language's Wikipedia with
   citations. Otherwise the official English name, marked **[CẦN KIỂM TRA]**. People: Latin letters without
   tone marks (Tran Hai Anh, Tran Trung Nghia) in all four.

   | | (Trường) Đại học Bách khoa Hà Nội | Đại học Quốc gia Hà Nội | Trường/Viện CNTT và Truyền thông |
   |---|---|---|---|
   | fr | **Institut polytechnique de Hanoï**: the university's letter of 2010-05-19 ([archived](https://web.archive.org/web/20100827025549/http://www.hut.edu.vn/c/document_library/get_file?uuid=a56977bb-c666-4872-a74b-f85741e76bd5&groupId=133689)), cited by [fr.wikipedia](https://fr.wikipedia.org/wiki/Institut_polytechnique_de_Hanoï) | English **[CẦN KIỂM TRA]**; seen: "Université nationale du Vietnam de Hanoï" (fr.wikipedia, the name not cited), "… à Hanoï" | English **[CẦN KIỂM TRA]** |
   | zh | English **[CẦN KIỂM TRA]**; seen: 河内理工大学 (zh.wikipedia title, its citation is not about the name), 河内百科大学 | English **[CẦN KIỂM TRA]**; seen: 河内国家大学, 越南国家大学河内校区 (same zh.wikipedia article) | English **[CẦN KIỂM TRA]** |
   | ja | English **[CẦN KIỂM TRA]**; seen: ハノイ工科大学 (ja.wikipedia without citations; JICA reports) | **ベトナム国家大学ハノイ校**: [Vietnam Japan University](https://vju.ac.vn/ja/), a member university, and ja.wikipedia with citations | English **[CẦN KIỂM TRA]** |
   | ko | **하노이 과학기술대학교**: [ko.wikipedia](https://ko.wikipedia.org/wiki/하노이_과학기술대학교) with citations | English **[CẦN KIỂM TRA]**; seen: 하노이 국가대학 (ko.wikipedia title), 하노이 국립 대학교 (its citation) | English **[CẦN KIỂM TRA]** |

   English names: Hanoi University of Science and Technology; Vietnam National University, Hanoi; School of
   Information and Communication Technology. The first draft's French name for Bách khoa, "Université des
   sciences et technologies de Hanoï", is **wrong**: that is USTH, another university.

6. **Grammar around a term**, counted on the 20 sentences and listed as a limitation: the French article
   ("Le ZQX1" → "Le Université"), the Korean particle (ZQX1**는** / **은** depends on the last sound).

## 5. Where the target side assumes Latin script or spaces

| Place | Today | What is done |
|---|---|---|
| `glossary.py:249` `restore` | `\w` boundaries: never matches next to Han, kana, Hangul | ASCII boundaries for non-Latin targets (§4) |
| `glossary.py:223` `_RESIDUE` | `x`, `under`: the same hole, a leak could pass; full-width forms not seen | ASCII rule + NFKC (§4) |
| `translate.py:249, 361` joining sentences | `" ".join(out)`: "…。 …。" | no space for zh and ja; ko and fr unchanged |
| `translate.py:248, 360` pieces | `▁` → space, also between Han characters | spaces between two Han/kana characters removed; kept around Latin words |
| `translate.py:180` `split_sentences` | only `.!?…` + space | no change needed: it only sees Vietnamese or the English middle step. Documented |
| `latency_log.py:98` `n_words_en` | `split()`: a Chinese sentence = 1 word | zh, ja: characters without punctuation; ko, fr: words. Column name kept, unit documented |
| `orchestrator.py:722` Google fallback | gets the app code; `zh` is refused by deep-translator (checked) | the `google` code of the language table (`zh-CN`) |
| `tts.py:446` `MacSayTTS.check` | any region; bare name | locale per language, full name (§3.3) |
| `languages.py` | 2 languages, 2 normalisers; `bleu_tokenize`, `script` per language exist | 4 rows; normalisers for fr, zh, ja, ko (eval only) |
| `gui_strings.py`, `cli.py` | language names for vi/en; voice tip, help and `--list-pairs` note written for two pairs | 4 names; texts built from `PAIRS` |
| `eval/tts_bench.py:65`, `eval/macos_tts_bench.py:60` | sentence length in words: no Chinese sentence is "long" | length in the same unit as the latency log |

Checked, nothing to do: playout, health, the transcript and compact windows (elided by pixel width),
`say -f` and Edge (UTF-8), `_session_voice` (`zh-CN-…` starts with `zh-`). A **source** in Han, kana or
Hangul stays unsupported (`SOURCE_SCRIPTS`).

## 6. Latency, GUI

- **Latency** (`eval/pair_latency_bench.py`, extended to a list of pairs): one real session, all six
  pairs, 4 rounds × 10 recordings, the order rotating each round, Edge over the real network. The five
  vi pairs play the **same** recordings, so they differ only in translation and speech. About 70 min.
- **Limit:** p50 of `e2e − playout_wait` ≤ 1.2 × vi→en's p50 in the same bench. On 2026-12-06 vi→en had
  3249 ms, so the limit would be about 3.9 s. p95 is reported but not judged: vi→en itself had 10 s.
- Peak memory with every pair used once, and the time of each switch.
- **GUI:** the pair box lists the ready pairs; a switch while running works for every pair (the model is
  shared when both pairs use NLLB); "Giọng đọc" and "Bộ dịch" follow each pair's defaults.

## 7. vi→en and en→vi unchanged

- `eval/session_replay.py` (modes mt and asr) on `main` (7d98131) and on this branch: transcripts,
  translations, configurations and latency-log columns identical for vi→en.
- The same comparison for **en→vi**: 50 FLEURS en recordings + the glossary sentences. If the replay tool
  cannot take the pair yet, it gets a `--pair` option, copied unchanged into the `main` worktree.
- The existing 751 tests pass; a test that pins the single translator default is updated, not removed.

## 8. Ready criteria (yours)

1. Full translation numbers (§2). 2. Processing p50 ≤ 1.2 × vi→en (§6). 3. No sentence lost at the
speech stage, in the TTS benches and in the latency bench. 4. 0 placeholders leaked (§4, and a search
for every form in the latency bench's log). A pair that misses one stays `ready=False`, with the reason
in `Pair.note` (shown by `--list-pairs`).

## 9. Stop 2: what you get

Translation per pair × backend; Edge and macOS voices; placeholder survival; interleaved latency; the
proposed configuration and the criteria per pair; 10 sample translations per pair. I cannot judge
Japanese, Korean or Chinese as a native speaker would; the samples are for someone who reads them.

## 10. Tests and documents

- Tests: tables and profiles of the four pairs; translator precedence and the not-converted path; joining
  and spaces per script; `restore`/residue next to Han, kana, Hangul and full-width forms; no
  placeholder in any output for fakes that drop, repeat or deform it; unit counts; `zh-CN` for Google;
  voice by locale (fr_FR against fr_CA, zh_CN against zh_TW); GUI lists, defaults and a live switch.
- `README.md`, `README.en.md`, `docs/manual_test.md` (a scenario per new pair, switching across them).

## 11. Order of work

Language rows and pairs (`ready=False`) → script fixes (§5) → glossary → translator per pair → voices by
locale → benches → **stop 2** → defaults, ready flags, GUI texts, documents → comparison with `main`
(also once before stop 2) → push, no merge.

## 12. Decisions (approved 2026-12-10)

1. **School names:** the target-language name only with a verified source, noted beside the entry; otherwise the
   official English name. Unsure entries are marked [CẦN KIỂM TRA] (§4.5). People in Latin without tone marks.
2. **Best translator + Edge over the limit:** keep the translator, use the macOS voice.
3. **BLEU for ja and ko:** by character, no MeCab. chrF decides.
4. The placeholder rule for Han, kana and Hangul and the Google code `zh-CN` are fixed, **both with tests**, and
   the leak check is repeated (`tests/test_pairs_vi_x.py`).

## 13. Found while building

- **Argos en→ja and en→ko 1.1 use an older package layout** (text vocabulary, no `config.json`). The loader
  refused them; it now accepts both layouts.
- **Unknown tokens.** Argos en→zh has no "Q" in its vocabulary and wrote `Z<unk>1` for the placeholder. NLLB wrote
  `<unk>` in 17 of 60 Chinese sentences, M2M100 in 4. For the new targets Argos copies the source word
  (`replace_unknowns`), NLLB and M2M100 may not produce the token (`disable_unk`). vi→en and en→vi decode as before.
- **Half a bracket** (`[1`) passed the residue check of the `bracket` form; it is caught now.
- **Argos en→zh invents text** that was never said: "(原始内容存档于2018-07-21)", an archive note, in 2 of the 100
  FLEURS recordings. NLLB and M2M100: 0.
- **The `bracket` form** (`[1]`) keeps every placeholder with Argos en→zh, which then treats it as a footnote: an
  archive note is added or the name moves in at least 4 of 60 sentences. Not used.
- **NLLB writes " ?? " in Chinese** for a character it does not have (橄榄 → "橄 ??") in 1 of 100 recordings.
- **Years read out in words** ("một ngàn, chín trăm, bốn mươi" for 1940, as PhoWhisper writes them) are
  mistranslated by every backend ("cinq mille, neuf cents, quarante ans"). The recognition side is not in scope.
- **M2M100 mixes traditional characters** into 5 of 100 Chinese outputs (it has one code for both scripts).
  A converter would be a new library; not done.
- **Edge answers a sentence it has read before sooner**: the same 99 Chinese sentences took 1172 ms (p50) in one
  bench and 843 ms in the next, with vi→en level in both. The first six-pair bench used the recordings of 2026-12-06,
  so vi→en was on old sentences (98 of 103) and the new pairs on new ones: its ratios with Edge (fr 1.46, ja 1.35,
  ko 1.29, zh 1.22) are too high and do not count. The bench now reports `sent_before`.
- **The first sentence of a macOS voice** costs about 1.5 s (the voice is loaded), the next ones 0.65 to 1 s.

## 14. Results for stop 2

### 14.1 Translation (100 FLEURS sentences, the same for the four; `asr_seg` + vibert-capu; source WER 15.1 %)

| chrF / BLEU / ms p50 / ms p95 per segment | Argos through English | NLLB-600M | M2M100-418M |
|---|---|---|---|
| fr (BLEU `13a`) | 43.31 / 14.41 / 96 / 242 | **45.00 / 16.50 / 299 / 765** | 43.51 / 14.83 / 227 / 612 |
| zh (BLEU `zh`) | 15.45 / 16.60 / 87 / 206 | 15.52 / 17.17 / 238 / 554 | 15.69 / 16.77 / 186 / 465 |
| ja (BLEU `char`) | 18.19 / 18.77 / 93 / 246 | 17.60 / 19.39 / 204 / 536 | **20.37 / 22.67 / 212 / 566** |
| ko (BLEU `char`) | 15.40 / 16.76 / 88 / 216 | 19.40 / 22.32 / 223 / 598 | **20.05 / 21.69 / 216 / 538** |

0 failed translations. Perfect transcript (`text`), chrF: fr 50.57 / 53.04 / 50.14; zh 22.19 / 21.82 / 22.40;
ja 24.19 / 24.87 / 27.76; ko 19.72 / 26.68 / 26.23. Difference to the best, 95 % interval (`results/mt_vi_x_compare.csv`):

- **fr:** NLLB is better than both (M2M100 −2.76 to −0.22, Argos −3.38 to −0.10).
- **ja:** M2M100 is better than both (Argos −3.62 to −0.75, NLLB −4.02 to −1.40).
- **ko:** M2M100 and NLLB are equal (−1.95 to 0.61); M2M100 is not slower. Argos is clearly worse.
- **zh:** the three are equal. The rule (§2, equal → faster) gives Argos; **the proposal is M2M100** because of the
  invented text above. The cost: traditional characters in 5 of 100 outputs (Argos 1), and about 0.1 s per segment.

10 samples per pair, the same 10 sentences: `results/mt_vi_x_samples_10.md`.

### 14.2 Glossary (60 sentences with a term)

| Intact placeholders, chosen translator | `zqx` | `x` | Chosen form |
|---|---|---|---|
| fr, NLLB | 60 | | `zqx` |
| zh, M2M100 | 60 | 60 | `x` (Argos, the route when M2M100 is not converted: `zqx` 38, `x` 59) |
| ja, M2M100 | 60 | | `zqx` |
| ko, M2M100 | 60 | | `zqx` |

0 leaks for every backend and form; sentences without a term 100 % identical; FLEURS chrF unchanged. Limitations: the
Korean particle is wrong in 19 of 26 sentences where it can be checked; the French article is missing or wrong in
about 24 of 41 sentences with a school.

### 14.3 Voices

| Edge, 30 new sentences, one request each | failed | p50 | p95 | max (ms) |
|---|---|---|---|---|
| fr Yvette | 0 | 1405 | 2606 | 6212 |
| zh Xiaoxiao | 0 | 1268 | 1842 | 2381 |
| ja Nanami | 0 | 1894 | 3267 | 4235 |
| ko SunHi | 0 | 1788 | 2824 | 3041 |
| en Aria (control) | 0 | 1284 | 1920 | 1980 |

| macOS, 80 sentences per voice | failed | p50 short / long (ms) | p95 long |
|---|---|---|---|
| fr Thomas | 0 | 672 / 724 | 778 |
| zh Tingting | 0 | 650 / 694 | 746 |
| ja Kyoko | 0 | 958 / 1032 | 1122 |
| ko Yuna | 0 | 722 / 778 | 829 |

Jacques and the multilingual voices are 45 to 63 % faster, but Whisper hears more wrong characters on the same
sentences for every one of them; the standard voices stay. Every long sentence is read to the end.

### 14.4 vi→en and en→vi against `main` (7d98131)

vi→en: identical (recognition and translation). en→vi: translation identical; recognition identical except one
segment of `18066939864018796519.wav`, which differs between two runs of `main` too:

| Run | decoding attempts | final temperature | text |
|---|---|---|---|
| main, 1 | 5 | 0.8 | `rugby...` |
| main, 2 | 5 | 0.8 | `rugby` |
| branch, 1 | 5 | 0.8 | `rugby,` |
| branch, 2 | 3 | 0.4 | `rugby,` |

Above temperature 0 Whisper samples at random. The other 49 recordings are identical in every run and none was decoded
again. So the difference is not the branch's.

### 14.5 Latency, six pairs interleaved (p50 of `e2e − playout_wait`; limit 1.2 × vi→en of the same bench)

| | Edge, 82 new segments per pair (`pair_latency_six_edge_new_m6`) | macOS voice, 103 segments (`pair_latency_six_macos_m6`) |
|---|---|---|
| vi→en (Aria) | 3150 ms, 1.00 | 2857 ms, 1.00 |
| en→vi (Linh) | 2396 ms, 0.76 | 2406 ms, 0.84 |
| vi→fr, NLLB | 3935 ms, **1.25** (95 % interval 1.16 to 1.34) | 2976 ms, 1.04 |
| vi→zh, M2M100 | 3381 ms, 1.07 (1.01 to 1.15) | 2850 ms, 1.00 |
| vi→ja, M2M100 | 3394 ms, 1.08 (1.04 to 1.19) | 3141 ms, 1.10 |
| vi→ko, M2M100 | 3457 ms, 1.10 (1.04 to 1.17) | 2974 ms, 1.04 |

- The right column is stricter than it looks: vi→en ran there on sentences Edge had read before (about 0.3 s sooner).
- zh with Argos and Edge, same bench as the right column: 3219 ms, 1.13, on new sentences against that fast vi→en.
- p95 is 9 to 16 s for **every** vi pair, vi→en included (15.0 s on the new recordings): a few segments are decoded
  again by the recognition, the same ones in each pair.
- 0 segments lost in the three benches (1358 of the four new pairs), 0 placeholders in a translation, 0 Google fallbacks.
  Edge failed on 3 sentences; the macOS voice read them, after 9 to 12 s.
- Peak memory 2.5 to 2.8 GB with every pair used once. A switch takes at most
  0.44 s from the second round on; the first one to a new pair 0.4 to 0.8 s (to en→vi 1.3 to 5.7 s: its own ASR model).
- These recordings contain no glossary name; the leak count for names rests on §14.2.

### 14.6 Proposed configuration and criteria (nothing is marked ready before your approval)

| | Translator | Voice (backup) | Placeholder | MT numbers | Latency ≤ 1.2 | Lost | Leaks |
|---|---|---|---|---|---|---|---|
| vi→fr | NLLB-600M | macOS Thomas (none; 0 failures) | `zqx` | yes | 1.04 | 0 | 0 |
| vi→zh | M2M100 (or Argos, **to decide**) | Edge Xiaoxiao (Tingting) | `x` | yes | 1.07 | 0 | 0 |
| vi→ja | M2M100 | Edge Nanami (Kyoko) | `zqx` | yes | 1.08 | 0 | 0 |
| vi→ko | M2M100 | Edge SunHi (Yuna) | `zqx` | yes | 1.10 | 0 | 0 |

fr with Edge is over the limit, so the translator stays and the macOS voice reads (decision 2). Edge stays a user choice.
