---
title: 'Đóng gói app thành Audio Translator.app trong file .dmg (macOS, Apple Silicon)'
type: 'đóng gói (không đổi hành vi app)'
created: '2026-12-18'
status: 'đã duyệt 2026-12-18 (Q1–Q13 = A, 4 điều chỉnh ở §16); phần 1–5 xong trên feat/packaging (ghi chú ở §18); chờ chứng chỉ và (t); chưa merge'
baseline_revision: '06a6b45'
branch: 'feat/packaging'
route: 'full'
risk: 'trung bình (công cụ đóng gói, chữ ký và quyền của macOS là phần mới; src/ không đổi, uv run như cũ)'
context: ['plan-ui-console.md', 'plan-pairs-vi-x.md', 'plan-pair-en-vi.md', 'plan-model-selection.md',
          'plan-offline-translation.md']
---

## Mục đích và giới hạn

- **Kết quả:** `Audio Translator.app` nằm trong `AudioTranslator-0.1.0-arm64.dmg`. Bấm đúp là mở thẳng cửa sổ
  chính, không cần Terminal, uv hay Python trên máy.
- **Không đổi:** `orchestrator.py`, pipeline (asr, translate, restore, segmenter, tts, playout…), `cli.py`,
  `latency_log.py` và giao diện (`gui*.py`). Tiêu chí kiểm được: cuối nhánh, **`git diff main -- src/` rỗng**.
  Mọi thứ mới nằm trong thư mục mới `macos_app/` và file test mới `tests/test_macos_app.py`.
- **`uv run audio-translator` chạy như cũ.** Mốc đo ngày 18/12 trên `06a6b45`: `uv run --group eval pytest -q` →
  **907 passed** (71 s). Cuối nhánh phải có 907 test cũ cộng các test mới, và không test cũ nào bị sửa.
- **Lịch:** demo 27/12 (Chủ nhật). Ngừng sửa code từ 23/12. **Cổng quyết định 22/12** (Thứ Ba): nếu .app chưa đạt
  các tiêu chí ở §13.2 thì demo bằng `uv run`, đúng như `docs/demo_checklist.md` hiện tại.
- Chỉ làm bản Apple Silicon (arm64), macOS 14 trở lên (§9).
- Lần này chỉ viết plan. Nhánh `feat/packaging` tạo từ `main` (`06a6b45`), được push, không merge.

## 0. Tóm tắt đề xuất

| Câu hỏi | Đề xuất |
|---|---|
| 1. Công cụ | PyInstaller 6.x, chế độ onedir và BUNDLE (ra .app), arm64 |
| 2. Model | A: app đọc model trong `~/.cache` như `uv run` (máy demo đã có đủ). C (tải ở lần chạy đầu) làm sau demo. Không làm B |
| 3. File đi kèm | Gom mọi file không phải `.py` của gói `audio_translator` cùng asset của faster-whisper. Không sửa dòng `Path(__file__)` nào. Smoke test kiểm từng file |
| 4. Quyền micro | `NSMicrophoneUsageDescription`. Ký bằng một chứng chỉ tự tạo để macOS không hỏi lại quyền micro sau mỗi lần build |
| 5. Môi trường | Launcher đặt locale UTF-8 cho lệnh `say`, tắt App Nap. Edge, BlackHole và thiết bị chạy như cũ |
| 6. Nhật ký | `~/Library/Logs/Audio Translator/`: `app.log` và một file `latency_*.csv` cho mỗi lần mở app |
| 7. Dung lượng | .app khoảng 240–280 MB, .dmg khoảng 90–130 MB (ước lượng; số thật đo ở bước spike) |
| 8. Tên | Audio Translator, bundle id `com.audio-translator.gui`, phiên bản 0.1.0, số build là số commit |
| 9. Kiểm tra | Một lệnh `uv run --group package python macos_app/build.py`; tự chạy smoke test; kịch bản thử tay (t) |
| 10. Thời gian | Trước demo khoảng 3 ngày công (19–21/12), 22/12 để chạy lại và quyết định. Phần để sau ở §13.3 |

## 1. Phát hiện khi khảo sát (ảnh hưởng tới plan)

1. **Python của uv đóng gói được.** Bản `cpython-3.12.15-macos-aarch64-none` (python-build-standalone) có
   `libpython3.12.dylib` dùng chung (`Py_ENABLE_SHARED=1`, 16 MB), đúng thứ PyInstaller cần. Vẫn phải build thử
   thật (spike, bước 0 ở §13.1).
2. **App không ghi gì vào thư mục của chính nó.** Các chỗ ghi file là: TMPDIR (ảnh mũi tên của `gui_theme`, file
   tạm của `say`), `~/.cache/audio-translator/argos` (tải gói Argos), `~/.cache/huggingface` (faster-whisper tự
   tải model), đường dẫn của `--latency-log`, và `~/Library/Preferences/com.audio-translator.gui.plist`
   (QSettings). Không chỗ nào ghi cạnh `__file__`. Vì vậy .app chỉ cần đọc nội dung của chính nó: một bundle đã
   ký không được phép ghi vào.
3. **Đường dẫn model đã là `~/.cache/...`** (`asr.LOCAL_MODELS_DIR`, `translate.MT_MODELS_DIR`,
   `Settings.translation_cache_dir`, cache Hugging Face mặc định). App mở từ Finder vẫn có `HOME`, nên đọc đúng
   các thư mục mà `uv run` đang dùng. Phương án A (§3) không cần sửa dòng code nào.
4. **Thiếu file đi kèm thì phần lớn báo lỗi ngay, riêng font thì không.** `languages.validate` chạy lúc import và
   báo lỗi khi thiếu danh sách câu ma, danh sách junk token hay bảng thuật ngữ; `asr.JUNK_TOKENS` cũng đọc file
   ngay lúc import. Ngược lại, `gui_theme.load_fonts` thiếu font thì lặng lẽ dùng font hệ thống. Smoke test phải
   kiểm riêng font.
5. **Trong .app, lỗi lúc khởi động không ai thấy.** App mở từ Finder có stdout và stderr đi vào /dev/null. Nếu app
   chết trước khi hiện cửa sổ, người dùng chỉ thấy icon nảy trên Dock rồi biến mất. Vì vậy launcher phải ghi log
   ra file và báo lỗi (§7).
6. **App mở từ Finder không có biến môi trường của shell.** Không có `LANG`/`LC_*`; `PATH` chỉ còn
   `/usr/bin:/bin:/usr/sbin:/sbin`; không có `HF_HOME`, `OMP_NUM_THREADS` hay proxy. `MacSayTTS` chạy
   `say -f` với file UTF-8 và đọc kết quả của `say -v ?` bằng `text=True`. Thiếu locale có thể làm đọc sai mã hóa
   (chữ Việt, tên giọng có dấu). Launcher sẽ đặt locale UTF-8 (§6).
7. **sounddevice tìm PortAudio của hệ thống trước** (`find_library('portaudio')`); chỉ khi không thấy mới dùng
   bản đi kèm trong `_sounddevice_data`. Trên máy có PortAudio cài bằng Homebrew ở `/usr/local/lib` (máy Intel),
   .app có thể nạp bản bên ngoài. Máy này không có PortAudio của Homebrew. Smoke test sẽ in đường dẫn PortAudio
   đang dùng.
8. **QSettings đã dùng đúng bundle id.** File `~/Library/Preferences/com.audio-translator.gui.plist` đã có
   (`ui.theme = system`). Đặt `CFBundleIdentifier = com.audio-translator.gui` thì .app và `uv run` dùng chung lựa
   chọn "Giao diện".
9. **Qt của PySide6 là universal2** (x86_64 và arm64); onnxruntime, av, ctranslate2, numpy, tokenizers chỉ có
   arm64. Thư mục PySide6 nặng 1,1 GB, chủ yếu vì QtWebEngine (588 MB), mà app không dùng: app chỉ import QtCore,
   QtGui và QtWidgets.
10. **Thư viện cần macOS 14.** Wheel của ctranslate2, av và numpy có nhãn `macosx_14_0_arm64`, nên
    `LSMinimumSystemVersion = 14.0`.
11. **Người chỉ có .app không thể tự có model đã convert.** PhoWhisper, vibert-capu, NLLB và M2M100 phải convert
    bằng torch và transformers (lệnh `uv run --with …`). Thông báo trong app hiện chỉ đưa ra lệnh đó. Đây là lý do
    chính khi chọn phương án model (§3).

## 2. Công cụ đóng gói (câu hỏi 1)

So sánh với đúng các thư viện của dự án:

| | PyInstaller 6.x | pyside6-deploy (Nuitka) | py2app |
|---|---|---|---|
| Cách làm | Gom bytecode và thư viện, chạy bằng bootloader; onedir + BUNDLE ra .app | Dịch Python sang C rồi biên dịch (Nuitka); có chế độ tạo .app | Gom theo kiểu setuptools (`setup.py py2app`); chỉ dành cho macOS |
| PySide6 | Hook có sẵn trong PyInstaller: chỉ gom module Qt được import và plugin của các module đó | Công cụ chính thức của Qt for Python; Nuitka có plugin cho PySide6 | Có recipe cho Qt nhưng ít người dùng với Qt 6; thường phải tự chép plugin `platforms` và `styles` |
| ctranslate2 (`.dylibs/libctranslate2`) | Tự tìm thư viện phụ thuộc bằng `otool` | Được, nhưng phải biên dịch cả phần Python | Thường được (chép nguyên gói) |
| faster-whisper (`assets/silero_vad_v6.onnx`) | `collect_data_files("faster_whisper")` trong spec | Phải khai báo dữ liệu của gói | Phải khai báo |
| onnxruntime | Có hook trong pyinstaller-hooks-contrib | Phải tự kiểm, không có cấu hình sẵn | Thường được |
| av (15 dylib của FFmpeg) | Có hook trong contrib | Được, build lâu | Được |
| sounddevice + PortAudio (`_sounddevice_data`) | Có hook trong contrib | Phải khai báo thư mục dữ liệu | Phải khai báo |
| soxr, miniaudio (cffi), sentencepiece, tokenizers (Rust), webrtcvad | Extension bình thường, tự gom | Biên dịch được | Chép |
| edge-tts, aiohttp, certifi (`cacert.pem`) | Có hook cho certifi | Được | Phải khai báo certifi |
| Python của uv (python-build-standalone) | Được nếu có libpython dùng chung (có, §1.1); kiểm ở spike | Chưa chắc: Nuitka khuyên dùng Python của python.org trên macOS, cần thêm Xcode CLT | Chưa chắc: py2app quen với Python dạng framework |
| Thời gian một lần build (ước) | 1–3 phút | 20–60 phút (biên dịch C cả numpy, onnxruntime…) | Vài phút |
| Tình trạng | Ra bản đều, nhiều người dùng với PySide6 | Chính thức, nhưng trên macOS ít người dùng hơn | Ít bản mới, tài liệu cho Qt 6 cũ |
| Lợi ích riêng | — | Khởi động nhanh hơn một chút, mã khó dịch ngược | — |

