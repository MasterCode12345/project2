# Audio Translator: dịch giọng nói Việt ⇄ Anh, Việt → Pháp / Trung / Nhật / Hàn qua micro ảo

> **EN summary:** A desktop app (macOS) that listens to Vietnamese speech from the microphone, recognizes it (PhoWhisper via faster-whisper, Silero VAD, hallucination filter), restores casing/punctuation (vibert-capu), translates it to English (Argos, offline), synthesizes English speech (Edge TTS) and plays it into a **virtual microphone (BlackHole)**, so the other side of a Zoom / Google Meet / Discord call hears English. Other pairs: English → Vietnamese, and Vietnamese → French, Chinese (simplified), Japanese, Korean. English install guide: [README.en.md](README.en.md).

Đồ án **GR2 (Project 2)**, đề tài 1 **"Công cụ Dịch Audio"**, thuộc định hướng *Ứng dụng đa phương tiện và AI/ML trong hệ thống Edge–Cloud*, Trường CNTT & TT, Đại học Bách khoa Hà Nội (SOICT – HUST).

**Kịch bản:** người dùng nói tiếng Việt vào micro. Ứng dụng dịch sang tiếng Anh rồi phát giọng đọc tiếng Anh vào micro ảo. Trong ứng dụng chat, người dùng chọn micro ảo đó làm micro, nên người bên kia nghe được tiếng Anh.

