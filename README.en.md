# Audio Translator (VI ⇄ EN, VI → FR / ZH / JA / KO virtual microphone, macOS)

> Vietnamese README with architecture, measurements, known issues and roadmap: [README.md](README.md).

Speak Vietnamese into your mic; the other side of a voice chat hears English. Since 2026-12-06 the
other direction works too: speak English, the other side hears Vietnamese (pick the pair in the
language channel column, even while running). Since 2026-12-11 a Vietnamese speaker can also be heard in **French,
Chinese (simplified), Japanese or Korean** (one way; see "Vietnamese → French, Chinese, Japanese, Korean").
Pipeline: mic capture → VAD segmentation → faster-whisper ASR → offline
translation (Argos vi→en model on CTranslate2; Google Translate as fallback) → Edge TTS → resample/ordered playout → **BlackHole 2ch** (virtual mic).

## Requirements

- macOS (Apple Silicon or Intel) and [Homebrew](https://brew.sh)
- [uv](https://docs.astral.sh/uv/); the project pins Python 3.12, which uv downloads by itself if it is missing
- Network access: once for the model downloads, and **on every run** for Edge TTS
- Disk: about 1.4 GB for `.venv`, 0.65 GB for the converted models and the translation model, plus about 1.3 GB while converting (the original checkpoints stay in `~/.cache/huggingface`; the app does not need them afterwards)

## Install

Checked step by step on a fresh clone with empty model caches (2026-11-19). The command blocks carry no `#` comments: pasted into zsh, a `#` is passed as an argument, not read as a comment.

```sh
brew install uv blackhole-2ch
git clone https://github.com/MasterCode12345/project2.git
cd project2
uv sync
uv run audio-translator --cli --list-devices
uv run audio-translator --cli --list-models
```

- BlackHole is an audio driver: its installer asks for your password, and a restart (or log-out) may be needed before **BlackHole 2ch** shows up in `--list-devices`, under both Input and Output.
- Device names follow the macOS language ("MacBook Pro Microphone", "Micrô MacBook Pro" in Vietnamese). `--input` / `--output` take any part of a name, case-insensitive, e.g. `--input "MacBook Pro"`.
- On a fresh machine `--list-models` shows every model as `not-downloaded`, with the convert command for `phowhisper-small`.

The default ASR model is `phowhisper-small` (Vietnamese fine-tune of Whisper,
FLEURS WER 16.7% vs 27.3% for `small`, `results/asr_fleurs_demand.csv`). Convert it once
(torch/transformers are only installed for this command). It downloads 971 MB, writes 464 MB and took about 1 min 15 s:

```sh
uv run --with transformers --with torch python scripts/convert_phowhisper.py small
```

Casing and punctuation restoration (vibert-capu) is converted the same way. It downloads 462 MB, writes 113 MB, checks itself against PyTorch and took about 1 min. Without it the app translates the raw ASR text (`--restore auto`):

```sh
uv run --with "transformers<5" --with torch python scripts/convert_capu_model.py vibert-capu
```

Only for Vietnamese → French (NLLB-600M) and Vietnamese → Chinese, Japanese, Korean (M2M100): convert
their translators once. This downloads about 2.5 GB and 1.9 GB and writes 604 MB and 473 MB; leave out
the name you do not need. Without it these pairs still run, through English with Argos (65 to 121 MB per
language, downloaded on first use), with a warning and worse translations, most of all in Korean:

```sh
uv run --with transformers --with torch --with sentencepiece --with accelerate python scripts/convert_mt_model.py nllb-600m m2m100-418m
```

Run `--list-models` again: `phowhisper-small` must now say `downloaded`.

If it is not converted, the app warns (red line in the GUI, WARNING in the CLI) with this
command and runs Whisper `small` (downloaded on first use, ≈ 485 MB) for the session.

Per-segment latency of a real session: `--latency-log PATH` (CLI and GUI), summarised by
`uv run python eval/latency_report.py PATH`; manual test script: `docs/manual_test.md`.
The last column, `pair` (e.g. `vi-en`), is the session's language pair; logs without it are still read.
The column before it, `asr_threads`, is the number of CPU threads the ASR model really uses
(shown on the report's `config:` line). By default CTranslate2 chooses, which means 4 threads;
`--asr-threads N` (CLI and GUI) changes it.

**Glossary of proper names** (on by default; `--no-glossary` to turn it off):
- `src/audio_translator/glossary_vi_en.tsv` holds the names; `--glossary PATH` adds your own file, which also overrides identical terms.
- Before MT each name is replaced by a placeholder (`ZQX1`…), and restored to the official English name after MT.
- A sentence whose placeholders do not survive is translated again without the glossary; sentences without a name are unchanged.
- Results (`results/mt_glossary_vi_en.csv`): Argos term accuracy 0 → 100 %; NLLB and M2M100 also reach 100 %; no placeholder leaked; FLEURS unchanged.
- Limitations: sentences with a placeholder sometimes lose an article or a preposition around the name; with two terms, their relation can change ("thuộc", "belongs to", → "is"). The table is for proper names only. Possible extension (not done): a placeholder with its class noun, e.g. "trường ZQX1".

**First word of an utterance** (`--pre-roll-ms`, default 600): an utterance still starts when ≥ 5 of the last 10 frames (300 ms) are voiced, but it now keeps the 600 ms of audio before that, so a soft first syllable is no longer cut ("đồ án" → "án"). The length light and the 15 s cap are unchanged. Measured on a continuous stream of VIVOS/FLEURS through the app's Segmenter + Silero + PhoWhisper (`eval/preroll_bench.py`, `results/preroll_*.csv`): first word lost 9.5 → 7.0 % (VIVOS clean; best possible 8.0 %) and 27 → 13 % (FLEURS clean); WER better in every cell at seed 0 (FLEURS DEMAND 10 dB, seed 2: +0.73); ASR p95 in noise 5–7.5 s → 1.4–2.4 s.

**Anti-stall** (experimental, **off** by default): the checkbox "Chống kẹt nhận dạng (thử nghiệm)" in Cài đặt is the preset `c4b` (`--asr-anti-stall c4b`). Its tooltip states the trade-off: the longest ASR stall drops from about 36 s to about 7.5–8.3 s in the bench, but in very heavy noise a few sentences can be lost. Opening the app with `--asr-anti-stall c4a` shows the box checked and keeps `c4a` until it is clicked. A model that is already loaded (also the `small` fallback) gets the new setting at the next Start, without a reload; a segment of the previous session still decoding keeps its old rules and is dropped. The latency log column `asr_anti_stall` (`off` / `c4a` / `c4b` / `custom`, from the model's real state) and `latency_report.py` (`anti-stall per session: …`) show it per session. The 600 ms pre-roll (default since 2026-11-16) already lowered ASR p95 in noise from 5–7.5 s to 1.4–2.4 s.

**Segment merging before translation: not done** (decision 2026-11-17). It would wait for the next segment and so add latency; latency comes first (the supervisor approved the current latency) and translation quality in real use is good enough. Listed as an extension.

Speaker indicator (green / yellow / red, observation only): it shows the highest of three signals: utterance length (yellow ≥ 8 s, red ≥ 12 s), ASR backlog (yellow with ≥ 1 segment queued or ASR > 3 s; red with ≥ 2 queued or ASR > 6 s), and an unclear last segment (filtered, ASR time abnormal for its length, or a temperature fallback). The GUI shows a coloured strip and disc, always with the light's sentence and a spoken name ("Đèn đỏ"); the CLI prints a line only when the level changes; `--latency-log` adds the columns `health_max` and `health_reason`. The thresholds live in `Settings.indicator_*`.

## Install from the .dmg (no Terminal)

`Audio Translator.app` comes in `AudioTranslator-0.1.0-arm64.dmg`. It opens with a double-click straight into the window: no Terminal, no uv. It runs the same code as `uv run audio-translator`, so the window and the behaviour are the same.

- **Machine:** Apple silicon, macOS 14 or later. BlackHole 2ch is still needed, and a network connection for the Edge voices.
- **Models are not inside the app.** It reads `~/.cache/audio-translator` and `~/.cache/huggingface`, like `uv run`: a machine where the models are already converted needs nothing more. Without them the app still runs, on Whisper `small`, and the four Vietnamese → French, Chinese, Japanese, Korean pairs translate through English with Argos. "Đọc trước khi cài.txt" in the DMG explains this in Vietnamese.
- **Install:** open the DMG, drag the app to Applications, open it from Applications. On the first Start, macOS asks for microphone access for "Audio Translator" (with `uv run`, Terminal holds that permission instead).
- **On another Mac:** the first open is blocked because the app has no Apple Developer ID. Go to System Settings → Privacy & Security and click **Open Anyway**.
- **Logs:** `~/Library/Logs/Audio Translator/` holds `app.log`, plus one `latency_<date_time>.csv` for each launch in which Start was pressed (read with `eval/latency_report.py`).
- **Build the app and the DMG** (about 30 s; app 224 MB, DMG 87 MB):
  ```sh
  uv run --group package python macos_app/build.py
  ```
  Smoke test, signing, and the self-signed certificate that keeps the microphone permission across builds: [docs/build_app.md](docs/build_app.md) (Vietnamese).

## Models

Only multilingual Whisper models are offered (`.en` / `distil-*` are English-only):

| Model | Approx. size |
|-------|-------------|
| `tiny` | 75 MB |
| `base` | 145 MB |
| `small` | 485 MB |
| `medium` | 1.5 GB |
| `large-v3-turbo` | 1.6 GB |
| `large-v3` | 3.1 GB |
| `phowhisper-small` (default, converted locally) | 485 MB |
| `phowhisper-medium` (converted locally) | 1.5 GB |

```sh
uv run audio-translator --cli --list-models
```

**Model choice: `phowhisper-small` stays the default** (2026-12-04). Measured in the real app on a
MacBook Pro M6 (24 GB), no call, with the same 8 spoken sentences, n = 8 segments per model (logs
kept outside the repo):

| | `phowhisper-small` (default) | `phowhisper-medium` |
|---|---|---|
| ASR p50 | **1.03 s** | 3.02 s (about 3×) |
| TTS p50 | 1.17 s | 1.06 s |
| processing latency p50 / p95 | **2.89 / 3.30 s** | 4.82 / 8.12 s |
| continuous-speech latency (end-to-end) p50 / p95 | **2.89 / 3.30 s** | 5.08 / 8.81 s |
| Recognised text | same as medium in 6 of 8 sentences | 2 sentences differ by one word |

On the M6, medium is 3 times slower without a clear quality gain on real speech. Small is
therefore the choice for live translation, both on 8 GB machines and on faster ones. Medium's
p95 includes one 5.9 s TTS call, which has nothing to do with the model (see below). On the
FLEURS bench medium has a lower WER (13.0 % vs 16.7 %), but that is not worth about 2 s more per
sentence in live translation. This is a paired comparison on 8 sentences; the M6's overall
latency (4 logs, 31 segments) is under "Real-app latency" below.

**ASR CPU threads** (`results/asr_threads_m6.csv`). The app lets CTranslate2 choose
(`cpu_threads=0`, `num_workers=1`); counting the process's threads shows this means 4 threads
(or `OMP_NUM_THREADS` when set). Restoration and MT use the same CTranslate2 default. Measured with
`eval/asr_bench.py --asr-threads N` on 50 clean VIVOS test clips (`phowhisper-small`, Silero and
filter as in the app). Each setting ran twice, the second round in reverse order:

| Threads | ASR p50 | mean | p95 | p50 vs default | WER |
|---|---|---|---|---|---|
| 0 (default = 4) | 1054 ms | 1190 ms | 1284 ms | – | 5.46 % |
| 4 | 1057 ms | 1200 ms | 1230 ms | +0.3 % | 5.46 % |
| 6 | 924 ms | 1073 ms | 1126 ms | −12.3 % | 5.46 % |
| 8 | 915 ms | 1087 ms | 1157 ms | −13.1 % | 5.46 % |

The recognised text was identical in all 400 segments. The gain is below the 15 % set before
measuring (about 0.13 s per sentence), so the default stays at 4. `--asr-threads N` is there to
try other values.

**TTS that is sometimes slow** (`eval/tts_bench.py`, `results/tts_edge_m6.csv`). 30 Edge TTS calls
were made the way the app makes them, in 5 sessions. Each session was a fresh process, with
sentences 5 s apart.
- The first call of a session is not consistently slower: it was slow in 2 of 5 sessions, and
  2 of 25 later calls were slow too.
- Every slow call (3.8–5.0 s instead of about 0.9 s) spent 3.1–4.1 s resolving the DNS name of
  the TTS host. The server always sent its first audio within 0.53 s.
- edge-tts opens a new WebSocket connection for every call, so there is no connection to open in
  advance; no warm-up was added.
- Slow TTS depends on the network at the time, not on the machine: in the real-app logs, 4 of 39
  TTS calls on the M6 (2026-12-04) took ≥ 3 s, against 0 of 130 on the M1 (2026-11-11 to 11-19).

A model that is not downloaded is fetched from Hugging Face on first use
(cached in `~/.cache/huggingface/hub`). Recently used models stay loaded in
memory so switching back is instant; at most `max_loaded_models` (default 2,
sized for 8 GB RAM) are kept, least recently used first out — the model a
running session uses is never released. The model can be changed only while no
session is running (`Orchestrator.list_models()` / `select_model(name)` for
front ends; loading happens in the background and is reported as `model` events).
In the window, pick the model from **Cài đặt → Model nhận dạng** (shows each model's
status; enabled only while stopped).

## Run

GUI (Vietnamese UI; every string lives in `gui_strings.py`):

```sh
uv run audio-translator
uv run audio-translator --translator nllb-600m
```

The second command opens the GUI with a different initial translator.

Press **Bắt đầu** (Start), speak Vietnamese, then press **Dừng** (Stop).

The window has a light and a dark theme (**Giao diện** in the settings). Pictures of every state are in
[docs/ui/](docs/ui/); `uv run python scripts/ui_screenshots.py` makes them again.

![Full window, light theme, yellow light](docs/ui/full-light-yellow.png)

**Full window**, from top to bottom:
- a 6 px light strip across the top, the colour of the round light (green, yellow, red; grey when not running);
- a red error banner: a Vietnamese headline plus a hint. The English original is in the tooltip; **Chi tiết** (Details) opens the technical log;
- a yellow banner when translation fell back to Google (it names the translator the session really uses);
- on the left, the **Kênh ngôn ngữ** (language channel) column: one button per ready pair ("Việt → Anh", "Anh → Việt", and Vietnamese to French, Chinese (simplified), Japanese and Korean), each with the voice it will use underneath ("Giọng cloud" / "Giọng máy tính"). **The channel can change while running:** the session stops (the translation playing is cut, nothing more of the old session comes out) and a new one starts with the new pair on the same devices; a second click during the switch is ignored. The column is locked while a session starts, stops or switches; the first switch to a pair whose model is not loaded shows "Đang tải model…" and a grey light; later switches reload nothing (two ASR models and the Argos packages stay in memory). The running text gets a divider "Đổi sang Việt → Pháp" (copy-all still writes "— Việt → Pháp —"). Under the channels: the mic and output in use, **Cài đặt** (Settings) and **Nhật ký kỹ thuật** (Technical log);
- the status row: the round light, its sentence (main reason) and a line under it ("Cũng: …" for the other reasons, or the state such as "Đã dừng"), **Bắt đầu / Dừng** and **Thu gọn** (Compact);
- the running text: per sentence the translation (large), the source (small, secondary colour) and the latency on the right, thin lines between sentences. The text column (translation, source, latency, divider) is at most 960 px wide and left-aligned, so lines stay readable on a very wide (full-screen) window ([docs/ui/wide-light.png](docs/ui/wide-light.png)), and the copy-all / clear buttons and the three figures line up with it (buttons on its right edge, figures sharing its width); narrower, it follows the window. It auto-scrolls unless you scrolled up, keeps the last 200 sentences, and has **Sao chép tất cả** (copy all) / **Xóa** (clear) in the top-right corner;
- three figures at the bottom: last sentence, median ("Trung vị"), sentences translated. They count the whole run from **Bắt đầu** (Start), every channel: a channel switch does not reset them, only **Bắt đầu** or **Xóa** (clear) does (the median's tooltip says "Tính từ lúc bấm Bắt đầu, gồm mọi kênh"). After **Dừng** (Stop) they stay on screen. The latency log still records each orchestrator session as before.

**Cài đặt** (Settings) slides in from the right; the button shows pressed while it is open. Close it with ×, **Esc** or the button again.

![Settings open, dark theme, running](docs/ui/settings-dark.png)

- Items: microphone; output (virtual mic) with a hint to pick BlackHole 2ch as the mic in Zoom or Meet; ASR model; translator and voice; noise suppression; **Giao diện** (appearance); the anti-stall box.
- **Bộ dịch** (translator) and **Giọng đọc** (voice) start at **"Theo kênh"** (per channel): each pair uses its own (English → Vietnamese and Vietnamese → French speak with the macOS voice, the others with Edge TTS). A line under them says what the selected channel uses, e.g. "Việt → Pháp: NLLB-600M, giọng máy tính". Picking a value makes it hold for every pair (like `--translator`, `--tts-engine`); picking "Theo kênh" again goes back to each pair's own. Voice: "Giọng máy tính (offline, nhanh)" = the built-in macOS voice, "Giọng cloud (tự nhiên hơn, cần mạng)" = Edge TTS.
- While running, every processing item is locked and the drawer says "Đang chạy: thay đổi áp dụng từ lần Bắt đầu sau." (changes apply from the next Start). The model list shows only the models that recognise the source language of the pair (PhoWhisper: Vietnamese only; `small.en`: English only), and the choice is remembered per source language. VAD, restore, ASR filter and the token cap are CLI-only.
- **Giao diện:** Theo hệ thống (follow macOS, the default), Sáng (light), Tối (dark). Never locked: it applies at once, also while running. "Theo hệ thống" follows macOS when its appearance changes while the app is open. The choice is saved (on macOS in `~/Library/Preferences/com.audio-translator.gui.plist`) and kept after a restart; the other settings are not saved and start from the command line each time.

**Nhật ký kỹ thuật** (Technical log) is a window of its own (not always on top), opened from the left column or from **Chi tiết** on the red banner.

**Thu gọn** (Compact) switches to a small always-on-top bar (about 420×52):

![Compact bar, light theme, green light](docs/ui/compact-light-green.png)

- a 4 px light strip, a light dot, a short status (the light's main reason without its numbers; when too long, the phrase before the comma, e.g. "Đang nghe"), the newest translation (elided; full text in the tooltip), and icon-only Start/Stop and **Mở rộng** (Expand) buttons whose Vietnamese names are in their tooltips and accessible names;
- it first opens at the top-right of the screen, away from the call controls, and reopens where you moved it;
- closing it returns to the full window; Cmd+Q still shuts down cleanly;
- on macOS it may not float above an app in native full-screen (e.g. Meet in full-screen Chrome). Keep the call in a normal window; see scenario (f) in `docs/manual_test.md`.

Keyboard: Tab goes through the channels and buttons with a visible focus ring, Space presses, Esc closes the settings (on macOS the app turns Tab on for every control, even when "Keyboard navigation" is off). Window size: 960×640 by default; the minimum, 760×560, is the smallest size at which the layout stays whole. Type: Be Vietnam Pro (OFL, in `src/audio_translator/assets/fonts/`), numbers in the system font with equal-width digits, Chinese, Japanese and Korean in each language's system font. Every text/background pair reaches 4.5:1 in both themes: `uv run python scripts/ui_contrast.py`.

CLI:

```sh
uv run audio-translator --cli [--source vi --target en] [--input "MacBook Pro"] [--output BlackHole] [--model medium] [--list-models]
uv run audio-translator --cli --list-pairs
```

`--source/--target` default to `vi`/`en`; a pair that is not ready is refused, and `--list-pairs` prints every pair with its status. Without `--model` the pair's model runs (vi→en: `phowhisper-small`).

Other flags (CLI and GUI launch):
- `--tts-voice NAME`: the Edge voice, of the form `xx-YY-…Neural` (e.g. `en-US-GuyNeural`); used for the pair whose target language it speaks, other pairs keep their own voice (defaults: `en-US-AriaNeural`, `vi-VN-HoaiMyNeural`, `fr-FR-YvetteNeural`, `zh-CN-XiaoxiaoNeural`, `ja-JP-NanamiNeural`, `ko-KR-SunHiNeural`).
- `--tts-engine {edge,macos}`: default: the pair's (en→vi and vi→fr `macos`, the others `edge`). `macos` = every sentence is read by the macOS voice of the target language, no request to Edge (with Argos the pair then runs fully offline); `--tts-voice/--tts-policy/--tts-call-timeout/--tts-sentence-timeout/--tts-fallback` do nothing then. A Mac without that voice warns once and Edge reads instead.
- `--tts-policy {off,retry,hedge}` and `--tts-call-timeout S` (`0` = no cap): default: the pair's (`hedge`, 5 s). What to do when the speech service is slow or sends no audio (at most two requests per sentence); the timeout caps **each request**, not the sentence as a whole. A sentence whose requests all fail (and that no backup voice reads) is dropped at once, in order, with the yellow light "Không tạo được giọng đọc". Measurements and the trade-offs: README.md (Vietnamese), "Độ tin cậy của giọng đọc".
- `--tts-sentence-timeout S` (`0` = none): default: the pair's (5.5 s). The limit of the **whole sentence**: when no running request has audio S seconds after the first one was sent, the backup voice reads at once. Ignored without a backup voice.
- `--tts-fallback {off,macos}`: default: the pair's (`macos`). `macos` = a sentence Edge cannot read is read by the built-in macOS voice of the target language (the `say` command, offline: Linh, Samantha, Thomas, Tingting, Kyoko or Yuna), at once after the first "no audio" answer or at the sentence's limit; the latency log and an INFO line say "backup voice". `off` = such a sentence is dropped. `--tts-engine edge --tts-policy off --tts-call-timeout 0 --tts-fallback off` is the old one-request speech.
- `--glossary [PATH]`: repeatable; a file whose first line is `# pair: en-vi` is used for that pair only, a file without it for the pair the app starts with. Column 3 `alias` marks another spelling of a term (matched and translated, never a Whisper hint); the en→vi table ships `Tran Chung Nghia` as an alias of `Tran Trung Nghia`. An English-source glossary also matches the possessive inside a term ("Hanoi's University of Science and Technology"); after the last word nothing changes ("HUST's" matches "HUST"). It also matches an abbreviation of the table (one word, 3+ letters, 2+ capitals: HUST, SoICT) written with dots, "S.O.I.C.T." or "H.U.S.T". The final dot stays in the sentence; two-letter forms ("U.S.", "a.m.") are never read as a term.
- `--asr-hints {off,hotwords,prompt,verify,verify_all}`: default: the pair's (en→vi `verify` since 2026-12-09, vi→en `off`). English sources only.
  - `verify`: pass 1 runs with no hint. A segment whose text is near a glossary name is recognised again with only that name as a hint, and the second text is kept only when it passes a check. There is no second pass while the ASR queue is backed up.
  - `verify_all`: the same, with every name in the hint (to try).
  - `hotwords` / `prompt` (to try; they did not pass): the glossary's English terms go to Whisper from the first pass, as a list through faster-whisper's `hotwords` or as one sentence through `initial_prompt`. Every decoding attempt keeps the usual 224-token limit.
  - See "Proper names in English ASR" below.

**Language pairs** (`languages.py`, `plan-lang-pairs.md`): `LANGUAGES` has one row per language
(backend codes, Whisper language, ASR model and fallback, voice, script, restore on/off, the
ghost-sentence and junk-token lists), `PAIRS` one entry per pair (ready or not, glossary file,
voice override), `ARGOS_PACKAGES` the Argos package of each direction (the vi→en package keeps
its URL, version 1.9 and cache directory). `pair_profile(source, target)` returns everything the
pair decides and is read once per session start; offline MT goes direct when a package exists for
the direction, else through English with two packages (`PivotTranslator`), else Google with a
warning. Precedence: the user's choice (CLI flag or GUI control) > the pair > the default; the
pair never overrides a user choice. PhoWhisper only knows Vietnamese: a model the user chose that
cannot recognise the source is an error; a default or leftover one is replaced by the pair's model
with a warning naming both. Sources written without spaces between words (Chinese, Japanese,
Korean) are not supported yet. Both vi→en and en→vi are ready (en→vi since stop 2 of
`plan-pair-en-vi.md` was approved on 2026-12-06): `small.en`, no restore, its own ghost list
`hallucinations_en.txt` and glossary `glossary_en_vi.tsv`, direct Argos en→vi 1.9. NLLB-600M is
4.6 BLEU better on ASR text and about 0.45 s slower per sentence: `--translator nllb-600m`.

**Speech per pair** (in `languages.PAIRS`; the user's choice comes first):

| Pair | Default | The other voice |
|---|---|---|
| en→vi | **Linh** (macOS, offline; 0.49 s p50, none lost) | cloud: HoaiMy with hedge 2.5 s + 5 s cap + Linh as backup |
| vi→en | **Aria** (Edge) with hedge 2.5 s + 5 s cap + Samantha as backup | computer: Samantha (macOS, offline) |
| vi→fr | **Thomas** (macOS, offline) | cloud: Yvette, with Thomas as backup |
| vi→zh | **Xiaoxiao** (Edge), with Tingting as backup | computer: Tingting |
| vi→ja | **Nanami** (Edge), with Kyoko as backup | computer: Kyoko |
| vi→ko | **SunHi** (Edge), with Yuna as backup | computer: Yuna |

With a backup voice, the first "no audio" answer from Edge hands the sentence to the backup at once
(a second request saved none of HoaiMy's failures); a slow request still gets the hedge at 2.5 s.
Measured again with HoaiMy: 0 lost, 29/30 read by Linh, 3.5 s p50 (6.0 s before the change).

**Limit per sentence** (`--tts-sentence-timeout`, 5.5 s in every pair): when no running request has audio 5.5 s after the first one was sent, the backup voice reads at once. Chosen from 750 sentences Edge had never read: first audio p50 1.1 s, p95 2.3 s, p99 3.3 s, no healthy request cut; one sentence whose first request stalled now goes to the macOS voice (`results/tts_first_audio_m6.csv`). Wait with a simulated hanging Edge, before → after (`results/tts_hang_m6.csv`): no answer 8.2 → 6.2 s, a stall in mid-sentence 10.9 → 5.9 s, a hanging DNS lookup 8.2 → 6.2 s.

Network lost mid-call: vi→en reads the sentences Edge cannot with Samantha; en→vi with Linh needs
no network for speech. A Mac without Linh: warned once, en→vi reads with HoaiMy (hedge + cap, no
backup); without Samantha: warned once, vi→en runs Aria without a backup. Each session logs one
`Speech: …` INFO line. Why: on 2026-12-06 Edge's HoaiMy lost 81.8 % of new sentences (45/55). Numbers:
README.md, "Cặp Anh → Việt", "Giọng đọc mặc định của từng cặp" and "Độ tin cậy của giọng đọc".

**Vietnamese → French, Chinese, Japanese, Korean** (`plan-pairs-vi-x.md`, stop 2 approved 2026-12-10).
The Vietnamese side is the one of vi→en; only translation and speech differ. chrF / BLEU on the same 100
FLEURS sentences, from the text the app recognised (WER 15.1 %); BLEU counts words for French, sacrebleu's
`zh` units for Chinese and characters for Japanese and Korean, so it does not compare across languages:

| Pair | Argos through English | NLLB-600M | M2M100-418M | Default |
|---|---|---|---|---|
| vi→fr | 43.31 / 14.41 | **45.00 / 16.50** | 43.51 / 14.83 | NLLB-600M |
| vi→zh | 15.45 / 16.60 | 15.52 / 17.17 | **15.69 / 16.77** | M2M100 (equal scores; Argos invents text in 2 % of recordings) |
| vi→ja | 18.19 / 18.77 | 17.60 / 19.39 | **20.37 / 22.67** | M2M100 |
| vi→ko | 15.40 / 16.76 | 19.40 / 22.32 | **20.05 / 21.69** | M2M100 |

- Processing latency (p50) against vi→en in the same bench: fr 1.04, zh 1.07, ja 1.08, ko 1.10 (limit 1.2).
  vi→fr with the Edge voice is 1.25, so the macOS voice Thomas is its default.
- 0 of 1358 segments lost; 0 placeholders leaked, 60/60 glossary sentences keep their names.
- **Limitations.** Chinese output sometimes contains traditional characters (5 % of recordings: M2M100 has one
  code for both scripts); this affects the text on screen, not the voice. Recognition errors carry over. Years
  read out in words ("một ngàn, chín trăm, bốn mươi") are mistranslated. Around a name, Korean particles and
  French articles are often wrong. Schools without a verified name in the target language keep their official
  English name. No native speaker has judged the translations yet.
- **Licence:** NLLB is CC-BY-NC-4.0, non-commercial use only. `--translator m2m100-418m` (MIT) is the
  alternative for French.

**Proper names in English ASR** (`plan-en-asr-hotwords.md`). `small.en` writes the Vietnamese names of the glossary by sound ("Chanchung Nia", "host" for HUST, "SOICD"), so the glossary cannot replace them. On 44 recordings of the author's voice (22 sentences × 2, 36 name occurrences; kept outside the repo, totals in `results/asr_names_en.csv`), it finds 16/36 without a hint.
- **Possessive matching (kept).** The English glossary now also matches "Hanoi's University of Science and Technology", the way Whisper often writes it. Names found: 12 → 16 clean, 7 → 10 with DEMAND 10 dB; 0 new false names; 0 FLEURS segments changed. The en→vi glossary bench (Argos, `zqx`) is unchanged: 100 % terms, 23/23 placeholders kept, 0 leaks, FLEURS BLEU 32.96, all 24 sample translations identical.
- **Direct name hints (`--asr-hints hotwords` / `prompt`, to try only): neither mode passes.** Names found rise to 28 (`hotwords`) and 30 (`prompt`) of 36 clean, and 27 and 29 at 10 dB. But both fail the other criteria:
  - FLEURS WER (normalised) gets worse: clean 6.43 → 7.19 / 7.06, DEMAND 10 dB 8.46 → 9.86 / 9.28 (allowed: +0.2).
  - Names are inserted into real FLEURS sentences: clean / 10 / 5 dB, `hotwords` 4 / 6 / 4, `prompt` 2 / 2 / 0 (allowed: 0).
  - The worst ASR time on noise-only segments gets longer: DEMAND 5 dB 2.2 s → 5.9 / 8.4 s.
  - `hotwords` also writes the hint list on noise (10 / 11 ghosts at DEMAND 10 / 5 dB) and is ruled out.
  - `prompt` writes it on noise only when the ghost filter is off (5 at DEMAND 5 dB), but it inserts names into real speech at every noise level ("Hanoi University, located in Flagstaff, Arizona.").
  - The cap does not change anything: capped and uncapped transcripts are identical on 44/44 recordings, and on 299/300 FLEURS sentences for `prompt`.
  - "Trung" always comes out as "Chung", and the trap "train schedule" becomes "Tran schedule" with either hint.
  - No "Ha Noi" entry: Whisper never wrote it as two words.
- **Verified two-pass hint (`--asr-hints verify`, the en→vi default since 2026-12-09).**
  - **How it works.** Pass 1 runs with no hint. When pass 1 has a phrase that sounds like a glossary term the glossary did not find, that segment is recognised again with a `prompt` hint of the near terms only. Pass 2 is kept only when:
    - it holds the term;
    - it keeps every term pass 1 already had (since 2026-12-10, reason `term_lost`);
    - the rest of the sentence is nearly unchanged;
    - any other new term replaces a similar-sounding phrase of pass 1.
  - **Reasons in `asr_verify_reason`.** A rejection gives, in the order checked: `empty`, `term_missing`, `term_lost`, `other_term`, `rest_changed`. A skip gives `busy`.
  - **When pass 2 is skipped.** It never runs while the ASR queue is backed up, i.e. while the indicator is yellow or red for backlog: a segment waits, or pass 1 took over 3 s. The segment keeps pass 1's text.
  - **Latency log.** It records which segments ran pass 2, kept or rejected, and why.
  - **Design recordings** (the 44 above, used to choose the rule, so a code check only):
    - names found: 16 → 27 clean and 10 → 25 at DEMAND 10 dB, with 0 false names;
    - every rejection was the trap "Who will host the meeting tomorrow?".
  - **FLEURS** (DEMAND clean / 10 / 5 dB, MUSAN 10 / 5 dB): pass 2 never ran.
    - The transcripts match `off`, except one segment where Whisper's sampling fallback differed between runs.
    - Finding near phrases costs 4 ms per segment at the median, under 1 % of the ASR time.
  - **Alias.** The glossary now takes alternative spellings (flag `alias`). "Tran Chung Nghia" → "Trần Trung Nghĩa" is in the shipped table, because Whisper writes "Trung" as "Chung". It matched nothing in FLEURS (references and about 9,500 transcripts) and nothing in the trap clips. The en→vi glossary bench is unchanged.
  - **Fresh recordings** (24 clips recorded after the rule was fixed, `results/asr_names_en_verify.csv`): every criterion passes.
    - Names found: 5 → 13 of 18 clean (+44 points) and 5 → 9 at 10 dB (+22).
    - 0 false names.
    - 6 of 8 trap clips run pass 2, and all are rejected.
    - Each triggered sentence takes about 1 s longer.
    - `verify_all` also passes: 12 / 10 of 18, the same total over both sets. `verify` is the default because it writes "Tran Trung Nghia" itself, has the shorter hint and gives Whisper fewer other names to insert.
  - **The default.** `verify` is the en→vi default since 2026-12-09.
    - vi→en never runs pass 2. Its golden comparison with main is identical; the latency log only gains `asr_hint` = `off` and five empty `asr_verify*` columns.
    - The alias stays in the shipped table as the fallback when pass 2 does not run or is rejected.
  - **Live test** (2026-12-09, the author's voice and microphone; 15 en→vi segments, 11 name mentions, 6 trap segments).
    - Pass 2 ran 6 times: 3 kept, all right ("SOICD" → SoICT, two "Tran Hai Anh"); 3 rejected, all traps. It was never skipped.
    - No name was inserted into a trap.
    - Names found: 3/11 after pass 1, 5/11 after pass 2, 6/11 with the dotted-abbreviation matching.
    - One kept pass 2 turned "SOICT" into "S.O.I.C.T.". The glossary then lost SoICT, which the dotted matching and the `term_lost` rule now prevent.
    - Re-judged on the stored texts, `term_lost` changes nothing in either recording set. In the live test, with the matching of that day, it rejects that one segment.
    - Pass 2 takes 925 ms at the median. The e2e median is 3.0 s on triggered sentences vs 2.0 s on the others.
  - **Limits.**
    - About 1 s more on each triggered sentence, including ordinary ones that sound like a name ("the train in", "a national university").
    - No name fix while the queue is backed up.
    - A name is fixed only when pass 1 is close enough, a limit of `small.en` with Vietnamese speakers; the rule is not loosened. In the author's live test, 5 of 11 name mentions did not trigger: "Janshun Gia", "a post", "Chantai Aang", "Shanghai Ain", "Chennai AIM".
    - The rest-unchanged rule is strict: at 10 dB it rejected 3 of the 7 name clips that ran pass 2.
- **ASR filter on Vietnamese speakers' English (a limit, measured only).** Over the author's 68 recordings, the filter empties 2 clean and 2 at 10 dB. Those sentences are not translated, and `verify` has nothing to fix. Every drop is avg_logprob < −1, always a sentence with "Tran Hai Anh".
- **The two-pass estimate made before building it** (`eval/two_pass_sim.py`, `results/asr_names_two_pass_sim.csv`), from these transcripts:
  - How it works: pass 2 (with the hint) runs only when pass 1 holds a phrase whose sound key or spelling is close to a term. Pass 2 is kept only if it holds that term and the rest is ≥ 0.80 alike.
  - Results: names 16 → 25 clean and 10 → 22 at 10 dB, with 0 false names (the two false names of `prompt` never trigger). Traps are triggered 2 + 2 times and never accepted. FLEURS has 0 triggers. Each triggered segment costs about 1.0 s more.
  - Caveat: the sound key was designed on these recordings, so the gains are optimistic.

Numbers and the full criteria table: README.md, "Tên riêng khi nhận dạng tiếng Anh".

Ctrl+C stops the session (press twice to abort while the model is loading).

## Translation backend

Translation runs **offline** by default. Between Vietnamese and English it uses the Argos Translate
model, executed directly by CTranslate2 + SentencePiece (the `argostranslate`
library is not used). The model package (~66 MB) is downloaded once, at the first
session start ("Downloading translation model (~66 MB)…"), and cached in
`~/.cache/audio-translator/argos` (`Settings.translation_cache_dir`). After that
no translation request leaves the machine.

Google Translate is the fallback: if the model cannot be downloaded or loaded
the session starts with Google and a warning (offline is retried on the next
start), and if offline translation fails for one segment that segment alone is
sent to Google. To use Google only:

```sh
uv run audio-translator --cli --translator google
```

## Use it in a chat app

- **In the app:** microphone = your real mic (Mac or headset), **not BlackHole**; output = **BlackHole 2ch**.
- **In macOS** (System Settings → Sound → Input): keep the real mic. Do not make BlackHole the system's default input. With no mic chosen the app listens to the default input, so it would then pick up its own translated speech.
- **Google Meet** (Chrome): ⋮ → Settings → Audio:
  - **Microphone = BlackHole 2ch**;
  - **Speakers = headphones**;
  - turn noise cancellation off if offered, since it can cut the English voice;
  - Chrome needs microphone permission.
- **Zoom:** Settings → Audio:
  - **Microphone = BlackHole 2ch**;
  - **Speaker = headphones**;
  - untick "Automatically adjust microphone volume";
  - set "Suppress background noise" to its lowest level.
- **Wear headphones:** with loudspeakers, the real mic picks up the other side, and a sentence can be translated twice.
- Translated speech is written only to BlackHole; it is never played on your own speakers, so you cannot hear it yourself. To check it, join the same call from a phone (scenario (b) in `docs/manual_test.md`).

Demo checklist (preparation, a 7-minute script covering the six language pairs, troubleshooting, in Vietnamese): `docs/demo_checklist.md`.

macOS asks for microphone permission for the app that runs the command (Terminal, iTerm, VS Code) the first time. If it was denied, turn it back on in **System Settings → Privacy & Security → Microphone**. Press Start once before a real call: the first Start downloads the translation model (about 66 MB, network needed).

## Real-app latency

Measured with `--latency-log` and summarised with `eval/latency_report.py`; `phowhisper-small` and
the default configuration; logs kept outside the repo because they hold the spoken text. Every
segment was played (none dropped). Milliseconds, p50 / p95:

| Machine, mode | logs · sessions · segments | ASR | TTS | playout wait | **processing** | **continuous speech** (end-to-end) |
|---|---|---|---|---|---|---|
| M1 8 GB, CLI | 4 · 4 · 31 | 1353 / 2204 | 1035 / 1603 | 9 / 18 | 3167 / 4912 | 3285 / 4925 |
| M1 8 GB, GUI, no call | 5 · 6 · 21 | 1125 / 2540 | 1134 / 1774 | 9 / 21 | 3006 / 4986 | 3027 / 4997 |
| M1 8 GB, through Meet | 7 · 8 · 55 | 1268 / 2265 | 1022 / 1936 | 10 / 1847 | 2948 / 4799 | 3039 / 5748 |
| **M1 8 GB, all** | **16 · 18 · 107** | 1273 / 2321 | 1026 / 1765 | 9 / 1513 | **3036 / 5010** | **3142 / 5391** |
| M6 24 GB, no call | 3 · 3 · 15 | 1039 / 1355 | 1208 / 5021 | 6 / 149 | 3015 / 6919 | 3030 / 6932 |
| M6 24 GB, through Meet | 1 · 1 · 16 | 1034 / 1381 | 1183 / 2377 | 324 / 3150 | 2932 / 4420 | 3711 / 6103 |
| **M6 24 GB, all** | **4 · 4 · 31** | 1039 / 1356 | 1203 / 4533 | 7 / 2332 | **2935 / 6427** | **3291 / 6717** |

- **Processing latency** = end-to-end − playout wait: end of speech → translated audio ready. It
  includes the 0.6 s of silence that tells the utterance has ended.
- **Continuous-speech latency** = end-to-end: end of speech → English starts playing.
  - Translations play one after another, in sentence order, so a sentence waits for the previous
    one to finish. That wait is most of the "playout wait" column.
  - The rest is waiting for an earlier sentence that is not translated yet (at most 5 s), plus at
    most one output block (usually 5–20 ms).
  - In the no-call runs the speaker said one sentence and waited, so there was almost no playout
    wait. Through Meet the speech was more continuous: playout wait p95 1.8 s (M1) and 3.2 s (M6).
- **Slowest stage:** ASR on the M1. TTS on the M6: Edge TTS is a cloud service, so the faster
  machine does not speed it up, while ASR is about 20 % faster.
- **Slow TTS depends on the network at the time.** On the M6 (2026-12-04) 4 of 39 TTS calls took
  ≥ 3 s, all spent resolving the DNS name of the TTS host; that is why the M6's p95 is higher than
  the M1's. On the M1 (2026-11-11 to 11-19) none of 130 calls did.
- The M1 logs span a few app versions (pre-roll 300 ms before 2026-11-16, glossary from
  2026-11-15). 16 logs close to the default configuration are counted; 5 others are left out
  (token-cap trials, unknown run mode, or empty).
- Per-stage tables, the log files of each row and the commands: `docs/report_numbers.md`
  (Vietnamese), section 4.

## Tests

```sh
uv run --group eval pytest -q
```

Tests use fake audio streams, ASR, translator and TTS — no devices or network needed. Keep `--group eval`: without it the two MT-bench test files are skipped silently. Current count (2026-12-18, branch `feat/packaging`): 948 passed when `phowhisper-small` is converted, `small.en` is downloaded and the VIVOS data is in `~/data/vivos`; on a fresh clone without them two tests are skipped: 946 passed, 2 skipped. GUI tests run offscreen: `QT_QPA_PLATFORM=offscreen uv run --group eval pytest -q`. No test runs the real `say` command (`tests/conftest.py` fakes it, with Linh and Samantha).