**Đề xuất: PyInstaller** (Q1), chế độ onedir + BUNDLE, `target_arch="arm64"`:

- Đã có sẵn cách xử lý cho bốn phần khó nhất: PySide6, onnxruntime, av và PortAudio.
- Build xong trong vài phút. Với 3 ngày làm việc, mỗi lần sửa phải thử lại được nhanh.
- Chạy trong chính `.venv` của uv, nên đóng gói đúng các phiên bản trong `uv.lock`.
- Onedir giữ các dylib của Qt thành file riêng, đủ điều kiện LGPL (người dùng thay được thư viện). Không dùng
  onefile: onefile giải nén vào thư mục tạm mỗi lần mở, chậm, và PyInstaller 6 không khuyến khích kiểu này cho .app.
- Nuitka chỉ có lợi ở thời gian khởi động, mà thời gian đó của app chủ yếu là nạp model. py2app có rủi ro với
  PySide6 6.11 và Python của uv mà không có lợi gì thêm.

**Cách PyInstaller xử lý file đi kèm trong .app:** `sys._MEIPASS` là `Contents/Frameworks`; `__file__` của module
là `Contents/Frameworks/audio_translator/<module>.pyc`; file dữ liệu nằm ở `Contents/Resources/audio_translator/…`
và được liên kết sang `Contents/Frameworks/audio_translator/…`. Nhờ vậy `Path(__file__).parent / "glossary_vi_en.tsv"`
vẫn đúng mà không phải sửa code. Spike sẽ kiểm điều này.

**Cài PyInstaller:** thêm nhóm phụ thuộc `package = ["pyinstaller>=6"]` vào `pyproject.toml` (bản cụ thể được ghim
trong `uv.lock`). `uv run` thông thường chỉ cài nhóm `dev`, nên không cài PyInstaller (Q10).

## 3. Model (câu hỏi 2)

### 3.1 Model có trên máy này (đo bằng `du -sh` ngày 18/12; cache Hugging Face đo theo liên kết)

**Cache riêng của app, `~/.cache/audio-translator`: 3,6 GB**

| Model | Thư mục | Dung lượng | Dùng cho | Giấy phép |
|---|---|---|---|---|
| PhoWhisper-small (CT2, float16) | `models/phowhisper-small-ct2` | 464 MB | ASR tiếng Việt, mặc định của 5 kênh Việt → … | BSD-3-Clause (model card, có trong cache) |
| PhoWhisper-medium (CT2, float16) | `models/phowhisper-medium-ct2` | 1,4 GB | Tùy chọn trong danh sách model | BSD-3-Clause |
| vibert-capu (CT2 int8 + lớp nhãn bằng numpy) | `models/vibert-capu-ct2` | 113 MB | Khôi phục chữ hoa, dấu câu khi nguồn là tiếng Việt | CC-BY-SA-4.0 (`SOURCE.json`). Từ vựng lấy từ FPTAI/vibert-base-cased, bản tải về không ghi giấy phép: phải kiểm trước khi phân phối lại |
| NLLB-200-distilled-600M (CT2 int8) | `models/nllb-600m-ct2` | 604 MB | Dịch Việt → Pháp | **CC-BY-NC-4.0, chỉ phi thương mại** |
| M2M100-418M (CT2 int8) | `models/m2m100-418m-ct2` | 473 MB | Dịch Việt → Trung, Nhật, Hàn | MIT |
| Argos vi→en 1.9 | `argos/translate-vi_en-1_9` | 76 MB | Dịch Việt → Anh | CC-BY-4.0 (README của gói: dẫn xuất từ OPUS-MT) |
| Argos en→vi 1.9 | `argos/translate-en_vi-1_9` | 76 MB | Dịch Anh → Việt | CC-BY-4.0 |
| Argos en→fr 1.9 | `argos/translate-en_fr-1_9` | 79 MB | Chặng 2 khi chưa có NLLB | CC-BY-4.0 |
| Argos en→zh 1.9 | `argos/translate-en_zh-1_9` | 82 MB | Chặng 2 khi chưa có M2M100 | CC-BY-4.0 |
| Argos en→ja 1.1 | `argos/translate-en_ja-1_1` | 128 MB | Như trên | README chỉ ghi nguồn dữ liệu (OPUS, CCAligned, Wiktionary, Stanza), không ghi giấy phép: **chưa rõ** |
| Argos en→ko 1.1 | `argos/translate-en_ko-1_1` | 128 MB | Như trên | Như trên: **chưa rõ** |

**Cache Hugging Face, `~/.cache/huggingface/hub`: 12 GB.** App chỉ đọc 4 model đầu; phần còn lại là bản gốc dùng
để convert.

| Model | Dung lượng | Dùng cho | Giấy phép |
|---|---|---|---|
| Systran/faster-whisper-small | 464 MB | ASR dự phòng khi thiếu PhoWhisper | MIT (model card; cache không có README) |
| Systran/faster-whisper-small.en | 464 MB | ASR tiếng Anh (kênh Anh → Việt) | MIT |
| Systran/faster-whisper-medium | 1,4 GB | Tùy chọn | MIT |
| mobiuslabsgmbh/faster-whisper-large-v3-turbo | 1,5 GB | Tùy chọn | MIT |
| vinai/PhoWhisper-small, PhoWhisper-medium | 926 MB, 2,8 GB | Bản gốc để convert; app không đọc | BSD-3-Clause |
| dragonSwing/vibert-capu, FPTAI/vibert-base-cased | 440 MB, 0,3 MB | Bản gốc để convert | CC-BY-SA-4.0; FPTAI chưa rõ |
| facebook/nllb-200-distilled-600M | 2,3 GB | Bản gốc để convert | CC-BY-NC-4.0 |
| facebook/m2m100_418M | 1,8 GB | Bản gốc để convert | MIT |

Hai thứ tự động vào .app cùng thư viện, không phải model riêng: Silero VAD v6
(`faster_whisper/assets/silero_vad_v6.onnx`, 1,2 MB, MIT) và font Be Vietnam Pro (OFL, đã có `OFL.txt`).

### 3.2 Model của sáu kênh với cấu hình mặc định

| Kênh | ASR | Khôi phục | Dịch | Giọng đọc |
|---|---|---|---|---|
| Việt → Anh | phowhisper-small | vibert-capu | Argos vi→en | Edge Aria (mạng); dự phòng Samantha (macOS) |
| Anh → Việt | small.en | — | Argos en→vi | Linh (macOS) |
| Việt → Pháp | phowhisper-small | vibert-capu | NLLB-600M | Thomas (macOS) |
| Việt → Trung, Nhật, Hàn | phowhisper-small | vibert-capu | M2M100-418M | Edge (mạng); dự phòng giọng macOS của ngôn ngữ đích |

Đủ sáu kênh cần 7 model: 464 + 113 + 464 + 76 + 76 + 604 + 473 = **2 270 MB (khoảng 2,2 GB)**. Máy demo đã có đủ.

### 3.3 Ba phương án

**A) App đọc model có sẵn trong `~/.cache`; máy chưa có thì có hướng dẫn rõ ràng**

- Cách làm: không sửa code. Smoke test và `app.log` ghi model nào có, model nào thiếu. DMG kèm file
  "Đọc trước khi cài.txt", và README có thêm một mục, ghi rõ thiếu model nào thì app làm gì (danh sách dưới) và
  cách lấy model (trên máy có môi trường dev: các lệnh convert hiện có).
- Trên máy mới chỉ có .app và có mạng, mọi kênh vẫn chạy nhưng kém hơn:
  - Thiếu PhoWhisper: app dùng Whisper `small` (tự tải khoảng 485 MB ở lần đầu) và hiện dòng đỏ "chưa được
    convert". WER FLEURS tiếng Việt 27,3 % thay vì 16,7 %.
  - Thiếu vibert-capu: không khôi phục chữ hoa và dấu câu, app không báo gì.
  - Thiếu NLLB hoặc M2M100: dịch bằng Argos qua tiếng Anh (tự tải 65–121 MB mỗi gói), kém nhất ở tiếng Hàn; app có
    dòng báo.
  - `small.en`, Argos vi→en và en→vi: tự tải ở lần đầu (cần mạng).
- Ưu: không sửa code; .app nhỏ (§8); build lại nhanh; không phân phối lại model nên không vướng giấy phép; dùng
  chung model với `uv run` trên máy demo.
- Nhược: máy khác không có được chất lượng như máy demo nếu không có môi trường dev. Thông báo trong app chỉ đưa
  ra lệnh `uv run …`, vô nghĩa với người không dùng Terminal; sửa chữ đó là đổi giao diện, nên để sau.

**B) Nhúng model vào .dmg**

- Ưu: cài xong là đủ, không cần mạng cho nhận dạng và dịch (Edge vẫn cần mạng).
- Nhược:
  - DMG khoảng 2,3–2,5 GB, vì trọng số float16/int8 gần như không nén được. Mức này vượt giới hạn 2 GB cho mỗi
    file của GitHub Releases.
  - Mỗi lần build phải chép và ký lại 2,2 GB, mất vài phút.
  - Code chỉ tìm model trong `~/.cache`. Muốn dùng model trong bundle thì hoặc sửa `asr.py`, `translate.py`,
    `restore.py` (trái ràng buộc), hoặc để launcher chép model từ bundle sang `~/.cache` ở lần mở đầu (tốn gấp đôi
    ổ đĩa: 2,2 GB trong app cộng 2,2 GB trong cache; chép mất 10–30 s).
  - Phân phối lại model thì phải kèm giấy phép: NLLB chỉ được dùng phi thương mại, vibert-capu phải giữ
    CC-BY-SA, Argos ja/ko chưa rõ giấy phép.

**C) Tải về ở lần chạy đầu**

- Cần làm:
  - Đưa 4 model đã convert (phowhisper-small, vibert-capu, nllb-600m, m2m100-418m; tổng 1,65 GB) lên một chỗ tải
    được (repo Hugging Face của nhóm hoặc GitHub Releases, mỗi file dưới 2 GB), kèm giấy phép và sha256.
  - Một cửa sổ tải ở lần mở đầu: hiện tiến độ, kiểm ổ trống, tải tiếp khi đứt mạng, kiểm sha256, đặt model vào
    đúng `~/.cache/audio-translator/models/<tên>-ct2` mà code đang đọc. Phần này làm trong launcher nên không đụng
    pipeline, nhưng là giao diện mới.
- Ưu: DMG nhỏ; máy mới có chất lượng như máy demo.
- Nhược: mất 1,5–2,5 ngày công cộng thời gian thử; lần đầu cần mạng tốt (1,65 GB cộng `small.en` và Argos); vẫn
  phải xử lý giấy phép như B.

**Đề xuất (Q2): A cho bản demo**, vì máy demo đã có đủ model, không đụng code và kịp thời gian. **C làm sau demo**
(§13.3). Không làm B.