Từ 06/12/2026 có thêm chiều ngược lại: người dùng nói **tiếng Anh**, người bên kia nghe **tiếng Việt** (mục [Cặp Anh → Việt](#cặp-anh--việt)). Đổi chiều bằng cột Kênh ngôn ngữ, kể cả khi đang chạy.

Từ 11/12/2026 người nói tiếng Việt chọn thêm được người nghe **tiếng Pháp, tiếng Trung (giản thể), tiếng Nhật, tiếng Hàn** (mục [Cặp Việt → Pháp, Trung, Nhật, Hàn](#cặp-việt--pháp-trung-nhật-hàn)). Bốn cặp này chỉ có một chiều.

---

## 1. Luồng hoạt động

Cấu hình mặc định hiện nay (`src/audio_translator/config.py`):

```
🎤 Micro máy tính
   │ khung 30 ms, 16 kHz mono
   ▼
[M2] Thu âm ──▶ (M3a lọc nhiễu, mặc định tắt)
                  ▼
[M3] Silero VAD + cắt câu (600 ms im lặng = hết câu, tối đa 15 s)        mốc speech_end, segmented
                  ▼
[M4] ASR – PhoWhisper-small (faster-whisper, CPU int8)                   mốc asr_start / asr_end
     + bộ lọc câu ma: no_speech_prob / avg_logprob / compression_ratio,
       danh sách đen, viết vòng lặp lặp từ một lần, bỏ token rác "unk"/"ofc" đứng riêng
     (chưa convert PhoWhisper → cảnh báo và dùng tạm Whisper small)
                  ▼
[M4b] Khôi phục chữ hoa + dấu câu – vibert-capu (nếu đã convert)          mốc restored
                  ▼
[M5] Dịch – Argos vi→en offline (câu lỗi → Google); bộ dịch theo cặp      mốc mt_start / mt_end
                  ▼
[M6] TTS – Edge TTS hoặc giọng macOS, theo cặp                            mốc tts_start / tts_end
                  ▼
[M7] Sắp thứ tự theo segment_id + đổi sang 48 kHz stereo
                  ▼
[M8] Phát vào BlackHole 2ch                                               mốc first_audio_out
                  ▼
Zoom / Meet / Discord chọn "BlackHole 2ch" làm micro ──▶ 🎧 người nghe

[M1] Giao diện PySide6 / CLI + bộ điều phối: Start/Stop, phiên, luồng, hàng đợi, sự kiện,
     ghi độ trễ từng đoạn ra CSV khi có --latency-log,
     đèn báo cho người nói 🟢🟡🔴 (độ dài câu, mức dồn hàng, câu vừa rồi có rõ không)
```

- **Độ trễ đầu cuối** = `first_audio_out − speech_end`, tính từ lúc kết thúc câu nói đến lúc âm thanh đầu tiên vào micro ảo. Con số này gồm cả 600 ms chờ im lặng để biết câu đã kết thúc.
- Mỗi khâu chạy trên **một luồng riêng**, nối với nhau bằng **hàng đợi có giới hạn**, nên các câu được xử lý song song theo kiểu dây chuyền.
- Mỗi câu mang theo `session_id`, `segment_id` và mốc thời gian của từng bước. `--latency-log PATH` ghi các mốc đó ra CSV, mỗi đoạn một dòng (mục 4, "Đo độ trễ trong app thật").

## 2. Kiến trúc 8 module

| Module | File | Cách làm |
|---|---|---|
| M1 Giao diện / điều phối | `gui.py`, `cli.py`, `orchestrator.py`, `latency_log.py`, `health.py` | Start/Stop; chọn micro, đầu ra và model; mỗi lần Start là một phiên mới. Giao diện chỉ giao tiếp với orchestrator qua sự kiện. Log độ trễ (tùy chọn) được ghi từ luồng worker, không bao giờ từ callback âm thanh. Đèn báo (sự kiện `HEALTH`) được tính trên luồng monitor, tối đa 10 lần/giây, chỉ quan sát |
| M2 Thu âm | `capture.py` | sounddevice (PortAudio). Callback chỉ chép khung âm thanh, gắn mốc thời gian rồi đẩy vào hàng đợi |
| M3a Lọc nhiễu (tắt) | `denoise.py` | log-MMSE + observation adding + cổng SNR; chưa bật vì bench chưa thấy lợi (mục 4) |
| M3 VAD / phân đoạn | `segmenter.py` | **Silero VAD** v6 (ONNX có sẵn trong faster-whisper, chạy streaming), hoặc webrtcvad (`--vad webrtc`). Bắt đầu câu khi ≥ 5 trong 10 khung gần nhất (300 ms) có tiếng, rồi lấy lùi lại **600 ms** âm thanh trước đó (pre-roll) để không mất chữ đầu; chốt câu sau 600 ms im lặng, cắt câu dài quá 15 s |
| M4 ASR | `asr.py`, `model_manager.py` | faster-whisper chạy CPU int8, ngôn ngữ `vi`. Mặc định **`phowhisper-small`** (convert một lần, dự phòng `small`). Có 8 model trong danh mục, tải ở luồng nền, giữ tối đa 2 model trong RAM. Bộ lọc câu ma theo từng segment Whisper (`--asr-filter`, bật) |
| M4b Khôi phục | `restore.py` | vibert-capu (viBERT gắn nhãn kiểu GECToR), encoder CTranslate2 int8 + lớp nhãn numpy; `--restore auto` dùng nếu đã convert |
| M5 Dịch | `translate.py`, `languages.py` | Model Argos vi→en (~66 MB) chạy trực tiếp bằng CTranslate2 + SentencePiece; dự phòng bằng Google Translate theo từng câu. NLLB-600M là mặc định của Việt → Pháp, M2M100 của Việt → Trung / Nhật / Hàn (`--translator` để đổi) |
| M6 TTS | `tts.py` | edge-tts (giọng theo cặp, ví dụ `en-US-AriaNeural`), giải mã MP3 thành PCM; hoặc giọng có sẵn của macOS (`say`), làm engine hay làm dự phòng |
| M7 Chuẩn hóa / lập lịch phát | `playout.py` | Đổi tần số bằng soxr; sắp câu theo `segment_id`; câu thiếu chờ tối đa 5 s; quá tải thì bỏ câu cũ nhất |
| M8 Kết nối audio ảo | `virtual_out.py`, `devices.py` | Phát vào BlackHole 2ch; watchdog 2 s phát hiện mất thiết bị |

Phần dùng chung: `config.py` (toàn bộ tham số), `models.py` (định dạng dữ liệu và sự kiện).

## 3. Công nghệ, giấy phép và chi phí

| Khâu | Công cụ | Giấy phép | Chạy ở đâu | Chi phí |
|---|---|---|---|---|
| ASR | faster-whisper + CTranslate2 | MIT | Trên máy, CPU | Miễn phí |
| ASR (model mặc định) | [PhoWhisper-small](https://huggingface.co/vinai/PhoWhisper-small) (VinAI), convert sang CTranslate2 | BSD-3-Clause (model card) | Trên máy | Miễn phí |
| ASR (dự phòng, tùy chọn) | Whisper `small` … `large-v3` (OpenAI, bản Systran) | MIT | Trên máy | Miễn phí |
| VAD | Silero VAD v6, file ONNX đi kèm faster-whisper, chạy bằng onnxruntime | MIT | Trên máy | Miễn phí |
| VAD (tùy chọn) | webrtcvad | MIT | Trên máy | Miễn phí |
| Khôi phục chữ hoa, dấu câu | [dragonSwing/vibert-capu](https://huggingface.co/dragonSwing/vibert-capu) | CC-BY-SA-4.0 (`SOURCE.json`) | Trên máy | Miễn phí |
| Dịch (mặc định của Việt ⇄ Anh) | Argos Translate vi→en 1.9, en→vi 1.9, dẫn xuất từ OPUS-MT | CC-BY-4.0 (README của gói) | Trên máy, offline | Miễn phí |
| Dịch (mặc định của Việt → Pháp; tùy chọn ở cặp khác) | NLLB-200-distilled-600M | **CC-BY-NC-4.0: chỉ dùng phi thương mại** | Trên máy | Miễn phí |
| Dịch (mặc định của Việt → Trung, Nhật, Hàn; tùy chọn ở cặp khác) | M2M100-418M | MIT | Trên máy | Miễn phí |
| Dịch dự phòng | Google Translate qua `deep-translator` (không chính thức) | MIT (thư viện) | Cloud | Miễn phí, bị giới hạn số lần gọi |
| TTS | Edge TTS qua `edge-tts` (không chính thức) | LGPLv3 (thư viện) | Cloud | Miễn phí, cần internet |
| Micro ảo | BlackHole 2ch | GPL-3.0 | macOS | Miễn phí |

Python 3.12 · PySide6 (LGPL) · sounddevice · Silero / webrtcvad · soxr · miniaudio · CTranslate2 · onnxruntime · uv. Không có torch trong app: torch chỉ được cài tạm khi convert model.

## 4. Cài đặt và chạy (macOS)

Các bước dưới đây đã được làm lại từ đầu trên một bản clone mới, với cache model trống (19/11/2026). Mỗi dòng lệnh dán riêng được vào zsh: **không có chú thích `#` trong khối lệnh**, vì zsh mặc định coi `#` là tham số, không phải chú thích.

**Cần có:**
- macOS (Apple Silicon hoặc Intel) và [Homebrew](https://brew.sh).
- Mạng: để tải model một lần, và **mỗi lần chạy** cho giọng đọc Edge TTS.
- Ổ trống: `.venv` khoảng 1,4 GB, model đã convert và model dịch khoảng 0,65 GB. Trong lúc convert còn cần thêm khoảng 1,3 GB cho bản gốc tải về; bản này nằm lại trong `~/.cache/huggingface`, và app không cần đến nó nữa sau khi convert xong.

**1. Cài uv và BlackHole:**
```sh
brew install uv blackhole-2ch
```
- BlackHole là driver âm thanh, nên trình cài sẽ hỏi mật khẩu máy. Cài xong nên khởi động lại máy (hoặc đăng xuất rồi đăng nhập lại) để macOS nhận thiết bị **BlackHole 2ch**.
- Python 3.12 không cần cài riêng: `uv` tự tải về ở bước 2 nếu máy chưa có.

**2. Lấy mã nguồn và cài thư viện:**
```sh
git clone https://github.com/MasterCode12345/project2.git
cd project2
uv sync
```

**3. Kiểm tra thiết bị âm thanh và model:**
```sh
uv run audio-translator --cli --list-devices
uv run audio-translator --cli --list-models
```
- `--list-devices` phải có dòng **BlackHole 2ch** ở cả phần Input lẫn Output. Nếu chưa có thì khởi động lại máy.
- Tên thiết bị theo ngôn ngữ của macOS, ví dụ "Micrô MacBook Pro" trên macOS tiếng Việt, "MacBook Pro Microphone" trên macOS tiếng Anh. `--input` và `--output` nhận **một phần tên** và không phân biệt hoa thường, ví dụ `--input "MacBook Pro"`.
- Trên máy mới, `--list-models` ghi `not-downloaded` cho mọi model, kèm lệnh convert cho `phowhisper-small`.

**4. Convert model một lần** (torch và transformers chỉ được cài tạm cho các lệnh này):

ASR mặc định (PhoWhisper-small). Lệnh tải 971 MB từ Hugging Face, ghi 464 MB; đo được khoảng 1 phút 15 giây:
```sh
uv run --with transformers --with torch python scripts/convert_phowhisper.py small
```

Khôi phục chữ hoa và dấu câu (vibert-capu). Lệnh tải 462 MB, ghi 113 MB, rồi tự kiểm tra lại với PyTorch; đo được khoảng 1 phút:
```sh
uv run --with "transformers<5" --with torch python scripts/convert_capu_model.py vibert-capu
```

Bộ dịch cho Việt → Pháp (NLLB-600M) và Việt → Trung, Nhật, Hàn (M2M100). **Chỉ cần nếu dùng các cặp này.** Lệnh tải khoảng 2,5 GB và 1,9 GB, ghi 604 MB và 473 MB; chỉ cần một trong hai thì bỏ tên kia đi:
```sh
uv run --with transformers --with torch --with sentencepiece --with accelerate python scripts/convert_mt_model.py nllb-600m m2m100-418m
```

- Chạy lại `uv run audio-translator --cli --list-models`: `phowhisper-small` phải chuyển sang `downloaded`.
- Chưa convert NLLB hay M2M100 thì bốn cặp đó vẫn chạy: app báo kèm lệnh convert, rồi dịch bằng Argos qua tiếng Anh (tự tải 65–121 MB mỗi ngôn ngữ ở lần đầu), kém hơn, rõ nhất ở tiếng Hàn.
- Chưa convert PhoWhisper thì app vẫn chạy: nó báo rõ (dòng đỏ trên giao diện, WARNING trong CLI) kèm lệnh convert, rồi dùng tạm Whisper `small` (tự tải khoảng 485 MB ở lần đầu).
- Chưa convert vibert-capu thì app dịch nguyên chữ ASR như trước, không báo gì, vì `--restore auto`.

**5. Chạy test** (không cần micro, BlackHole hay mạng):
```sh
uv run --group eval pytest -q
```
- Phải có `--group eval`: thiếu nó thì 2 file test của bench dịch bị bỏ qua mà không báo lỗi.
- Kết quả hiện tại (21/12/2026, nhánh `fix/device-reconnect`): **968 passed** khi đã convert `phowhisper-small`, đã tải `small.en` và có dữ liệu VIVOS ở `~/data/vivos`. Trên bản clone mới chưa có các thứ đó thì hai test bị bỏ qua: **966 passed, 2 skipped**.
- Test không bao giờ gọi lệnh `say` thật hay Edge thật: `tests/conftest.py` thay `say` bằng bản giả có sẵn hai giọng Linh và Samantha.

**6. Mở app:**
```sh
uv run audio-translator
```
- Bấm **Bắt đầu**. Đầu ra mặc định là **BlackHole 2ch**, model mặc định là `phowhisper-small`.
- Muốn đổi micro, đầu ra, model, bộ dịch, lọc nhiễu, giọng đọc hay chống kẹt thì mở ngăn **Cài đặt**.
- Có thể mở sẵn với bộ dịch khác: `uv run audio-translator --translator nllb-600m`.
- **Lần Bắt đầu đầu tiên** tải model dịch Argos (khoảng 66 MB, cần mạng), có dòng "Downloading translation model (~66 MB)…". Nên bấm Bắt đầu một lần trước buổi dùng thật.
- **Quyền micro:** lần đầu, macOS hỏi quyền micro cho ứng dụng đang chạy lệnh (Terminal, iTerm hoặc VS Code). Nếu lỡ bấm từ chối thì vào **Cài đặt hệ thống → Quyền riêng tư & Bảo mật → Micrô** và bật lại cho ứng dụng đó.

**7. Dùng trong cuộc gọi (Zoom / Meet):**
- **Trong app:** Micro là micro thật (của Mac hoặc của tai nghe), **không phải BlackHole**; Đầu ra là **BlackHole 2ch**.
- **Trong macOS** (Cài đặt hệ thống → Âm thanh → Đầu vào): giữ micro thật. Không đặt BlackHole làm micro mặc định của hệ thống. Nếu không chọn micro, app nghe micro mặc định, nên khi đó nó sẽ thu lại chính giọng dịch của mình.
- **Google Meet** (Chrome): ⋮ → Cài đặt → Âm thanh:
  - **Micrô = BlackHole 2ch**;
  - **Loa = tai nghe**;
  - tắt lọc tạp âm nếu có, vì nó có thể cắt mất giọng đọc tiếng Anh;
  - Chrome phải được cấp quyền micro.
- **Zoom:** Settings → Audio:
  - **Microphone = BlackHole 2ch**;
  - **Speaker = tai nghe**;
  - bỏ chọn "Automatically adjust microphone volume";
  - để "Suppress background noise" ở mức thấp nhất.
- **Đeo tai nghe:** nếu dùng loa ngoài, micro thật thu lại tiếng người bên kia, và một câu có thể bị dịch hai lần (mục 8).
- Giọng dịch chỉ đi vào BlackHole, không phát ra loa, nên bạn không tự nghe được nó. Muốn kiểm tra thì dùng một điện thoại vào cùng cuộc họp; xem kịch bản (b) trong [docs/manual_test.md](docs/manual_test.md).

Checklist cho buổi demo (chuẩn bị, kịch bản 7 phút với 6 cặp ngôn ngữ, xử lý sự cố): [docs/demo_checklist.md](docs/demo_checklist.md).

### Cài bằng .dmg (không cần Terminal)

Bản đóng gói `Audio Translator.app` nằm trong file `AudioTranslator-0.1.0-arm64.dmg`. App mở bằng bấm đúp, không cần Terminal hay uv, và vào thẳng giao diện. Giao diện và cách xử lý giống hệt `uv run audio-translator`, vì app chạy đúng mã nguồn trong `src/`.

- **Máy:** chỉ Mac chip Apple, macOS 14 trở lên. Vẫn cần BlackHole 2ch (bước 1) và mạng cho giọng Edge.
- **Model không nằm trong app.** App đọc `~/.cache/audio-translator` và `~/.cache/huggingface` như `uv run`, nên máy đã làm bước 4 thì không cần làm gì thêm. Máy chưa có model thì app vẫn chạy, nhưng dùng tạm Whisper `small` và dịch kém hơn ở bốn cặp Việt → Pháp, Trung, Nhật, Hàn; xem "Đọc trước khi cài.txt" trong DMG.
- **Cài:** mở DMG, kéo app vào Applications, mở app từ Applications. Lần đầu bấm Bắt đầu, macOS hỏi quyền micro cho "Audio Translator" (khác với `uv run`, khi đó quyền thuộc về Terminal).
- **Máy khác máy build:** lần mở đầu, macOS chặn vì app không có chữ ký Developer ID của Apple. Vào Cài đặt hệ thống → Quyền riêng tư & Bảo mật, bấm **Vẫn mở**.
- **Nhật ký:** `~/Library/Logs/Audio Translator/`. Thư mục có `app.log`, và mỗi lần mở app có bấm Bắt đầu thì thêm một file `latency_<ngày_giờ>.csv` (đọc bằng `eval/latency_report.py`).
- **Build app và DMG** (khoảng 30 giây; app 224 MB, DMG 87 MB):
  ```sh
  uv run --group package python macos_app/build.py
  ```
  Smoke test, chữ ký và cách tạo chứng chỉ để quyền micro không bị hỏi lại sau mỗi lần build: [docs/build_app.md](docs/build_app.md).

### Giao diện dùng trong cuộc gọi

Giao diện chỉ có chữ tiếng Việt, gom ở `gui_strings.py` để sau này thêm ngôn ngữ giao diện. Có theme sáng và theme tối (mục **Giao diện** trong Cài đặt). Ảnh của mọi trạng thái nằm trong [docs/ui/](docs/ui/); tạo lại bằng `uv run python scripts/ui_screenshots.py`.

![Cửa sổ đầy đủ, theme sáng, đèn vàng](docs/ui/full-light-yellow.png)

**Cửa sổ đầy đủ**, từ trên xuống:
- **Dải đèn** 6 px chạy ngang mép trên, cùng màu với đèn tròn (xanh, vàng, đỏ; xám khi chưa chạy).
- **Băng đỏ báo lỗi**, chỉ hiện khi có lỗi:
  - Hiện tiêu đề tiếng Việt kèm gợi ý cách xử lý, ví dụ "Không tìm thấy BlackHole – cài bằng: brew install blackhole-2ch".
  - Câu gốc tiếng Anh nằm trong tooltip và trong nhật ký kỹ thuật. Nút **Chi tiết** mở nhật ký đó.
- **Băng vàng:** "Đang dịch bằng Google (cần mạng) vì … chưa sẵn sàng", khi bộ dịch offline không dùng được. Tên trong băng là bộ dịch phiên đang thực dùng.
- **Cột Kênh ngôn ngữ** (bên trái): mỗi kênh là một cặp đã sẵn sàng, ví dụ "Việt → Anh", và dòng dưới ghi giọng mà cặp đó sẽ dùng ("Giọng cloud" hoặc "Giọng máy tính"). Kênh đang chọn có nền xanh.
  - Các kênh: Việt → Anh, Anh → Việt (mục [Cặp Anh → Việt](#cặp-anh--việt)), và Việt → Pháp / Trung (giản thể) / Nhật / Hàn (mục [Cặp Việt → Pháp, Trung, Nhật, Hàn](#cặp-việt--pháp-trung-nhật-hàn)).
  - **Đổi kênh được cả khi đang chạy.** App dừng phiên cũ rồi bắt đầu phiên mới với cặp mới, trên cùng micro và đầu ra. Câu dịch của phiên cũ đang phát bị cắt ngay, và không kết quả nào của phiên cũ được phát hay hiện nữa. Bấm thêm một kênh khác trong lúc đang đổi thì lần bấm đó bị bỏ qua.
  - Cột bị khóa trong lúc phiên đang bắt đầu, đang dừng hoặc đang đổi kênh. Lần đầu đổi sang một cặp mà model chưa nạp, dòng trạng thái ghi "Đang tải model…" và đèn xám tới khi nạp xong. Các lần sau không phải nạp lại, vì app giữ sẵn 2 model nhận dạng và các gói Argos đã dùng.
  - Dải chữ chạy có thêm một dòng ngăn "Đổi sang Việt → Pháp" (khi **Sao chép tất cả**, dòng ngăn vẫn ghi "— Việt → Pháp —" như trước); latency log ghi phiên mới với cặp mới.
  - Cuối cột: micro và đầu ra đang dùng, nút **Cài đặt** và nút **Nhật ký kỹ thuật**.
- **Hàng trạng thái:** đèn tròn, câu của đèn (lý do chính) và dòng phụ bên dưới ("Cũng: …" cho các lý do khác; khi chưa chạy là trạng thái như "Đã dừng", "Đang tải model…"), nút **Bắt đầu / Dừng** và nút **Thu gọn**.
- **Dải chữ chạy:**
  - Mỗi câu: bản dịch chữ lớn, câu gốc chữ nhỏ màu phụ, độ trễ bên phải, đường kẻ mảnh giữa các câu.
  - Cột chữ (câu dịch, câu gốc, độ trễ, dòng ngăn) rộng tối đa 960 px và căn trái, để dòng không kéo quá dài khi cửa sổ rất rộng (phóng to toàn màn hình; ảnh [docs/ui/wide-light.png](docs/ui/wide-light.png)). Hàng nút **Sao chép tất cả** / **Xóa** và ba ô số liệu cũng thẳng theo cột đó (nút theo mép phải của cột, ba ô chia đều chiều rộng cột). Cửa sổ hẹp hơn thì cột co giãn theo cửa sổ, nút và ô số liệu giữ như cũ.
  - Tự cuộn tới câu mới, trừ khi bạn đang cuộn lên đọc lại. Giữ 200 câu gần nhất.
  - Nút **Sao chép tất cả** và **Xóa** ở góc trên bên phải.
- **Ô số liệu** ở cuối: Câu gần nhất, Trung vị, Số câu đã dịch. Ba ô tính cả lượt chạy từ lúc bấm **Bắt đầu**, gồm mọi kênh: đổi kênh không đặt lại, chỉ bấm **Bắt đầu** hoặc **Xóa** mới đặt lại (rê chuột lên ô Trung vị để xem tooltip "Tính từ lúc bấm Bắt đầu, gồm mọi kênh"). Bấm **Dừng** thì số liệu vẫn còn trên màn hình. Latency log vẫn ghi theo từng phiên của orchestrator như trước.

**Ngăn Cài đặt** trượt ra từ bên phải khi bấm **Cài đặt**; trong lúc ngăn mở, nút này hiện ở trạng thái đang bấm. Đóng bằng nút ×, phím **Esc** hoặc bấm lại **Cài đặt**.

![Ngăn Cài đặt, theme tối, đang chạy](docs/ui/settings-dark.png)

- Gồm: Micro; Đầu ra (micro ảo), kèm dòng nhắc chọn micro BlackHole 2ch trong Zoom hoặc Meet; Model nhận dạng; Bộ dịch và Giọng đọc; Lọc nhiễu; **Giao diện**; ô **Chống kẹt nhận dạng (thử nghiệm)**.
- **Bộ dịch** và **Giọng đọc** mặc định là **"Theo kênh"**: mỗi cặp dùng bộ dịch và giọng của nó (Anh → Việt và Việt → Pháp đọc bằng giọng máy tính, các cặp khác bằng giọng cloud). Dòng dưới hai ô cho biết kênh đang chọn thực dùng gì, ví dụ "Việt → Pháp: NLLB-600M, giọng máy tính".
  - Chọn một giá trị cụ thể thì giá trị đó dùng cho mọi cặp (giống `--translator`, `--tts-engine`); chọn lại "Theo kênh" thì về mặc định của từng cặp. Tooltip của hai ô liệt kê mặc định của từng cặp.
  - Giọng đọc: "Giọng máy tính (offline, nhanh)" là giọng có sẵn của macOS; "Giọng cloud (tự nhiên hơn, cần mạng)" là Edge TTS. Chi tiết ở mục [Giọng đọc mặc định của từng cặp](#giọng-đọc-mặc-định-của-từng-cặp).
  - Máy không có giọng macOS cần dùng: băng vàng báo một lần, ví dụ "Máy này không có giọng Linh của macOS: đang đọc bằng giọng cloud vi-VN-HoaiMyNeural (cần mạng)".
  - Ô Model chỉ liệt kê các model nghe được ngôn ngữ nguồn của cặp đang chọn (PhoWhisper chỉ cho tiếng Việt, `small.en` chỉ cho tiếng Anh). App nhớ model đã chọn cho từng ngôn ngữ nguồn, nên đổi Việt → Anh, sang Anh → Việt, rồi về lại thì vẫn là `phowhisper-small`.
- Khi đang chạy, các ô xử lý (mọi ô trừ Giao diện) bị khóa, và ngăn ghi "Đang chạy: thay đổi áp dụng từ lần Bắt đầu sau."
- **Giao diện:** Theo hệ thống (mặc định), Sáng, Tối.
  - Không bao giờ bị khóa: đổi được cả khi đang chạy, và áp dụng ngay.
  - "Theo hệ thống" đi theo chế độ Sáng/Tối của macOS, kể cả khi macOS đổi lúc app đang mở.
  - Lựa chọn này được lưu (trên macOS: `~/Library/Preferences/com.audio-translator.gui.plist`), mở lại app vẫn còn. Các cài đặt khác không được lưu: mỗi lần mở app lại bắt đầu từ cờ dòng lệnh.
- Ô chống kẹt:
  - Mặc định **tắt**; bật tương ứng preset `c4b` (`--asr-anti-stall c4b`, plan `plan-asr-anti-stall.md`). Tooltip ghi đánh đổi: giảm lần kẹt lâu nhất (khoảng 36 s xuống khoảng 7,5–8,3 s trong bench) nhưng trong nhiễu rất nặng có thể mất vài câu.
  - Mở app với `--asr-anti-stall c4b` hoặc `c4a` thì ô hiện đã chọn; với `c4a`, app giữ `c4a` cho tới khi bạn bấm vào ô.
  - Model đã nạp sẵn (kể cả model dự phòng `small`) nhận cài đặt mới ngay ở lần Bắt đầu sau, không phải nạp lại. Một đoạn của phiên trước còn đang giải mã thì giữ luật cũ tới hết, rồi bị bỏ.
- VAD, khôi phục dấu câu, bộ lọc ASR và giới hạn token chỉ chỉnh được bằng CLI.

**Nhật ký kỹ thuật** là một cửa sổ riêng (không luôn nổi), mở bằng nút ở cột trái hoặc nút **Chi tiết** của băng đỏ: các dòng model, info, warning, error.

**Thanh thu gọn** (khoảng 420×52, luôn nằm trên các cửa sổ khác):

![Thanh thu gọn, theme sáng, đèn xanh](docs/ui/compact-light-green.png)

- Gồm dải đèn 4 px, chấm đèn, trạng thái ngắn (lý do chính của đèn, bỏ phần số trong ngoặc; quá dài thì lấy cụm trước dấu phẩy, ví dụ "Đang nghe"), câu dịch gần nhất (cắt bằng "…", bản đầy đủ ở tooltip), nút Bắt đầu/Dừng và nút **Mở rộng**. Hai nút chỉ có icon; tooltip và trình đọc màn hình đọc tên tiếng Việt của chúng.
- Lần đầu mở, thanh nằm ở góc trên bên phải, để không che thanh điều khiển của Meet/Zoom ở phía dưới. Kéo sang chỗ khác thì lần sau mở lại đúng chỗ đó.
- Đóng thanh thu gọn thì app quay về cửa sổ chính. Cmd+Q vẫn tắt app gọn gàng.
- **Hạn chế trên macOS:** cửa sổ nổi có thể không hiện đè lên ứng dụng đang ở chế độ toàn màn hình (ví dụ Meet trong Chrome toàn màn hình). Khi đó, để Meet ở cửa sổ thường. Xem kịch bản (f) trong `docs/manual_test.md`.

**Bàn phím:** Tab đi qua các kênh và các nút, có viền focus; Space bấm nút; Esc đóng ngăn Cài đặt. Trên macOS, app bật Tab cho mọi nút kể cả khi hệ thống chưa bật "Điều hướng bàn phím".

**Cỡ cửa sổ:** mặc định 960×640; nhỏ nhất 760×560, cỡ nhỏ nhất mà bố cục chưa vỡ (đủ 6 kênh, các nút ở hàng trạng thái không bị cắt, ô số liệu đủ chữ).

**Chữ và màu:** font Be Vietnam Pro (giấy phép OFL, trong `src/audio_translator/assets/fonts/`); con số dùng font hệ thống có chữ số đều nhau; câu tiếng Trung, Nhật, Hàn dùng font hệ thống của từng ngôn ngữ. Mọi cặp chữ/nền đạt tương phản ít nhất 4,5:1 ở cả hai theme; kiểm bằng `uv run python scripts/ui_contrast.py`.

**Chạy dòng lệnh:**
```sh
uv run audio-translator --cli [--source vi --target en] [--model phowhisper-small] [--input "Tên micro"] [--translator google]
uv run audio-translator --cli --list-pairs
```
`--source/--target` mặc định là `vi`/`en`; cặp chưa sẵn sàng bị từ chối, `--list-pairs` in mọi cặp kèm trạng thái. Không ghi `--model` thì dùng model của cặp (Việt → Anh: `phowhisper-small`).

| Cờ (CLI và khi mở giao diện) | Ý nghĩa | Mặc định |
|---|---|---|
| `--tts-voice NAME` | giọng Edge của bản dịch, dạng `xx-YY-…Neural` (ví dụ `en-US-GuyNeural`). Giọng chỉ được dùng cho cặp có đích là ngôn ngữ của giọng đó; cặp khác vẫn dùng giọng của cặp | giọng của cặp: `en-US-AriaNeural`, `vi-VN-HoaiMyNeural`, `fr-FR-YvetteNeural`, `zh-CN-XiaoxiaoNeural`, `ja-JP-NanamiNeural`, `ko-KR-SunHiNeural` |
| `--tts-engine {edge,macos}` | `macos`: mọi câu đọc bằng giọng macOS của ngôn ngữ đích, không gọi Edge (chạy offline hoàn toàn cùng Argos). Khi đó `--tts-voice`, `--tts-policy`, `--tts-call-timeout`, `--tts-sentence-timeout`, `--tts-fallback` không có tác dụng. `edge`: Edge TTS. Máy thiếu giọng macOS thì báo một lần rồi đọc bằng Edge. Trên giao diện là ô **Giọng đọc** | của cặp: Anh → Việt và Việt → Pháp `macos`, còn lại `edge` |
| `--tts-policy {off,retry,hedge}` | Cách xử lý khi dịch vụ giọng đọc chậm hoặc không trả âm thanh, tối đa 2 yêu cầu mỗi câu. Xem mục [Độ tin cậy của giọng đọc](#độ-tin-cậy-của-giọng-đọc-edge-tts) | của cặp: `hedge` |
| `--tts-call-timeout S` | Hủy một yêu cầu giọng đọc chưa xong sau S giây, kể cả khi âm thanh đã bắt đầu về. Giới hạn tính cho **từng yêu cầu**, không phải cho cả câu (`0` = không giới hạn) | của cặp: 5 s |
| `--tts-sentence-timeout S` | Giới hạn của **cả câu**: sau S giây kể từ yêu cầu đầu tiên mà không yêu cầu nào đang chạy có âm thanh thì giọng dự phòng đọc ngay (`0` = tắt; không có giọng dự phòng thì không áp dụng) | của cặp: 5,5 s |
| `--tts-fallback {off,macos}` | `macos`: câu Edge không đọc được thì giọng có sẵn của macOS (Linh, Samantha, Thomas, Tingting, Kyoko, Yuna tùy ngôn ngữ) đọc thay, ngay sau lần "không có âm thanh" đầu tiên hoặc khi hết giới hạn của câu; log ghi "backup voice". `off`: câu đó bị bỏ | của cặp: `macos` |
| `--glossary [PATH]` | thêm file thuật ngữ riêng, ghi được nhiều lần. Xem mục Bảng thuật ngữ | bảng của cặp |
| `--asr-hints {off,hotwords,prompt,verify,verify_all}` | tên riêng trong bảng thuật ngữ cho Whisper, **chỉ khi nguồn là tiếng Anh**. `verify` (mặc định của Anh → Việt từ 09/12) = lượt 1 không gợi ý; đoạn nào có cụm gần giống một tên thì được nhận dạng lại với gợi ý chỉ chứa tên đó, và chỉ nhận khi qua kiểm chứng; không chạy lượt 2 khi hàng chờ nhận dạng đang dồn. `verify_all` = như trên nhưng gợi ý đủ các tên (để thử). `hotwords` = danh sách tên, `prompt` = một câu có các tên (để thử, chưa đạt tiêu chí); khi bật, mỗi lần giải mã vẫn giữ trần 224 token. `off` = tắt. Xem mục [Tên riêng khi nhận dạng tiếng Anh](#tên-riêng-khi-nhận-dạng-tiếng-anh) | của cặp: `verify` cho Anh → Việt, `off` cho Việt → Anh |

### Cặp Anh → Việt

Người dùng nói **tiếng Anh**, người bên kia nghe **tiếng Việt**. Cặp **sẵn sàng từ 06/12/2026**, khi số đo ở điểm dừng 2 của `plan-pair-en-vi.md` được duyệt: chọn ở cột Kênh ngôn ngữ của giao diện, hoặc `--source en --target vi` ở CLI. Tham số của cặp:
- **Nhận dạng:** `small.en` (chọn theo quy tắc ở dưới, đã duyệt); Silero, pre-roll 600 ms và bộ lọc như cặp Việt → Anh.
- **Không khôi phục chữ hoa, dấu câu** (vibert-capu chỉ cho tiếng Việt; Whisper tiếng Anh đã tự viết hoa và chấm câu), không có danh sách "từ rác".
- **Danh sách câu ma riêng** `hallucinations_en.txt`, hai loại dòng (xem bên dưới). Không dùng gì của tiếng Việt cho nguồn tiếng Anh.
- **Dịch:** Argos `en→vi` 1.9 (dịch thẳng, khoảng 68 MB, tải ở lần đầu).
- **Thuật ngữ:** `glossary_en_vi.tsv`, là bảng Việt → Anh đảo chiều, thêm `HUST`, `SoICT` và cách viết thay thế "Tran Chung Nghia".
- **Kiểm tra tên riêng hai lượt** (`--asr-hints verify`, mặc định từ 09/12): câu nghe giống một tên trong bảng được nhận dạng lại với tên đó làm gợi ý, chậm thêm khoảng 1 s ở câu đó (mục [Tên riêng khi nhận dạng tiếng Anh](#tên-riêng-khi-nhận-dạng-tiếng-anh)).
- **Giọng đọc:** mặc định là **Linh**, giọng có sẵn của macOS (offline, khoảng 0,5 s mỗi câu, không mất câu nào trong bench). Chọn "Giọng cloud" (hoặc `--tts-engine edge`) thì HoaiMy (`vi-VN-HoaiMyNeural`) đọc, kèm cách (d): Linh đọc thay câu nào HoaiMy không trả âm thanh. NamMinh không dùng vì lỗi 17/30 lần gọi.

**Chọn model nhận dạng** (FLEURS en, 100 câu, seed 0, M6; `results/asr_fleurs_en_demand.csv`). Quy tắc: giữ các model có P50 mỗi đoạn ≤ 1,2 lần PhoWhisper-small trên FLEURS vi (1151 ms, nên trần là 1381 ms); trong số đó chọn WER sạch thấp nhất; nhiễu 10/5 dB chỉ dùng để phân xử khi chênh dưới 0,5 điểm. WER tính sau bộ chuẩn hóa tiếng Anh của Whisper (số thô ghi trước dấu /):

| Model | Sạch | DEMAND 10 dB | DEMAND 5 dB | P50 (ms) | P95 (ms) | RTF |
|---|---|---|---|---|---|---|
| `small.en` | 7,01 / **6,43** | 8,97 / 8,46 | 12,11 / 11,58 | 1079 | 1371 | 0,154 |
| `small` | 7,56 / 6,92 | 9,70 / 9,14 | 11,98 / 11,54 | 1100 | 1455 | 0,161 |
| `large-v3-turbo` | 6,06 / 5,48 | 6,56 | 9,70 | 5015 | 5297 | 0,699 |

- `large-v3-turbo` chậm gấp 4,4 lần, bị loại.
- `small.en` và `small` chênh 0,49 điểm khi sạch, nằm trong ngưỡng phân xử; trung bình hai mức nhiễu `small.en` 10,02 so với `small` 10,34, nên quy tắc chọn **`small.en`**.
- WER tiếng Anh tuyệt đối bị đánh giá hơi bi quan ở bản thô, vì Whisper viết "100%" còn FLEURS viết "one hundred percent"; bộ chuẩn hóa của Whisper (vendored trong `eval/whisper_normalizers/`) xử lý phần này.

**Câu ma** (`results/asr_fleurs_en_{musan,demand}_filters.csv`; 100 clip chỉ có nhiễu mỗi ô; tắt lọc / chỉ ngưỡng / ngưỡng + danh sách):

| Nhiễu | Model | Tắt lọc | Chỉ ngưỡng | **Ngưỡng + danh sách** |
|---|---|---|---|---|
| MUSAN sạch / 10 / 5 dB | `small.en` | 0 / 0 / 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| MUSAN sạch / 10 / 5 dB | `small` | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| DEMAND 10 / 5 dB | `small.en` | 20 (13 + 7) / 21 (17 + 4) | 15 (11 + 4) / 16 (15 + 1) | 15 (11 + 4) / 16 (15 + 1) |
| DEMAND 10 / 5 dB | `small` | 18 (14 + 4) / 20 (17 + 3) | 14 (12 + 2) / 19 (16 + 3) | 13 (12 + 1) / 19 (16 + 3) |

- Ô DEMAND ghi "tổng (**người nói ở nền** + câu ma)". Một câu được tính là chép lời người nói ở nền khi Whisper `medium`, chạy trên cùng đoạn nhiễu chưa chỉnh âm lượng, nghe ra ít nhất 4 từ và chứa ít nhất một nửa số từ của câu đó (`eval/background_speech.py`). Toàn bộ phần này đến từ file OMEETING (phòng họp có người nói tiếng Anh).
- **Hạn chế:** chép lời người nói ở nền không phải câu ma; không danh sách nào chặn được, muốn chặn phải "chỉ nghe người dùng". Cách tách dựa vào bản chép của `medium`, nên có thể sai ở vài câu.
- Danh sách bỏ thêm: một câu ma "Thank you." (DEMAND, `small`, 10 dB), phần "I'll see you in the next video." của một đoạn (DEMAND, `small`, 5 dB), và một chữ "You" Whisper tự thêm sau một câu thật (MUSAN, `small`, 10 dB; WER 9,38 → 9,34). Phần lớn câu ma đã bị các ngưỡng có sẵn chặn.
- **Không mất câu thật:** 0 đoạn FLEURS bị danh sách đổi ở mọi ô; WER sạch giữ nguyên (7,01 / 7,56).
- **Câu ngắn nói thật** (`eval/short_phrase_bench.py`: 8 câu như "Thank you.", "Okay.", "Bye." × 2 giọng Edge × sạch / DEMAND 10 / 5 dB, 48 clip mỗi model): **0/48 câu bị bỏ** với cả hai model. `no_speech_prob` cao nhất của câu thật là 0,105 (`small.en`) và 0,077 (`small`), dưới ngưỡng 0,15.

**Danh sách câu ma tiếng Anh** (`src/audio_translator/hallucinations_en.txt`, thu từ 200 file nhiễu MUSAN không trùng với nhiễu đo, `results/hallucination_candidates_en.tsv`). Quy tắc được chốt trước khi chọn danh sách:
- **Loại A:** cụm ≥ 4 từ, gặp ở ≥ 2 file nhiễu, là câu của kênh video mà không ai nói trong cuộc gọi, ví dụ "thank you for watching", "see you in the next video", "this video is made possible by". Bỏ đoạn nếu chứa cụm đó. Các câu người ta vẫn nói trong cuộc gọi ("thank you very much", "I'll see you next time") không được đưa vào.
- **Loại B:** cụm ngắn ≤ 3 từ gặp ở ≥ 5 file, ví dụ "you", "thank you", "thanks for watching", "music". Chỉ bỏ khi **cả đoạn** đúng là cụm đó **và** `no_speech_prob` ≥ 0,15. Ngưỡng 0,15 là mức 0,05 đầu tiên nằm trên mọi câu ngắn nói thật đã đo. Vì vậy "Thank you." nói thật (≤ 0,049) vẫn được dịch.

**Khôi phục tắt:** 9/10 đoạn mẫu của `small.en` đã có chữ hoa và dấu câu đúng. Đoạn còn lại là nửa đầu của một câu bị cắt, viết thường và không có dấu câu. Trên toàn bộ đoạn sạch, 10/118 đoạn của `small.en` (4/117 của `small`) không có dấu câu nào.

**Pre-roll** (`results/preroll_fleurs_en_demand.csv`, `small.en`): mất từ đầu câu (tốt nhất có thể / 300 / **600 ms**): sạch 3 / 6 / **3%**, DEMAND 10 dB 3 / 9 / **8%**. WER 6,65 → 6,56 và 8,33 → 8,33. Ở 10 dB, 2 trong 8 câu "mất" thật ra là lời người nói ở nền chen vào trước câu. Giữ 600 ms.

**Dịch** (FLEURS en → vi, 100 câu, seed 0, `results/mt_en_vi.csv`; BLEU / chrF giữ hoa thường; "từ ASR" = chữ của `small.en` qua bộ cắt câu của app, WER đầu vào 7,88%):

| Bộ dịch | Văn bản gốc | Từ ASR | P50 / P95 mỗi câu (gốc) |
|---|---|---|---|
| **Argos 1.9** (mặc định) | 32,96 / 52,50 | 27,88 / 48,64 | 117 / 213 ms |
| NLLB-600M | 39,29 / 57,03 | 32,49 / 52,54 | 577 / 1060 ms |
| M2M100-418M | 32,49 / 51,67 | 27,10 / 48,00 | 472 / 986 ms |
| Google | không đo được | | |

Mặc định là **Argos**, như cặp Việt → Anh. **NLLB hơn 4,6 BLEU trên chữ ASR, chậm thêm khoảng 0,45 s, chọn được bằng `--translator nllb-600m`** (hoặc ô Bộ dịch; cần convert một lần, mục 6.2). Đã thử cờ này cho Anh → Việt qua đúng đường của app: model CT2 nạp được, không rơi về Google, mỗi câu 240–320 ms. Google trả lỗi "too many requests" ngay từ câu đầu ở cả ba lần thử ngày 06/12 (16:40, 17:31, 17:36), nên chưa có số; hai dòng Google trong `results/mt_en_vi.csv` là lần lỗi đó (`n_failed` = 100 / 118).

**Thuật ngữ** (`eval/glossary_bench.py --src en --tgt vi`, `results/mt_glossary_en_vi.csv`; 32 câu của `eval/data/mt_glossary_en_vi.tsv`, 23 câu có thuật ngữ, 29 thuật ngữ; dạng giữ chỗ `zqx` như app):

| Bộ dịch | Thuật ngữ đúng: trước → sau | Giữ chỗ còn nguyên | Rò rỉ | Câu không có thuật ngữ giữ nguyên | BLEU bộ thuật ngữ |
|---|---|---|---|---|---|
| **Argos** | 20,7% → **100%** | 23/23 | 0 | 9/9, 24/24, FLEURS 100/100 | 31,10 → 52,87 |
| NLLB-600M | 24,1% → 100% | 23/23 | 0 | như trên | 35,25 → 47,57 |
| M2M100-418M | 24,1% → 93,1% | 21/23 (2 câu dịch không dùng bảng) | 0 | như trên | 29,87 → 47,29 |
| Google | không đo được (bị chặn) | | | | |

- Đạt quy tắc giữ `zqx` cho Anh → Việt: với Argos, 100% giữ chỗ còn nguyên, không rò rỉ, mọi câu không có thuật ngữ cho bản dịch giống hệt; BLEU FLEURS không đổi (32,96).
- Các dạng khác kém hơn với Argos: `bracket` 65,5%, `under` và `inline` không cứu được câu nào (rơi về dịch thường).
- Cả bộ câu đã được tác giả duyệt: năm dòng mới `h01`–`h03`, `n04`, `n05` được duyệt ngày 06/12/2026 (bản tham chiếu `n05` sửa thành "Lối sống cày cuốc rất phổ biến trong giới sinh viên."). Bench chạy lại trên bộ đã duyệt: chỉ BLEU / chrF của bộ thuật ngữ đổi chút ít (Argos 30,25 → 52,12 thành 31,10 → 52,87); tỉ lệ thuật ngữ đúng, giữ chỗ và rò rỉ không đổi.

**Giọng đọc:** HoaiMy hôm 06/12 bỏ **81,8%** câu mới (45/55) với một yêu cầu; câu đọc được cũng mất 10,7 s (P50). Chi tiết và cách khắc phục ở mục [Độ tin cậy của giọng đọc](#độ-tin-cậy-của-giọng-đọc-edge-tts).

**Độ trễ hai cặp trong một phiên** (`eval/pair_latency_bench.py --en-vi-tts d,e`, `results/pair_latency_m6/`; 4 vòng × 10 bản ghi FLEURS, phát theo thời gian thực; mỗi vòng chạy Việt → Anh như hiện nay, rồi chính các bản ghi Anh → Việt đó một lần với cách (d) và một lần với cách (e); thời gian xử lý = e2e trừ thời gian chờ câu trước phát xong):

| Cặp | Câu được đọc | Đọc bằng giọng dự phòng | TTS P50 / P95 | Xử lý P50 / P95 |
|---|---|---|---|---|
| Việt → Anh (Aria) | 103 | 0 | 1178 / 1821 ms | 3249 / 10059 ms |
| Anh → Việt (d): HoaiMy, dự phòng Linh | 48 | 42 | 6038 / 8021 ms | **8012** / 10365 ms |
| Anh → Việt (e): Linh | 48 | – | 458 / 520 ms | **2258** / 2735 ms |

- Tiêu chí "P50 của Anh → Việt ≤ 1,2 lần Việt → Anh" (≤ 3899 ms): (e) đạt (0,69 lần), (d) không đạt (2,5 lần).
- Các khâu khác của Anh → Việt (P50): cắt câu 674–680 ms, nhận dạng `small.en` 1014–1016 ms, dịch 86–87 ms.
- P95 10 s của Việt → Anh là do 5 lần PhoWhisper bị kẹt 8–12 s (vấn đề đã biết, xem `--asr-anti-stall`), không phải do giọng đọc.
- RAM (đỉnh RSS của tiến trình): 1092 MB khi mới chạy Việt → Anh, **2070 MB** khi đã nạp model của cả hai cặp. Đổi cặp mất 0,05–0,06 s (lần đầu 1,08 s).

**So với `main`** (`eval/session_replay.py`, chế độ mt và asr; chạy lại ngày 06/12 sau khi bật mặc định mới): **giống hệt**. Chữ nhận dạng, bản dịch và cấu hình của Việt → Anh trùng khớp; log độ trễ cùng các cột, không khác gì ngoài thời gian. Việt → Anh giờ đọc với cách (d) (Samantha dự phòng), nhưng giọng dự phòng chỉ chạy khi Edge lỗi, nên không đổi gì khác.

### Cặp Việt → Pháp, Trung, Nhật, Hàn

Người dùng nói **tiếng Việt**, người bên kia nghe **tiếng Pháp, tiếng Trung (giản thể), tiếng Nhật hoặc tiếng Hàn**. Một chiều. Sẵn sàng từ 11/12/2026, sau khi số đo ở điểm dừng 2 của `plan-pairs-vi-x.md` được duyệt. Phần nghe tiếng Việt (PhoWhisper, Silero, bộ lọc, vibert-capu) giống hệt Việt → Anh; chỉ phần dịch và đọc khác nhau:

| Cặp | Bộ dịch | Giọng đọc | Khi Edge hỏng |
|---|---|---|---|
| Việt → Pháp | NLLB-600M | **Thomas** (macOS, offline) | – |
| Việt → Trung | M2M100 | **Xiaoxiao** (Edge) | Tingting (macOS) |
| Việt → Nhật | M2M100 | **Nanami** (Edge) | Kyoko (macOS) |
| Việt → Hàn | M2M100 | **SunHi** (Edge) | Yuna (macOS) |

Bộ dịch phải convert một lần (mục 4, bước 4); chưa convert thì cặp đó dịch bằng Argos qua tiếng Anh.

**Chất lượng dịch** (100 câu FLEURS giống nhau cho cả bốn cặp, đầu vào là chữ app nghe được, WER 15,1%; mỗi ô: chrF / BLEU / P50 / P95 ms mỗi đoạn; `results/mt_vi_{fr,zh,ja,ko}.csv`, `results/mt_vi_x_compare.csv`):

| | Argos qua tiếng Anh | NLLB-600M | M2M100-418M |
|---|---|---|---|
| Pháp (BLEU theo từ) | 43,31 / 14,41 / 96 / 242 | **45,00 / 16,50 / 299 / 765** | 43,51 / 14,83 / 227 / 612 |
| Trung (BLEU `zh` của sacrebleu) | 15,45 / 16,60 / 87 / 206 | 15,52 / 17,17 / 238 / 554 | **15,69 / 16,77 / 186 / 465** |
| Nhật (BLEU theo ký tự) | 18,19 / 18,77 / 93 / 246 | 17,60 / 19,39 / 204 / 536 | **20,37 / 22,67 / 212 / 566** |
| Hàn (BLEU theo ký tự) | 15,40 / 16,76 / 88 / 216 | 19,40 / 22,32 / 223 / 598 | **20,05 / 21,69 / 216 / 538** |

- chrF quyết định. BLEU của bốn ngôn ngữ tính theo đơn vị khác nhau nên **không so được với nhau**.
- Tiếng Pháp và tiếng Nhật: bộ được chọn hơn hẳn (khoảng tin cậy 95% không chứa 0). Tiếng Hàn: M2M100 ngang NLLB, không chậm hơn.
- Tiếng Trung: ba bộ ngang nhau. Chọn M2M100 vì Argos tự bịa thêm chữ ở 2/100 bản ghi, ví dụ "(原始内容存档于2018-07-21)", và người nghe sẽ nghe cả phần bịa.
- 10 câu mẫu mỗi cặp, để người biết tiếng đọc: [results/mt_vi_x_samples_10.md](results/mt_vi_x_samples_10.md).

**Độ trễ xử lý** (P50, sáu cặp xen kẽ trong một phiên đo; giới hạn 1,2 lần Việt → Anh):

| Cặp | Cấu hình mặc định | So với Việt → Anh |
|---|---|---|
| Việt → Anh | 3150 ms | 1,00 |
| Việt → Pháp (Thomas) | 2976 ms | 1,04 (Việt → Anh của phiên đo đó: 2857 ms) |
| Việt → Trung | 3381 ms | 1,07 |
| Việt → Nhật | 3394 ms | 1,08 |
| Việt → Hàn | 3457 ms | 1,10 |

- Việt → Pháp với giọng Edge (Yvette) là 1,25 lần, vượt giới hạn, nên mặc định là Thomas. Muốn nghe Yvette thì chọn "Giọng cloud".
- Không mất câu nào trong 1358 đoạn của bốn cặp. Nguồn: `results/pair_latency_six_edge_new_m6/` và `results/pair_latency_six_macos_m6/`.
- P95 là 9–16 s ở **mọi** cặp có nguồn tiếng Việt, kể cả Việt → Anh, do vài đoạn phải nhận dạng lại (mục 8).

**Thuật ngữ:** mỗi cặp một bảng `glossary_vi_{fr,zh,ja,ko}.tsv`. 60/60 câu có tên riêng giữ được placeholder với bộ dịch mặc định, 0 placeholder lọt ra (`results/mt_glossary_vi_*.csv`). Tên người viết bằng chữ Latin không dấu. Tên trường chỉ dùng tên ở ngôn ngữ đích khi có nguồn kiểm chứng (ghi ngay trên dòng đó trong bảng); còn lại dùng tên tiếng Anh chính thức:

| | Đại học Bách khoa Hà Nội | Đại học Quốc gia Hà Nội | Trường CNTT&TT |
|---|---|---|---|
| Pháp | Institut polytechnique de Hanoï | tên tiếng Anh | tên tiếng Anh |
| Trung | tên tiếng Anh | tên tiếng Anh | tên tiếng Anh |
| Nhật | tên tiếng Anh | ベトナム国家大学ハノイ校 | tên tiếng Anh |
| Hàn | 하노이 과학기술대학교 | tên tiếng Anh | tên tiếng Anh |

**Hạn chế:**
- **Tiếng Trung đôi khi lẫn chữ phồn thể:** 5/100 bản ghi với M2M100, vì model dùng chung một mã cho cả hai loại chữ. Chỉ ảnh hưởng chữ hiện trên màn hình, không ảnh hưởng giọng đọc.
- **Nghe sai thì dịch sai theo:** "hợp kim" nghe thành "họp kim" thì bản dịch tiếng Trung, Nhật, Hàn đều nói tới "kim khâu".
- **Số đọc thành chữ bị dịch sai:** PhoWhisper viết năm 1940 là "một ngàn, chín trăm, bốn mươi", và không bản dịch nào ra đúng 1940 (mục 9).
- **Ngữ pháp quanh tên riêng:** tiểu từ tiếng Hàn sai ở 19/26 câu kiểm tra được; mạo từ tiếng Pháp thiếu hoặc sai ở khoảng 24/41 câu có tên trường.
- Kyoko đánh vần "Anh" trong "Tran Hai Anh" thành A-N-H.
- Số đo chỉ cho biết bản dịch gần câu tham chiếu tới đâu; tác giả không đọc được bốn ngôn ngữ này như người bản ngữ.
- **NLLB chỉ được dùng phi thương mại** (CC-BY-NC-4.0). Cần dùng thương mại thì chọn M2M100 cho Việt → Pháp (`--translator m2m100-418m`).

### Giọng đọc mặc định của từng cặp

Duyệt ngày 06/12/2026 (điểm dừng 2), ghi trong bảng cặp `languages.PAIRS` (`tts_engine`, `tts_policy`, `tts_call_timeout_s`, `tts_sentence_timeout_s`, `tts_fallback`; giọng macOS của mỗi ngôn ngữ ở `Language.macos_voice`). Lựa chọn của người dùng (ô **Giọng đọc**, các cờ `--tts-*`) luôn được ưu tiên hơn mặc định của cặp.

| Cặp | Mặc định | Khi chọn giọng kia |
|---|---|---|
| Anh → Việt | **Linh** (macOS, offline), cách (e) | "Giọng cloud": HoaiMy + cách (d), Linh dự phòng |
| Việt → Anh | **Aria** (Edge) + cách (d), Samantha dự phòng | "Giọng máy tính": Samantha (macOS, offline) |
| Việt → Pháp | **Thomas** (macOS, offline) | "Giọng cloud": Yvette + cách (d), Thomas dự phòng |
| Việt → Trung | **Xiaoxiao** (Edge) + cách (d), Tingting dự phòng | "Giọng máy tính": Tingting |
| Việt → Nhật | **Nanami** (Edge) + cách (d), Kyoko dự phòng | "Giọng máy tính": Kyoko |
| Việt → Hàn | **SunHi** (Edge) + cách (d), Yuna dự phòng | "Giọng máy tính": Yuna |

- **Cách (d)** = `hedge` ở 2,5 s + giới hạn 5 s mỗi yêu cầu + giới hạn 5,5 s cho cả câu (từ 11/12) + giọng macOS dự phòng. Edge trả "không có âm thanh" (`NoAudioReceived`) thì giọng dự phòng đọc **ngay**, không gửi thêm yêu cầu (trong bench, yêu cầu thứ hai không cứu được câu nào của HoaiMy). Edge chậm (2,5 s chưa có âm thanh) thì vẫn gửi yêu cầu song song như trước.
- Khi Edge trả lời bình thường, (d) không làm chậm thêm (Aria: P50 1429 ms với (d), 1400 ms với một yêu cầu).
- **Mất mạng giữa chừng:** Việt → Anh đọc bằng Samantha mọi câu Edge không đọc được; nhật ký kỹ thuật ghi "read with the backup voice Samantha (macOS)", log độ trễ ghi `backup voice Samantha (macOS)`. Anh → Việt với Linh không cần mạng cho giọng đọc (Argos cũng offline), nên chạy như thường.
- Đầu mỗi phiên, nhật ký kỹ thuật có một dòng `Speech: …` ghi giọng nào đang đọc, cách xử lý và giọng dự phòng, ví dụ `Speech: en-US-AriaNeural (Edge TTS, network; hedge at 2.5 s, cap 5 s per request, backup: Samantha (macOS) after 5.5 s without audio)`.
- **Máy thiếu giọng macOS** (kiểm tra bằng `say -v '?'`), mỗi giọng chỉ cảnh báo một lần mỗi lần mở app:
  - không có **Linh**: Anh → Việt đọc bằng HoaiMy với (d) nhưng không có giọng dự phòng (giọng dự phòng cũng là Linh);
  - không có **Samantha**: Việt → Anh dùng Aria không có giọng dự phòng ("Backup voice unavailable…").
  - không có **Thomas**: Việt → Pháp đọc bằng Yvette (Edge), không có giọng dự phòng;
  - không có **Tingting**, **Kyoko** hay **Yuna**: cặp đó dùng Edge không có giọng dự phòng, nên giới hạn 5,5 s cho cả câu cũng không áp dụng.
  - Cài thêm giọng: System Settings → Accessibility → Spoken Content → System Voice → Manage Voices.

### Độ tin cậy của giọng đọc (Edge TTS)

Edge TTS là dịch vụ qua mạng. Có lúc dịch vụ nhận yêu cầu rồi đóng kết nối khoảng 2,4 s sau mà không gửi âm thanh (`NoAudioReceived`), có lúc trả rất chậm; một lần từng treo 297 s. Trước đây câu đó bị bỏ và mọi câu sau phải chờ. Mặc định của từng cặp ở mục trên; các cờ dưới đây chọn cách khác.

- `--tts-policy retry`: sau 2,5 s chưa có âm thanh thì hủy và gửi lại một lần.
- `--tts-policy hedge`: sau 2,5 s chưa có âm thanh thì gửi thêm một yêu cầu song song, yêu cầu nào xong trước thì dùng.
- `--tts-call-timeout 5`: mỗi yêu cầu tối đa 5 s, tính từ lúc **yêu cầu đó** bắt đầu (không phải cho cả câu). Nếu không có giới hạn của cả câu thì trường hợp xấu nhất là 10 s: yêu cầu đầu có âm thanh rồi đứng lại tới 5 s, yêu cầu thứ hai lại chờ thêm 5 s.
- `--tts-sentence-timeout 5.5`: giới hạn của **cả câu**, tính từ yêu cầu đầu tiên. Hết giới hạn mà yêu cầu đang chạy chưa có âm thanh thì giọng dự phòng đọc ngay; yêu cầu nào đang có âm thanh thì được đọc tiếp. Sau một yêu cầu hỏng, app chỉ gửi thêm yêu cầu nếu còn đủ 2,5 s. Chọn 5,5 s theo số đo: trong 750 câu Edge chưa từng đọc, âm thanh đầu tiên tới sau 1,1 s (P50), 2,3 s (P95), 3,3 s (P99), và không yêu cầu nào đang chạy tốt bị cắt; một câu có yêu cầu đầu đứng giữa chừng sẽ do giọng macOS đọc (`results/tts_first_audio_m6.csv`). Thời gian chờ khi mô phỏng Edge treo, trước → sau (`results/tts_hang_m6.csv`): không trả lời 8,2 → 6,2 s, đứng giữa chừng 10,9 → 5,9 s, kẹt ở bước tra DNS 8,2 → 6,2 s.
- `--tts-fallback macos`: khi Edge không đọc được câu, câu được đọc bằng giọng có sẵn của macOS (lệnh `say`, offline, không thêm thư viện), ví dụ Linh cho tiếng Việt, Samantha cho tiếng Anh. Sau lần `NoAudioReceived` đầu tiên thì đọc ngay, không chờ yêu cầu thứ hai. Log độ trễ ghi `fallback ok … ; backup voice Linh (macOS)`, nhật ký kỹ thuật có một dòng INFO; đèn không đổi vì người nghe vẫn nghe được câu.
- `--tts-engine macos`: không gọi Edge, mọi câu đọc bằng giọng macOS. `--tts-engine edge --tts-policy off --tts-call-timeout 0 --tts-fallback off` là cách cũ (một yêu cầu, không giới hạn, không dự phòng).
- Câu bị bỏ (mọi cách đều lỗi): đèn vàng "Không tạo được giọng đọc", thứ tự câu giữ nguyên.

**So 5 cách** (`eval/tts_retry_bench.py`, 06/12; mỗi giọng 55 câu **chưa từng gửi** cho mỗi cách, vì dịch vụ nhớ câu đã đọc; câu tiếng Việt là bản dịch Argos Anh → Việt của câu FLEURS tiếng Anh, đúng chữ app sẽ đọc; `results/tts_policies_m6.csv`, `results/tts_engine_macos_m6.csv`):

| Giọng | Cách | Mất | Đọc bằng dự phòng | TTS P50 / P95 / max (ms) |
|---|---|---|---|---|
| Aria | (a) 1 yêu cầu, như hiện nay | 0 | – | 1400 / 2020 / 3190 |
| Aria | (b) retry / (c) hedge | 0 / 0 | – | 1394 / 2140 / 2239 · 1577 / 2262 / 2714 |
| Aria | (d) hedge + Samantha | 0 | 0 | 1429 / 2036 / 2567 |
| Samantha | (e) chỉ macOS, cùng câu | 0 | – | 735 / 761 / 919 |
| HoaiMy | (a) 1 yêu cầu | **45 (81,8%)** | – | 10740 / 20404 / 24227 |
| HoaiMy | (b) retry / (c) hedge | 55 / 54 | – | – |
| HoaiMy | (d) hedge + Linh | **0** | **55** | **6005 / 8046 / 8198** |
| Linh | (e) chỉ macOS, cùng câu | **0** | – | **493 / 515 / 523** |

- (d) cứu mọi câu, nhưng ở lần đo này phải chờ Edge lỗi hai lần (khoảng 2,4 s mỗi lần) hoặc chạm giới hạn 5 s rồi Linh mới đọc (Linh mất 0,49 s). Vì vậy mỗi câu mất khoảng 6 s.
- **Sau khi duyệt, (d) chuyển sang giọng dự phòng ngay sau lần `NoAudioReceived` đầu tiên.** Đo lại với HoaiMy (`results/tts_d_first_noaudio_m6.csv`, 30 câu VIVOS mới, 06/12 21:11): mất 0, Linh đọc thay 29/30, TTS P50 / P95 / max **3486 / 6333 / 6843 ms** (trước 6005 / 8046 / 8198). Hôm đó HoaiMy trả `NoAudioReceived` sau khoảng 2,9 s, tức là sau mốc hedge 2,5 s, nên yêu cầu thứ hai vẫn được gửi rồi bị hủy ngay. 8/30 câu có yêu cầu đầu treo tới giới hạn 5 s, nên mất 5,8–6,8 s. (e) Linh vẫn nhanh hơn nhiều (0,49 s), nên là mặc định của Anh → Việt.
- (e) đọc đúng những câu của (d) (110/110 câu trùng văn bản) mà không hỏi Edge: không mất câu nào, 0,49 s.
- **Dạng chữ không phải nguyên nhân:** gửi lại 20 câu VIVOS đã lỗi sau khi thêm chữ hoa và dấu câu (vibert-capu): lỗi 19/20, so với 17/20 khi giữ nguyên; câu mới: 14/20 so với 17/20 (`results/tts_textform.csv`). Bản dịch Argos có đủ chữ hoa, dấu câu vẫn lỗi 45/55.
- Khoảng cách giữa các lần gọi (liền nhau, 5 s, 30 s) cũng không ảnh hưởng (`results/tts_probe_spacing_fresh.csv`).

**Giọng macOS như một engine** (`eval/macos_tts_bench.py`, `results/tts_macos_m6.csv`; 30 câu ngắn + 30 câu dài mỗi giọng; không tính lần gọi đầu):

| Giọng | Câu ngắn P50 / P95 | Câu dài (22–49 từ) P50 / P95 | Lỗi |
|---|---|---|---|
| Linh (vi) | 432 / 437 ms | 471 / 480 ms | 0/60 |
| Samantha (en-US) | 698 / 710 ms | 741 / 783 ms | 0/60 |
| Daniel (en-GB) | 548 / 562 ms | 589 / 622 ms | 0/60 |

- `say` ghi WAV 22,05 kHz, mono, 16 bit; app đổi sang 48 kHz stereo cho BlackHole trong 0,3–2,9 ms.
- Giọng tiếng Anh offline dùng được trên máy này: Samantha, Daniel, Karen, Moira, Tessa, Rishi, Aman, Tara, Kathy, Fred, Ralph, Junior, Eddy, Flo, Reed, Sandy, Shelley, Rocko, Grandma, Grandpa. Các giọng còn lại (Bad News, Bells, Zarvox…) là giọng hiệu ứng. Giọng "Enhanced/Premium" phải tải thêm trong System Settings, app không giả định có sẵn.

### Đo độ trễ trong app thật

`--latency-log PATH` (mặc định tắt) ghi thêm vào `PATH` một dòng CSV cho mỗi đoạn. Mỗi dòng gồm:
- `session_id`, `segment_id`, `status` (`played` / `dropped`) và lý do khi bị bỏ, ví dụ `no_speech` (bộ lọc chặn câu ma, `detail` ghi `blacklist: …`), `mt_error`, `tts_error`, `overload`;
- cấu hình đã thật sự chạy: model ASR (ghi `small` nếu đang dùng dự phòng), VAD, bộ lọc, bộ khôi phục, bộ dịch;
- các mốc `speech_end … first_audio_out` và thời gian từng khâu (ms), kể cả thời gian chờ trong hàng đợi;
- `e2e_ms`, số từ, chữ tiếng Việt và bản dịch.

File được ghi từ luồng worker, không bao giờ từ callback âm thanh. Nếu không ghi được file thì app báo một lần, phiên vẫn chạy tiếp. Cờ này dùng được với cả CLI lẫn giao diện:

```sh
LOG=~/gr2_manual/latency_cli_$(date +%Y%m%d_%H%M).csv
uv run audio-translator --cli --latency-log "$LOG"
uv run audio-translator --latency-log "$LOG"
uv run python eval/latency_report.py "$LOG"
```

- Mỗi lần chạy dùng một file mới có ngày giờ trong tên, để không ghi đè log cũ.
- Lệnh thứ hai mở giao diện; lệnh thứ ba ở trên dùng CLI.
- `latency_report.py` in TB / P50 / P95 / max từng khâu, số đoạn bị bỏ và mức đèn; thêm `--markdown` để in dạng bảng.
- Cột `pair` (cột cuối, ví dụ `vi-en`) ghi cặp ngôn ngữ của phiên; log cũ không có cột này vẫn đọc được, và dòng mới ghi tiếp vào log cũ không làm lệch cột.
- Cột `asr_threads` (ngay trước `pair`) ghi số luồng CPU mà model nhận dạng thật sự dùng; `latency_report.py` in nó trên dòng `config:`. Mặc định là 4 (CTranslate2 tự chọn); `--asr-threads N` (CLI và giao diện) đổi số này. Xem mục 6.4.
- Cột `asr_decode` cho biết giới hạn giải mã có được bật không (`base` = tắt). Cột `asr_anti_stall` ghi chống kẹt thật sự chạy trong phiên đó (`off`, `c4a`, `c4b` hoặc `custom`; chỉ ghi tên preset khi limiter thật sự được gắn vào model). `latency_report.py` in dòng `anti-stall per session: 1=off, 2=c4b, …`.
- **zsh:** khối lệnh trong README không có chú thích `#`, nên dán thẳng vào zsh được. Nếu tự thêm chú thích vào lệnh, zsh sẽ coi `#` là tham số (trừ khi đã chạy `setopt interactivecomments`).

Kịch bản thử thật (CLI, Google Meet, môi trường ồn; mỗi kịch bản 10 câu chuẩn bị sẵn): [docs/manual_test.md](docs/manual_test.md). File log chứa nguyên văn lời nói, nên để **ngoài repo**.

### Bảng thuật ngữ (tên riêng)

**Vấn đề:** tên riêng bị dịch theo nghĩa từng chữ. Ví dụ "Đại học Bách khoa Hà Nội" bị Argos dịch thành "University of Hanoi Encyclopedia", còn "Trần Trung Nghĩa" thành "Chen Yi".

**Cách làm** (bật mặc định):
- Trước khi dịch, mỗi thuật ngữ trong bảng được thay bằng một placeholder (`ZQX1`, `ZQX2`…).
- Dịch xong, mỗi placeholder phải còn nguyên đúng một lần; khi đó nó được thay bằng tên tiếng Anh chính thức.
- Nếu một placeholder bị mất hoặc biến dạng, câu đó được dịch lại không dùng bảng. Placeholder không bao giờ lọt ra bản dịch hay giọng đọc.
- Câu không chứa thuật ngữ nào được dịch y như trước.

**Kết quả đo** (`results/mt_glossary_vi_en_reviewed.csv`, bộ 27 câu `eval/data/mt_glossary_vi_en.tsv`; **tham chiếu đã được tác giả duyệt ngày 2026-11-16**; số trước khi duyệt ở `results/mt_glossary_vi_en.csv`):

| Bộ dịch | Thuật ngữ dịch đúng | BLEU bộ thuật ngữ |
|---|---|---|
| Argos | 0% → 100% | 20,0 → 58,1 |
| NLLB-600M | 12% → 100% | 28,3 → 58,9 |
| M2M100-418M | 8% → 100% | 27,3 → 56,4 |

- 0 placeholder lọt ra.
- FLEURS 100/100 câu giống hệt trước; mt_custom (đã duyệt) có BLEU tăng: Argos 42,5 → 44,4, NLLB 51,2 → 53,6, M2M100 44,6 → 47,2.
- Khi duyệt, bản dịch không đổi; điểm BLEU của bộ thuật ngữ đổi chỉ vì sửa 6 câu tham chiếu (trước khi duyệt Argos là 18,6 → 57,9).
- Bước khớp tốn khoảng 0,004 ms mỗi câu.
- Google: không đo được (bị chặn vì gọi quá nhiều).

**Hạn chế:**
- Câu có placeholder đôi khi thiếu mạo từ hoặc giới từ quanh tên, ví dụ "I'm School of Information and Communication Technology…", "…student School of…". Tên vẫn đúng, nhưng câu kém tự nhiên hơn.
- Câu có hai thuật ngữ có thể bị đổi quan hệ giữa chúng. Ví dụ "Trường CNTT&TT **thuộc** Đại học Bách khoa Hà Nội" được dịch thành "… **is** Hanoi University of Science and Technology".
- Bảng chỉ dành cho tên riêng. Các cụm thường như "đồ án tốt nghiệp" hay "giảng viên hướng dẫn" không có trong bảng mặc định.
- Hướng mở rộng (chưa làm): placeholder kèm danh từ loại, ví dụ "trường ZQX1", để bộ dịch giữ được mạo từ, giới từ và quan hệ.

**Thêm thuật ngữ:**
- Sửa `src/audio_translator/glossary_vi_en.tsv` (Việt → Anh), `glossary_en_vi.tsv` (Anh → Việt) hoặc `glossary_vi_{fr,zh,ja,ko}.tsv`, hoặc tạo file riêng rồi chạy `uv run audio-translator --glossary ~/thuat_ngu.tsv`. File riêng cộng thêm vào và ghi đè các mục trùng.
- Mỗi dòng là `tên ở ngôn ngữ nguồn<TAB>tên ở ngôn ngữ đích`. Dòng bắt đầu bằng `#` là chú thích.
- **File riêng dùng cho cặp nào:** nếu dòng đầu là `# pair: en-vi` thì file chỉ dùng cho cặp đó; với cặp khác, file bị bỏ qua kèm một dòng INFO. File không có dòng này dùng cho cặp mà app được mở với (`--source/--target` trong CLI; Việt → Anh trong giao diện), đúng như trước đây. `--glossary` ghi được nhiều lần, ví dụ mỗi cặp một file.
- Bảng chỉ dành cho **tên riêng** (người, trường, tổ chức), và mỗi tên phải có **ít nhất 3 âm tiết**. Muốn nhận tên ngắn hơn thì ghi `short_ok` ở cột thứ 3. Quy tắc này chặn các từ chung chung như "bách khoa" hay "Hà Nội".
- Khớp không phân biệt hoa thường, có tính dấu, chỉ khớp nguyên từ, cụm dài nhất được ưu tiên.
- **Cách viết thay thế:** nhiều tên nguồn có thể trỏ về cùng một tên đích. Ghi `alias` ở cột thứ 3 cho cách viết sai mà Whisper hay dùng: dòng đó vẫn được khớp và dịch như thuật ngữ, nhưng không bao giờ được đưa cho Whisper làm gợi ý. Bảng Anh → Việt có sẵn `Tran Chung Nghia → Trần Trung Nghĩa` (alias), vì Whisper nghe "Trung" thành "Chung" ở mọi bản ghi (mục [Tên riêng khi nhận dạng tiếng Anh](#tên-riêng-khi-nhận-dạng-tiếng-anh)).
- **Dạng sở hữu (chỉ bảng có nguồn tiếng Anh):** một từ đứng trước từ cuối của thuật ngữ được phép mang `'s` hoặc `’s`. Ví dụ "Hanoi's University of Science and Technology" (cách Whisper hay viết) khớp "Hanoi University of Science and Technology", và cả cụm được thay. Sau từ cuối thì như trước: "HUST's lab" khớp "HUST", phần "'s lab" để bộ dịch lo. Không khớp nhầm: "Hanoi's universities…" (số nhiều), "the university's science…", "Hanois…", "Hanoi' …", "hustle", "host's". Bảng Việt → Anh không đổi.
- **Viết tắt có dấu chấm (chỉ bảng có nguồn tiếng Anh, từ 10/12):** thuật ngữ viết tắt trong bảng (một từ, từ 3 chữ cái, có ít nhất 2 chữ hoa, như `HUST`, `SoICT`) cũng khớp khi Whisper viết có dấu chấm giữa các chữ cái: "S.O.I.C.T.", "H.U.S.T". Phần được thay dừng ở chữ cái cuối, nên dấu chấm cuối câu vẫn giữ. Dạng hai chữ cái như "U.S.", "a.m.", "e.g." không bao giờ được xét. Kiểm tra: 0 thay đổi trên 647 câu tham chiếu FLEURS và 11.429 chữ FLEURS do Whisper viết (có "U.S.", "A.D.", "A.I.", "A.S.U.S."), 0 trên 33 câu bench dịch; chỉ đổi ở 3 chỗ "S.O.I.C.T" thật trong bản ghi và log của tác giả.
- Dòng lỗi trong file riêng sẽ bị bỏ qua, kèm cảnh báo vàng ghi file:dòng. Đường dẫn không tồn tại thì app không cho bắt đầu phiên.
- Tắt bảng bằng `--no-glossary`.
- Cột `glossary` của `--latency-log` ghi các thuật ngữ đã dùng cho từng đoạn, hoặc `fallback`.

### Tên riêng khi nhận dạng tiếng Anh

**Vấn đề:** `small.en` không biết các tên Việt trong bảng thuật ngữ, nên viết theo âm. Ví dụ:
- "Trần Trung Nghĩa" → "Chanchung Nia";
- "Trần Hải Anh" → "Chen Hayang";
- "HUST" → "host";
- "SoICT" → "SOICD".

Bảng thuật ngữ chỉ thay được tên khi Whisper viết đúng. Phép đo dùng 44 bản ghi giọng tác giả: 22 câu × 2 lần, có 36 lần nhắc tên trong bảng (`eval/record_names.py`). Bản ghi không nằm trong repo, chỉ có số tổng (`results/asr_names_en.csv`). Không gợi ý, app chỉ tìm được **16/36** tên.

**Khớp dạng sở hữu `'s` (giữ lại, bật cho bảng có nguồn tiếng Anh):**
- Whisper hay viết "Hanoi's University of Science and Technology", và giờ bảng khớp được dạng này (mục [Bảng thuật ngữ](#bảng-thuật-ngữ-tên-riêng)).
- Tên tìm được tăng 12 → 16/36 trên bản ghi sạch, 7 → 10/36 khi thêm nhiễu DEMAND 10 dB.
- 0 tên sai mới. FLEURS: không đoạn nào đổi.
- Bench thuật ngữ Anh → Việt (Argos, `zqx`) chạy lại với dạng `'s`: **giống hệt trước**. Thuật ngữ đúng 100%, giữ chỗ còn nguyên 23/23, 0 rò rỉ, câu không có thuật ngữ giữ nguyên 9/9, 24/24 và FLEURS 100/100, BLEU FLEURS 32,96; 24/24 bản dịch mẫu không đổi.

**Gợi ý thẳng cho Whisper (`--asr-hints hotwords` / `prompt`, chỉ để thử, không bật mặc định).** Hai cách đưa các tên trong bảng thuật ngữ cho Whisper ngay từ lượt đầu:
- `hotwords`: danh sách tên.
- `prompt`: một câu chứa các tên (`initial_prompt`).

Khi có gợi ý, mỗi lần giải mã vẫn giữ trần 224 token thực. Kết quả có trần và không trần giống hệt nhau trên 44/44 bản ghi; trên FLEURS là 299/300 câu với `prompt`. Câu khác duy nhất có một lượt thử lại ở temperature 0,2, và cả hai bên đều không chạm trần.

Số đo: `small.en`, Silero, bộ lọc câu ma của app, seed 0, chạy lần lượt trên M6. Các file:
- `results/asr_names_en.csv`: bản ghi;
- `results/asr_fleurs_en_{demand,musan}_hints.csv`: FLEURS en, 100 câu;
- `results/short_phrases_en_small.en_hints.csv`: câu ngắn.

| Tiêu chí (plan `plan-en-asr-hotwords.md` §13) | Tắt | `hotwords` | `prompt` |
|---|---|---|---|
| Tên tìm được (trên 36), bản ghi sạch / DEMAND 10 dB (cần +20 điểm) | 16 / 10 | **28 / 27** (+33 / +47) | **30 / 29** (+39 / +53) |
| WER FLEURS chuẩn hóa, sạch / DEMAND 10 dB (tệ hơn tối đa 0,2) | 6,43 / 8,46 | 7,19 / 9,86 ✗ | 7,06 / 9,28 ✗ |
| Tên bị chèn vào câu FLEURS, DEMAND sạch / 10 / 5 dB (cần 0) | 0 / 0 / 0 | 4 / 6 / 4 ✗ | 2 / 2 / 0 ✗ |
| Tên bị chèn vào câu FLEURS, MUSAN 10 / 5 dB | 0 / 0 | 7 / 9 ✗ | 1 / 1 ✗ |
| Câu ma trên đoạn chỉ có nhiễu, DEMAND 10 / 5 dB | 15 / 16 | 21 / 25 ✗ | 9 / 9 |
| Câu ma đọc lại gợi ý, DEMAND 10 / 5 dB | 0 / 0 | **10 / 11** ✗ | 0 / 0 |
| Câu ma, MUSAN 10 / 5 dB | 0 / 0 | 0 / 0 | 0 / 0 |
| ASR P50 mỗi đoạn FLEURS, sạch / 10 dB (tối đa +10%) | 1132 / 1139 ms | +7% / +10,4% ✗ | +5% / +2% |
| ASR lâu nhất trên đoạn chỉ có nhiễu, DEMAND 10 / 5 dB (không được tệ hơn) | 1,2 / 2,2 s | 4,1 / 5,9 s ✗ | 5,1 / 8,4 s ✗ |
| ASR lâu nhất trên đoạn chỉ có nhiễu, MUSAN 5 dB | 1,0 s | 1,1 s | 5,4 s ✗ |
| ASR P50 mỗi bản ghi, sạch / 10 dB (tối đa +10%) | 979 / 985 ms | +4,4% / +4,7% | +4,6% / +4,3% |
| ASR lâu nhất trên bản ghi, sạch / 10 dB | 5,1 / 6,1 s | 2,1 / 4,4 s | 2,1 / 3,0 s |
| Tên trong bảng xuất hiện ở 10 bản ghi câu bẫy | 0 | 0 | 0 |
| Chữ của tên ("Tran") xuất hiện ở câu bẫy, sạch / 10 dB | 0 / 0 | 2 / 1 | 2 / 1 |
| Tên sai ở 34 bản ghi có tên, sạch / 10 dB | 0 / 0 | 1 / 1 | 2 / 2 |

**Kết luận: cả hai cách đều không đạt, nên mặc định giữ `off`.** Cả hai cách tìm được nhiều tên hơn hẳn, nhưng:
- **`hotwords` đọc lại danh sách gợi ý.**
  - Trên đoạn chỉ có nhiễu, Whisper viết "Hanoi University of Science and Technology, Vietnam National University, Tran Hai Anh" (10–11 câu mỗi mức nhiễu).
  - Trong một câu FLEURS sạch, một đoạn ngắn 0,66 s cũng thành nguyên danh sách đó. Không gợi ý thì Whisper nghe đoạn này là "Thank you." và bộ lọc bỏ đi.
  - Cách này bị loại.
- **`prompt` không đọc lại gợi ý trên đoạn chỉ có nhiễu, nhờ bộ lọc.** Tắt lọc thì có 5 câu như vậy ở DEMAND 5 dB, ví dụ "A talk by Tran Hai Anh with Tran Hai Anh.".
  - Cách này vẫn chèn tên vào câu thật, ở mọi mức nhiễu. Ví dụ: "Hanoi University, located in Flagstaff, Arizona.", "Tran Hai Anh with Tran Hai Anh", "Hanoi University of Vietnam National University of Vietnam National University of Vietnam".
  - Lần nhận dạng lâu nhất trên nhiễu tăng lên 8,4 s: năm lần thử, mỗi lần 88–134 token. Trần 224 token không chặn được trường hợp này; không có trần thì mất 9,7 s.

**Ghi nhận thêm trên bản ghi:**
- **"Trung" luôn ra "Chung"** ở mọi chế độ, kể cả có gợi ý ("Tran Chung Nghia"). Vì vậy "Trần Trung Nghĩa" chưa lần nào được nhận đúng.
- **"train" ra "Tran"** ở câu bẫy t05 ("Can you check the Tran schedule for me?"), cả hai lần ghi, với cả hai cách gợi ý. "Tran" không phải thuật ngữ nên không thành tên sai, nhưng câu bị hỏng. Cột `hint_words_traps` đếm các trường hợp này.
- **Nhầm người** (`prompt`, n02-2): nói "Trần Trung Nghĩa" mà ra "Tran Hai Anh".
- **Bản ghi n03-1 nghe giống có nói tên.** Với gợi ý, bản ghi này (11,6 s) mở đầu bằng "My supervisor is Tran Hai Anh". Không gợi ý thì phần đó bị bộ lọc bỏ, vì Whisper không chắc (avg_logprob < −1, giống n04). Nhiều khả năng câu đó được nói thật, nên lần "tên sai" này cần nghe lại để xác nhận.
- **Câu ngắn:** có gợi ý thì "Okay." thành "OK." (4/48 với `hotwords`, 5/48 với `prompt`). Câu vẫn được dịch, không có tên nào bị chèn; không gợi ý thì 0/48 câu bị bỏ.

**"Ha Noi":** Whisper chưa lần nào viết "Ha Noi" tách hai chữ: 0/8 bản ghi có Hà Nội, ở mọi chế độ. Vì vậy không thêm mục "Ha Noi" vào bảng. Câu "I live in Hanoi with my family." được dịch có "Hà Nội" ở 2/2 bản ghi.

**Ước lượng hai lượt có kiểm chứng (06/12, trước khi làm; quyết định làm ngày 09/12).**

Cách làm:
1. **Lượt 1:** nhận dạng không gợi ý, như hiện nay.
2. **Kích hoạt:** chỉ khi chữ lượt 1 có một cụm gần giống một thuật ngữ mà bảng chưa tìm thấy. Gần giống nghĩa là một trong hai điều sau:
   - cùng khóa âm, khóa dài ít nhất 4 ký tự. Khóa âm: nguyên âm → V, tr/ch/j → C, bỏ phân biệt hữu thanh, h giữa từ câm, ký tự lặp gộp lại. Ví dụ "Chanchung Nia" và "Tran Trung Nghia" cùng khóa;
   - chữ giống nhau ≥ 0,85.
3. **Lượt 2:** nhận dạng lại đoạn đó với gợi ý.
4. **Chỉ nhận lượt 2** khi nó chứa đúng thuật ngữ đó, không thêm thuật ngữ nào khác, và phần còn lại giống lượt 1 ≥ 0,80. Ngược lại giữ lượt 1.

Ước lượng trên dữ liệu đã có (`eval/two_pass_sim.py`, `results/asr_names_two_pass_sim.csv`): không chạy Whisper mới. Lượt 1 là chữ của chế độ tắt; lượt 2 là chữ của `prompt` trên cùng đoạn và cùng seed; thời gian thêm là thời gian ASR của lượt 2. Các ngưỡng được chốt trước khi xem kết quả FLEURS.

| Dữ liệu | Kích hoạt | Nhận lượt 2 | Tên tìm được | Tên sai | WER | ASR P50 |
|---|---|---|---|---|---|---|
| Bản ghi sạch (44) | 13 | 9 | 16 → **25** (+25 điểm) | 0 → 0 | 21,7 → 16,0 | 979 → 1041 ms (+6,3%) |
| Bản ghi DEMAND 10 dB | 17 | 12 | 10 → **22** (+33 điểm) | 0 → 0 | 30,9 → 25,4 | 984 → 1109 ms (+12,7%) |
| Câu bẫy (10 × 2 điều kiện) | 2 + 2 ("host" ở t01) | 0 | – | 0 | không đổi | |
| FLEURS + DEMAND sạch / 10 / 5 dB (366 đoạn có lời) | 0 / 0 / 0 | 0 | – | 0 | không đổi | không đổi |
| FLEURS, đoạn chỉ có nhiễu (31 câu ma) | 0 | 0 | – | – | – | – |

- **Thời gian thêm:** khoảng 1,0 s cho mỗi đoạn bị kích hoạt, vì lượt 2 chạy sau lượt 1. Trong cuộc gọi, phần này chỉ rơi vào câu nghe giống tên.
- **Lượt 2 bị từ chối** (4 bản ghi sạch, 5 ở 10 dB):
  - n01 (cả hai lần ghi, cả hai điều kiện): lượt 2 viết "Tran Chung Nghia", không đúng thuật ngữ;
  - t01 (câu bẫy): lượt 2 vẫn là "host";
  - n12-1 ở 10 dB: lượt 2 sửa cả "SoICT" lẫn "HUST" ("Boost" → "HUST"). Cả hai đều đúng, nhưng quy tắc "không thêm thuật ngữ khác" vẫn từ chối.
- **Hai lần tên sai của `prompt` không xảy ra:** lượt 1 của n02-2 và n03-1 không có cụm nào gần thuật ngữ, nên lượt 2 không chạy.
- **Độ nhạy:** với ngưỡng lỏng hơn (khóa ≥ 3 ký tự, chữ ≥ 0,75), FLEURS kích hoạt 5 / 5 / 6 đoạn, vẫn 0 đoạn được nhận, mỗi đoạn tốn khoảng 1,3–1,6 s.
- **Hạn chế:**
  - Khóa âm được thiết kế khi đã nhìn vài lỗi của chính các bản ghi này, nên số tên sửa được có phần lạc quan. FLEURS là phép kiểm độc lập, nhưng chỉ kiểm được việc kích hoạt nhầm.
  - Lượt 2 trong ước lượng dùng gợi ý đủ 7 thuật ngữ. Bản thật có thể chỉ gợi ý thuật ngữ gần giống; trường hợp này chưa đo.
  - Lượt 2 lấy lại chữ của lần chạy `prompt` sẵn có trên cùng âm thanh, không chạy lại riêng. Bản thật dùng cùng gợi ý thì lẽ ra cho cùng chữ, nhưng chưa kiểm.

**Kiểm chứng hai lượt trong app (`--asr-hints verify`, mặc định của Anh → Việt từ 09/12; plan §16).** Luật giống phần ước lượng ở trên, với các thay đổi theo quyết định ngày 09/12 và 10/12:
- **Lượt 2 chỉ gợi ý thuật ngữ gần giống** (`A talk about HUST.`). Bench đo thêm cách gợi ý đủ 7 thuật ngữ (`verify_all`).
- **Cho phép thêm một thuật ngữ khác** nếu nó thay đúng chỗ một cụm của lượt 1 có khóa âm giống ≥ 0,75, ví dụ "SOICD is part of Boost." → "SoICT is part of HUST." (n12). Thuật ngữ chèn vào chỗ không có gì ở lượt 1 vẫn bị từ chối.
- **Bỏ qua lượt 2 khi đang dồn việc:** khi đèn báo đã vàng hoặc đỏ vì hàng chờ nhận dạng, tức có câu khác đang chờ hoặc lượt 1 đã mất hơn 3 s. Luật này dùng chung ngưỡng với đèn.
- **Không được làm mất thuật ngữ lượt 1 đã có** (thêm ngày 10/12, sau lượt thử thật): lượt 2 phải giữ mọi thuật ngữ mà lượt 1 đã tìm được, đủ số lần, so theo tên tiếng Việt (cách viết thay thế vẫn tính). Nếu không, lượt 2 bị từ chối với lý do `term_lost: …`. Ca gốc là đoạn 5 của lượt thử: lượt 1 "Chun-Hai Aang teaches us SOICT", lượt 2 "Tran Hai Anh teaches us S.O.I.C.T.". Khi bảng chưa khớp dạng có dấu chấm, bản dịch được tên Trần Hải Anh nhưng mất SoICT.
- **Ghi log:** 5 cột `asr_verify` (`accepted` / `rejected` / `skipped`), `asr_verify_reason`, `asr_verify_terms` (`thuật ngữ<-cụm`), `asr_verify_ms` và `asr_verify_other` (chữ của lượt không dùng). Lý do từ chối theo thứ tự kiểm: `empty`, `term_missing: …`, `term_lost: …`, `other_term: …`, `rest_changed: 0,xx`; lý do bỏ qua: `busy: …`. Nhật ký kỹ thuật cũng có một dòng `name check …` cho mỗi đoạn được kiểm.

Đèn "nghe không rõ" chỉ tính thời gian lượt 1, nên lượt 2 không tự làm đèn vàng.

**Kết quả trên bộ thiết kế** (09/12; 44 bản ghi đã dùng để chọn luật, nên số này chỉ để kiểm tra code; quyết định dựa trên bộ mới ở dưới. File `results/asr_names_en_verify_design.csv`):

| Bản ghi, sạch / DEMAND 10 dB | Tắt | `verify` (chỉ thuật ngữ gần giống) | `verify_all` (đủ 7 thuật ngữ) |
|---|---|---|---|
| Tên tìm được (trên 36) | 16 / 10 | **27 / 25** (+31 / +42 điểm) | **27 / 26** (+31 / +44 điểm) |
| Tên sai (34 bản ghi có tên + 10 câu bẫy) | 0 / 0 | 0 / 0 | 0 / 0 |
| Bản ghi chạy lượt 2 / được nhận | – | 13 / 11 và 17 / 15 | 13 / 11 và 17 / 15 |
| Câu bẫy chạy lượt 2 / được nhận | – | 2 / 0 và 2 / 0 | 2 / 0 và 2 / 0 |
| Thời gian lượt 2 (trung bình mỗi bản ghi được kiểm) | – | 964 / 969 ms | 977 / 986 ms |
| ASR P50 mỗi bản ghi | 927 / 956 ms | 1021 / 1085 ms | 1006 / 1065 ms |
| WER chuẩn hóa | 21,7 / 30,9 | 15,4 / 23,1 | 14,9 / 23,7 |

- **Mọi lần từ chối là câu bẫy t01** ("Who will host the meeting tomorrow?"): lượt 2 vẫn viết "host", lý do `term_missing: HUST`. Mọi bản ghi có tên đã chạy lượt 2 đều được nhận.
- **Gợi ý gần giống giúp Whisper viết đúng "Trung":** với `A talk about Tran Trung Nghia.`, n01 ra "My name is Tran Trung Nghia." ở cả 4 bản ghi. Gợi ý đủ 7 thuật ngữ vẫn ra "Tran Chung Nghia", và chỉ được nhận nhờ cách viết thay thế mới trong bảng thuật ngữ.
- **Hai cách chỉ khác nhau ở n12-1 (10 dB):** "SOICD is part of Boost." Chỉ "SOICD" kích hoạt, vì "Boost" không đủ gần HUST. Gợi ý gần giống nên chỉ có SoICT, kết quả "SoICT is part of Boost.". Gợi ý đủ 7 thì ra "SoICT is part of HUST": HUST là thuật ngữ thêm, thay đúng chỗ "Boost", và được nhận theo luật mới.
- **Tên vẫn trượt (9 / 11 lần nhắc tên):** lượt 1 không có cụm nào đủ gần, nên lượt 2 không chạy.
  - "Chen Chung here/near" (n02, n03);
  - "MitoChanHang", "Little China", "Shanghai Aang" (n06);
  - "from whose" cho HUST (n09);
  - n04 bị bộ lọc ASR bỏ hết chữ (xem dưới).
- **Dao động giữa hai lần chạy:** ở n03-1 sạch, lượt 1 của lần chạy `verify` khác lần chạy tắt. Phần đầu mà Whisper không chắc ra "My spovio is 정하안" chứ không bị bộ lọc bỏ. Lượt 2 không chạy ở bản ghi này. Whisper giải mã lại bằng lấy mẫu (temperature > 0), và kết quả có lúc khác dù đã cố định seed.

**FLEURS** (100 câu tiếng Anh mỗi điều kiện, bộ lọc bật; `results/asr_fleurs_en_{demand,musan}_verify.csv`):

| Nhiễu | Chế độ | WER chuẩn hóa | ASR P50 (ms) | Chạy lượt 2: có lời / chỉ nhiễu | Nhận lượt 2 | Câu ma |
|---|---|---|---|---|---|---|
| DEMAND sạch / 10 / 5 dB | tắt | 6,43 / 8,46 / 11,58 | 1145 / 1122 / 1147 | – | – | 0 / 15 / 16 |
| | `verify` | giống tắt | 1189 / 1223 / 1187 | 0 / 0 | 0 | giống tắt |
| | `verify_all` | giống tắt | 1215 / 1209 / 1189 | 0 / 0 | 0 | giống tắt |
| MUSAN 10 / 5 dB | tắt | 8,78 / 12,49 | 1160 / 1171 | – | – | 0 / 0 |
| | `verify` | 8,78 / 12,67 | 1162 / 1180 | 0 / 0 | 0 | 0 / 0 |
| | `verify_all` | 8,78 / 12,49 | 1185 / 1198 | 0 / 0 | 0 | 0 / 0 |

- Không đoạn FLEURS nào kích hoạt lượt 2. Ở DEMAND, chữ giống hệt chế độ tắt ở từng đoạn, mọi mức nhiễu.
- MUSAN 5 dB, `verify`: WER khác vì đúng một đoạn (đoạn 64), cũng do lấy mẫu khi giải mã lại, lượt 2 không chạy. Lần chạy tắt ra chữ rỗng sau 6 lần thử; lần chạy `verify` ra "F-T-I-O-L." sau 3 lần thử.
- P50 tăng 0,2–9 % dù lượt 2 không chạy lần nào. Phần việc thêm thật sự chỉ là bước tìm cụm gần giống: p50 4,4 ms, tối đa 14 ms mỗi đoạn (đo trên 1873 chữ FLEURS), chưa tới 1 % thời gian ASR. Phần chênh còn lại là dao động thời gian giữa các lần chạy.

**Cách viết thay thế "Tran Chung Nghia" → "Trần Trung Nghĩa".** Đề xuất đặt trong bảng có sẵn (`glossary_en_vi.tsv`), không phải file `--glossary` riêng:
- tên này đã có trong bảng;
- cách viết thay thế là một tên ba chữ mà câu tiếng Anh thường không có;
- để ở file riêng thì cấu hình mặc định sẽ không có nó.

Kiểm tra khớp nhầm:
- 0 lần trong 647 câu tham chiếu FLEURS tiếng Anh và trong khoảng 9.500 chữ FLEURS do Whisper viết (mọi file đoạn của các bench gợi ý).
- Trong chữ của các bản ghi, mục này chỉ khớp ở câu có nói tên này (n01–n03), không khớp ở câu bẫy nào.
- Bench thuật ngữ Anh → Việt (Argos, `zqx`) có mục mới: **giống hệt trước** (thuật ngữ đúng 100 %, 23/23 giữ chỗ, 0 rò rỉ, BLEU FLEURS 32,96).

**Bộ lọc ASR bỏ lời người Việt nói tiếng Anh (chỉ đo, chưa đổi gì).**
- **Bản ghi tên** (44 bản ghi, chế độ tắt): bộ lọc bỏ chữ ở 3 bản ghi sạch và 2 bản ghi 10 dB. Trong đó 2 / 1 bản ghi mất hết chữ, câu không được dịch.
  - Mọi lần bỏ đều vì avg_logprob < −1: Whisper không chắc.
  - Mọi lần đều rơi vào câu "My supervisor is Tran Hai Anh" (n04-1, n04-2, và phần đầu n03-1). Whisper nghe thành "My superior is Chantai Ain.", "My spovio is chun hai aan", …
- **Log các phiên app Anh → Việt thật** (06/12, 13 đoạn): 0 đoạn bị bỏ hết. Log chỉ ghi đoạn mất hết chữ, không ghi khi bộ lọc bỏ một phần.
- `verify` không cứu được các câu này: lượt 1 rỗng thì không có gì để so.

**Bộ mới để quyết định** (`record_names.py --set verify`, `~/gr2_manual/names_en_verify/`, 12 câu × 2 lần ghi):
- 8 câu có tên trong ngữ cảnh mới (v01–v08);
- 4 câu bẫy mới (t06–t09).

Các câu được viết trước khi chạy bất kỳ phép đo nào trên chúng. Tiêu chí để bật `verify` mặc định, chốt trước khi ghi: tên tìm được +15 điểm trở lên trên bộ mới; 0 tên sai mới; FLEURS 0 đoạn được nhận lượt 2; câu ma không tăng; ASR P50 trên FLEURS tăng tối đa 10 %.

```sh
uv run python eval/record_names.py --set verify --input "<micro>"
uv run python eval/record_names.py --set verify --check
caffeinate -i uv run --group eval python eval/names_bench.py --clips-dir ~/gr2_manual/names_en_verify \
    --noise-dir ~/data/demand_ch01 --snrs clean,10 --hint-modes off,verify,verify_all \
    --out results/asr_names_en_verify.csv
```

**Kết quả trên bộ mới (09/12): cả hai cách đều đạt năm tiêu chí** (`results/asr_names_en_verify.csv`; 18 lần nhắc tên, v06 có hai tên):

| Sạch / DEMAND 10 dB | Tắt | `verify` (gần giống) | `verify_all` (đủ 7) |
|---|---|---|---|
| Tên tìm được (trên 18) | 5 / 5 | **13 / 9** (+44 / +22 điểm) ✓ | **12 / 10** (+39 / +28 điểm) ✓ |
| Tên sai (16 bản ghi có tên + 8 câu bẫy) | 0 / 0 | 0 / 0 ✓ | 0 / 0 ✓ |
| Bản ghi có tên chạy lượt 2 / được nhận | – | 8 / 8 và 7 / 4 | 8 / 7 và 7 / 5 |
| Câu bẫy chạy lượt 2 / được nhận | – | 6 / 0 và 6 / 0 | 6 / 0 và 6 / 0 |
| Thời gian lượt 2 (trung bình) | – | 968 / 992 ms | 1036 / 1023 ms |
| ASR P50 mỗi bản ghi | 873 / 900 ms | 1843 / 1867 ms | 1956 / 1908 ms |
| WER chuẩn hóa | 30,1 / 33,0 | 18,9 / 28,2 | 20,9 / 27,7 |
| FLEURS: đoạn được nhận lượt 2 / câu ma | 0 / – | 0 / không đổi ✓ | 0 / không đổi ✓ |
| ASR P50 FLEURS, DEMAND sạch / 10 / 5 dB và MUSAN 10 / 5 dB (tối đa +10 %) | – | +3,8 / +9,0 / +3,5 % và +0,2 / +0,8 % ✓ | +6,1 / +7,8 / +3,7 % và +2,2 / +2,3 % ✓ |

- **Câu bẫy:** 6/8 bản ghi chạy lượt 2, và cả 6 đều bị từ chối (`term_missing`):
  - "the train in" (t07) gần "Tran Hai Anh";
  - "a national university" (t08) gần "Vietnam National University";
  - "University of Science and Technology" (t09) gần tên đầy đủ của HUST.

  Lượt 2 giữ nguyên câu, trừ t09-2 ở 10 dB với `verify`: "…in Holland." thành "…in Hanoi.". Lượt này bị từ chối vì thiếu thuật ngữ, nên câu cuối cùng không bị đổi. Câu t06 ("bank heist") không kích hoạt.
- **Bản ghi có tên bị từ chối** (`rest_changed`):
  - `verify`, 10 dB: v03-1, v03-2, v04-1;
  - `verify_all`, 10 dB: v03-1, v04-1;
  - `verify_all`, bản sạch: v06-2.

  Lượt 2 luôn có đúng tên. Hai lần nó còn sửa thêm từ khác cho đúng ("that's the day" → "yesterday", "dead lie" → "delay"), một lần làm sai đi ("our proper sources today"). Luật "phần còn lại gần như không đổi" khá chặt.
- **Bộ lọc ASR:** bỏ hết chữ của v06-2 ở 10 dB (avg_logprob). Tính cả hai bộ: có đoạn bị bỏ ở 3/68 bản ghi, mất hết chữ 2/68, ở cả bản sạch lẫn 10 dB.
- **Độ trễ:** mỗi câu chạy lượt 2 chậm thêm khoảng 1 s. Bộ này cố ý có nhiều tên và cụm gần giống tên, nên P50 mỗi bản ghi tăng gấp đôi. FLEURS không kích hoạt lần nào. Trong cuộc gọi, phần chậm thêm rơi vào câu nghe giống tên, kể cả câu thường như "the train in", nơi lượt 2 không đem lại gì.
- **`verify` hay `verify_all`:** bằng nhau, cùng 22 tên trên bộ mới, và 74 so với 75 trên cả hai bộ. `verify` (gợi ý gần giống) được chọn vì:
  - viết đúng "Tran Trung Nghia" mà không cần cách viết thay thế;
  - gợi ý ngắn hơn, lượt 2 nhanh hơn một chút;
  - ít tên khác để Whisper chèn vào.

**Quyết định (09/12): `verify` là mặc định của cặp Anh → Việt.**
- `verify_all`, `hotwords` và `prompt` vẫn chọn được bằng `--asr-hints`, nhưng chỉ để thử.
- Việt → Anh không bao giờ chạy lượt 2. So với main, phiên Việt → Anh giống hệt: chữ nhận dạng, bản dịch và cấu hình không đổi; log chỉ thêm cột `asr_hint` = `off` và 5 cột `asr_verify*` để trống.
- Cách viết thay thế "Tran Chung Nghia" vẫn nằm trong bảng mặc định, làm lớp dự phòng khi lượt 2 không chạy: hàng chờ đang dồn, lượt 2 bị từ chối, hoặc chính lượt 1 đã viết "Chung".

**Thử thật trong app (09/12, giọng tác giả, micro thật, `~/gr2_manual/latency_en_vi_20261209_2325.csv`):** 15 đoạn Anh → Việt, gồm 9 câu có tên (11 lần nhắc tên) và 6 đoạn câu bẫy.
- **Lượt 2 chạy 6 lần, không lần nào bị bỏ qua vì dồn việc:**
  - 3 lần được nhận, cả 3 sửa đúng: "SOICD" → SoICT, "Chun-Hai Aang" và "Zhenhai Aang" → Tran Hai Anh;
  - 3 lần bị từ chối, đều ở câu bẫy (`term_missing`).
- **Câu bẫy:** không có tên nào bị chèn.
- **Tên tìm được:** lượt 1 tìm được 3/11, sau lượt 2 là 5/11. Tính lại với cách khớp chữ viết tắt có dấu chấm thì 6/11.
- **Bỏ sót:** 5 lần nhắc tên không kích hoạt, vì Whisper nghe sai quá xa (xem hạn chế ở dưới).
- **Độ trễ:**
  - lượt 2 mất trung vị 925 ms (837–1464 ms);
  - nhận dạng một câu có chạy lượt 2: trung vị 1,87 s, so với 0,87 s ở câu không chạy;
  - e2e trung vị 3,0 s so với 2,0 s; e2e p50 cả phiên là 2,1 s.
- **Đèn đỏ ở đoạn 12** là vì câu dài 15 s (bị cắt), không phải vì hàng chờ, nên lượt 2 vẫn chạy, đúng như luật.
- **Bước 7 (câu "My supervisor is Tran Hai Anh."):** 0/3 lần bị mất hết chữ.
- **Một lượt 2 được nhận đã đổi "SOICT" thành "S.O.I.C.T."** Lúc đó bảng chưa khớp dạng có dấu chấm, nên câu dịch mất tên SoICT. Hai thay đổi xử lý ca này:
  - bảng khớp dạng có dấu chấm (10/12);
  - luật `term_lost` (10/12).

**Tính lại khi thêm luật `term_lost`** (trên chữ đã lưu, không chạy lại Whisper, cùng cách khớp của bảng):
- **Bộ thiết kế và bộ mới** (`verify`, `verify_all`, sạch và 10 dB): không bản ghi nào đổi.
  - Lượt 2 được nhận: thiết kế 10 / 14 (`verify`) và 10 / 14 (`verify_all`); bộ mới 8 / 4 và 7 / 5.
  - Tên tìm được: thiết kế 27 / 25 và 27 / 26 trên 36; bộ mới 13 / 9 và 12 / 10 trên 18.
  - Không có số nào thay đổi khi thêm luật.
  - Bộ thiết kế giờ có 10 / 14 lần nhận, thay vì 11 / 15 như lúc đo, vì n12-2 viết "S.O.I.C.T": bảng đã tìm thấy tên ngay ở lượt 1 nên lượt 2 không chạy.
- **Lượt thử thật:**
  - Với cách khớp hiện tại (có dạng dấu chấm), luật không đổi gì: 3 lượt 2 được nhận, 6/11 tên.
  - Với cách khớp như ngày thử, luật từ chối đoạn 5 (`term_lost: SoICT`): được nhận 3 → 2, tên tìm được vẫn 5/11. Câu giữ SoICT nhưng không có Trần Hải Anh.

**Hạn chế của `verify`:**
- **Câu bị kích hoạt chậm thêm khoảng 1 s** (thời gian của lượt 2), kể cả câu thường nghe giống tên mà lượt 2 không giúp gì ("the train in", "a national university"). Câu không kích hoạt chỉ tốn thêm khoảng 4 ms.
- **Khi đang dồn việc thì không sửa tên:** đèn đã vàng hoặc đỏ vì hàng chờ nhận dạng (có câu đang chờ, hoặc lượt 1 mất hơn 3 s), nên lượt 2 bị bỏ qua (`asr_verify` = `skipped`, lý do `busy: …`). Câu vẫn được dịch từ chữ của lượt 1.
- **Bộ lọc ASR có thể bỏ hết chữ của câu**, và khi đó `verify` không có gì để sửa: 2/68 bản ghi của tác giả, ở cả bản sạch lẫn 10 dB, đều là câu có tên "Tran Hai Anh" mà Whisper không chắc (avg_logprob < −1). Câu đó không được dịch.
- **Tên chỉ được sửa khi lượt 1 viết đủ gần.** Đây là hạn chế của `small.en` với giọng người Việt. Luật không được nới.
  - Trong bench: "Chen Chung here", "Christian Hang", "from whose" không kích hoạt, nên vẫn sai.
  - Trong lượt thử thật: 5/11 lần nhắc tên không kích hoạt: "Janshun Gia" (Trần Trung Nghĩa), "a post" (HUST), "Chantai Aang", "Shanghai Ain", "Chennai AIM" (Trần Hải Anh).
- **Luật "phần còn lại gần như không đổi" khá chặt:** ở 10 dB, nó từ chối 3 trong 7 bản ghi có tên đã chạy lượt 2, dù lượt 2 có đúng tên.

**Chạy lại:**

```sh
caffeinate -i uv run --group eval python eval/names_bench.py --noise-dir ~/data/demand_ch01 --snrs clean,10 \
    --hint-modes off,hotwords,hotwords_nocap,prompt,prompt_nocap --out results/asr_names_en.csv
caffeinate -i uv run --group eval python eval/asr_bench.py --corpus fleurs --fleurs-dir ~/data/fleurs_en \
    --language en --models small.en --vads silero --filters off,on --noise-dir ~/data/demand_ch01 \
    --snrs clean,10,5 --hint-modes off,hotwords,prompt,prompt_nocap \
    --segments-out results/asr_fleurs_en_demand_hints_segments.tsv --out results/asr_fleurs_en_demand_hints.csv
uv run --group eval python eval/two_pass_sim.py --segments results/asr_fleurs_en_demand_hints_segments.tsv \
    --out results/asr_names_two_pass_sim.csv
caffeinate -i uv run --group eval python eval/names_bench.py --noise-dir ~/data/demand_ch01 --snrs clean,10 \
    --hint-modes off,verify,verify_all --out results/asr_names_en_verify_design.csv
caffeinate -i uv run --group eval python eval/asr_bench.py --corpus fleurs --fleurs-dir ~/data/fleurs_en \
    --language en --models small.en --vads silero --filters on --noise-dir ~/data/demand_ch01 \
    --snrs clean,10,5 --hint-modes off,verify,verify_all \
    --segments-out results/asr_fleurs_en_demand_verify_segments.tsv --out results/asr_fleurs_en_demand_verify.csv
caffeinate -i uv run --group eval python eval/asr_bench.py --corpus fleurs --fleurs-dir ~/data/fleurs_en \
    --language en --models small.en --vads silero --filters on --noise-dir ~/data/musan/noise \
    --snrs 10,5 --hint-modes off,verify,verify_all \
    --segments-out results/asr_fleurs_en_musan_verify_segments.tsv --out results/asr_fleurs_en_musan_verify.csv
```

### Đèn báo cho người nói

Theo góp ý của giảng viên, app có một đèn **xanh / vàng / đỏ** để người nói biết lúc nào nên ngắt nghỉ, nói chậm lại, hoặc nói lại. Mục đích là để cuộc hội thoại không bị lỗi hay mất thông tin.

- Đèn **chỉ quan sát**: không thay đổi cách app cắt câu, nhận dạng, dịch hay phát.
- Đèn hiện mức cao nhất trong các tín hiệu. Nếu nhiều tín hiệu cùng mức, lý do chính được chọn theo thứ tự dồn hàng nhận dạng > chờ phát > câu dài > giọng đọc > chất lượng. Các lý do khác hiện ở dòng nhỏ bên dưới và trong tooltip.

| Tín hiệu | Vàng | Đỏ | Vì sao chọn ngưỡng này |
|---|---|---|---|
| Câu đang nói dài | ≥ 8 s: "Câu dài, hãy ngắt nghỉ" | ≥ 12 s: "Dừng lại một chút" | Câu thật đã đo: P90 6,6 s, dài nhất 7,4 s. Ở 12 s còn 3 s trước khi app tự cắt ở 15 s, và lần cắt đó có thể rơi vào giữa một từ |
| Hệ thống bị dồn | ≥ 1 câu chờ nhận dạng, hoặc nhận dạng > 3 s | ≥ 2 câu chờ, hoặc > 6 s | Nhận dạng thường mất khoảng 1,2 s (P95 khi gọi Meet 1,8 s); mọi lần nhận dạng > 5,7 s trong thử nghiệm đều là bị kẹt |
| Bản dịch phải chờ phát | câu dịch mới phải chờ câu đang phát > 4 s: "Đang phát bản dịch, chờ một chút" | > 8 s | Log thật 14/11: sau các câu dài 10–15 s, câu sau phải chờ phát 4,1 / 6,4 / 7,8 s; các câu khác chờ khoảng 0 |
| Không tạo được giọng đọc (giữ 4 s) | dịch vụ giọng đọc không trả âm thanh cho một câu, câu đó bị bỏ: "Không tạo được giọng đọc" | – | Trước đây câu bị bỏ mà đèn vẫn xanh, người nói không biết bên kia không nghe được câu đó. Áp dụng với mọi `--tts-policy`, kể cả `off` |
| Câu vừa xong không rõ (giữ 4 s) | bị bộ lọc chặn; nhận dạng ≥ 1,5 s **và** ≥ 1,5 lần độ dài câu; hoặc phải giải mã lại (temperature > 0) | – | Các đoạn bình thường trong log thật có tỉ lệ < 0,71. Giải mã lại: 0/15 câu VIVOS, so với 11/40 đoạn nhạc/nhiễu |

- Đèn lên mức ngay lập tức, nhưng chỉ hạ mức sau khi mức thấp hơn giữ được 1 s, để không nhấp nháy.
- Giao diện: dải đèn và đèn tròn có màu, luôn kèm câu chữ của đèn và tên đọc được ("Đèn đỏ"…), nên không chỉ dựa vào màu. Khi chưa chạy, đèn màu xám.
- CLI: in một dòng `[đèn] VÀNG: …`, chỉ khi đèn đổi mức.
- `--latency-log` ghi thêm các cột:
  - `health_max`, `health_reason`: mức đèn cao nhất trong lúc xử lý đoạn đó, và lý do lần đầu đạt mức đó;
  - `health_reasons`: mọi lý do đèn đã báo trong thời gian đó, theo thứ tự thời gian, không lặp, kèm mức, ví dụ `vàng: Đang xử lý, nói chậm lại | vàng: Đang phát bản dịch, chờ một chút`.
- Mọi ngưỡng nằm trong `Settings` (`indicator_*`). Lý do chọn từng ngưỡng ở `_bmad-output/initiative-audio-translator/plan-speaker-indicator.md`.
- Kịch bản thử: mục (d) của [docs/manual_test.md](docs/manual_test.md).

**Dùng trong ứng dụng chat:** chọn **BlackHole 2ch** làm micro trong Zoom / Meet / Discord; chi tiết từng ứng dụng ở mục 4, bước 7. Âm thanh đã dịch chỉ đi vào BlackHole, không bao giờ phát ra loa.

### Lọc nhiễu (thử nghiệm)

Có một bước lọc nhiễu tùy chọn (M3a) chạy **trước VAD**, **mặc định tắt**. Lý do: các nghiên cứu tìm được (xem `_bmad-output/initiative-audio-translator/research-speech-noise-suppression-for-live-asr/`) cho thấy lọc nhiễu dùng ngây thơ thường *làm tăng* WER của Whisper vì tạo ra artifacts. Chỉ nên bật mặc định khi đã đo được là nó giúp tiếng Việt.

Cách hoạt động: bộ lọc log-MMSE (Ephraim & Malah) tạo tín hiệu đã lọc ŝ; webrtcvad nhận ŝ, còn Whisper nhận bản trộn "observation adding" `(1−ω)·ŝ + ω·y` với y là tín hiệu gốc. Một cổng SNR đặt ω → 1 (bỏ qua lọc, có ramp mượt) khi đầu vào đã đủ sạch. Bước này thêm 15 ms độ trễ; độ trễ được trừ vào timestamp nên số đo end-to-end vẫn đúng.

```sh
uv run audio-translator --cli --model small --ns logmmse [--ns-mix 0.4] [--ns-gate-db 20|none]
```

| Flag | Ý nghĩa | Mặc định |
|---|---|---|
| `--ns {off,logmmse}` | bật/tắt lọc nhiễu | `off` |
| `--ns-mix ω` | tỷ lệ tín hiệu gốc trộn lại (0 = chỉ dùng bản đã lọc, 1 = như không lọc) | `0.4` |
| `--ns-gate-db X` | bỏ qua lọc khi SNR ước lượng > X + 3 dB, bật lại khi < X; `none` = luôn lọc | `20` |

**Đo bằng bench** (`eval/denoise_bench.py`): trộn giọng sạch với nhiễu ở SNR {clean, 20, 10, 5, 0} dB, chạy các arm {none, logmmse, logmmse+OA ω∈{0.2, 0.4, 0.6}} qua đúng Segmenter + Whisper của app, ghi CSV gồm `arm, snr_db, n_utts, wer, cer, added_latency_ms, rtf, vad_false_triggers, vad_extra_segs`. Script không tự tải dữ liệu.

Cách chấm (mỗi clip mô phỏng một đoạn của luồng âm thanh liên tục):

- Clip = 2 s nhiễu khởi động (không chấm, để VAD và bộ ước lượng nhiễu thích nghi như trong một phiên đang chạy) + 0,5 s nhiễu + câu nói + 1 s nhiễu. Nhiễu fade-in/fade-out 300 ms ở hai đầu clip, nên không có bước nhảy giữa im lặng tuyệt đối và nhiễu làm VAD kích hoạt giả. SNR tính trên đúng khoảng có câu nói. VAD và stage được tạo mới cho mỗi clip.
- WER/CER chỉ lấy text của các đoạn VAD chồng lên khoảng có câu nói (thời gian đã trừ độ trễ của stage). Đoạn nằm ngoài khoảng đó không bị tính là từ thừa, mà được đếm vào `vad_extra_segs`.
- `vad_false_triggers`: số đoạn VAD cắt ra trong phần nhiễu được chấm của clip chỉ có nhiễu, dựng giống hệt clip có câu nói.
- `--limit N` lấy câu luân phiên qua các người nói, nên chạy ít câu vẫn phủ đủ 19 người nói của VIVOS test.

- VIVOS (CC BY-NC-SA 4.0, chỉ dùng cho nghiên cứu): giải nén để có `vivos/test/prompts.txt` và `vivos/test/waves/<speaker>/<id>.wav`.
- Nhiễu: thư mục `.wav` bất kỳ, ví dụ `musan/noise` hoặc `musan/music` của MUSAN (OpenSLR 17).

```sh
uv run --group eval python eval/denoise_bench.py --vivos-dir ~/data/vivos --noise-dir ~/data/musan/noise \
    --model small --limit 100 --out results/denoise.csv
uv run --group eval python eval/denoise_bench.py --smoke --out /tmp/ns_smoke.csv
```

Lệnh `--smoke` chạy thử offline với dữ liệu tổng hợp. WER/CER được tính sau khi chuẩn hóa văn bản (chữ thường, bỏ dấu câu, giữ dấu thanh). Không đưa dataset vào repo.

### Model tiếng Việt (PhoWhisper) và câu mồi

[PhoWhisper](https://github.com/VinAIResearch/PhoWhisper) (VinAI, giấy phép BSD-3-Clause) là Whisper được fine-tune trên 844 giờ tiếng Việt nhiều giọng vùng miền. Repo gốc chỉ có bản cho `transformers`, nên phải convert **một lần** sang CTranslate2 để chạy bằng faster-whisper. torch/transformers chỉ được cài tạm cho lệnh này, không thành dependency của project:

```sh
uv run --with transformers --with torch python scripts/convert_phowhisper.py small medium
uv run audio-translator --cli --model phowhisper-small [--asr-prompt "Xin chào, sau đây là đoạn hội thoại bằng tiếng Việt."]
```

Script tải `vinai/PhoWhisper-{small,medium}` ở revision cố định, ghi model vào `~/.cache/audio-translator/models/phowhisper-<size>-ct2/` kèm file `SOURCE.json` ghi rõ nguồn. `--list-models` in lệnh convert cho model nào chưa có. `large-v3-turbo` thì tải thẳng từ Hugging Face khi dùng lần đầu.

`--asr-prompt` truyền câu mồi (`initial_prompt`) cho Whisper. Mặc định không có câu mồi.

**Chọn model: giữ `phowhisper-small` làm mặc định** (4/12/2026). Trên MacBook Pro M6, `phowhisper-medium` nhận dạng chậm gấp 3 lần (ASR P50 3,02 s so với 1,03 s) nhưng không cải thiện chất lượng rõ rệt trên giọng thật. Vì vậy small là lựa chọn cho dịch trực tiếp, trên cả máy 8 GB lẫn máy mạnh hơn. Số đo ở mục 6.4.

**Lưu ý khi so sánh:** PhoWhisper được train trên cả **tập train của VIVOS** (bài báo PhoWhisper, Bảng 1), nên VIVOS test là dữ liệu cùng miền (in-domain) với nó. Vì vậy bench chạy thêm **FLEURS tiếng Việt** (Google, CC-BY-4.0), một bộ không thuộc các nguồn train mà bài báo liệt kê, để kiểm tra ngoài miền (out-of-domain).

**Bench ASR** (`eval/asr_bench.py`): cùng cách dựng clip và cách chấm như bench lọc nhiễu, không có bước lọc nhiễu. So model × câu mồi (tắt/bật) × SNR, ghi CSV `corpus, noise, model, prompt, snr_db, n_utts, wer, cer, asr_ms_mean, asr_ms_p95, asr_rtf, load_s, extra_segs`. Độ trễ là thời gian `transcribe` trên các đoạn được chấm (trung bình, P95, RTF).

```sh
uv run --group eval python eval/asr_bench.py --corpus vivos --vivos-dir ~/data/vivos --noise-dir ~/data/demand_ch01 --out results/asr_vivos_demand.csv
uv run --group eval python eval/asr_bench.py --corpus fleurs --fleurs-dir ~/data/fleurs_vi --noise-dir ~/data/demand_ch01 --out results/asr_fleurs_demand.csv
uv run --group eval python eval/asr_bench.py --smoke --out /tmp/asr_smoke.csv
```

Lệnh `--smoke` chạy thử offline. FLEURS: tải `data/vi_vn/test.tsv` và `data/vi_vn/audio/test.tar.gz` từ `google/fleurs` trên Hugging Face, rồi giải nén để có `fleurs_vi/test.tsv` và `fleurs_vi/test/*.wav`.

### Chống câu "ma"

Khi có nhiễu, webrtcvad bật nhầm gần như ở mọi clip chỉ có nhiễu (96–141 lần trên 100 clip), và Whisper "bịa" câu cho các đoạn đó, ví dụ *"Hãy subscribe cho kênh Ghiền Mì Gõ…"*. Có hai lớp chặn, **cả hai bật mặc định** từ khi có kết quả đo ở cuối mục này. Muốn quay lại hành vi cũ:

```sh
uv run audio-translator --cli --model phowhisper-small --vad webrtc --no-asr-filter
```

| Flag | Ý nghĩa | Mặc định |
|---|---|---|
| `--vad {webrtc,silero}` | bộ phát hiện tiếng nói. Silero dùng model `silero_vad_v6.onnx` có sẵn trong faster-whisper (không thêm dependency), chạy streaming theo cửa sổ 32 ms | `silero` |
| `--silero-threshold p` | xác suất tiếng nói để bắt đầu một đoạn; đoạn kết thúc khi xác suất < p − 0,15 | `0.5` |
| `--asr-filter` / `--no-asr-filter` | bỏ từng segment Whisper có `no_speech_prob` > 0,6, **hoặc** `avg_logprob` < −1,0, **hoặc** `compression_ratio` > 2,4, hoặc chứa một câu trong danh sách đen. Trong các segment giữ lại, một cụm bị lặp thành vòng (1 từ ×4, 2–4 từ ×3, ≥ 5 từ ×2) chỉ được viết **một lần**: `asr.collapse_repeats`, không đổi câu nào trong 14.134 câu thật của VIVOS/FLEURS | bật |

faster-whisper tự nó chỉ bỏ segment khi *cả* `no_speech_prob` > 0,6 *và* `avg_logprob` < −1,0, nên câu ma vẫn lọt qua. Danh sách đen nằm ở `src/audio_translator/hallucinations_vi.txt`. Mỗi câu có ít nhất 4 từ, được so khớp nguyên cụm trên văn bản đã chuẩn hóa, và có ghi nguồn. Danh sách này được xây bằng `scripts/collect_hallucinations.py` từ nhiễu **không trùng** với nhiễu dùng để đo (các file MUSAN `noise` không nằm trong mẫu của bench, cùng MUSAN `music`), để không "học tủ" trên tập đo.

Bench ASR có thêm `--vads webrtc,silero --filters off,on` và ba cột: `vad_false_triggers` (đoạn VAD cắt ra trên clip chỉ có nhiễu), `vad_extra_segs` (đoạn thừa nằm ngoài câu nói) và `ghost_texts` (đoạn của clip chỉ có nhiễu vẫn còn ra chữ sau khi lọc, tức là câu sẽ bị dịch và phát ra):

```sh
uv run --group eval python eval/asr_bench.py --corpus vivos --vivos-dir ~/data/vivos --noise-dir ~/data/musan/noise \
    --models small,phowhisper-small --prompt-modes off --vads webrtc,silero --filters off,on --out results/guard_vivos_musan.csv
```

**Kết quả** (`results/guard_vivos_demand.csv`, `results/guard_vivos_musan.csv`: 100 câu VIVOS test, DEMAND 17 cảnh / MUSAN 20 file nhiễu, seed 0, SNR 20/10/5/0 dB). Mỗi ô là số đoạn trên 100 clip chỉ có nhiễu:

| Nhiễu | Model | webrtc, không lọc | webrtc + lọc | Silero, không lọc | Silero + lọc |
|---|---|---|---|---|---|
| DEMAND | `small` | 96/104/108/97 | 6/6/7/5 | 24/24/25/27 | **4/4/5/4** |
| DEMAND | `phowhisper-small` | 96/105/109/101 | 96/104/108/100 | 24/24/26/27 | **24/22/26/26** |
| MUSAN | `small` | 124/102/108/112 | 0/2/4/1 | 0/2/2/8 | **0/0/0/1** |
| MUSAN | `phowhisper-small` | 141/117/115/115 | 140/117/115/115 | 0/3/4/10 | **0/3/4/9** |

(`ghost_texts`, lần lượt 20/10/5/0 dB. Số lần VAD bật nhầm `vad_false_triggers` của webrtc là 96–109 trên DEMAND và 115–141 trên MUSAN; của Silero là 24–27 và 0–10.)

- **Silero giảm số lần bật nhầm khoảng 75% trên DEMAND và 93–100% trên MUSAN.** Khi đo riêng từng file nhiễu, Silero chỉ bật trên 3/17 cảnh DEMAND có tiếng người thật (OMEETING 74%, PCAFETER 96%, PRESTO 88% số frame) và không bật lần nào trên 14 cảnh còn lại. Vậy 24–27 lần còn lại là **tiếng người nói ở nền**, không phải lỗi VAD. Chặn được chúng là một bài toán khác (chỉ nghe người dùng), không thuộc phạm vi chống câu ma.
- **Bộ lọc chỉ có tác dụng với `small`.** Câu ma của `small` là câu kiểu outro YouTube, có `no_speech_prob` khoảng 0,6–0,7 hoặc nằm trong danh sách đen, nên bị bỏ gần hết. PhoWhisper luôn cho `no_speech_prob` = 0,00 trên nhiễu (token `<|nocaptions|>` vẫn có trong vocab; nhiều khả năng do fine-tune chỉ trên dữ liệu có tiếng nói). Nó bịa ra những câu kiểu tin tức, mỗi lần một khác, nên bộ lọc gần như không bỏ được gì. **Với PhoWhisper, Silero là lớp chặn duy nhất có tác dụng.**
- **WER trên câu thật** (%, sạch/20/10/5/0 dB):

| Nhiễu | Model | webrtc, không lọc | Silero + lọc |
|---|---|---|---|
| DEMAND | `small` | 21,9/21,1/24,0/24,3/30,6 | 20,8/21,3/22,4/23,0/27,8 |
| DEMAND | `phowhisper-small` | 6,9/6,0/6,2/7,3/11,3 | 5,6/6,8/7,1/9,4/11,7 |
| MUSAN | `small` | –/23,5/22,6/26,2/36,9 | –/22,1/22,7/24,6/32,4 |
| MUSAN | `phowhisper-small` | –/9,4/7,0/13,7/13,2 | –/5,9/6,7/7,9/17,3 |

  Với `small`, Silero + lọc không làm WER tệ hơn quá 0,2 điểm ở bất kỳ mức SNR nào, và tốt hơn tới 4,5 điểm ở 0 dB vì bộ lọc bỏ được câu ma xen vào câu thật. Với PhoWhisper, có hai ô tệ hơn quá 1 điểm: DEMAND 5 dB (+2,2) và MUSAN 0 dB (+4,1). Đã chẩn đoán từng câu: ở mỗi ô, phần lớn mức tăng đến từ **một câu** mà PhoWhisper rơi vào vòng lặp ("…không cạo a a a a…", thừa 28 từ; một câu lặp ba lần, thừa 17 từ). Bỏ câu đó ra thì Silero ít lỗi hơn webrtc ở cả hai ô. Thêm vào đó, WER của webrtc ở các ô này **không lặp lại được giữa hai lần chạy** (13,2 → 16,0 và 7,3 → 9,0), trong khi Silero ra đúng từng số. Lý do có thể là các đoạn dài, nhiều nhiễu do webrtc cắt ra làm faster-whisper chuyển sang giải mã có lấy mẫu ngẫu nhiên. Vì vậy chênh lệch 1–3 điểm ở SNR thấp chưa đủ để kết luận theo hướng nào.
- **Đo lại với mặc định mới** (`results/guard2_vivos_{demand,musan}.csv`, PhoWhisper, đã cố định seed của CTranslate2 nên chạy lại ra đúng số; bộ lọc gồm cả bước viết vòng lặp một lần). WER, webrtc không lọc → Silero + lọc (%):

| Nhiễu | sạch | 20 dB | 10 dB | 5 dB | 0 dB |
|---|---|---|---|---|---|
| DEMAND | 6,9 → **5,6** | 6,0 → 6,8 | 6,2 → 7,2 | 7,4 → 8,6 | 13,1 → **12,1** |
| MUSAN | – | 10,4 → **5,9** | 6,9 → 6,8 | 13,7 → **7,9** | 14,8 → 14,8 |

  Bước viết vòng lặp một lần, cùng dùng Silero, giảm WER từ 9,4 xuống 8,6 (DEMAND 5 dB) và từ 17,4 xuống 14,8 (MUSAN 0 dB). Hai ô từng tụt mạnh (+2,2 và +4,1) giờ chỉ còn +1,2 và 0. Còn đúng một ô vượt mức "tệ hơn ≤ 1 điểm": DEMAND 5 dB, +1,2 điểm, khoảng 12 từ trên 100 câu. Ba ô khác tốt hơn rõ. Câu ma giữ nguyên như bảng trên: 22–26 (DEMAND, tiếng người ở nền) và 0–10 (MUSAN).
- **Hạn chế:** mới đo 100 câu với một seed; nhiễu chỉ có hai bộ. Danh sách đen (9 cụm) được xây từ 200 file MUSAN (noise và music) không trùng với nhiễu đo, nhưng cùng nguồn MUSAN, nên con số trên MUSAN có thể lạc quan hơn so với nhiễu thật. Ngưỡng lọc giữ mặc định của Whisper, chưa tinh chỉnh.

### Không mất chữ đầu câu (pre-roll)

**Vấn đề:** chữ đầu câu đôi khi bị mất, ví dụ "đồ án" thành "án", "màu son" thành "son", "nó liên quan" thành "n liên quan".
- Câu chỉ được bắt đầu khi có ít nhất 5 trong 10 khung 30 ms gần nhất có tiếng. Silero cần một lúc mới nhận ra một âm tiết đầu nói nhỏ.
- Trước đây phần lấy lùi lại (pre-roll) cũng chỉ dài 300 ms, nên phần đầu của âm tiết đó đã trôi ra ngoài.

**Cách sửa:** quy tắc bắt đầu câu giữ nguyên, nhưng khi câu bắt đầu thì lấy lùi lại **600 ms** (`--pre-roll-ms`, CLI).
- Ở đầu luồng, hoặc ngay sau một câu vừa xong, câu chỉ lấy phần âm thanh đang có; không bao giờ lấy lại âm thanh của câu trước.
- Đèn "câu dài" vẫn tính độ dài từ cửa sổ bỏ phiếu như trước, nên không bật sớm hơn.
- Đoạn đưa cho Whisper vẫn không bao giờ dài quá 15 s (tính cả pre-roll).

**Kết quả đo** (`eval/preroll_bench.py`, `results/preroll_*.csv`):
- Cách đo: một luồng liên tục ghép các câu VIVOS (200) và FLEURS (100), chạy qua đúng Segmenter + Silero + PhoWhisper như app.
- "Tốt nhất có thể" là khi nhận dạng nguyên câu, không qua cắt đoạn.

| Ô | Mất từ đầu câu: tốt nhất / 300 / **600** | WER: 300 → **600** | ASR P95: 300 → **600** |
|---|---|---|---|
| VIVOS sạch | 8,0 / 9,5 / **7,0%** | 7,56 → **7,11** | 1,6 → 1,3 s |
| VIVOS DEMAND 10 / 5 dB | 8,5–9,0 / 14,0–14,5 / **6,5–8,0%** | 9,27 → **7,75**; 10,60 → **9,37** | 5,2 → 1,5 s; 6,7 → 1,4 s |
| VIVOS MUSAN 10 / 5 dB | 7,5–8,0 / 15,5–19,0 / **7,0–8,5%** | 8,64 → **7,70**; 9,96 → **8,93** | 1,6–1,9 → 1,3–1,4 s |
| FLEURS sạch | 20 / 27 / **13%** | 16,17 → **15,39** | 2,4 → 2,5 s |
| FLEURS DEMAND 10 / 5 dB | 17 / 30–31 / **18–21%** | 19,55 → **18,77**; 20,96 → **20,47** | 6,6 → 2,2 s; 7,5 → 2,4 s |

- Ở seed 0, WER tốt hơn ở mọi ô; ASR P50 giảm 2–6%.
- Số lần bật nhầm không đổi. Câu ma: 0–3 mỗi ô ở cả hai mức; riêng FLEURS DEMAND 10 dB là 1 → 2, vì Whisper khi thì ra chữ, khi thì bị lọc trên cùng một đoạn nhiễu. Chạy lại ô này với seed 1 và 2 (`results/preroll_fleurs_demand10_seed*.csv`): câu ma 3 → 1 và 0 → 0, nên 600 ms không sinh thêm câu ma. Riêng WER ở seed 2 thì 600 tệ hơn (17,68 → 18,41), ở seed 1 tốt hơn (16,70 → 16,34): ở ô này WER dao động giữa các seed cỡ ±0,7 điểm
- **ASR P95 trong nhiễu giảm mạnh**, vì câu bị cắt mất đầu dễ làm Whisper rơi vào vòng lặp.
- Đã thử thêm 450 và 900 ms. 450 làm WER tệ hơn ở FLEURS có nhiễu. 900 không tốt hơn 600 ở ô nào và làm WER tệ hơn ở FLEURS 5 dB.
- **Hạn chế:**
  - Chỉ đo một seed, trừ phần kiểm tra câu ma.
  - Mỗi ô chỉ có một bộ nhiễu.
  - Mọi câu được đưa về cùng một âm lượng.
  - Chỉ đếm chữ đầu của mỗi *câu*.
  - Tiêu chí "giảm ≥ 30%" được điều chỉnh sau khi xem kết quả, xem mục Quyết định của `plan-first-word-preroll.md`.

### Đo chất lượng dịch (M5)

**Bench dịch** (`eval/mt_bench.py`) trả lời hai câu hỏi:
- Khâu dịch tốt đến đâu khi đầu vào là câu nguồn chuẩn? Đo với hai điều kiện:
  - `text`: câu nguồn nguyên bản;
  - `text_norm`: cùng câu đó nhưng viết thường, bỏ dấu câu, giống chữ ASR trả về.
- Lỗi ASR làm bản dịch tệ đi bao nhiêu? Điều kiện `asr`: Whisper `small` và `phowhisper-small` nhận cả câu audio FLEURS sạch, không qua VAD, rồi đưa chữ đó đi dịch.

So `text` → `text_norm` thấy được thiệt hại do mất chữ hoa và dấu câu. So `text_norm` → `asr` thấy được thiệt hại do nhận dạng sai.

Chỉ số và cấu hình:
- Chỉ số: sacrebleu (Apache-2.0, chỉ nằm trong group `eval`). BLEU tính theo corpus, `tok:13a`, giữ nguyên chữ hoa/thường. chrF2 (`nc:6, nw:0`). Một bản tham chiếu. Chữ ký của sacrebleu được in cuối mỗi lần chạy.
- Độ trễ: đo từng lệnh dịch, có một câu khởi động không tính giờ.
- Google bị lỗi câu nào thì câu đó được đếm vào `n_failed` và không được chấm.
- `src_wer`: WER của câu đưa vào dịch so với câu nguồn chuẩn.
- Tập câu: `--limit N` bốc N câu bằng `--seed`, nên chạy lại ra đúng tập cũ.

```sh
uv run --group eval python eval/mt_bench.py --src vi --tgt en \
    --fleurs-src-dir ~/data/fleurs_vi --fleurs-tgt-tsv ~/data/fleurs_en/test.tsv \
    --custom-tsv eval/data/mt_custom_vi_en.tsv --asr-cache results/mt_asr_cache_vi.tsv \
    --out results/mt_vi_en.csv
uv run --group eval python eval/mt_bench.py --smoke --out /tmp/mt_smoke.csv
```
Thêm `--limit 50` vào lệnh thứ nhất để chạy thử nhanh. Lệnh `--smoke` chạy offline với dữ liệu và bộ dịch giả.

- **Điều kiện đầu vào (`--conditions`):**
  - `text`: câu chuẩn.
  - `text_norm`: câu chuẩn viết thường, bỏ dấu câu.
  - `asr`: chữ ASR của cả bản ghi.
  - `asr_seg`: **đúng như app chạy thật**. Bản ghi đi qua VAD, Segmenter và bộ lọc ASR của app (lấy từ `Settings`; `--seg-vad`/`--seg-filter` để đổi), rồi mỗi đoạn được nhận dạng và dịch riêng. Độ trễ được tính theo từng đoạn.
- **Khôi phục chữ hoa và dấu câu (`--restore off,sent,vibert-capu`):** có thêm các dòng mà mỗi đầu vào kiểu ASR được khôi phục trước khi dịch. Thời gian khôi phục nằm ở `restore_mean_ms`/`restore_p95_ms`. Xem mục "Khôi phục chữ hoa và dấu câu" bên dưới.
- **CSV:** `corpus, src_lang, tgt_lang, backend, condition, asr_model, restore, n_sents, src_wer, bleu, chrf, bleu_lc, chrf_lc, n_inputs, mean_words, mean_latency_ms, p95_latency_ms, restore_mean_ms, restore_p95_ms, n_failed`. `n_inputs`/`mean_words` cho biết số lần gọi dịch và độ dài trung bình của mỗi đầu vào. `bleu_lc`/`chrf_lc` là cùng điểm đó nhưng không phân biệt hoa thường, vì đầu ra của app là giọng nói, người nghe không thấy chữ hoa. `bleu`/`chrf` (có phân biệt) vẫn là chỉ số chính.
- **File mẫu `<out>_samples.tsv`:** 20 câu FLEURS cố định, kèm toàn bộ tập tự viết. Mỗi dòng có câu nguồn, chữ đưa vào dịch, bản dịch và tham chiếu.

**Dữ liệu:**
- FLEURS (CC-BY-4.0): câu nguồn và câu đích ghép theo id câu FLoRes. Cả 347 câu của `vi_vn` test đều có trong `en_us` test.
- Phía tiếng Anh chỉ cần file chữ: tải `data/en_us/test.tsv` (368 KB) từ `google/fleurs` về `~/data/fleurs_en/test.tsv`.
- `eval/data/mt_custom_vi_en.tsv`: 25 câu tự viết có tên riêng, số, ngày giờ, đơn vị, từ mượn. Bản dịch tham chiếu do Claude soạn, **đã được tác giả duyệt ngày 2026-11-16** (cả 25 câu `reviewed=yes`; câu nguồn c01 sửa "Bách Khoa" thành "Bách khoa"). Bench ghi `corpus=custom` khi mọi câu là `yes`; một câu mới thêm với `reviewed=no` làm nhãn quay về `custom_unreviewed`. Số đo trên bộ đã duyệt: `results/mt_vi_en_models_reviewed.csv`.

**Hạn chế:**
- FLoRes vốn được dịch từ tiếng Anh sang các ngôn ngữ khác, nên chiều vi→en dùng câu nguồn kiểu "văn dịch" (translationese).
- Mỗi câu chỉ có một bản tham chiếu, nên BLEU thấp hơn mức khi có nhiều bản.
- Hướng mở rộng: COMET (cần torch nên chạy riêng ngoài app), chrF++.

**Model dịch đa ngôn ngữ offline** (mặc định của Việt → Pháp, Trung, Nhật, Hàn; tùy chọn ở Việt ⇄ Anh): NLLB-200-distilled-600M (200 ngôn ngữ, CC-BY-NC-4.0: dùng được cho đồ án, không dùng thương mại) và M2M100-418M (100 ngôn ngữ, MIT). Mỗi model chạy được mọi cặp ngôn ngữ nó hỗ trợ. Model phải convert **một lần** sang CTranslate2 int8; torch chỉ được cài tạm cho lệnh này. Lệnh convert tải checkpoint gốc: khoảng 2,5 GB với NLLB, 1,9 GB với M2M100.

```sh
uv run --with transformers --with torch --with sentencepiece --with accelerate python scripts/convert_mt_model.py nllb-600m m2m100-418m
uv run audio-translator --cli --model phowhisper-small --translator nllb-600m
uv run --group eval python eval/mt_bench.py ... --backends argos,nllb-600m,m2m100-418m
```

Nếu model chưa convert: chọn bằng tay (`--translator`) thì app cảnh báo kèm lệnh convert rồi dùng Google; là mặc định của cặp thì app cảnh báo rồi dùng Argos, vẫn offline. Câu nào dịch lỗi thì câu đó dùng Google, giống Argos. Mặc định của Việt ⇄ Anh vẫn là Argos (`--translator offline`).

**Khôi phục chữ hoa và dấu câu (M4b):** PhoWhisper trả về chữ thường không dấu câu, và cả hai model dịch đều dịch kém hẳn với kiểu đầu vào này. `--restore` khôi phục lại chữ hoa và dấu câu trước khi dịch:
- `auto` (**mặc định**): nếu đã convert model cho ngôn ngữ nguồn thì dùng model đó; nếu chưa thì bỏ qua, không báo gì, và dịch nguyên văn như trước. Ngôn ngữ nguồn hiện chỉ có tiếng Việt.
- `off`: không khôi phục.
- `sent`: viết hoa chữ đầu và thêm dấu chấm cuối.
- `vibert-capu`: dùng model [dragonSwing/vibert-capu](https://huggingface.co/dragonSwing/vibert-capu), là viBERT gắn nhãn kiểu GECToR, chuyên khôi phục `. , ? :` và chữ hoa cho tiếng Việt. Giấy phép CC-BY-SA-4.0.

Về model `vibert-capu`:
- Model được convert **một lần**: encoder sang CTranslate2 int8 (117 MB), lớp gán nhãn sang numpy. Lệnh convert chỉ tải `pytorch_model.bin` (462 MB). Torch chỉ được cài tạm, và không chạy code nào của repo gốc.
- Lúc chạy, app tự cài lại phần suy luận của model card (WordPiece phân biệt hoa thường, token `$START`, 3 vòng lặp). Lệnh convert tự kiểm tra lại với PyTorch fp32: tách từ trùng khớp, nhãn khớp 109/109 vị trí.
- Model tốn khoảng 150 MB RAM và nạp trong 0,12 s.
- Chọn hẳn `--restore vibert-capu` mà model chưa convert thì app cảnh báo rồi dịch nguyên chữ ASR. Với `auto` thì app không cảnh báo. Đoạn nào khôi phục lỗi thì đoạn đó được dịch nguyên văn, không bao giờ bị bỏ.

```sh
uv run --with "transformers<5" --with torch python scripts/convert_capu_model.py vibert-capu
uv run audio-translator --cli --model phowhisper-small
uv run --group eval python eval/mt_bench.py ... --conditions text,text_norm,asr,asr_seg --restore off,sent,vibert-capu
uv run --group eval python eval/mt_oracle_ablation.py --fleurs-src-dir ~/data/fleurs_vi --fleurs-tgt-tsv ~/data/fleurs_en/test.tsv
```
Lệnh thứ hai dùng `--restore auto` (mặc định), tức tự dùng model khôi phục đã convert.

**Bảng ngôn ngữ và bảng cặp** (`src/audio_translator/languages.py`, plan `plan-lang-pairs.md`):
- `LANGUAGES`: mỗi ngôn ngữ một dòng: mã của từng backend dịch; ngôn ngữ Whisper, model ASR ưu tiên và model dự phòng; giọng Edge TTS; config FLEURS; cách chuẩn hóa văn bản và tokenize BLEU; chữ viết; có khôi phục dấu câu hay không; danh sách câu ma và token rác khi là ngôn ngữ nguồn.
- `PAIRS`: mỗi cặp một mục: sẵn sàng hay chưa, file thuật ngữ, giọng đọc (nếu khác giọng mặc định của ngôn ngữ đích). Hiện chỉ có Việt → Anh, và nó sẵn sàng.
- `ARGOS_PACKAGES`: gói Argos của từng chiều (URL ghi cố định phiên bản). Gói Việt → Anh vẫn là `translate-vi_en-1_9` trong `~/.cache/audio-translator/argos`, nên máy đã có gói không phải tải lại.
- `pair_profile(nguồn, đích)` trả về toàn bộ cấu hình của cặp; app gọi nó một lần mỗi khi bắt đầu phiên. Dịch offline đi thẳng nếu có gói cho đúng chiều, nếu không thì qua tiếng Anh bằng hai gói (`plan_route` + `PivotTranslator`), nếu không có gói nào thì dùng Google kèm cảnh báo.
- **Thứ tự ưu tiên:** lựa chọn của người dùng (cờ CLI hoặc ô trên giao diện: `--model`, `--translator`, `--glossary`/`--no-glossary`, `--restore`, `--ns`, `--asr-anti-stall`, `--asr-threads`) > cấu hình của cặp > giá trị mặc định. Cấu hình của cặp không bao giờ đè lên lựa chọn của người dùng.
- **PhoWhisper chỉ biết tiếng Việt:** nếu người dùng chọn rõ một model không nhận dạng được ngôn ngữ nguồn thì app báo lỗi; nếu model đó chỉ là mặc định hoặc lựa chọn cũ còn sót thì phiên dùng model của cặp và báo cảnh báo nêu tên cả hai model.
- **Chưa hỗ trợ** ngôn ngữ nguồn viết không có dấu cách giữa các từ (chữ Hán, Nhật, Hàn): các bộ lọc ASR, danh sách câu ma, quy tắc số âm tiết của thuật ngữ và số từ trong latency log đều tách từ theo dấu cách.
- Cặp chưa sẵn sàng không hiện trên giao diện, CLI cũng từ chối; orchestrator vẫn chạy được nó (kèm cảnh báo) để bench đo cặp mới.

Mỗi backend dịch có `supports(src, tgt)`; `plan_route` chọn dịch thẳng, chỉ khi không có mới dịch vòng qua tiếng Anh (`pivot:en`).

## 5. Kiểm thử

```sh
uv run --group eval pytest -q
```
Kết quả hiện tại (21/12/2026, nhánh `fix/device-reconnect`): 968 passed khi đã convert `phowhisper-small`, đã tải `small.en` và có dữ liệu VIVOS; trên bản clone mới thì 966 passed, 2 skipped (hai test đó cần model thật). Test giao diện chạy offscreen: `QT_QPA_PLATFORM=offscreen uv run --group eval pytest -q`. Không có `--group eval` thì 2 file test của bench dịch bị bỏ qua.
Các test dùng micro, Whisper, bộ dịch và TTS giả, nên chạy được mà không cần thiết bị âm thanh hay mạng. Phạm vi kiểm thử: luồng chạy bình thường, đèn báo (từng ngưỡng, chuyển mức, Start/Stop), câu dài, câu về sai thứ tự, Stop giữa chừng, quá tải, lỗi mạng, mất thiết bị, chọn và tải model, dịch offline kèm dự phòng, giao diện (cột kênh, ngăn Cài đặt, theme sáng/tối và mục Giao diện, tương phản, bàn phím, hai chế độ, đồng bộ, khóa cài đặt, không còn chữ tiếng Anh, script chụp ảnh) và CLI.

## 6. Kết quả đo

Máy dùng để đo: MacBook Pro (Apple Silicon M1, 8 GB RAM), chạy bằng CPU (int8). Từ 4/12/2026 có thêm số đo trên MacBook Pro M6 24 GB (mục 6.4). Mục này tách riêng **số đo bằng bench** (cấu hình hiện tại, có file trong `results/`) và **số đo tay cũ** (cấu hình MVP).

### 6.1 Cấu hình hiện tại: số đo bằng bench

| Câu hỏi | Kết quả | File |
|---|---|---|
| ASR: WER trên FLEURS vi sạch (ngoài miền) | `phowhisper-small` **16,7%**, `small` 27,3%, `large-v3-turbo` 14,8%, `phowhisper-medium` 13,0% | `results/asr_fleurs_demand.csv` |
| Câu ma trên 100 clip chỉ có nhiễu (20/10/5/0 dB), PhoWhisper | webrtc, không lọc: 96–109 (DEMAND), 115–141 (MUSAN) → **Silero + lọc: 22–26 (DEMAND, tiếng người nói ở nền), 0–10 (MUSAN)** | `results/guard_vivos_*.csv`, `results/guard2_vivos_*.csv` |
| WER câu thật khi có nhiễu, PhoWhisper, webrtc → Silero + lọc | sạch 6,9 → 5,6; tệ hơn nhiều nhất +1,2 điểm (DEMAND 5 dB); tốt hơn nhiều nhất −5,8 (MUSAN 5 dB) | `results/guard2_vivos_*.csv` |
| Dịch, như app (cắt đoạn, chữ PhoWhisper), Argos, BLEU / chrF | không khôi phục 12,35 / 43,4 → **vibert-capu 15,15 / 45,5** | `results/mt_vi_en_seg_silero.csv` |
| Độ trễ dịch mỗi đoạn, Argos + vibert-capu, TB / P95 | 95 / 215 ms; khôi phục thêm 23 / 47 ms | `results/mt_vi_en_seg_silero.csv` |

| Mất chữ đầu câu, pre-roll 300 → **600 ms** (mặc định) | VIVOS sạch 9,5 → 7,0% (tốt nhất có thể 8,0%), FLEURS sạch 27 → 13%; WER tốt hơn ở mọi ô (seed 0; FLEURS DEMAND 10 dB seed 2: +0,73); ASR P95 trong nhiễu 5–7,5 → 1,4–2,4 s | `results/preroll_*.csv` |
| Nhận dạng bị kẹt (cấu hình gốc), PhoWhisper + Silero + lọc | đoạn giọng thật lâu nhất 10–34 s ở mọi bộ (kể cả sạch); đoạn chỉ có nhiễu tới 20–30 s (DEMAND) | `results/stall_*.csv` |
| Thử giới hạn token 15/s + 32 (mặc định **tắt**) | lâu nhất còn 1,5–3 s, P95 ~1,5 s; nhưng WER tệ hơn: sạch +1,12, DEMAND +0,6 đến +1,9; MUSAN 0 dB −0,52, FLEURS −0,59 | `results/stall_*.csv` |
| Chống kẹt theo từng lượt giải mã (mặc định **tắt**) | (C+): lượt T=0 giới hạn ≥ 100 token, các lượt giải mã lại 15/s + 32. ASR lâu nhất còn 2,9 s (A: 35,9 s); hai ô chính không tệ hơn (VIVOS sạch 0,00; FLEURS −0,30), nhưng DEMAND 5/0 dB +1,64/+1,43 vì vòng lặp bị cắt ngắn rồi được chấp nhận (một câu thừa khoảng 11 từ). Chưa cấu hình nào đạt tiêu chí | `results/antistall_*.csv` |

Chi tiết từng bench nằm ở mục 4 ("Chống câu ma") và mục 6.2.

**Độ trễ trong app thật với cấu hình này** (`phowhisper-small`; log `--latency-log`, tổng hợp bằng `eval/latency_report.py`; kịch bản ở [docs/manual_test.md](docs/manual_test.md)). Log nằm ngoài repo vì chứa nguyên văn lời nói. Mọi đoạn đều được phát, không đoạn nào bị bỏ. Đơn vị ms, ô ghi P50 / P95:

| Máy, chế độ | Log · phiên · đoạn | ASR | TTS | Chờ phát | **Độ trễ xử lý** | **Khi nói liên tục** (e2e) |
|---|---|---|---|---|---|---|
| M1 8 GB, CLI | 4 · 4 · 31 | 1353 / 2204 | 1035 / 1603 | 9 / 18 | 3167 / 4912 | 3285 / 4925 |
| M1 8 GB, giao diện, không gọi | 5 · 6 · 21 | 1125 / 2540 | 1134 / 1774 | 9 / 21 | 3006 / 4986 | 3027 / 4997 |
| M1 8 GB, qua Meet | 7 · 8 · 55 | 1268 / 2265 | 1022 / 1936 | 10 / 1847 | 2948 / 4799 | 3039 / 5748 |
| **M1 8 GB, gộp** | **16 · 18 · 107** | 1273 / 2321 | 1026 / 1765 | 9 / 1513 | **3036 / 5010** | **3142 / 5391** |
| M6 24 GB, không gọi | 3 · 3 · 15 | 1039 / 1355 | 1208 / 5021 | 6 / 149 | 3015 / 6919 | 3030 / 6932 |
| M6 24 GB, qua Meet | 1 · 1 · 16 | 1034 / 1381 | 1183 / 2377 | 324 / 3150 | 2932 / 4420 | 3711 / 6103 |
| **M6 24 GB, gộp** | **4 · 4 · 31** | 1039 / 1356 | 1203 / 4533 | 7 / 2332 | **2935 / 6427** | **3291 / 6717** |

- **Độ trễ xử lý** = e2e − chờ phát: từ lúc hết tiếng nói đến lúc bản dịch sẵn sàng. Trong đó có 0,6 s chờ im lặng để biết câu đã hết.
- **Khi nói liên tục** = e2e: từ lúc hết tiếng nói đến lúc tiếng Anh bắt đầu phát.
  - Các bản dịch phát lần lượt theo thứ tự câu, không chồng lên nhau, nên câu sau phải chờ câu trước phát xong. Phần chờ này chiếm phần lớn cột "chờ phát".
  - Phần còn lại của cột "chờ phát" là lúc chờ một câu trước chưa dịch xong (tối đa 5 s), cộng tối đa một khối âm thanh đầu ra (thường 5–20 ms).
  - Khi thử không gọi, người nói nói từng câu rồi chờ, nên gần như không phải chờ phát.
  - Qua Meet, người nói nói liên tục hơn, nên chờ phát P95 lên 1,8 s (M1) và 3,2 s (M6).
- **Khâu chậm nhất:** trên M1 là ASR. Trên M6 là TTS: Edge TTS là dịch vụ cloud, M6 không làm nó nhanh hơn, còn ASR thì nhanh hơn khoảng 20%.
- **TTS chậm phụ thuộc mạng lúc đo.** Trên M6 (4/12), 4/39 lần gọi TTS mất ≥ 3 s, và đó là lý do P95 của M6 cao hơn M1. Cả 4 lần đều tốn thời gian tra DNS tên máy chủ TTS (mục 6.4). Trên M1 (11–19/11), không lần nào trong 130 lần gọi mất ≥ 3 s.
- **Log M1** đo từ 11/11 đến 19/11, nên trải qua vài phiên bản app: pre-roll 300 ms ở các log trước 16/11, bảng thuật ngữ từ 15/11. Tính 16 log có cấu hình gần mặc định; 5 log còn lại bị loại vì chạy thử trần token, không rõ chế độ chạy, hoặc trống.
- Bảng chi tiết từng khâu, danh sách file log của từng dòng và lệnh tạo lại: [docs/report_numbers.md](docs/report_numbers.md), mục 4.

### 6.2 Chi tiết bench dịch

**Chất lượng dịch (Argos vi→en, FLEURS test, 347 câu, `results/mt_vi_en.csv`):**

| Đầu vào dịch | WER đầu vào | BLEU | chrF | BLEU (bỏ hoa/thường) | chrF (bỏ hoa/thường) | Trễ dịch TB / P95 |
|---|---|---|---|---|---|---|
| Câu nguồn chuẩn (`text`) | 0 | **27,8** | **55,4** | 28,4 | 55,9 | 308 / 551 ms |
| Câu chuẩn viết thường, bỏ dấu câu (`text_norm`) | 0 | 18,1 | 49,7 | 19,9 | 51,5 | 429 / 889 ms |
| Chữ ASR `small` | 21,0% | 12,7 | 41,7 | 13,4 | 42,6 | 416 / 726 ms |
| Chữ ASR `phowhisper-small` | 13,0% | 15,8 | 45,4 | 16,7 | 46,6 | 356 / 599 ms |

Đọc bảng:
- Với PhoWhisper, BLEU giảm 12,1 điểm so với câu chuẩn. **9,7 điểm là do mất chữ hoa và dấu câu**: PhoWhisper trả về chữ thường, không có dấu câu, và Argos dịch kém hẳn với kiểu đầu vào này. Chỉ 2,4 điểm là do nhận sai chữ.
- Bỏ phân biệt hoa thường thì mức giảm do định dạng vẫn còn 8,5 điểm, nên đây là lỗi dịch thật chứ không chỉ do cách chấm.
- PhoWhisper giúp bản dịch tốt hơn `small` 3,1 BLEU và 3,8 chrF.
- Google bị chặn (HTTP 429) suốt lượt đo, nên chưa có số so sánh.
- Độ trễ được đo khi CPU đang chạy song song bench ASR, nên cao hơn thực tế.
- Hai lần chạy cho cùng điểm số.

**So sánh model dịch offline (FLEURS test, 347 câu, BLEU / chrF, `results/mt_vi_en_models.csv`):**

| Đầu vào dịch | Argos | NLLB-200-600M | M2M100-418M |
|---|---|---|---|
| Câu nguồn chuẩn (`text`) | 27,8 / 55,4 | **34,6 / 60,1** | 27,3 / 54,9 |
| Viết thường, bỏ dấu câu (`text_norm`) | 18,1 / 49,7 | **25,0 / 54,2** | 19,2 / 50,6 |
| Chữ ASR `small` | 12,7 / 41,7 | **16,9 / 44,2** | 12,9 / 41,6 |
| Chữ ASR `phowhisper-small` | 15,8 / 45,4 | **21,3 / 49,4** | 11,9 / 44,8 |
| Trễ dịch TB / P95 khi máy rảnh (50 câu, chữ PhoWhisper, beam 4) | **226 / 412 ms** | 1108 / 1560 ms | 863 / 1285 ms |

- NLLB tốt nhất ở cả bốn điều kiện. Với đầu vào thật của app (chữ PhoWhisper), NLLB hơn Argos 5,6 BLEU và 3,9 chrF.
- NLLB chậm gấp khoảng 5 lần Argos và vượt mục tiêu 500 ms/câu. Dùng beam 1 thì nhanh hơn (TB 779 ms, P95 1145 ms, 4 luồng) mà BLEU chỉ giảm 0,8 (20,1 so với 20,8, trên 50 câu). Dùng 8 luồng lại chậm hơn 4 luồng.
- Câu FLEURS dài, còn đoạn nói thật trong app thường ngắn hơn. Vì vậy đã đo thêm theo cách cắt đoạn như app (`results/mt_vi_en_restore.csv`, 09/11/2026, M1 khi máy rảnh, beam 4 như app):
  - 347 câu FLEURS được cắt bằng webrtcvad + Segmenter thành 761 đoạn, trung bình 14,8 từ mỗi đoạn;
  - từng đoạn được nhận dạng bằng PhoWhisper-small, khôi phục bằng `vibert-capu`, rồi dịch.
  - NLLB mất **552 / 1160 ms** mỗi đoạn (TB / P95). Con số này thấp hơn 1108 / 1560 ms khi dịch nguyên câu, nhưng vẫn vượt mục tiêu 500 ms. Argos cùng cách đo mất 97 / 214 ms (bảng "Khôi phục chữ hoa và dấu câu" bên dưới).
- M2M100 không hơn Argos. Một điểm bất thường chưa giải thích: BLEU của M2M100 với chữ PhoWhisper thấp hơn với chữ `small`, dù chrF lại cao hơn.
- Ở bảng này, điểm chất lượng đo trên 347 câu. Độ trễ đo lại riêng khi máy rảnh: hàng số trễ dùng 50 câu, các số beam 1 cũng là 50 câu.
- Giấy phép NLLB là CC-BY-NC-4.0, chỉ dùng phi thương mại. Mặc định của app vẫn là Argos, sau khi bench khôi phục bên dưới cho thấy Argos kèm khôi phục vừa nhanh vừa gần bằng NLLB.

**Mất điểm ở đâu (`results/mt_vi_en_oracle.csv`, `eval/mt_oracle_ablation.py`, 347 câu, BLEU):** câu nguồn chuẩn được bớt dần thông tin cho tới khi giống chữ ASR.

| Câu đưa vào dịch | Argos | NLLB-600M |
|---|---|---|
| Viết thường, không dấu câu (`norm`) | 18,1 | 25,0 |
| + chữ hoa đầu câu, dấu chấm cuối (`sent`) | 18,9 | 25,5 |
| + chữ hoa thật, ví dụ tên riêng (`case+sent`) | 21,4 | 28,9 |
| + dấu câu thật (`punct+sent`) | 24,1 | 31,0 |
| Câu chuẩn (`full`) | 27,8 | 34,6 |

Dấu câu giữa câu là phần đáng giá nhất (+5,2 và +5,5 BLEU so với `sent`), sau đó là chữ hoa tên riêng (+2,5 và +3,4). Chỉ viết hoa chữ đầu và thêm dấu chấm cuối thì gần như không giúp được gì.

**Khôi phục chữ hoa và dấu câu (`results/mt_vi_en_restore.csv`, máy rảnh, PhoWhisper-small, 347 câu, BLEU / chrF):**

| Đầu vào | Bộ dịch | `off` | `sent` | `vibert-capu` |
|---|---|---|---|---|
| Viết thường, bỏ dấu (`text_norm`) | Argos | 18,1 / 49,7 | 18,9 / 50,1 | **24,9 / 53,8** |
| | NLLB | 25,0 / 54,2 | 25,5 / 55,5 | **30,4 / 58,3** |
| Chữ ASR cả bản ghi (`asr`) | Argos | 15,8 / 45,4 | 16,3 / 45,9 | **18,8 / 47,8** |
| | NLLB | 21,3 / 49,4 | 21,4 / 49,5 | **23,1 / 51,1** |
| **Như app: cắt đoạn rồi ASR (`asr_seg`)** | Argos | 13,0 / 43,7 | 13,5 / 44,3 | **15,8 / 46,1** |
| | NLLB | 16,6 / 46,5 | 16,7 / 46,6 | **18,2 / 48,0** |

Độ trễ mỗi đoạn trong điều kiện `asr_seg` (761 đoạn, trung bình 14,8 từ), trung bình / P95:

| | Argos | NLLB |
|---|---|---|
| Dịch | 110 / 239 ms (97 / 214 ms khi có `vibert-capu`) | 586 / 1233 ms (552 / 1160 ms khi có `vibert-capu`) |
| Khôi phục `vibert-capu` | 22 / 44 ms | 22 / 44 ms |

- **`vibert-capu` giúp cả hai bộ dịch ở mọi điều kiện.** Trong điều kiện giống app nhất (`asr_seg`), Argos tăng +2,8 BLEU / +2,4 chrF, NLLB tăng +1,6 / +1,5. Chi phí chỉ khoảng 22 ms mỗi đoạn.
- Trên câu chuẩn bỏ dấu, `vibert-capu` cho Argos 24,9 BLEU, cao hơn cả mức "chỉ thêm dấu câu thật" (24,1), vì nó khôi phục được cả chữ hoa tên riêng. Riêng dấu câu thì đo trên chữ FLEURS bỏ dấu: F1 0,81 (dấu chấm 0,88, dấu phẩy 0,70), chữ hoa F1 0,88. Phép đo này chỉ chạy một lần để khám phá.
- **Cắt đoạn như app làm mất điểm:** WER tăng từ 13,0% lên 15,9%, và câu bị cắt giữa chừng nên khó dịch. Argos giảm từ 15,8 xuống 13,0 BLEU, NLLB từ 21,3 xuống 16,6. Đây là khoảng mất mà các số `asr` trước đây không thấy.
- Bảng trên đo với webrtcvad, mặc định khi đó. **Với mặc định mới (Silero + bộ lọc ASR, `results/mt_vi_en_seg_silero.csv`):** Argos đạt 12,35 / 43,4 (`off`) và **15,15 / 45,5** (`vibert-capu`), tức **thấp hơn khoảng 0,7 BLEU** so với webrtc. WER nguồn gần như không đổi (15,9%). Lý do: Silero cắt nhiều đoạn hơn (843 đoạn, trung bình 13,3 từ, so với 761 đoạn, 14,8 từ), nên câu bị chia nhỏ hơn. Đổi lại, trên audio có nhiễu, Silero giảm câu ma 75–100% (mục 4, "Chống câu ma"). Muốn bù khoản mất này thì gom đoạn ngắn trước khi dịch (mục 9).
- **Đạt mục tiêu ≤500 ms/đoạn:** Argos có hoặc không có `vibert-capu`. NLLB **không đạt**: trung bình khoảng 0,57 s, P95 khoảng 1,2 s.
- **Bất thường:** trên bộ 25 câu tự viết (đo khi tham chiếu chưa duyệt; khi duyệt, tham chiếu của bộ này không đổi), `sent` làm *giảm* điểm (Argos từ 31,5 xuống 28,2). Xem mẫu thì thấy câu có chữ hoa đầu và dấu chấm cuối khiến Argos chuyển sang thì quá khứ ("I was", "began"), có lẽ vì giống văn tin tức. Vì vậy `sent` không phải lựa chọn an toàn. Trên bộ này, `vibert-capu` đưa Argos từ 31,5 lên 40,9 và NLLB từ 35,6 lên 48,6, nhưng bộ này chưa được dùng để kết luận.
- `src_wer` của `text_norm` + `vibert-capu` là 0,0002 thay vì 0, vì nhãn `$MERGE_SPACE` có lúc ghép hai từ làm một.

### 6.3 Số đo tay cũ (cấu hình MVP: Whisper `small`/`medium`, webrtcvad, chưa lọc câu ma, chưa khôi phục)

Các số này đo tay trước khi có bench, chỉ để tham khảo lịch sử. Chúng **không** áp dụng cho cấu hình hiện tại.

**Độ trễ khi không gọi Meet (model `small`, 4 câu):** 2,45–2,69 s, **trung bình ≈ 2,57 s**. Trong đó có khoảng 0,6 s là thời gian chờ im lặng để biết câu đã kết thúc.

**So sánh model `small` và `medium` (cùng 5 câu tiếng Việt):**

| Câu gốc | small nhận dạng | medium nhận dạng |
|---|---|---|
| Ngày mai trời nắng hay mưa? | Ngay mai **tới nặng** hay mưa | Ngay mai **tới nặng** hay mưa |
| Tôi muốn đi học võ, đi tập gym. | …học **phỏ**, đi tập **dím** | …học **vỏ**, đi tập **diễn** |
| Bạn ăn tối chưa? | **Bàn** ăn tối chưa | Bạn **ảnh tội** chưa |
| Tôi là sinh viên ĐH Bách Khoa Hà Nội | …**Bạch** Khoa… | ✅ đúng hoàn toàn |
| Cuộc họp sẽ bắt đầu lúc ba giờ chiều | ✅ đúng | ✅ đúng |
| **Tỷ lệ lỗi âm tiết** | **7/37 ≈ 19%** | **7/37 ≈ 19%** |
| **Độ trễ trung bình** | **2,74 s** | **4,61 s** |

**Khi gọi thật qua Google Meet:** người bên kia nghe được tiếng Anh, nhưng độ trễ tăng lên **≈ 4,7–10,5 s** và xuất hiện các câu "ma" (xem mục 8).

### 6.4 Máy mới: MacBook Pro M6, 24 GB (4/12/2026)

Cấu hình app như mục 6.1: PhoWhisper, Silero, bộ lọc, vibert-capu, Argos. CPU của M6 có 12 nhân, chia ba loại: 2 "Super", 4 "Performance" và 6 "Efficiency". Máy cũ M1 có 4 nhân Performance và 4 nhân Efficiency.

**Chọn model: small hay medium (app thật, không gọi, cùng 8 câu nói thật, n = 8 đoạn mỗi model).** Log `m6_small_20261204_2125.csv` và `m6_medium_20261204_2127.csv` nằm ngoài repo vì chứa nguyên văn lời nói.

| | `phowhisper-small` (mặc định) | `phowhisper-medium` |
|---|---|---|
| ASR P50 | **1,03 s** | 3,02 s (gấp khoảng 3 lần) |
| TTS P50 | 1,17 s | 1,06 s |
| Độ trễ xử lý P50 / P95 | **2,89 / 3,30 s** | 4,82 / 8,12 s |
| Khi nói liên tục (e2e) P50 / P95 | **2,89 / 3,30 s** | 5,08 / 8,81 s |
| Chữ nhận dạng | giống hệt medium ở 6/8 câu | 2 câu khác nhau một từ |

- Hai câu khác nhau: "chát chiêu" (small) và "chắc chiêu" (medium), cả hai đều sai so với "chắt chiu"; small viết "cùng với bạn thân", medium bỏ chữ "cùng".
- P95 của medium bị đẩy lên bởi một lần TTS mất 5,9 s ở giữa phiên. Lần chậm này không liên quan đến model (xem phần TTS bên dưới).
- Đây là so sánh trên cùng 8 câu, nên chỉ dùng để so hai model. Độ trễ chung của M6 là số gộp 4 log (31 đoạn) ở mục 6.1: độ trễ xử lý P50 / P95 2,94 / 6,43 s, khi nói liên tục 3,29 / 6,72 s.
- **Quyết định: giữ `phowhisper-small` làm mặc định.** Trên M6, medium chậm gấp 3 lần mà không cải thiện chất lượng rõ rệt trên giọng thật. Vì vậy small là lựa chọn cho dịch trực tiếp, trên cả máy 8 GB lẫn máy mạnh hơn. Bench FLEURS cho medium WER thấp hơn (13,0% so với 16,7%, mục 6.1), nhưng trong dịch trực tiếp không đáng thêm khoảng 2 s mỗi câu.

**Số luồng CPU cho nhận dạng** (`results/asr_threads_m6.csv`, chữ từng đoạn ở `results/asr_threads_m6_segments.tsv`):
- App để CTranslate2 tự chọn số luồng: faster-whisper `cpu_threads=0`, `num_workers=1`. Đếm luồng của tiến trình trên M6 cho thấy giá trị 0 nghĩa là **4 luồng** (nếu có đặt biến môi trường `OMP_NUM_THREADS` thì theo biến đó). Khôi phục dấu câu (vibert-capu) và dịch (Argos, NLLB, M2M100) cũng dùng mặc định 4 luồng của CTranslate2, `inter_threads=1`.
- Đo bằng `eval/asr_bench.py --asr-threads N` trên 50 câu VIVOS test sạch, `phowhisper-small`, Silero và bộ lọc như app. Mỗi cấu hình chạy 2 vòng, vòng sau theo thứ tự ngược lại. Số trong bảng gộp cả 2 vòng (100 đoạn):

| Số luồng | ASR P50 | TB | P95 | P50 so với mặc định | WER |
|---|---|---|---|---|---|
| 0 (mặc định, = 4) | 1 054 ms | 1 190 ms | 1 284 ms | – | 5,46% |
| 4 | 1 057 ms | 1 200 ms | 1 230 ms | +0,3% | 5,46% |
| 6 | 924 ms | 1 073 ms | 1 126 ms | −12,3% | 5,46% |
| 8 | 915 ms | 1 087 ms | 1 157 ms | −13,1% | 5,46% |

- Chữ nhận dạng **giống hệt nhau** ở cả 8 lượt (400 đoạn), và WER không đổi.
- Kết luận: nhanh hơn chưa tới ngưỡng 15% đã đặt ra trước khi đo. Mức lợi là khoảng 0,13 s mỗi câu, tức khoảng 4% e2e. Vì vậy **mặc định giữ nguyên** và không thêm chế độ tự chọn số luồng theo số nhân.
- Có thêm cờ `--asr-threads N` (CLI, giao diện và bench) để thử. Số luồng thực tế được ghi vào cột `asr_threads` của latency log.

**TTS thỉnh thoảng chậm** (`eval/tts_bench.py`, `results/tts_edge_m6.csv`). Đo 30 lần gọi Edge TTS đúng như app gọi, chia thành 5 phiên. Mỗi phiên chạy trong một tiến trình mới, như khi mở app. Các câu trong phiên cách nhau 5 s, các phiên cách nhau 75 s.

| | n | P50 | TB | P95 | Max | Số lần ≥ 3 s |
|---|---|---|---|---|---|---|
| Câu đầu mỗi phiên | 5 | 985 ms | 2 510 ms | 4 949 ms | 5 003 ms | 2/5 |
| Các câu sau | 25 | 859 ms | 1 168 ms | 3 330 ms | 4 579 ms | 2/25 |

- Câu đầu **không chậm một cách nhất quán**: 3/5 phiên bình thường (0,85–0,99 s). Phần chậm thêm cố định ở câu đầu là lần import `edge_tts`, khoảng 60 ms.
- Cả 4 lần chậm (3,8–5,0 s) đều do **phân giải DNS** tên `speech.platform.bing.com`, mất 3,1–4,1 s. Máy chủ tổng hợp giọng luôn trả byte âm thanh đầu tiên trong vòng 0,53 s.
- Hỏi thẳng từng DNS server: hai DNS IPv6 của nhà mạng có 2/6 lần mất 3,8 s hoặc hết giờ; router 192.168.1.1 thì 0/3 lần.
- Bản ghi địa chỉ của tên này có TTL 60 s, nên lần tra lại có thể rơi vào giữa phiên. Điều này giải thích lần TTS 5,9 s ở giữa phiên medium. Trong 5 log thật trên M6, 4/39 lần gọi TTS mất ≥ 3 s, trong đó có câu đầu của 2/5 phiên (5,45 s và 4,84 s).
- **TTS chậm phụ thuộc mạng lúc đo, không phụ thuộc máy:** log M1 (11–19/11) có 0/130 lần gọi ≥ 3 s, lâu nhất 2,7 s.
- edge-tts mở **kết nối WebSocket mới cho mỗi lần gọi** (mỗi lần một `aiohttp.ClientSession` mới, app còn tạo event loop mới), nên không có kết nối nào để mở sẵn. Vì vậy **không làm "mở sẵn kết nối"**, và cũng chưa thêm cơ chế gọi lại hay hủy giữa chừng.
- Hướng có thể thử sau, cần đo lại trước khi làm: giữ cache DNS của máy luôn ấm trong suốt phiên, hoặc dùng DNS khác cho mạng.

## 7. Đã giải quyết được

- ✅ Đi trọn vẹn từ micro đến bên nghe qua micro ảo, theo đúng kiến trúc 8 module. Đã chạy được với Google Meet.
- ✅ **Câu dài và khoảng dừng:** dùng VAD kết hợp cắt câu ở 15 s.
- ✅ **TTS chậm hơn tốc độ nói:** mọi hàng đợi đều có giới hạn; quá tải thì bỏ câu cũ nhất và báo cảnh báo.
- ✅ **Kết quả về sai thứ tự:** bộ đệm sắp xếp lại theo `segment_id`; câu bị lỗi được đánh dấu bỏ qua để không làm kẹt các câu sau.
- ✅ **Stop phải bỏ kết quả cũ:** dùng `session_id`, mọi khâu tự loại kết quả của phiên trước.
- ✅ **Thu âm không bị nghẽn:** callback âm thanh không chạy tác vụ nặng.
- ✅ **Không vòng lặp từ chính app:** âm thanh dịch không bao giờ phát ra loa.
- ✅ **Dịch offline:** Google Translate từng chặn IP vì gọi quá nhiều, nên chuyển sang chạy model Argos trực tiếp bằng CTranslate2, không cần thư viện `argostranslate` vốn kéo theo PyTorch nặng vài GB.
- ✅ **Đổi model ngay trên giao diện:** tải ở luồng nền, giữ model trong RAM để đổi qua lại nhanh.
- ✅ **Mất thiết bị hay lỗi mạng chỉ bị báo lỗi**, ứng dụng không sập.
- ✅ **Nhận dạng tiếng Việt tốt hơn:** mặc định PhoWhisper-small, WER trên FLEURS giảm từ 27,3% (`small`) xuống 16,7% (`results/asr_fleurs_demand.csv`). Chưa convert thì app dùng tạm `small` và báo rõ.
- ✅ **Câu "ma" khi có nhiễu:** Silero VAD và bộ lọc ASR (danh sách đen, ngưỡng độ tin cậy, viết vòng lặp một lần), bật mặc định. Trên 100 clip chỉ có nhiễu, số câu ma giảm từ 96–141 xuống 0–26 (`results/guard*_vivos_*.csv`).
- ✅ **Token rác "unk", "ofc":** PhoWhisper đôi khi viết thêm những từ này. Bộ lọc ASR bỏ chúng khi chúng đứng riêng thành một từ.
  - Danh sách nằm ở `src/audio_translator/junk_tokens_vi.txt`, kèm bằng chứng cho từng từ. Muốn thêm từ mới thì sửa file này, không cần sửa code.
  - "unk": 3 lần trong log thật, 3/1166 đoạn bench.
  - "ofc": 1 lần trong log thật, 1/244 đoạn FLEURS.
  - Tham chiếu VIVOS/FLEURS không chứa hai từ này.
  - Tính lại WER từ transcript đã lưu thì không ô nào tệ hơn: DEMAND 0 dB 11,76 → 11,66; FLEURS 15,65 → 15,62 (`results/stall_*.csv`, cấu hình gốc).
- ✅ **Mất chữ đầu câu** ("đồ án" → "án"): lấy lùi lại 600 ms thay vì 300 ms khi bắt đầu câu, quy tắc bắt đầu câu giữ nguyên. FLEURS sạch giảm từ 27% xuống 13% số câu mất từ đầu; ở seed 0 WER tốt hơn ở mọi ô (`results/preroll_*.csv`).
- ✅ **Dịch kém vì chữ ASR không có dấu câu:** khôi phục chữ hoa và dấu câu bằng vibert-capu trước khi dịch, +2,8 BLEU với Argos trong điều kiện giống app (`results/mt_vi_en_restore.csv`).
- ✅ **Tham chiếu dịch tự viết đã duyệt:** 25 câu `mt_custom_vi_en.tsv` và 27 câu `mt_glossary_vi_en.tsv` **đã được tác giả duyệt ngày 2026-11-16** (sửa 6 tham chiếu và 1 câu nguồn). Số đo trên bộ đã duyệt: `results/mt_vi_en_models_reviewed.csv`, `results/mt_glossary_vi_en_reviewed.csv`.
- ✅ **Bench đo được, chạy lại ra đúng số:** WER/CER, BLEU/chrF, độ trễ từng khâu bench, seed cố định (kể cả seed của bộ giải mã CTranslate2).
- ✅ **Tên riêng khi nói tiếng Anh:** kiểm tra hai lượt (`verify`, mặc định của Anh → Việt từ 09/12). Trên 24 bản ghi mới, tên tìm được tăng từ 5 lên 13/18 (sạch) và từ 5 lên 9/18 (DEMAND 10 dB), không có tên sai; trên FLEURS lượt 2 không chạy lần nào (mục 4, "Tên riêng khi nhận dạng tiếng Anh").
- ✅ **Công cụ đo độ trễ trong app thật:** `--latency-log` và `eval/latency_report.py`. Đã đo trên M1 (16 log, 107 đoạn) và M6 (4 log, 31 đoạn), tách độ trễ xử lý và độ trễ khi nói liên tục (mục 6.1).

## 8. Vấn đề đang gặp (cần góp ý)

1. **Nhận dạng có lúc bị kẹt khoảng 20 s.**
   - Trong một phiên Meet (12/11), một đoạn tạo ra chữ vô nghĩa ("vơ sơ đê a tha nói.") mất 20 031 ms nhận dạng. Các câu sau phải chờ, e2e lên tới 22 s.
   - Nguồn: số do người dùng chép lại; file log gốc đã bị ghi đè nên mất. Từ đó kịch bản thử đặt tên log theo ngày giờ.
   - Nguyên nhân đã tái hiện được với đoạn nhạc 3 s (22,2 s): faster-whisper giải mã lại tối đa 6 lần (temperature 0 → 1,0), và mỗi lần bị loại lại chạy tới 224 token, khoảng 6–7 s.
   - Bộ lọc câu ma không chặn được vì `no_speech_prob` ≈ 0.
   - Bench (`results/stall_*.csv`) cho thấy kẹt xảy ra cả trên giọng **sạch**: đoạn lâu nhất 10–34 s ở mọi bộ.
   - Giới hạn token 15/s + 32 hết kẹt (lâu nhất 1,5–3 s), nhưng làm đổi kết quả beam search: thêm đuôi "a." hoặc chuỗi dấu chấm, nên WER sạch tệ hơn 1,12 điểm. Chỉ rút dãy temperature thì gần như không giới hạn được.
   - Chưa biến thể nào đạt tiêu chí "WER không tệ hơn quá 0,5 điểm", nên **mặc định vẫn tắt**. Cờ thử nghiệm của app hiện là `--asr-anti-stall`, xem mục bên dưới.
   - Đã thử thêm 3 cách chống kẹt theo từng lượt giải mã (`results/antistall_*.csv`, plan `plan-asr-anti-stall.md`):
     - (B) giới hạn token kèm bỏ đuôi rác;
     - (C) chỉ giới hạn các lượt giải mã lại;
     - (C+)/(C2) giới hạn rộng cho lượt T=0, có hoặc không có ngân sách thời gian.
   - Kết quả: (C+) hết kẹt (ASR lâu nhất 2,9 s) mà hai ô chính không tệ hơn, nhưng vẫn tệ hơn ở DEMAND 5 và 0 dB, nên **mặc định vẫn tắt**. Thêm hai lượt thử, C3 và C4, đều chưa đạt; hướng chống kẹt dừng ở đây (`plan-asr-anti-stall.md`).
     - C3: lượt T=0 bị cắt hoặc bị lặp thì giải mã lại.
     - C4: trần tính bằng token thực, và không bao giờ chấp nhận một lượt bị cắt.
     - C4 hết kẹt dài (ASR lâu nhất 6–9,6 s, so với 35,9 s) nhưng làm mất trọn vài câu ở DEMAND 0 dB (+2,96 WER), vì faster-whisper vẫn chọn lượt bị cắt khi mọi lượt đều thất bại.
     - Mặc định giữ nguyên. Thử trong app bằng `--asr-anti-stall c4a`, kịch bản (e) trong `docs/manual_test.md`.
   - **Quyết định (17/11/2026; giảng viên để sinh viên tự quyết):** chống kẹt là **ô tùy chọn trên giao diện, mặc định tắt** (preset `c4b`). Pre-roll 600 ms (mặc định từ 16/11) đã làm p95 ASR trong nhiễu giảm từ 5–7,5 s xuống 1,4–2,4 s (`results/preroll_*.csv`), vì câu bị cắt mất đầu dễ làm Whisper rơi vào vòng lặp.
     - Phát hiện phụ: CTranslate2 chỉ sinh `max_length // 2` token, nên các trần trước đây thực tế chỉ dùng khoảng một nửa số token.
   - Đèn báo cảnh báo người nói khi nhận dạng quá 3 s / 6 s.
2. **Khi nói liên tục, độ trễ cao hơn độ trễ xử lý.** Độ trễ app thật đã đo trên M1 (16 log, 107 đoạn) và M6 (4 log, 31 đoạn), mục 6.1.
   - Độ trễ xử lý P50 (số gộp) là 3,04 s trên M1 và 2,94 s trên M6.
   - Các bản dịch phát lần lượt, nên khi nói liên tục câu sau phải chờ câu trước phát xong. Qua Meet, độ trễ xử lý P95 là 4,8 s (M1) và 4,4 s (M6), nhưng e2e P95 là 5,7 s và 6,1 s.
   - Hướng giảm nằm ở mục 9 (phát TTS dần theo từng phần, chỉnh thời gian chờ im lặng).
3. **Tiếng người nói ở nền vẫn bị dịch:** Silero nghe đúng là có giọng người (quán cà phê, phòng họp), nên 22–26/100 clip DEMAND vẫn ra chữ (`results/guard2_vivos_demand.csv`). Đây là bài toán chỉ nghe người dùng, chưa có hướng giải.
4. **Cắt đoạn làm mất điểm dịch:** câu bị cắt giữa chừng khó dịch. Argos giảm từ 15,8 BLEU (cả bản ghi) xuống 13,0 (cắt đoạn, webrtc), Silero còn thấp hơn khoảng 0,7 vì cắt đoạn ngắn hơn (`results/mt_vi_en_restore.csv`, `results/mt_vi_en_seg_silero.csv`).
   - **Quyết định (17/11/2026): không gom đoạn trước khi dịch.** Gom đoạn nghĩa là phải chờ thêm câu sau mới dịch, nên làm tăng độ trễ. Ưu tiên độ trễ (giảng viên đã duyệt độ trễ hiện tại), và chất lượng dịch khi dùng thật đã đạt yêu cầu. Để làm hướng mở rộng (mục 9).
5. **Nhận dạng vẫn còn sai** (WER 16,7% trên FLEURS), nhất là dấu thanh và tên riêng. `phowhisper-medium` tốt hơn trên bench (13,0%), nhưng trong app thật trên M6 nó chậm gấp 3 lần mà chữ gần như giống small. Vì vậy vẫn giữ small (mục 6.4).
6. **Nghi có vòng lặp âm thanh khi gọi:** micro thu lại tiếng phát từ loa, làm một câu xuất hiện hai lần. Tạm thời phải đeo tai nghe; chưa kiểm chứng lại.
7. **Bốn cặp Việt → Pháp, Trung, Nhật, Hàn chưa được người bản ngữ đánh giá**, và chỉ có một chiều. Nguồn tiếng Trung, Nhật, Hàn chưa hỗ trợ, vì các bộ lọc nhận dạng tách từ theo dấu cách.
8. **TTS và dịch dự phòng dùng dịch vụ không chính thức, cần internet.**
   - TTS thỉnh thoảng mất 3–5 s thay vì khoảng 1 s, cả ở câu đầu lẫn giữa phiên. Nguyên nhân là phân giải DNS tên máy chủ TTS, không phải phía máy chủ (mục 6.4). Hiện tượng này phụ thuộc mạng lúc đo: gặp trên M6 ngày 4/12 (4/39 lần gọi), không gặp trong log M1 tháng 11 (0/130). Chưa sửa.

## 9. Hướng phát triển

Theo định hướng của giảng viên: **ưu tiên làm cho nhận dạng Việt → Anh chính xác**, sau đó mở rộng **càng nhiều ngôn ngữ càng tốt**.

- [x] Thử **PhoWhisper** (VinAI) và **Whisper large-v3-turbo**, convert sang CTranslate2 để dùng với faster-whisper (mục 4, "Model tiếng Việt").
- [x] Truyền **câu mồi tiếng Việt** cho Whisper (`--asr-prompt`).
- [x] Lọc câu theo `no_speech_prob` / `avg_logprob` / danh sách đen, thêm **Silero VAD** (mục 4, "Chống câu ma").
- [x] Đo **WER** trên VIVOS/FLEURS (`eval/asr_bench.py`) và **chất lượng dịch** BLEU/chrF + độ trễ dịch trung bình/P95 (`eval/mt_bench.py`), ghi CSV.
- [x] Công cụ đo độ trễ từng khâu trong app thật (`--latency-log`, `eval/latency_report.py`).
- [x] Chạy đo thật theo `docs/manual_test.md` qua CLI, giao diện và Meet, trên M1 và M6, và ghi số vào mục 6.1.
- [ ] Đo thật trong môi trường ồn (kịch bản trong `docs/manual_test.md`).
- [x] Mặc định cấu hình Việt → Anh đã chọn qua bench: PhoWhisper-small, Silero + bộ lọc, vibert-capu, Argos.
- [x] Thử model dịch tốt hơn cho tiếng Việt: NLLB-600M hơn Argos 3–6 BLEU nhưng chậm gấp khoảng 5 lần (mục 6). Có trong app qua `--translator nllb-600m`.
- [x] Khôi phục chữ hoa và dấu câu trước khi dịch (mặc định `--restore auto`, mục 6): +1,6 đến +2,8 BLEU trong điều kiện giống app.
- [x] Đèn báo cho người nói (xanh / vàng / đỏ), chỉ quan sát (mục 4, "Đèn báo cho người nói").
- [x] Đo chống kẹt nhận dạng: trần token và dãy temperature ngắn (`results/stall_*.csv`). Chưa đạt tiêu chí WER nên mặc định vẫn tắt.
- [ ] Chống kẹt mà không làm đổi chữ: bỏ đuôi "a." / dấu chấm sau trần token, hoặc chỉ giới hạn các lượt giải mã lại.
- [x] Ô **Chống kẹt nhận dạng (thử nghiệm)** trên giao diện, mặc định tắt (preset `c4b`); model đã nạp nhận cài đặt mới ở lần Bắt đầu sau.
- [ ] *Hướng mở rộng, chưa làm (quyết định 17/11: ưu tiên độ trễ):* giảm mất điểm do cắt đoạn bằng cách dịch khi đoạn đã đủ câu, hoặc gom đoạn ngắn trước khi dịch.
- [ ] Chỉ nghe người dùng (bỏ tiếng người nói ở nền).
- [x] Gợi ý tên riêng hai lượt có kiểm chứng cho nguồn tiếng Anh (`verify`, mặc định của Anh → Việt từ 09/12; mục 4, "Tên riêng khi nhận dạng tiếng Anh").
- [ ] Giữ câu tiếng Anh của người Việt mà bộ lọc ASR đang bỏ hết chữ (avg_logprob < −1, 2/68 bản ghi), mà không làm tăng câu ma.
- [x] **Đa ngôn ngữ, bước đầu:** Việt ⇄ Anh hai chiều, Việt → Pháp / Trung / Nhật / Hàn một chiều; đổi cặp khi đang chạy.
- [ ] **Đa ngôn ngữ, tiếp theo:** chiều ngược lại (nguồn tiếng Pháp, Trung, Nhật, Hàn) và thêm ngôn ngữ đích.
- [ ] **Đổi số đọc thành chữ sang chữ số trước khi dịch:** "vào năm, một ngàn, chín trăm, bốn mươi" phải thành "vào năm 1940". Hiện câu này bị dịch sai ở cả bốn ngôn ngữ Pháp, Trung, Nhật, Hàn, ví dụ tiếng Pháp ra "cinq mille, neuf cents, quarante ans" (`plan-pairs-vi-x.md`, mục 16).
- [ ] Giảm độ trễ: phát TTS dần theo từng phần, chỉnh thời gian chờ im lặng, giảm beam size; thêm TTS offline (Piper).
- [ ] Edge–Cloud: cho chọn chạy tại máy hay trên cloud/GPU cho từng khâu và đo so sánh.
- [ ] Hỗ trợ Windows (VB-CABLE).

## 10. Xin góp ý từ chuyên gia

Mình rất mong được góp ý, đặc biệt về các câu hỏi sau:
1. Để nhận dạng tiếng Việt (nhất là dấu thanh) tốt hơn trên **laptop không có GPU**: nên dùng PhoWhisper, Whisper large-v3-turbo, hay một model/dịch vụ khác?
2. Cách lọc câu "ma" của Whisper và chống vòng lặp âm thanh hiệu quả trong ứng dụng thời gian thực?
3. Model dịch Việt → Anh nào chạy offline mà xử lý tên riêng tốt hơn Argos?
4. Nên thiết kế bộ đánh giá (WER, chất lượng dịch, độ trễ P95) thế nào để có ý nghĩa?
5. Kiến trúc pipeline (luồng + hàng đợi có giới hạn + `session_id`/`segment_id`) đã hợp lý chưa, có nên chuyển sang xử lý streaming không?

Vui lòng mở **Issue** trong repo này hoặc liên hệ trực tiếp với mình.

## 11. Cấu trúc thư mục

```
├── src/audio_translator/   mã nguồn
│   ├── __main__.py         điểm vào: giao diện, hoặc CLI khi có --cli
│   ├── gui.py, cli.py      tầng giao diện (gui_widgets.py: đèn, cột kênh, dải chữ chạy, ngăn Cài đặt, thanh thu gọn; gui_theme.py: màu, font, QSS của hai theme; gui_strings.py: mọi chữ hiển thị; assets/fonts/: Be Vietnam Pro, OFL)
│   ├── orchestrator.py     tầng điều phối (M1); latency_log.py: CSV độ trễ từng đoạn; health.py: đèn báo cho người nói
│   ├── model_manager.py    quản lý model Whisper
│   ├── capture.py → denoise.py → segmenter.py → asr.py → restore.py → translate.py → tts.py → playout.py → virtual_out.py   (M2 → M8)
│   └── config.py, models.py, devices.py, languages.py   dùng chung (languages.py: bảng ngôn ngữ trung tâm)
├── tests/                  968 test (pytest)
├── eval/denoise_bench.py   bench đo lọc nhiễu (WER/CER, độ trễ, RTF)
├── eval/asr_bench.py       bench so model ASR / câu mồi (WER/CER, độ trễ ASR)
├── eval/mt_bench.py        bench dịch: BLEU/chrF, độ trễ dịch, lỗi lan truyền ASR → dịch, cắt đoạn như app, khôi phục dấu câu
├── eval/mt_oracle_ablation.py   mất điểm dịch do chữ hoa hay do dấu câu (biến thể oracle của câu nguồn)
├── eval/latency_report.py   bảng TB / P95 / max từng khâu từ file --latency-log
├── eval/tts_bench.py       đo độ trễ Edge TTS: câu đầu phiên so với các câu sau, tách DNS / kết nối / tổng hợp
├── eval/data/              tập câu tự viết cho bench dịch (tham chiếu đã được tác giả duyệt)
├── scripts/convert_phowhisper.py   convert PhoWhisper sang CTranslate2 (chạy một lần)
├── scripts/convert_mt_model.py     convert NLLB-200 / M2M100 sang CTranslate2 (chạy một lần)
├── scripts/convert_capu_model.py   convert bộ khôi phục chữ hoa/dấu câu vibert-capu sang CTranslate2 (chạy một lần)
├── scripts/collect_hallucinations.py   thu thập câu ma từ nhiễu không trùng với bench
├── scripts/ui_contrast.py   bảng tương phản chữ/nền của hai theme (WCAG)
├── scripts/ui_screenshots.py   chụp 21 ảnh giao diện vào docs/ui/ (offscreen, 2x)
├── results/                CSV kết quả các bench
├── docs/manual_test.md     kịch bản thử thật: CLI, Google Meet, môi trường ồn, đèn báo, chế độ thu gọn
├── docs/demo_checklist.md  checklist buổi demo: chuẩn bị, kịch bản 7 phút, xử lý sự cố
├── docs/build_app.md       build Audio Translator.app và file .dmg, chứng chỉ tự tạo
├── macos_app/              đóng gói macOS: spec PyInstaller, launcher, --self-test, build.py, icon, "Đọc trước khi cài"
├── docs/ui/                ảnh giao diện: hai theme, 4 mức đèn, ngăn Cài đặt, băng lỗi, đổi kênh, thanh thu gọn, cửa sổ rất rộng
├── _bmad-output/           các bản kế hoạch thiết kế (tiếng Anh): MVP, quản lý model, ô chọn model, dịch offline
├── pyproject.toml, uv.lock, .python-version
├── README.md               (tài liệu này)
└── README.en.md            hướng dẫn cài đặt bằng tiếng Anh
```

> Ghi chú: mã nguồn được viết với sự hỗ trợ của **Claude Code** theo quy trình lập kế hoạch → cài đặt → review (xem `_bmad-output/`). Sinh viên chịu trách nhiệm định hướng, kiểm thử thực tế và đánh giá kết quả.