## 4. File đi kèm (câu hỏi 3)

Mọi chỗ dùng `Path(__file__)` trong `src/`, và các file mà thư viện tự tìm bên cạnh mã của nó:

| Chỗ dùng | File | Đọc lúc | Thiếu thì sao |
|---|---|---|---|
| `gui_theme.py:79` `FONT_DIR = Path(__file__).parent / "assets" / "fonts"` | `assets/fonts/BeVietnamPro-{Regular,Medium,SemiBold}.ttf`, `OFL.txt` | Mở cửa sổ (`load_fonts`) | **Không báo gì**, dùng font hệ thống |
| `asr.py:77` `BLACKLIST_PATH = Path(__file__).with_name(...)` | `hallucinations_vi.txt` | Lọc câu ma | Lỗi |
| `asr.py:88` `JUNK_TOKENS_PATH = Path(__file__).with_name(...)` | `junk_tokens_vi.txt` | **Lúc import `asr`** | App không mở được |
| `glossary.py:41` `GLOSSARY_DIR = Path(__file__).parent` | `glossary_{vi_en,en_vi,vi_fr,vi_zh,vi_ja,vi_ko}.tsv` | Bắt đầu phiên | Đã bị `languages` chặn lúc import |
| `languages.py:29` `RESOURCE_DIR = Path(__file__).parent` | `hallucinations_vi.txt`, `hallucinations_en.txt`, `junk_tokens_vi.txt`, 6 bảng thuật ngữ | **Lúc import** (`validate`) và `pair_profile` | App không mở được |
| `faster_whisper/utils.py` `get_assets_path()` (thư viện) | `silero_vad_v6.onnx` | Bắt đầu phiên (VAD mặc định là Silero) | Phiên báo lỗi |
| `certifi.where()` (edge-tts, requests) | `cacert.pem` | Gọi Edge, Google | Edge lỗi SSL, chuyển sang giọng dự phòng |
| `_sounddevice_data` (sounddevice) | `portaudio-binaries/libportaudio.dylib` | Import sounddevice | Không có thiết bị âm thanh |
| `gui_theme.py:256` `ARROW_DIR` (dùng `tempfile`, không dùng `__file__`) | PNG mũi tên vẽ lúc chạy | Ghi vào TMPDIR | — |

Tổng cộng 13 file dữ liệu trong gói: 3 font + `OFL.txt`, 6 bảng thuật ngữ, 3 danh sách. `scripts/*.py` cũng dùng
`Path(__file__)` nhưng là công cụ dev, không vào .app.

**Bảo đảm chúng có trong bản đóng gói, ba lớp:**

1. **Spec:** `collect_data_files("audio_translator")` gom mọi file không phải `.py` của gói; thêm
   `collect_data_files("faster_whisper")`. certifi và PortAudio do hook lo. Bảng thuật ngữ thêm sau này tự vào .app
   mà không phải sửa spec.
2. **Test trong repo** (`tests/test_macos_app.py`): mọi file mà `LANGUAGES`, `PAIRS` và `FONT_DIR` nhắc tới đều
   nằm trong gói và khớp mẫu của spec.
3. **Smoke test trong .app** (§10.2): import mọi module (việc này chạy `languages.validate`); gọi `pair_profile`
   và đọc bảng thuật ngữ của cả sáu kênh; kiểm `load_fonts() == "Be Vietnam Pro"`; nạp Silero VAD và chạy trên
   0,5 s im lặng; kiểm `certifi.where()` và PortAudio nằm trong .app.

Không sửa dòng `Path(__file__)` nào: PyInstaller đã liên kết file dữ liệu sang cạnh module (§2), spike sẽ kiểm.
Nếu điều đó sai thì phải sửa `src/` (dùng `sys._MEIPASS`), tức là trái ràng buộc: khi đó tôi dừng lại hỏi.

## 5. Quyền micro, Gatekeeper, chữ ký (câu hỏi 4)

### 5.1 Quyền micro

- **Info.plist:** `NSMicrophoneUsageDescription` = "Audio Translator cần micro để nghe giọng nói và dịch. Âm thanh
  chỉ được xử lý trên máy này." Câu này đúng: nhận dạng chạy trên máy; ra mạng chỉ có chữ (bản dịch gửi Edge, câu
  gốc gửi Google khi dùng Google), không có âm thanh. Thiếu khóa này thì macOS không hiện hộp hỏi quyền và app
  không nhận được âm thanh (tùy phiên bản: nhận im lặng, hoặc app bị dừng).
- Hộp hỏi quyền hiện **ở lần bấm Bắt đầu đầu tiên**, vì app chỉ mở micro lúc đó, không mở lúc khởi động. Nếu đã
  bấm Cho phép mà thanh tín hiệu vẫn đứng yên thì bấm Dừng rồi Bắt đầu; kịch bản (t) ghi lại trường hợp này có xảy
  ra hay không.
- Nếu đã bấm từ chối: app vẫn chạy nhưng chỉ nghe thấy im lặng (thanh tín hiệu phẳng). Bật lại ở Cài đặt hệ thống →
  Quyền riêng tư & Bảo mật → Micrô → Audio Translator. Hiện app không tự phát hiện được việc bị từ chối; muốn phát
  hiện thì phải sửa giao diện, nên để sau (§13.3).
- Không cần entitlement: app không chạy trong sandbox, không bật hardened runtime. Khi notarize (để sau) mới cần
  `com.apple.security.device.audio-input`.
- Với `uv run`, quyền micro thuộc về Terminal hoặc VS Code. .app được hỏi riêng, dưới tên "Audio Translator".
  Chạy trực tiếp file trong `Contents/MacOS` từ Terminal (như smoke test) thì quyền lại thuộc về Terminal.

### 5.2 Mở lần đầu qua Gatekeeper khi không có Developer ID

- Gatekeeper chỉ kiểm file có thuộc tính quarantine, tức file tải qua trình duyệt, AirDrop, Mail hay Tin nhắn.
  **DMG build trên chính máy demo, kéo app vào Applications: không có quarantine, app mở thẳng**, không có hộp hỏi
  nào. Buổi demo thuộc trường hợp này.
- DMG chép sang máy khác qua mạng: lần mở đầu macOS chặn ("Apple không thể kiểm tra…"). Từ macOS 15, Control-click →
  Mở không còn bỏ qua được bước này. Phải làm: bấm Xong → Cài đặt hệ thống → Quyền riêng tư & Bảo mật → cuộn xuống,
  bấm **Vẫn mở** (trong khoảng một giờ sau lần bị chặn) → nhập mật khẩu → Mở. Từ đó app mở bình thường. Với người
  làm kỹ thuật, có cách bằng Terminal: `xattr -dr com.apple.quarantine "/Applications/Audio Translator.app"`.
  Chữ chính xác trên macOS 27 sẽ được ghi lại khi chạy kịch bản (t).
- Nếu chạy app ngay trong DMG, hoặc trong Downloads khi file còn quarantine, macOS chạy một bản sao ở đường dẫn
  ngẫu nhiên, chỉ đọc (App Translocation). App không ghi vào bundle nên vẫn chạy được, nhưng hướng dẫn luôn là kéo
  app vào Applications.
- Trên Apple Silicon, mọi mã máy phải có chữ ký, ít nhất là ad-hoc. PyInstaller ký từng file; `build.py` kiểm bằng
  `codesign --verify --deep --strict`. `spctl --assess` sẽ báo "rejected": đúng như dự kiến khi không có Developer ID.

### 5.3 Quyền micro có bị hỏi lại sau mỗi lần build không?

- macOS lưu quyền theo "yêu cầu chữ ký" (designated requirement) của app. Ký ad-hoc thì yêu cầu đó là mã băm của
  chính bản build. **Build lại là thành app khác, nên bị hỏi lại**, và Cài đặt hệ thống có thể hiện hai dòng
  "Audio Translator". Nếu không build lại thì không bị hỏi lại (mở lại app hay khởi động lại máy đều giữ quyền).
- Ký bằng chứng chỉ tự tạo (Keychain Access → Trợ lý chứng chỉ → Tạo chứng chỉ, loại "Ký mã", tên
  "Audio Translator Dev"; tạo một lần, miễn phí): yêu cầu chữ ký trở thành "bundle id + chứng chỉ này", nên
  **quyền được giữ qua các lần build** (Q3). Cách này không thay được Developer ID với Gatekeeper: máy khác vẫn phải
  qua bước "Vẫn mở".
- Xóa quyền cũ để thử lại từ đầu: `tccutil reset Microphone com.audio-translator.gui`.
- Quy ước cho demo: bản build cuối xong trước 23/12, cấp quyền một lần trên máy demo, sau đó không build lại.

## 6. say, Edge TTS, BlackHole, danh sách thiết bị: khác gì khi chạy trong .app (câu hỏi 5)

| | `uv run` (từ Terminal) | `.app` (mở bằng Finder) | Việc cần làm |
|---|---|---|---|
| Lệnh `say` | Tìm trong `PATH` của shell | `PATH` tối thiểu, nhưng `say` nằm ở `/usr/bin` nên vẫn tìm thấy. Giọng Linh, Samantha, Thomas, Tingting, Kyoko, Yuna là giọng của hệ thống, dùng chung | Smoke test chạy `say -v ?` và đọc thử một câu tiếng Việt |
| Locale (`LANG`, `LC_*`) | Lấy từ shell | Không có | Launcher đặt `LC_CTYPE=UTF-8` khi không có `LANG`, `LC_ALL`, `LC_CTYPE` (chỉ đổi phần mã hóa); bật chế độ UTF-8 của Python (tùy chọn `X utf8` của PyInstaller). Kịch bản (t) nghe Linh đọc tiếng Việt |
| Biến môi trường khác (`HF_HOME`, `HF_HUB_OFFLINE`, `OMP_NUM_THREADS`, proxy…) | Có nếu `.zshrc` đặt | Không có | Máy này không đặt `HF_HOME`. README ghi chú điều này |
| Thư mục làm việc | Repo | `/` | Không cần gì: `src/` không dùng đường dẫn tương đối (đã kiểm) |
| Edge TTS (cần mạng) | aiohttp + certifi | Như cũ. App không sandbox nên không cần quyền mạng; `cacert.pem` phải có trong .app | Smoke test kiểm `cacert.pem`; kịch bản (t) rút mạng |
| Google, tải Argos và Hugging Face | urllib dùng `/private/etc/ssl/cert.pem` của hệ thống; requests dùng certifi | Như cũ, cùng thư mục cache | — |
| BlackHole | Driver của hệ thống | Như cũ. Khi thiếu BlackHole, app vẫn ghi "cài bằng: brew install blackhole-2ch" | "Đọc trước khi cài.txt" đưa link trình cài `.pkg` của BlackHole. Sửa chữ trong app để sau |
| Danh sách thiết bị | PortAudio đọc một lần lúc mở app | Như cũ: cắm tai nghe sau khi mở thì phải mở lại app (demo_checklist bước 15 vẫn đúng) | Smoke test kiểm PortAudio được nạp từ bên trong .app |
| stdout, stderr | Terminal | /dev/null | Launcher chuyển sang `app.log` (§7) |
| App Nap | Tiến trình con của Terminal, ít bị macOS hãm | App bị che (Meet ở trước) có thể bị macOS hãm, làm tăng độ trễ | `NSAppSleepDisabled = true` trong Info.plist; kịch bản (t) đo độ trễ khi app bị che |
| Tên trên thanh menu | "Python" | "Audio Translator" | — |
| Mở lần thứ hai | Chạy thêm một tiến trình | macOS đưa cửa sổ đang có lên trước | Không chạy `uv run` và .app cùng lúc (ghi vào tài liệu) |
| Thoát | Đóng cửa sổ | Cmd+Q, hoặc Dock → Thoát. Dự kiến Qt 6 vẫn gửi `closeEvent` nên `shutdown()` vẫn chạy, như khi Cmd+Q trên bản `uv run` | Kịch bản (t) bước 10: sau Cmd+Q không còn tiến trình nào |

## 7. Nhật ký và latency log khi không có Terminal (câu hỏi 6)

- **Thư mục: `~/Library/Logs/Audio Translator/`.** Đây là chỗ macOS dành cho log của người dùng; Console.app xem
  được ở mục "Báo cáo nhật ký"; ghi vào không cần quyền gì. Không ghi vào bên trong .app (bundle đã ký, có thể chỉ
  đọc) và không ghi vào `~/.cache`.
- **`app.log`:**
  - Launcher chuyển stdout và stderr vào file này **ở mức file descriptor** (`os.dup2`). Nhờ vậy, ngoài thông báo
    của Python, các thông báo của thư viện C/C++ (Qt, CTranslate2, onnxruntime) và thanh tiến độ khi Hugging Face
    tải model cũng vào đây.
  - `faulthandler` ghi stack của mọi luồng khi app chết vì lỗi mã máy.
  - Mỗi lần mở, launcher ghi một dòng đầu: thời điểm, phiên bản, commit, phiên bản macOS, model nào có và thiếu.
  - Khi mở app mà file lớn hơn 5 MB thì đổi tên thành `app.log.1` (giữ một bản cũ).
  - Chỉ chuyển hướng khi app được macOS mở (Finder, Dock, Launchpad: tiến trình cha là `launchd`). Chạy từ Terminal
    (`…/Contents/MacOS/Audio Translator --cli …`) hay từ `build.py` (smoke test) thì vẫn in ra như thường.
- **`latency_YYYYMMDD_HHMMSS.csv`:**
  - Khi macOS mở giao diện (cùng điều kiện như trên) mà không có sẵn `--latency-log`, launcher thêm
    `--latency-log <đường dẫn này>`. Đây là cờ có sẵn; định dạng và cách ghi của `latency_log.py` không đổi.
  - Mỗi lần mở app ghi một file mới, theo quy ước "không ghi đè log cũ" của manual_test.
  - File chứa nguyên văn lời nói, nên nằm trong thư mục của người dùng và không tự gửi đi đâu; app không tự xóa
    file cũ (Q4).
- **"Nhật ký kỹ thuật"** (cửa sổ riêng trong app) giữ như cũ: chỉ nằm trong bộ nhớ, tối đa 2000 dòng. Ghi nó ra
  file thì phải sửa `gui.py`, nên để sau.
- **Báo lỗi khi app không mở được:** launcher bắt lỗi quanh `main()`, ghi traceback vào `app.log`, rồi hiện hộp
  thoại "Không mở được Audio Translator. Chi tiết trong ~/Library/Logs/Audio Translator/app.log", có nút "Mở thư
  mục nhật ký". Hộp này chỉ có trong .app và chỉ hiện khi app chết lúc khởi động; giao diện bình thường không đổi
  (Q5).
- Khi app tắt ngang vì lỗi mã máy, macOS còn ghi báo cáo riêng vào `~/Library/Logs/DiagnosticReports/`.
- Đọc log sau buổi dùng vẫn như cũ:
  `uv run python eval/latency_report.py ~/Library/Logs/"Audio Translator"/latency_….csv`.

## 8. Dung lượng và cách bỏ các module Qt không dùng (câu hỏi 7)

Đo trong `.venv` ngày 18/12; cột cuối là ước lượng trong .app:

| Phần | Trong `.venv` | Dự kiến trong .app |
|---|---|---|
| Python 3.12 (libpython + thư viện chuẩn) | libpython 16 MB | khoảng 25 MB |
| Qt: QtCore, QtGui, QtWidgets, QtDBus (universal2) | 42 MB | khoảng 21 MB nếu chỉ giữ arm64 |
| PySide6: binding QtCore, QtGui, QtWidgets, libpyside, shiboken (universal2) | 43 MB | khoảng 22 MB nếu chỉ giữ arm64 |
| Plugin Qt cần dùng (cocoa, macstyle) | khoảng 3 MB | khoảng 2 MB |
| onnxruntime (Silero VAD) | 71 MB | 71 MB |
| av (FFmpeg; faster-whisper import nó) | 41 MB | 41 MB |
| numpy | 24 MB | 24 MB |
| tokenizers, hf_xet, ctranslate2, sentencepiece | 25 MB | 25 MB |
| aiohttp và các gói đi cùng, requests, bs4, certifi, edge-tts, soxr, miniaudio, webrtcvad, PortAudio | khoảng 10 MB | khoảng 10 MB |
| **Bỏ:** QtWebEngine (588 MB), QtPdf (15 MB), bản dịch Qt (16 MB), lxml (19 MB), plugin ảnh thừa | | 0 |
| **Tổng** | | **khoảng 240–280 MB** |

- **.dmg** (nén ULFO/lzfse): khoảng **90–130 MB**. Đây là đoán theo tỉ lệ nén thường gặp của mã máy; số thật đo ở
  spike rồi ghi vào plan.
- Nếu chọn B: cộng thêm khoảng 2,2 GB.

**Cách bỏ các module Qt không dùng:**

1. Hook PySide6 của PyInstaller chỉ gom module được import (QtCore, QtGui, QtWidgets) cùng thư viện chúng cần
   (QtDBus; `otool` cho thấy QtGui cần nó trên macOS). QtWebEngine, QtQml, QtQuick, QtPdf không vào .app nếu không
   có gì import chúng.
2. `excludes` trong spec chặn trường hợp có import lạc: các module PySide6 khác (`QtNetwork`, `QtQml`, `QtQuick`,
   `QtWebEngine*`, `QtPdf`, `QtMultimedia`, `QtSvg`, `QtOpenGL`…), `tkinter`, `lxml` (deep-translator dùng
   `html.parser`, bs4 chỉ thử import lxml), `pytest`, `jiwer`, `sacrebleu`.
3. Lọc file sau bước Analysis:
   - Bỏ `PySide6/Qt/translations` (16 MB): app không nạp bản dịch của Qt.
   - Bỏ các plugin ảnh không dùng: qpdf (kéo theo QtPdf 15 MB), qsvg (kéo theo QtSvg), qwebp, qtiff, qjpeg…
     Ảnh PNG đã được hỗ trợ sẵn trong QtGui.
   - Chỉ giữ `platforms/libqcocoa` và `styles/libqmacstyle`.
4. Bỏ phần x86_64 của Qt, PySide6 và PortAudio (universal2 thành arm64), tiết kiệm khoảng 40 MB. Nếu PyInstaller
   với `target_arch="arm64"` không tự làm, `build.py` chạy `lipo -thin arm64` rồi ký lại. Bước này không ảnh hưởng
   chức năng; gặp rắc rối thì bỏ.
5. `build.py` in kích thước theo từng thư mục, và **báo lỗi nếu thấy** QtWebEngineCore, QtPdf, QtQml hoặc lxml
   trong .app.

**Không bỏ:**
- `av`: faster-whisper import nó ngay lúc import, dù app không giải mã file nào. Bỏ được bằng một module giả, nhưng
  để sau.
- `onnxruntime`: Silero VAD cần.
- `hf_xet`: Hugging Face dùng nó để tải các model lưu theo định dạng Xet.

## 9. Tên app, icon, phiên bản, bundle id (câu hỏi 8)

- **Tên:** "Audio Translator" (`CFBundleName`, `CFBundleDisplayName`); thanh menu hiện "Audio Translator" thay vì
  "Python". Tên file: `Audio Translator.app` và `AudioTranslator-0.1.0-arm64.dmg`; tên ổ khi mở DMG là
  "Audio Translator".
- **Bundle id: `com.audio-translator.gui`.** Đây đúng là miền mà QSettings đang dùng: `PREFS_ORG = "audio-translator"`
  và `PREFS_APP = "gui"` cho ra `com.audio-translator.gui.plist`.
  - Hệ quả: .app và `uv run` dùng chung lựa chọn "Giao diện". macOS có thể ghi thêm vài khóa của nó vào cùng file,
    không ảnh hưởng gì.
  - Có test kiểm bundle id bằng đúng miền suy ra từ `gui_theme.PREFS_ORG` và `PREFS_APP`.
- **Phiên bản** (Q6): `CFBundleShortVersionString` lấy version trong `pyproject.toml` (`0.1.0`); `CFBundleVersion` là
  số commit (`git rev-list --count HEAD`); thêm khóa riêng `ATGitCommit` chứa mã commit ngắn, để biết .app được build
  từ đâu.
- **Icon** (Q7): vẽ bằng script (QPainter, không cần công cụ ngoài). Hình vuông bo góc theo khuôn icon của macOS,
  nền màu kênh `#3A67B5` của theme, hai bong bóng lời thoại màu trắng chồng lên nhau. Xuất đủ 10 kích thước
  (16–1024 px, @1x và @2x) rồi `iconutil -c icns`. File `.icns` được tạo lúc build, không commit.
- **Info.plist đầy đủ:** `CFBundleName`, `CFBundleDisplayName`, `CFBundleIdentifier`, `CFBundleShortVersionString`,
  `CFBundleVersion`, `CFBundleIconFile`, `LSMinimumSystemVersion = 14.0`, `NSMicrophoneUsageDescription`,
  `NSAppSleepDisabled = true`, `NSHighResolutionCapable = true`,
  `LSApplicationCategoryType = public.app-category.productivity`, `ATGitCommit`. **Không** đặt
  `NSRequiresAquaSystemAppearance`, để lựa chọn "Theo hệ thống" vẫn theo được chế độ tối.

## 10. Kiểm tra (câu hỏi 9)

### 10.1 Một lệnh build

```sh
uv run --group package python macos_app/build.py
```

Lệnh này lần lượt:

1. Kiểm máy (macOS, arm64, Python 3.12 của `.venv`), đọc phiên bản và commit; báo nếu thư mục làm việc còn thay
   đổi chưa commit.
2. Vẽ icon vào `build/icon/`.
3. Chạy PyInstaller với `macos_app/audio_translator.spec` (`--noconfirm --clean`), ra
   `dist/Audio Translator.app`.
4. Ký: bằng chứng chỉ "Audio Translator Dev" nếu có (Q3), nếu không thì ad-hoc. Sau đó chạy
   `codesign --verify --deep --strict`.
5. Kiểm nội dung: đủ 13 file dữ liệu và các khóa Info.plist; không có QtWebEngineCore, QtPdf, QtQml, lxml hay bản
   dịch Qt.
6. Chạy smoke test (§10.2) bằng file thực thi của .app, giới hạn 120 s.
7. Tạo DMG: thư mục tạm gồm app, lối tắt tới Applications và "Đọc trước khi cài.txt", rồi
   `hdiutil create -format ULFO` và `hdiutil verify`.
8. In kích thước .app và .dmg cùng sha256 của DMG.

Tùy chọn: `--no-dmg`, `--no-smoke`, `--sign <tên chứng chỉ>`. Dự kiến mất 3–5 phút. `build/` và `dist/` được thêm
vào `.gitignore`.

### 10.2 Smoke test tự động cho bản đóng gói

Chạy bằng `"dist/Audio Translator.app/Contents/MacOS/Audio Translator" --self-test`; `build.py` tự chạy ở bước 6.

- Cờ `--self-test` do launcher xử lý rồi bỏ đi trước khi gọi `audio_translator.__main__.main`, nên CLI và giao diện
  không đổi.
- Mỗi mục in một dòng OK, BỎ QUA hoặc LỖI. Có LỖI thì mã thoát là 1. Chạy dưới 60 s.
- Không mở micro (nên không hỏi quyền), không gọi mạng, trừ khi dùng `--self-test=net`.

Các mục kiểm:

1. Import mọi module của `audio_translator` và các thư viện: PySide6.QtWidgets, ctranslate2, faster_whisper,
   onnxruntime, av, sounddevice, soxr, miniaudio, sentencepiece, tokenizers, edge_tts, webrtcvad, deep_translator,
   huggingface_hub, certifi. Import `languages` cũng chạy luôn bước kiểm tài nguyên của nó.
2. Với sáu kênh: `pair_profile`, đọc bảng thuật ngữ, danh sách câu ma, danh sách junk token.
3. Font: tạo QApplication (cocoa), `load_fonts()` trả về "Be Vietnam Pro". Dựng `MainWindow`, hiện 1 giây rồi
   `shutdown()` (không bấm Bắt đầu).
4. Silero VAD: `get_vad_model()` chạy trên 0,5 s im lặng (kiểm onnxruntime).
5. CTranslate2 và sentencepiece: nếu có Argos vi→en trong cache thì dịch "xin chào"; nếu có `phowhisper-small` thì
   nạp và nhận dạng 1 s im lặng. Không có model thì BỎ QUA và ghi tên model thiếu.
6. sounddevice: liệt kê thiết bị; đường dẫn PortAudio phải nằm trong .app; BlackHole có hay không chỉ là cảnh báo.
7. `say`: `say -v ?` có Linh (vi_VN) và Samantha (en_US); `MacSayTTS("Linh").synthesize("Xin chào các bạn")` ra
   hơn 0,5 s âm thanh.
8. Môi trường: `locale.getpreferredencoding()` là UTF-8; `certifi.where()` nằm trong .app;
   `ssl.create_default_context(cafile=certifi.where())` chạy được; thư mục log ghi được; chế độ smoke không tạo
   latency log.
9. Với `=net`: Edge đọc "Hello" bằng Aria; tải danh sách giọng của Edge.

Cùng lệnh này chạy được ngoài .app (`uv run python macos_app/launcher.py --self-test`) để so hai kết quả.

### 10.3 Test trong repo (`tests/test_macos_app.py`, không cần PyInstaller)

1. Bundle id bằng miền QSettings suy ra từ `gui_theme.PREFS_ORG` và `PREFS_APP`.
2. Info.plist (sinh từ `macos_app/bundle_config.py`) có `NSMicrophoneUsageDescription` không rỗng,
   `LSMinimumSystemVersion = "14.0"`, `NSAppSleepDisabled = True`, và không có `NSRequiresAquaSystemAppearance`.
3. Mọi file mà `LANGUAGES`, `PAIRS` và `FONT_DIR` nhắc tới nằm trong gói và khớp mẫu dữ liệu của spec.
4. Tham số mà launcher tạo ra:
   - macOS mở giao diện, không có `--latency-log`: thêm `--latency-log` với tên có ngày giờ trong thư mục log;
   - đã có `--latency-log`, dùng `--cli`, chạy từ Terminal, hoặc `--self-test`: không thêm;
   - bỏ `--self-test`;
   - giữ nguyên các tham số khác.
5. Đổi tên `app.log` khi lớn hơn 5 MB; chỉ chuyển hướng khi tiến trình cha là `launchd` (dùng giá trị giả).
6. Locale: chỉ đặt `LC_CTYPE` khi không có `LANG`, `LC_ALL` và `LC_CTYPE`.
7. Danh sách model trong dòng đầu của `app.log` lấy đúng 7 model của sáu kênh (§3.2), dùng thư mục cache giả.

Dự kiến khoảng 12 test. Launcher được nạp qua `importlib.util.spec_from_file_location`, như các test của `scripts/`.

### 10.4 Kịch bản thử tay mới: (t) trong `docs/manual_test.md`

**(t) Bản .app: cài từ .dmg, mở lần đầu, quyền micro, sáu kênh, rút mạng, rút tai nghe**

Chuẩn bị:
- DMG do `build.py` tạo; ghi lại sha256 mà lệnh in ra.
- Tai nghe có micro, BlackHole 2ch đã cài.
- Muốn thấy đúng trạng thái "lần đầu": chạy `tccutil reset Microphone com.audio-translator.gui` và xóa bản
  `/Applications/Audio Translator.app` cũ. **Không** xóa `~/.cache/audio-translator`.
- Đóng mọi cửa sổ `uv run audio-translator`.

Trên tài khoản chính:
1. Bấm đúp DMG. Cửa sổ có `Audio Translator.app`, lối tắt Applications và "Đọc trước khi cài.txt". Kéo app vào
   Applications, rồi đẩy DMG ra.
2. Mở app từ Launchpad hoặc Finder → Applications. Ghi lại: có hộp Gatekeeper không (máy build thì không được
   có); thời gian từ lúc bấm đúp tới lúc thấy cửa sổ, ở lần mở đầu và lần mở thứ hai.
3. Thanh menu ghi "Audio Translator"; icon có trên Dock; theme đúng lựa chọn "Giao diện" đã lưu khi dùng `uv run`.
4. Cài đặt: Micro là micro của tai nghe, Đầu ra là BlackHole 2ch. Danh sách thiết bị giống kết quả của
   `uv run audio-translator --cli --list-devices`.
5. Chọn kênh Việt → Anh, bấm Bắt đầu. macOS hỏi quyền micro cho "Audio Translator", kèm câu giải thích của app →
   Cho phép. Nói "Xin chào các bạn": có bản dịch, có giọng Aria. Nếu thanh tín hiệu đứng yên sau khi cho phép thì
   bấm Dừng rồi Bắt đầu, và ghi lại.
6. Sáu kênh, mỗi kênh 2 câu (dùng câu của (r)):
   - Việt → Anh;
   - Anh → Việt: nghe Linh đọc tiếng Việt đúng dấu. Đây là phép kiểm mã hóa của `say`;
   - Việt → Pháp: giọng Thomas;
   - Việt → Trung, Nhật, Hàn: giọng Edge.
   Nhật ký kỹ thuật không có dòng "chưa convert", không có dòng báo đang dùng Argos thay NLLB hay M2M100. Không có
   băng vàng hay băng đỏ.
7. Kiểm App Nap: Cài đặt → Giọng đọc → "Giọng máy tính (offline, nhanh)" (Việt → Anh đọc bằng Samantha). Đưa
   Chrome lên trước che app trong 5 phút; trong lúc đó nói 10 câu Việt → Anh (câu của (a)). P50 của `processing_ms`
   trong log của lượt này nằm trong ±10 % so với các lượt .app ở bước 13 (cùng giọng máy tính, app không bị che).
8. Tắt Wi-Fi khi đang ở kênh Việt → Anh: câu tiếp theo được đọc bằng Samantha, Nhật ký ghi giọng dự phòng. Bật
   Wi-Fi lại: Aria đọc lại như cũ (giống (l)).
9. Rút tai nghe khi đang chạy: trong khoảng 2 giây hiện băng đỏ "Thiết bị … ngừng hoạt động", trạng thái về
   "Đã dừng". Cắm lại, chờ 3 giây, bấm Bắt đầu: app chạy tiếp.
10. Bấm Cmd+Q khi đang chạy: app đóng trong vài giây; Activity Monitor không còn tiến trình "Audio Translator".
11. Mở lại app: **không** bị hỏi lại quyền micro. Bấm Bắt đầu, nói một câu.
12. Trong `~/Library/Logs/Audio Translator/` có `app.log` (không có chữ "Traceback") và hai file `latency_*.csv`
    (của bước 2 và bước 11). Chạy `uv run python eval/latency_report.py <file>`: cột `pair` có đủ sáu kênh.
13. So độ trễ .app với `uv run`. Edge trả lời nhanh hơn với câu đã từng đọc và dao động mạnh, nên không so bằng
    giọng cloud. Cách so cố định:
    - **Cả hai bên dùng giọng máy tính:** Cài đặt → Giọng đọc → "Giọng máy tính (offline, nhanh)"; kênh Việt → Anh
      khi đó đọc bằng Samantha. Lựa chọn này mất khi đóng app, nên đặt lại ở mỗi lượt.
    - **Bốn lượt xen kẽ:** `uv run` → .app → `uv run` → .app. Mỗi lượt 10 câu của (a), cùng micro, cùng chỗ ngồi.
      - Lượt `uv run`: mỗi lượt một file log riêng, ví dụ
        `LOG=~/gr2_manual/pkg_uv1_$(date +%Y%m%d_%H%M).csv` rồi `uv run audio-translator --latency-log "$LOG"`
        (lượt sau dùng `pkg_uv2_…`).
      - Lượt .app: mở app (app tự ghi một `latency_*.csv` mới), nói xong thì Cmd+Q.
    - **So bằng `eval/latency_report.py`, gộp hai lượt của mỗi bên:**
      ```sh
      uv run python eval/latency_report.py ~/gr2_manual/pkg_uv1_….csv ~/gr2_manual/pkg_uv2_….csv
      uv run python eval/latency_report.py ~/Library/Logs/"Audio Translator"/latency_….csv ~/Library/Logs/"Audio Translator"/latency_….csv
      ```
    - **Đạt** khi P50 của `e2e_ms` **và** P50 của `processing_ms` (= `e2e_ms` − `playout_wait_ms`) của .app đều nằm
      trong ±10 % so với `uv run`. Ghi cả bốn số vào bảng (t), kèm P50 của từng lượt để thấy độ dao động.

Trên một tài khoản macOS mới, để mô phỏng máy mới (Q13). **Bước 14–16 không thuộc cổng 22/12**; chỉ làm khi còn
thời gian (§13.1):
14. Chép DMG vào `/Users/Shared`. Trong tài khoản mới, gắn quarantine như file tải về:
    `xattr -w com.apple.quarantine "0081;$(printf %x $(date +%s));Safari;" AudioTranslator-….dmg`. Mở DMG, kéo app vào
    `~/Applications`, rồi mở: macOS chặn. Làm theo bước "Vẫn mở" và ghi lại đúng chữ hiện trên macOS 27.
15. Tài khoản mới chưa có `~/.cache`. App vẫn mở được. Chọn Việt → Anh, bấm Bắt đầu: hiện dòng đỏ báo
    `phowhisper-small` chưa convert và đang dùng tạm `small`; app tự tải `small` và Argos vi→en, rồi dịch được. Ghi
    thời gian tải. Kết quả phải khớp với "Đọc trước khi cài.txt".
16. Xóa tài khoản thử.

Gửi lại: bảng kết quả (t) điền tay (Bước / Mong đợi / Đạt? / Ghi chú), `app.log`, các file `latency_*.csv`, ảnh chụp
hộp Gatekeeper và hộp hỏi quyền micro.

### 10.5 Giữ `uv run` như cũ

- `git diff main -- src/` rỗng.
- `uv run --group eval pytest -q`: 907 test cũ cộng test mới, tất cả pass.
- `uv run audio-translator` mở như trước. `uv run audio-translator --cli --list-models` in như trước.
- `uv sync` thường không cài PyInstaller (nhóm `package` không phải nhóm mặc định).

## 11. File thêm và sửa

**Thêm:**
- `macos_app/audio_translator.spec`: Analysis, lọc file, EXE, COLLECT, BUNDLE.
- `macos_app/bundle_config.py`: tên, bundle id, phiên bản, Info.plist, mẫu file dữ liệu, danh sách loại trừ. Cả
  spec, `build.py` và test cùng đọc file này.
- `macos_app/launcher.py`: điểm vào của .app. Lo log, locale, tham số latency log, hộp báo lỗi, `--self-test`; sau
  đó gọi `audio_translator.__main__.main`.
- `macos_app/build.py`: lệnh build duy nhất.
- `macos_app/make_icon.py`: vẽ icon.
- `macos_app/doc_truoc_khi_cai.txt`: được chép vào DMG với tên "Đọc trước khi cài.txt". Nội dung: yêu cầu máy,
  BlackHole, model, Gatekeeper, quyền micro, chỗ để log, cách gỡ app.
- `tests/test_macos_app.py`.

Thư mục tên `macos_app/`, không phải `packaging/`, vì `packaging` là tên một thư viện đã có trong `.venv` (pytest và
PyInstaller đều dùng).

**Sửa:**
- `pyproject.toml`: thêm nhóm `package`.
- `uv.lock`: thêm PyInstaller và các gói đi cùng.
- `.gitignore`: thêm `build/`, `dist/`.
- `README.md`, `README.en.md`: thêm mục "Cài bằng .dmg (không cần Terminal)".
- `docs/manual_test.md`: thêm (t).
- `docs/demo_checklist.md`: bước 15 có hai cách (mở .app, hoặc `uv run` làm dự phòng); chỗ để log; mục C8.
- Plan này: ghi chú khi làm.

**Không đổi:** mọi file trong `src/audio_translator/`.

## 12. Rủi ro (câu hỏi 10)

| # | Rủi ro | Khả năng | Ảnh hưởng | Cách giảm |
|---|---|---|---|---|
| R1 | PyInstaller không chạy với Python của uv | Thấp–trung bình | Chặn toàn bộ | Spike giờ đầu tiên ngày 19/12. Nếu hỏng: thử Python 3.12 của python.org (+1 giờ). Vẫn hỏng: Q9 |
| R2 | Thiếu import ẩn hoặc file dữ liệu (asset của faster-whisper, certifi, PortAudio, provider của onnxruntime) | Trung bình | App lỗi khi bắt đầu phiên | Smoke test chạm vào từng thứ; spec gom dữ liệu tường minh |
| R3 | Lỗi chữ ký (dylib của av, onnxruntime, Qt): app bị macOS chặn ngay khi mở | Trung bình | Không mở được | `codesign --verify --deep --strict` trong build; smoke test chạy đúng file của .app |
| R4 | Quyền micro bị hỏi lại sau mỗi lần build | Chắc chắn nếu chỉ ký ad-hoc | Phiền; trong demo có thể hiện hộp hỏi | Q3 (chứng chỉ tự tạo); không build lại sau 22/12; `tccutil reset` |
| R5 | Gatekeeper trên máy khác | Chắc chắn với file tải về | Người dùng không biết cách mở | Máy demo không bị; "Đọc trước khi cài.txt"; (t) bước 14 |
| R6 | App Nap làm tăng độ trễ khi app bị Meet che | Trung bình | Độ trễ cao trong cuộc gọi | `NSAppSleepDisabled`; (t) bước 7 và 13 so với `uv run` |
| R7 | Sai mã hóa khi gọi `say` (thiếu locale) | Trung bình | Linh đọc sai, hoặc không thấy giọng nên chuyển sang Edge | `LC_CTYPE=UTF-8` và chế độ UTF-8; smoke test mục 7; (t) bước 6 |
| R8 | Thư viện ghi vào stderr khi stderr là None hoặc /dev/null (thanh tiến độ khi Hugging Face tải model) | Thấp | Lỗi khi tải model | Launcher luôn gắn stdout và stderr vào `app.log`; (t) bước 15 có tải model |
| R9 | .app lớn hơn ước lượng (gom thừa QtPdf, QtNetwork…) | Trung bình | Chỉ ảnh hưởng dung lượng | Lọc file; `build.py` báo lỗi khi thấy module bị cấm |
| R10 | macOS 27 khác với những gì mô tả ở §5 (chữ trong hộp thoại, cách xử lý quyền) | Thấp–trung bình | Tài liệu sai | Ghi lại đúng chữ ở (t); sửa tài liệu trước 23/12 |
| R11 | Thiếu thời gian (3 ngày công trong 4 ngày, gồm cả thời gian duyệt plan) | Trung bình | Không đạt cổng 22/12 | Thứ tự cắt việc ở §13.1; dự phòng là `uv run`, đã sẵn sàng |
| R12 | Dùng .app trên máy khác: thiếu model nên chất lượng kém | Chắc chắn với phương án A | Không phải vấn đề của demo | Tài liệu; C để sau |

## 13. Thời gian: phần làm kịp trước demo và phần để sau (câu hỏi 10)

### 13.1 Trước demo (19–22/12)

| # | Việc | Ước tính | Ngày |
|---|---|---|---|
| 0 | Spike: .app tối thiểu với Python của uv: cửa sổ PySide6; import ctranslate2, faster_whisper, onnxruntime, sounddevice; đọc một bảng thuật ngữ qua `Path(__file__)`; đo kích thước thật | 1–2 giờ | 19/12 |
| 1 | Nhóm `package`, `bundle_config.py`, spec, Info.plist, lọc Qt | 3–4 giờ | 19/12 |
| 2 | Launcher: log, locale, latency log, hộp báo lỗi | 2–3 giờ | 19–20/12 |
| 3 | Smoke test `--self-test` | 2–3 giờ | 20/12 |
| 4 | `build.py` (ký, kiểm, DMG, kích thước, sha256) và icon | 2–3 giờ | 20/12 |
| 5 | `tests/test_macos_app.py` | 1–2 giờ | 20/12 |
| 6 | Chạy (t) trên tài khoản chính và trên một tài khoản macOS mới | 3–4 giờ | 21/12 |
| 7 | Tài liệu: README, README.en, manual_test (t), demo_checklist, "Đọc trước khi cài" | 2–3 giờ | 21–22/12 |
| 8 | Dự phòng cho lỗi khó (hook thiếu, chữ ký) | 4 giờ | Rải các ngày |
| | **Tổng** | **20–28 giờ, khoảng 3 ngày** | |

Thứ tự cắt việc nếu trễ: icon (dùng icon mặc định) → hộp báo lỗi → README.en → thu gọn universal2 → chứng chỉ tự
tạo (khi đó: không build lại sau khi đã cấp quyền) → (t) bước 14–16 trên tài khoản macOS mới. Bước 14–16 không
thuộc cổng 22/12: chỉ làm khi còn thời gian sau mọi việc khác.

### 13.2 Cổng quyết định ngày 22/12

Demo bằng .app khi đạt **cả bốn** điều sau:
1. `build.py` chạy hết trên một bản clone mới của nhánh (không phải thư mục đang làm việc); smoke test không có LỖI.
2. (t) đạt từ bước 1 tới bước 13: mở lần đầu, cấp quyền, sáu kênh, App Nap, rút mạng, rút tai nghe, Cmd+Q, log,
   độ trễ. Bước 14–16 (tài khoản macOS mới) không thuộc cổng.
3. Độ trễ, so theo (t) bước 13: giọng máy tính (Samantha) ở cả hai bên; bốn lượt xen kẽ `uv run`, .app, `uv run`,
   .app, mỗi lượt 10 câu; P50 của `e2e_ms` và của `processing_ms` (= `e2e_ms` − `playout_wait_ms`) của .app (gộp hai
   lượt) đều nằm trong ±10 % so với `uv run` (gộp hai lượt), đo bằng `eval/latency_report.py`.
4. 907 test cũ và các test mới đều pass; `git diff main -- src/` rỗng; `uv run audio-translator` mở như cũ.

Đạt: demo bằng .app; `uv run` vẫn là phương án dự phòng tại chỗ (demo_checklist ghi cả hai cách). Không đạt: demo
bằng `uv run`, nhánh để đó làm tiếp sau 27/12, không merge. Từ 23/12 tới 26/12: không sửa code, chỉ chạy thử theo
checklist.

### 13.3 Để sau demo

| Việc | Ước tính |
|---|---|
| Phương án C: tải model ở lần chạy đầu, đưa model đã convert lên kèm giấy phép và sha256 | 2–3 ngày |
| Developer ID, notarize, hardened runtime và entitlement (`audio-input`) | 1 ngày, cộng tài khoản Apple Developer (99 USD/năm) |
| Sửa giao diện cho người dùng .app: phát hiện quyền micro bị từ chối; link trình cài BlackHole; thông báo "chưa convert" không đưa lệnh `uv run` (plan riêng) | 0,5–1 ngày |
| Ghi "Nhật ký kỹ thuật" ra file (sửa `gui.py`) | 0,5 ngày |
| Bỏ `av` bằng module giả: −41 MB, và bỏ FFmpeg có kèm x264/x265 (giấy phép GPL) | 0,5 ngày, cộng kiểm faster-whisper |
| Bản Intel/universal2 | 1–2 ngày |
| DMG có ảnh nền, sắp xếp icon | 0,5 ngày |
| Build tự động trên GitHub Actions (runner macOS arm64), đưa DMG lên Releases | 0,5–1 ngày |
| Tệp giấy phép bên thứ ba đầy đủ trong .app (Qt LGPL, FFmpeg, PortAudio, các model) | 0,5 ngày; **phải có trước khi phát DMG cho người ngoài** (Q12) |
| Tùy chọn tắt latency log trong .app | 1 giờ |

## 14. Commit (trên `feat/packaging`, push, không merge)

- Lần này chỉ có một commit: plan này.
- Sau khi duyệt, mỗi phần một commit:
  1. Nhóm `package`, `bundle_config`, spec.
  2. Launcher, `--self-test` và test.
  3. `build.py`, icon, DMG.
  4. Tài liệu.
  5. Ghi chú khi làm vào plan.

## 15. Câu hỏi cần chọn

| | Câu hỏi | Các lựa chọn | Đề xuất |
|---|---|---|---|
| Q1 | Công cụ đóng gói | A. PyInstaller · B. pyside6-deploy (Nuitka) · C. py2app | **A** (§2) |
| Q2 | Model cho bản demo | A. đọc `~/.cache`, máy thiếu thì có tài liệu hướng dẫn · B. nhúng vào DMG · C. tải ở lần chạy đầu | **A** trước demo; **C** sau demo (§3) |
| Q3 | Chữ ký | A. chứng chỉ tự tạo "Audio Translator Dev" (tạo một lần, khoảng 10 phút; quyền micro giữ qua các lần build) · B. chỉ ad-hoc (mỗi lần build bị hỏi lại quyền micro) | **A** (§5.3) |
| Q4 | Latency log trong .app | A. bật, mỗi lần mở app một file trong `~/Library/Logs/Audio Translator/` · B. tắt như `uv run` | **A** (§7) |
| Q5 | Hộp báo lỗi khi app không mở được (chỉ có trong .app) | A. có · B. không, chỉ ghi `app.log` | **A** (§7) |
| Q6 | Phiên bản | A. giữ 0.1.0 như `pyproject.toml`, số build là số commit · B. đổi thành 1.0.0 cho demo (sửa `pyproject.toml`) | **A** (§9) |
| Q7 | Icon | A. tự vẽ: nền xanh kênh `#3A67B5`, hai bong bóng lời thoại trắng · B. bạn gửi hình | **A** (§9) |
| Q8 | Máy chưa có model | A. chỉ tài liệu ("Đọc trước khi cài" + README) · B. thêm hộp kiểm model ở lần mở đầu trong .app (giao diện mới, thêm 0,5 ngày) | **A** |
| Q9 | Nếu spike ngày 19/12 hỏng (cả Python của uv lẫn của python.org) | A. dừng, demo bằng `uv run` · B. làm ".app vỏ" gọi `uv run` trong thư mục repo (1–2 giờ; bấm đúp được nhưng máy vẫn cần uv và repo) | **A** |
| Q10 | Cài PyInstaller | A. nhóm `package` trong `pyproject.toml` và `uv.lock` · B. môi trường build riêng, ngoài `uv.lock` | **A** (§2) |
| Q11 | Kiến trúc | A. chỉ Apple Silicon · B. universal2 (thêm Intel, 1–2 ngày) | **A**; B để sau |
| Q12 | Trước 27/12, DMG dùng ở đâu | A. chỉ trên máy demo · B. phát cho người khác (khi đó phải có tệp giấy phép trước, người nhận phải qua bước "Vẫn mở" và có model) | **A** |
| Q13 | Thử như máy mới ở đâu | A. một tài khoản macOS mới trên chính máy này (cache, quyền và quarantine đều trống) · B. một Mac khác | **A** (B nếu có sẵn máy) |

## 16. Quyết định (đã duyệt 2026-12-18)

**Lựa chọn:** Q1–Q13 đều chọn A, đúng như đề xuất ở §15:
- PyInstaller.
- Model đọc trong `~/.cache` (C làm sau demo).
- Ký bằng chứng chỉ tự tạo.
- Bật latency log trong .app.
- Có hộp báo lỗi khi app không mở được.
- Giữ phiên bản 0.1.0, số build là số commit.
- Icon tự vẽ.
- Máy thiếu model chỉ được hướng dẫn bằng tài liệu.
- Spike hỏng thì dừng và demo bằng `uv run`.
- Cài PyInstaller qua nhóm `package`.
- Chỉ Apple Silicon.
- Trước 27/12, DMG chỉ dùng trên máy demo.
- Thử máy mới trên một tài khoản macOS mới.

**Điều chỉnh:**
1. **Cách so độ trễ** (§13.2 điều 3, (t) bước 7 và 13): Edge trả lời nhanh hơn với câu đã từng đọc và dao động
   mạnh, nên so 10 câu bằng giọng cloud dễ sai lệch. Cách so:
   - cả hai bên dùng giọng máy tính (Samantha);
   - bốn lượt xen kẽ: `uv run`, .app, `uv run`, .app;
   - so cả P50 của `e2e_ms` lẫn P50 của `processing_ms` (= `e2e_ms` − `playout_wait_ms`) bằng
     `eval/latency_report.py`, gộp hai lượt của mỗi bên.
2. **(t) bước 14–16** (tài khoản macOS mới) không thuộc cổng 22/12. Chúng nằm cuối thứ tự cắt việc ở §13.1 và chỉ
   làm khi còn thời gian.
3. **Chứng chỉ tự tạo** do bạn tự làm trên máy. Tôi viết hướng dẫn từng bước bằng tiếng Việt, ngắn gọn, đủ lệnh
   (dùng Terminal được thì đưa lệnh), nói rõ phải bấm gì khi codesign hỏi quyền dùng khóa. Hướng dẫn nằm trong
   tài liệu build `docs/build_app.md`; §17 trỏ tới đó. Tôi báo đúng lúc cần làm, tức là khi `build.py` đã biết ký
   bằng chứng chỉ; trước lúc đó build ký ad-hoc.
4. **Làm spike (bước 0) trước tiên**, rồi báo kết quả: có chạy được không, kích thước .app thật, `Path(__file__)` có
   đọc đúng file không.
   - Spike ổn: làm tiếp, không chờ duyệt.
   - Spike hỏng với cả Python của uv lẫn Python của python.org: dừng theo Q9 A.
   - Nếu thấy phải sửa `src/`: dừng lại hỏi.

**Cách làm:** mỗi phần một commit; chạy toàn bộ test trước mỗi lần push; push; không merge.

## 17. Hướng dẫn tạo chứng chỉ tự tạo

Hướng dẫn nằm ở một chỗ, để không có hai bản lệch nhau: [docs/build_app.md](../../docs/build_app.md), mục "Chứng chỉ
tự tạo".
- Bảy bước, toàn bộ bằng Terminal: `/usr/bin/openssl` tạo chứng chỉ có `extendedKeyUsage = codeSigning`; đóng gói
  `.p12`; `security import` vào keychain đăng nhập; `security find-identity` để kiểm; xóa file tạm; build; xóa quyền
  micro cũ bằng `tccutil`.
- Khi codesign hỏi quyền dùng khóa: nhập mật khẩu đăng nhập máy, bấm **Luôn cho phép**. Không bấm "Cho phép" (hộp
  thoại sẽ hiện lại cho từng file), không bấm "Từ chối" (build dừng với `errSecInternalComponent`).
- Đã chạy thử bước 1 (openssl) trên máy build; bước 2–7 chưa chạy thử (§18, mục 7).
- Đến lúc làm: ngay bây giờ. `build.py` đã tự tìm chứng chỉ "Audio Translator Dev" và ký bằng nó.

## 18. Ghi chú khi làm (2026-12-18)

**Commit trên `feat/packaging`** (không merge):

| Phần | Commit | Nội dung |
|---|---|---|
| Plan | `676de94`, `a2e0471` | plan; duyệt Q1–Q13 = A và 4 điều chỉnh |
| 1 | `fb4b90e` | nhóm `package`, `bundle_config.py`, spec, launcher tối thiểu |
| 2 | `83a6e2d` | launcher đủ (log, locale, latency log, hộp báo lỗi), `--self-test` |
| 3 | `b5f1110` | `build.py`, icon, DMG, "Đọc trước khi cài", `docs/build_app.md` |
| 4 | `d248d07` | README, README.en, (t), demo_checklist |
| 5 | `6ed75b4` | ghi chú khi làm |
| (t) | commit này | kết quả (t) bước 1–13 và cổng 22/12 (mục 10) |

Sau mỗi phần: `git diff main -- src/` rỗng; toàn bộ test pass (907 trên `main`; 948 sau phần 3 và 4, trong đó
41 test của `tests/test_macos_app.py`).

**1. Spike (bước 0) ổn với Python của uv**, nên không cần thử Python của python.org:
- Python của uv (python-build-standalone 3.12.15) có `libpython3.12.dylib` dùng chung; PyInstaller đóng gói được.
- Build 13 s. .app 246 MB khi chưa lọc Qt; DMG 92,6 MB.
- `Path(__file__)` đọc đúng file: PyInstaller tạo liên kết `Contents/Frameworks/audio_translator` →
  `Contents/Resources/audio_translator`, nên mọi đường dẫn trong `src/` giữ nguyên. Font nạp ra "Be Vietnam Pro";
  bảng thuật ngữ, câu ma, junk token đều đọc được.
- Silero chạy; PortAudio và `cacert.pem` lấy từ trong .app; Argos dịch "xin chào các bạn" → "Hi, guys."; Linh đọc
  được cả khi chạy với môi trường rỗng (`env -i`); `utf8_mode=1`.

**2. Lọc Qt: 246 → 224 MB.** Các plugin (bàn phím ảo, icon SVG, định dạng ảnh) kéo theo QtQml, QtQuick,
QtVirtualKeyboard, QtPdf, QtSvg, QtNetwork, QtOpenGL. Spec chỉ giữ 2 plugin (`platforms/libqcocoa`,
`styles/libqmacstyle`) và 4 thư viện QtCore, QtGui, QtWidgets, QtDBus. `otool -L` xác nhận QtGui và plugin cocoa
cần QtDBus.
- Việc bỏ phần x86_64 (§8, mục 4) không cần làm thêm: với `target_arch="arm64"`, PyInstaller tự cắt các file
  universal2. `lipo -archs` trên QtCore, `QtCore.abi3.so` và `libportaudio.dylib` trong .app đều chỉ ra `arm64`;
  bản trong `.venv` là `x86_64 arm64`.
- Liên kết tượng trưng phải được lọc theo cả đích của nó. Nếu không, các liên kết `Contents/Resources/QtQml` … trỏ
  vào thư viện đã bị bỏ, và `codesign --verify --deep --strict` báo lỗi. `build.py` kiểm không còn liên kết hỏng.

**3. PyInstaller và hardened runtime.** Khi được đưa tên chứng chỉ, PyInstaller tự thêm `--options=runtime` và
`--timestamp`. Hardened runtime chặn micro khi không có entitlement, và chặn thư viện không cùng Team ID. Vì vậy:
- spec để `codesign_identity=None`, tức PyInstaller ký ad-hoc;
- `build.py` tự ký lại bằng chứng chỉ, từ trong ra ngoài: 114 file Mach-O rời, rồi 4 framework, rồi .app. Không
  dùng `--deep` khi ký, không bật hardened runtime, không timestamp.

**4. `multiprocessing.freeze_support()` là bắt buộc.** tqdm tạo khóa của multiprocessing, nên Python khởi động
`resource_tracker` bằng `sys.executable`. Trong .app, đó chính là file thực thi của app. Thiếu `freeze_support()`, tiến
trình con chạy lại cả app và `--self-test` bị treo. Launcher gọi nó đầu tiên, trước mọi việc khác.

**5. Số đo** (máy build, macOS 27.3, arm64):

| | Plan dự kiến | Đo được |
|---|---|---|
| Thời gian một lệnh build (gồm smoke và DMG) | 3–5 phút | 28–35 s |
| .app | khoảng 240–280 MB (§8) | 224 MB |
| DMG (ULFO) | khoảng 90–130 MB (§8) | 87,1–87,2 MB |
| `--self-test` trong .app | dưới 60 s | 5,5–5,9 s, 11 mục OK |
| `--self-test` ngoài .app (`uv run python macos_app/launcher.py --self-test`) | | 5,4 s, 10 OK, 1 BỎ QUA (đường dẫn trong .app) |

- Mở bằng `open` (như Finder): một tiến trình; `app.log` có dòng `=== … Audio Translator 0.1.0 (build 132, …)`
  và dòng model báo đủ 7 model.
- File `latency_*.csv` chỉ được tạo khi bấm Bắt đầu. Đây là hành vi sẵn có của `--latency-log`.

**6. Điều 1 của cổng 22/12 đã thử.** Bản clone mới của `feat/packaging` tại `d248d07`: `build.py` chạy hết 8 bước
trong 35 s, smoke 0 LỖI (ký ad-hoc). Sau khi có chứng chỉ, chạy lại một lần, vì đường ký sẽ khác.

**7. Chưa thử được:**
- **Ký bằng chứng chỉ.** Khi tôi định thêm một chứng chỉ thử vào keychain riêng để chạy thử hướng dẫn, thao tác đó
  bị chặn trong phiên làm việc. Vì vậy chỉ thử được bước 1 (openssl tạo chứng chỉ và `.p12`).
  - Đã thử thay: cùng đường ký từ trong ra ngoài với `--sign -` (ad-hoc). Kết quả: verify được, smoke 11 OK.
  - Có test cho phần đọc kết quả `security find-identity` và cho phép kiểm yêu cầu chữ ký.
  - Lần build đầu sau khi tạo chứng chỉ, bước 4/8 phải in `identifier "com.audio-translator.gui" and certificate …`.
    Nếu không, build tự dừng với LỖI.
- **Mọi việc cần người:** quyền micro, Gatekeeper, sáu kênh bằng giọng thật, App Nap, rút mạng, rút tai nghe, so
  độ trễ. Tất cả nằm trong (t).

**8. Khác với plan:**
- Smoke test có 11 mục (plan liệt kê 9 nhóm), chia lại theo thứ tự chạy. `build.py` kiểm 14 file dữ liệu: 13 file
  của gói, cộng model Silero của faster-whisper.
- `build.py` làm thêm hai việc: gắn DMG (chỉ đọc, không mở Finder) để kiểm lại app bên trong; và tùy chọn
  `--sign -` để thử đường ký khi chưa có chứng chỉ. Nó cũng xóa thư mục onedir `dist/Audio Translator` sau khi có
  .app.
- `tests/test_macos_app.py` có 41 test (plan dự kiến khoảng 12).
- (t) bước 7 (App Nap): đo ở lần Bắt đầu đầu tiên của một lần mở app mới. Nhờ vậy, phiên cần đọc luôn là phiên 1
  (`latency_report … --session 1`); CSV không có cột giọng đọc nên không có cách nào khác để nhận ra phiên đó.
  Bước 12 vì thế có ba file latency.
- (t) bước 14: chép DMG về Downloads của tài khoản mới rồi mới gắn quarantine. Tài khoản mới không sửa được thuộc
  tính của file mà tài khoản chính để trong `/Users/Shared`.
- PyInstaller in `WARNING: Library ntdll required via ctypes not found`: một gói nhắc tới thư viện của Windows;
  không ảnh hưởng.

**9. Còn lại trước cổng 22/12** (phần của bạn; 21/12: cả ba việc đã xong, kết quả ở mục 10):
1. Tạo chứng chỉ theo `docs/build_app.md`, build lại, bấm "Luôn cho phép".
2. Chạy (t) bước 1–13, gồm so độ trễ bốn lượt xen kẽ.
3. Gửi bảng (t), `app.log` và các file latency. Tôi đọc kết quả, rồi cùng bạn quyết định cổng 22/12.

Bước 14–16 chỉ làm khi còn thời gian.

**10. Kết quả (t) bước 1–13 (2026-12-21, tài khoản chính).** Bản đã thử:
- DMG `8c44865d…6f61df` (build 136, `6ed75b4`), ký bằng chứng chỉ "Audio Translator Dev";
- micro là AirPods (Bluetooth), đầu ra BlackHole 2ch.

Bảng đầy đủ (gồm câu nói và bản dịch) nằm ngoài repo, ở `~/gr2_manual/ket_qua.md`.

| Bước | Kết quả |
|---|---|
| 1. DMG | Đạt |
| 2. Mở lần đầu | Đạt: không có hộp Gatekeeper; cửa sổ hiện dưới 1 s ở lần 1 và lần 2 |
| 3. Tên, icon, theme | Đạt |
| 4. Thiết bị | Đạt: giống `--list-devices` |
| 5. Quyền micro | Đạt: hỏi ở lần Bắt đầu đầu tiên, ghi "Audio Translator" và câu giải thích; cho phép xong là thu được |
| 6. Sáu kênh | Đạt: 18 đoạn, 0 bỏ, đủ sáu cặp; `asr_model` và `translator` đúng (không dùng tạm `small`, không đổi sang Argos); đúng giọng |
| 7. App Nap | Đạt: P50 `processing_ms` khi bị che 5 phút 2481 ms, +0,5 % so với .app ở bước 13 |
| 8. Rút mạng | Đạt: 3/3 câu lúc mất mạng đọc bằng Samantha (`tts_ms` 705–1567); có mạng lại thì Aria |
| 9. Rút tai nghe | Ngắt: đạt (băng đỏ trong 1–2 s, "Đã dừng"). **Nối lại rồi Bắt đầu: không đạt** (`PaErrorCode -9986`) |
| 10. Cmd+Q khi đang chạy | Đạt: đóng dưới 1 s; không còn tiến trình nào, kể cả `resource_tracker` |
| 11. Mở lại | Đạt: không hỏi lại quyền micro |
| 12. Nhật ký | Đạt: 0 Traceback; mỗi lần mở một dòng `===` và một dòng `models:`; đủ sáu cặp; bốn file latency (thêm một vì phải mở lại app ở bước 9) |
| 13. Độ trễ | Đạt: −0,7 % (`e2e_ms`) và −0,7 % (`processing_ms`) |

Bước 13: giọng máy tính (Samantha), Việt → Anh, 10 câu mỗi lượt, xen kẽ `uv run` → .app → `uv run` → .app, đo bằng
`eval/latency_report.py`:

| | P50 `e2e_ms` | P50 `processing_ms` |
|---|---|---|
| `uv run` lượt 1 | 2493 | 2485 |
| .app lượt 1 | 2482 | 2475 |
| `uv run` lượt 2 | 2506 | 2498 |
| .app lượt 2 | 2469 | 2463 |
| `uv run` gộp (20 câu) | 2494 | 2487 |
| .app gộp (20 câu) | 2476 | 2469 |
| Chênh lệch .app so với `uv run` | −0,7 % | −0,7 % |

- Các khâu gần như trùng nhau ở bốn lượt:
  - P50 `asr_ms`: 1070, 1071, 1098, 1071;
  - P50 `mt_ms`: 45–46;
  - P50 `tts_ms`: 725–734;
  - P50 `playout_wait_ms`: 7–8.
- Một câu của `uv run` lượt 2 kẹt nhận dạng (`asr_ms` 4541): P95 bên `uv run` cao hơn, P50 gần như không đổi.

Lỗi ở bước 9 nằm trong `src/`, không phải trong phần đóng gói; `uv run` có cùng code (chưa thử tay với `uv run`):
- Khi bấm Bắt đầu, `resolve_device` tìm thiết bị theo tên trong `sd.query_devices()`.
- PortAudio chỉ được khởi tạo một lần, lúc import `sounddevice`, và không tự làm mới danh sách thiết bị.
- Ngắt rồi nối lại AirPods làm CoreAudio tạo lại thiết bị. Chỉ số PortAudio không đổi, nhưng trỏ vào thiết bị cũ.
  `app.log` có `PaMacCore … err='!obj'` (`kAudioHardwareBadObjectError`) và `err='-10851'`
  (`kAudioUnitErr_InvalidPropertyValue`).
- Danh sách trong Cài đặt cũng chỉ dựng một lần, nên cắm tai nghe sau khi mở app thì app không thấy.
- Cách tạm thời: Cmd+Q rồi mở lại app.
- Sửa: plan riêng trên nhánh `fix/device-reconnect` tạo từ `main`.

`app.log` (và stderr của `uv run`) còn có hai loại thông báo không phải lỗi:
- `getApplicationProperty: called with invalid property` của macOS;
- `qt.qpa.keymapper … virtual key 53` của Qt.

**Cổng 22/12** (§13.2), kiểm ngày 21/12:

| # | Điều | Kết quả |
|---|---|---|
| 1 | `build.py` trên bản clone mới | Đạt. Clone mới ở `6ed75b4`: 8/8 bước trong 36 s; ký bằng chứng chỉ (114 file, 4 framework, app), `codesign --verify --deep --strict` được; smoke 11 mục, 0 lỗi, 5,7 s. Đường ký bằng chứng chỉ (mục 7) vậy là đã thử xong. |
| 2 | (t) đạt bước 1–13 | **Không đạt**: phần nối lại của bước 9. Mọi bước khác đạt |
| 3 | Độ trễ trong ±10 % | Đạt: −0,7 % và −0,7 % |
| 4 | Test, `src/`, `uv run` | Đạt: 948 passed (907 cũ + 41 mới); `git diff main -- src/` rỗng; `uv run audio-translator` mở như cũ; `--cli --list-models` in như cũ |

Chưa chọn demo bằng .app hay `uv run`; `demo_checklist` chưa sửa.
