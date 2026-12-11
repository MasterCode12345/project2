# Số liệu cho báo cáo cuối kỳ

Tài liệu này gom mọi số đã đo của đồ án (dịch giọng nói trực tiếp trong cuộc gọi) vào một chỗ, để viết báo cáo cuối kỳ. App có 6 cặp ngôn ngữ: Việt → Anh, Anh → Việt, Việt → Pháp, Trung, Nhật, Hàn.
- Chỉ tổng hợp số đã có, không chạy lại bench nào.
  - Lần 1: 04/12/2026, main `6335ee0`, chỉ có Việt → Anh.
  - Lần 2: 11/12/2026, main `c9b3560`, thêm năm cặp mới, gợi ý tên riêng và độ tin cậy của giọng đọc: mục 1.5, 2.7, 2.8, 3.6–3.8, 4.5–4.9, bảng B15–B27, điểm 16–23 ở mục 8.
- Chỗ nào hai file cho số khác nhau thì ghi ở mục 8.

## 0. Cách đọc

- **Nguồn** của mỗi số là một trong ba loại:
  - file trong `results/` (có trong repo);
  - plan trong `_bmad-output/initiative-audio-translator/` (dưới đây chỉ ghi tên file `plan-….md`);
  - log của app thật trong `~/gr2_manual/`. Các log này **nằm ngoài repo** vì chứa nguyên văn lời nói; repo chỉ chứa số tổng hợp.
- **Ngày đo:**
  - bench: ngày commit file kết quả (`git log`); bench chạy cùng ngày hoặc ngay trước đó;
  - log app thật: ngày giờ trong tên file, hoặc ngày sửa file nếu tên không có giờ.
- **Máy:** M1 = MacBook Pro M1 8 GB, M6 = MacBook Pro M6 24 GB (mục 1.1). Mọi số trước 04/12/2026 đo trên M1. Mọi số từ 04/12/2026 trở đi đo trên M6.
- **Seed:**
  - *Seed dữ liệu 0:* câu, file nhiễu và đoạn nhiễu được chọn bằng bộ sinh số ngẫu nhiên với seed 0.
  - *Decoder có seed:* lượt giải mã lại ở temperature > 0 của Whisper là lấy mẫu ngẫu nhiên. Từ 10/11/2026 bench gọi `seed_decoder(seed + k)` để cố định nó.
  - Các bench trước 10/11 (denoise 31/10, asr 01/11, guard 09/11) **không** cố định decoder, nên các ô có nhiễu có thể ra số khác khi chạy lại (mục 8).
  - `mt_bench` không có phần ngẫu nhiên: dịch bằng beam search, FLEURS dùng đủ 347 câu. Khi có `--limit` thì câu được chọn bằng `--seed 0`.
- **n:** số câu hoặc số đoạn được tính.
- **Cách viết số:** thập phân dùng dấu phẩy; mili giây viết liền, không có dấu phân cách hàng nghìn. WER và CER tính bằng %. BLEU và chrF tính bằng sacrebleu 2.6.0, tokenizer `13a`; riêng BLEU tiếng Trung dùng `zh`, tiếng Nhật và tiếng Hàn dùng `char` (mục 3.7).

### Cách dùng số liệu

- **Chỉ so các ô có nhiễu trong cùng một file.**
  - Cùng cấu hình danh nghĩa, hai file khác nhau vẫn có thể cho WER khác nhau ở các ô có nhiễu.
  - Ví dụ VIVOS + DEMAND 0 dB là 10,43 / 11,25 / 13,09 qua ba file (mục 8, điểm 2).
  - Ô sạch thì ổn định hơn.
- **WER dao động khoảng ±0,1 điểm giữa các lần đo cùng cấu hình** (đều có seed), tức khoảng 1 từ trên 100 câu.
  - Ví dụ VIVOS sạch 5,62 và 5,73 (mục 8, điểm 3).
  - Chênh lệch cỡ này không phải khác biệt thật giữa hai cấu hình.
  - Ô nhiễu nặng có thể lệch hơn: DEMAND 0 dB lệch 0,4 điểm giữa hai lần đo đó.
  - Đổi seed dữ liệu thì lệch tới khoảng ±0,7 điểm (FLEURS DEMAND 10 dB, mục 2.3).
  - Bench trước 10/11 không cố định seed của bộ giải mã, nên các ô nhiễu lệch tới 2–3 điểm.
- **Số nào cũng phải ghi kèm cách đo:** bộ dữ liệu và n, cách cắt đoạn (từng câu một clip, cả bản ghi, hay cắt đoạn như app), máy và cấu hình. Cùng một đại lượng có thể có nhiều con số đúng, tùy cách đo:
  - WER FLEURS của PhoWhisper-small là 16,7 / 13,0 / 15,9% (mục 2.6);
  - độ trễ NLLB là 1108 hoặc 552 ms (mục 8, điểm 5);
  - độ trễ app thật có độ trễ xử lý và độ trễ khi nói liên tục (mục 4.1).

## 1. Cấu hình

### 1.1 Máy đo

| | M1 (máy cũ) | M6 (máy mới) |
|---|---|---|
| Máy | MacBook Pro, Apple M1 | MacBook Pro, Apple M6 (`Mac18,1`) |
| Nhân CPU | 8: 4 Performance + 4 Efficiency | 12: 2 Super + 4 Performance + 6 Efficiency |
| RAM | 8 GB (8589934592 B) | 24 GB (25769803776 B) |
| macOS | 27.2.1, build 26B131 | 27.2.1, build 26B7131 |
| uv / Python | 0.12.23 / 3.12.15 | 0.12.23 / 3.12.15 |
| Chạy model | CPU, int8 | CPU, int8 |
| Thời gian đo | 31/10 – 19/11/2026 | 04/12 – 11/12/2026 (từng phép đo: mục 1.5) |
| Nguồn | `~/gr2_manual/may_cu_M1.txt` (ghi 04/12 22:01, lúc chuyển máy; repo khi đó ở `a3a0687`) | `sw_vers`, `sysctl hw.model hw.memsize hw.ncpu hw.perflevel*` (04/12) |

### 1.2 Phần mềm

`uv.lock` không đổi từ 31/10/2026 (`git log -- uv.lock`), nên mọi lần đo trên cả hai máy dùng cùng phiên bản thư viện:

| Thư viện | Phiên bản | Dùng cho |
|---|---|---|
| faster-whisper | 1.2.1 | ASR (Whisper / PhoWhisper) |
| ctranslate2 | 4.8.2 | chạy Whisper, Argos, NLLB, M2M100, vibert-capu |
| onnxruntime | 1.30.0 | Silero VAD (đi kèm faster-whisper) |
| edge-tts | 7.3.1 | TTS (dịch vụ Microsoft Edge, cần internet) |
| aiohttp | 3.14.4 | kết nối của edge-tts |
| deep-translator | 1.11.4 | Google (dự phòng) |
| sentencepiece | 0.2.2 | tokenizer của model dịch |
| sounddevice / miniaudio / soxr | 0.5.6 / 1.71 / 1.1.0 | thu, phát, giải mã MP3, đổi tần số mẫu |
| webrtcvad-wheels | 2.0.14.post1 | VAD cũ (`--vad webrtc`) |
| PySide6 | 6.11.2 | giao diện |
| numpy | 2.5.3 | |
| jiwer / sacrebleu | 4.0.0 / 2.6.0 | WER/CER, BLEU/chrF (nhóm `eval`) |

Model: PhoWhisper-small và PhoWhisper-medium (VinAI), Whisper `small`, `large-v3-turbo`, NLLB-200-600M, M2M100-418M và vibert-capu đều được convert sang CTranslate2. Nhận dạng tiếng Anh dùng Whisper `small.en`. Argos dùng gói `vi→en` 1.9 và `en→vi` 1.9. Giọng đọc offline là lệnh `say` của macOS, không thêm thư viện. Âm thanh ra loa ảo BlackHole.

### 1.3 Mặc định hiện tại của app

Nguồn: `src/audio_translator/config.py` và bảng cặp `PAIRS` trong `src/audio_translator/languages.py`, main `c9b3560`.

**Khác nhau theo cặp:**

| Cặp | Nhận dạng | Dịch | Giọng đọc | Giọng dự phòng | Dạng giữ chỗ của bảng thuật ngữ |
|---|---|---|---|---|---|
| Việt → Anh | `phowhisper-small` | Argos | Aria (Edge) | Samantha (macOS) | `zqx` |
| Anh → Việt | `small.en`, kiểm tra tên riêng hai lượt (`verify`) | Argos | **Linh (macOS)** | – | `zqx` |
| Việt → Pháp | `phowhisper-small` | NLLB-600M | **Thomas (macOS)** | – | `zqx` |
| Việt → Trung (giản thể) | `phowhisper-small` | M2M100 | Xiaoxiao (Edge) | Tingting (macOS) | `x` |
| Việt → Nhật | `phowhisper-small` | M2M100 | Nanami (Edge) | Kyoko (macOS) | `zqx` |
| Việt → Hàn | `phowhisper-small` | M2M100 | SunHi (Edge) | Yuna (macOS) | `zqx` |

**Chung cho mọi cặp:**

| Khâu | Mặc định |
|---|---|
| ASR | int8, beam 5, không câu mồi, `asr_threads=0`, tức 4 luồng (mục 2.4). PhoWhisper chưa convert thì dùng `small` |
| VAD / cắt đoạn | Silero, ngưỡng 0,5; bắt đầu câu khi ≥ 5/10 khung 30 ms có tiếng; pre-roll **600 ms**; chốt câu sau 600 ms im lặng; cắt câu dài quá 15 s |
| Lọc câu ma | bật: `no_speech_prob` 0,6, `avg_logprob` −1,0, `compression_ratio` 2,4, danh sách đen của ngôn ngữ nguồn, gộp chữ lặp; nguồn tiếng Việt bỏ thêm token rác ("unk", "ofc") |
| Chống kẹt | **tắt** (ô "Chống kẹt nhận dạng (thử nghiệm)" trên giao diện; bật thì dùng preset `c4b`) |
| Khôi phục chữ hoa / dấu câu | `auto`: `vibert-capu` cho nguồn tiếng Việt, tắt cho nguồn tiếng Anh |
| Dịch | offline; NLLB / M2M100 chưa convert thì cặp đó dịch bằng Argos qua tiếng Anh; dự phòng cuối là Google |
| Lọc nhiễu | tắt |
| Giọng Edge | gửi thêm một yêu cầu nếu sau 2,5 s chưa có âm thanh; mỗi yêu cầu tối đa 5 s; cả câu tối đa **5,5 s** chưa có âm thanh, rồi giọng dự phòng đọc (mục 4.5, 4.6) |
| Đèn báo người nói | câu dài 8 / 12 s; ASR 3 / 6 s; chờ phát 4 / 8 s (vàng / đỏ) |

### 1.4 Dữ liệu đánh giá

| Bộ | Dùng ở | n |
|---|---|---|
| VIVOS test | `asr_bench`: xoay vòng theo người nói; `preroll_bench`: luồng liên tục | 100 câu; 200 câu (pre-roll); 50 câu (số luồng M6) |
| FLEURS `vi_vn` test | `asr_bench`, `preroll_bench`; `mt_bench` dùng cặp với FLEURS `en_us` theo id FLoRes | 100 câu (ASR, pre-roll); 347 câu (MT); 100 câu (thuật ngữ) |
| DEMAND kênh 01 | nhiễu, 17 cảnh | SNR sạch / 20 / 10 / 5 / 0 dB |
| MUSAN noise | nhiễu, 20 file chọn bằng seed 0 | SNR 20 / 10 / 5 / 0 dB |
| `eval/data/mt_custom_vi_en.tsv` | câu tự viết: tên riêng, số, ngày, đơn vị; bản dịch tham chiếu do người dùng duyệt 16/11 | 25 câu |
| `eval/data/mt_glossary_vi_en.tsv` | câu có thuật ngữ | 27 câu (20 câu có thuật ngữ, 25 thuật ngữ) |
| FLEURS `en_us` test | `asr_bench`, `preroll_bench` (nguồn tiếng Anh); `mt_bench` en→vi, ghép với FLEURS `vi_vn` | 100 câu, seed 0 |
| FLEURS `fr_fr`, `cmn_hans_cn`, `ja_jp`, `ko_kr` test | bản tham chiếu của `mt_bench` vi→X | 100 câu có ở cả năm ngôn ngữ |
| `eval/data/mt_glossary_en_vi.tsv` | câu tiếng Anh có thuật ngữ, do người dùng duyệt 06/12 | 32 câu (23 câu có thuật ngữ, 29 thuật ngữ) |
| `eval/data/mt_glossary_vi_en.tsv` + `mt_glossary_vi_x_extra.tsv` (10/12) | câu có thuật ngữ cho bốn cặp vi→X | 63 câu (60 câu có thuật ngữ, 73 thuật ngữ) |
| Bản ghi tên riêng của tác giả (ngoài repo) | `names_bench`: người Việt nói tiếng Anh, micro thật | bộ thiết kế 44 bản ghi (36 lần nhắc tên); bộ mới 24 bản ghi (18 lần nhắc tên) |

### 1.5 Các phép đo trên M6

Mọi phép đo dưới đây chạy trên cùng một máy (MacBook Pro M6 24 GB, mục 1.1). Ngày là ngày đo ghi trong file; file nào không ghi giờ thì lấy ngày commit.

| Ngày | Đo gì | Nguồn | Mục |
|---|---|---|---|
| 04/12 | Edge TTS: lần gọi đầu, DNS | `results/tts_edge_m6.csv` | 4.4 |
| 04/12 | Số luồng CPU cho ASR | `results/asr_threads_m6.csv` | 2.4 |
| 04/12 | PhoWhisper-small và medium trên giọng thật; app thật không gọi và qua Meet | log `m6_*_20261204_*.csv` (ngoài repo) | 2.5, 4.2 |
| 05/12 | HoaiMy và NamMinh, 30 lần gọi mỗi giọng | `results/tts_edge_vi_m6.csv` | 4.5 |
| 06/12 | Chọn model nhận dạng tiếng Anh, câu ma, câu ngắn, pre-roll | `results/asr_fleurs_en_*.csv`, `results/short_phrases_en_*.csv`, `results/preroll_fleurs_en_demand.csv` | 2.7 |
| 06/12 | Dịch và thuật ngữ Anh → Việt | `results/mt_en_vi.csv`, `results/mt_glossary_en_vi.csv` | 3.6, 3.8 |
| 06/12 | Năm cách gọi giọng đọc; nguyên nhân HoaiMy lỗi; giọng macOS | `results/tts_policies_m6.csv`, `tts_engine_macos_m6.csv`, `tts_d_first_noaudio_m6.csv`, `tts_probe_spacing_fresh.csv`, `tts_textform.csv`, `tts_macos_m6.csv` | 4.5, 4.7 |
| 06/12 | Độ trễ hai cặp trong một phiên | `results/pair_latency_m6/` | 4.8 |
| 06/12, 09/12 | Gợi ý tên riêng cho tiếng Anh; thử thật ngày 09/12 | `results/asr_names_en*.csv`, `results/asr_fleurs_en_*_verify.csv`, log `latency_en_vi_20261209_2325.csv` (ngoài repo) | 2.8 |
| 10/12 | Dịch và thuật ngữ bốn cặp vi→X | `results/mt_vi_{fr,zh,ja,ko}.csv`, `results/mt_vi_x_compare.csv`, `results/mt_glossary_vi_{fr,zh,ja,ko}.csv` | 3.7, 3.8 |
| 10/12 | Giọng Edge và giọng macOS của bốn cặp | `results/tts_edge_pairs_m6.csv`, `results/tts_macos_pairs_m6.csv` | 4.5, 4.7 |
| 10/12 | Độ trễ sáu cặp trong một phiên | `results/pair_latency_six_edge_new_m6/`, `results/pair_latency_six_macos_m6/` | 4.8 |
| 10/12 | Âm thanh đầu tiên của Edge (750 câu); mô phỏng Edge treo | `results/tts_first_audio_m6.csv`, `results/tts_hang_m6.csv` | 4.6 |
| 06/12 – 11/12 | App thật với năm cặp mới, có cả lúc mất mạng | bảy log `enviet*`, `latency_en_vi_*`, `latency_vix*`, `latency_six_*` (ngoài repo) | 4.9 |

## 2. Nhận dạng giọng nói (ASR)

### 2.1 WER / CER theo model và bộ dữ liệu

**Nguồn và cấu hình:**
- File `results/asr_vivos_demand.csv`, `results/asr_vivos_musan.csv`, `results/asr_fleurs_demand.csv`, đo 01/11/2026 trên M1 bằng `eval/asr_bench.py`.
- Cắt đoạn bằng webrtcvad (mặc định lúc đó), không lọc câu ma, không câu mồi, beam 5, int8.
- n = 100 câu mỗi ô. Seed dữ liệu 0, decoder **không** seed.
- Ô "sạch" của VIVOS dùng chung cho DEMAND và MUSAN.

WER / CER (%):

| Bộ + nhiễu | SNR | Whisper `small` | `phowhisper-small` | `phowhisper-medium` | `large-v3-turbo` |
|---|---|---|---|---|---|
| VIVOS | sạch | 22,19 / 10,75 | **6,85 / 4,26** | 4,91 / 2,35 | 10,22 / 5,03 |
| VIVOS + DEMAND | 20 dB | 21,06 / 8,86 | 6,03 / 2,90 | 8,59 / 4,02 | 9,00 / 3,50 |
| | 10 dB | 24,03 / 10,61 | 6,24 / 3,11 | 5,42 / 2,54 | 10,12 / 3,98 |
| | 5 dB | 24,34 / 11,71 | 8,69 / 5,29 | 5,83 / 3,09 | 12,37 / 5,80 |
| | 0 dB | 30,78 / 16,36 | 10,43 / 5,82 | 8,08 / 3,86 | 16,87 / 9,22 |
| VIVOS + MUSAN | 20 dB | 23,42 / 10,66 | 8,59 / 4,98 | 5,32 / 2,30 | 9,00 / 3,47 |
| | 10 dB | 22,19 / 9,68 | 6,95 / 2,95 | 7,57 / 4,24 | 11,04 / 5,25 |
| | 5 dB | 26,58 / 12,79 | 13,70 / 7,31 | 13,50 / 7,21 | 13,29 / 7,19 |
| | 0 dB | 37,01 / 21,92 | 13,19 / 7,62 | 14,83 / 7,31 | 21,06 / 13,63 |
| FLEURS | sạch | 27,33 / 14,54 | **16,73 / 10,91** | 12,96 / 8,47 | 14,83 / 9,13 |
| FLEURS + DEMAND | 20 dB | 26,21 / 13,59 | 17,45 / 11,66 | 13,29 / 8,97 | 15,42 / 9,85 |
| | 10 dB | 29,40 / 15,98 | 17,32 / 11,43 | 12,34 / 8,00 | 17,85 / 11,35 |
| | 5 dB | 35,40 / 20,70 | 21,88 / 15,00 | 15,91 / 10,94 | 25,20 / 17,55 |
| | 0 dB | 46,39 / 31,17 | 25,52 / 17,09 | 23,75 / 16,90 | 30,61 / 21,57 |

Thời gian ASR trung bình mỗi câu (ms) ở các ô sạch, cùng các file trên, M1:

| | `small` | `phowhisper-small` | `phowhisper-medium` | `large-v3-turbo` |
|---|---|---|---|---|
| VIVOS sạch | 1124 | 1401 | 4429 (RTF 1,31) | 5481 (RTF 1,62) |
| FLEURS sạch | 2361 | 3419 | 6386 (RTF 1,28) | 3912 |

- PhoWhisper-small giảm WER so với Whisper `small` từ 22,2% xuống 6,9% (VIVOS sạch) và từ 27,3% xuống 16,7% (FLEURS sạch).
- PhoWhisper-medium tốt hơn PhoWhisper-small (FLEURS sạch 13,0% so với 16,7%), nhưng chậm hơn 3,2 lần trên VIVOS và 1,9 lần trên FLEURS.
- Các file này còn có hàng bật câu mồi (`prompt=on`), không dùng trong báo cáo vì app không bật câu mồi.

### 2.2 Chống câu "ma" và token rác

**Câu ma** là chữ Whisper sinh ra từ đoạn chỉ có nhiễu.
- Nguồn của bảng dưới: `results/guard2_vivos_*.csv` (10/11, M1, `phowhisper-small`, decoder có seed 0; bộ lọc gồm cả bước gộp chữ lặp). Lần đo trước, `results/guard_vivos_*.csv` (09/11, decoder không seed, chưa gộp chữ lặp), cho số câu ma gần như giống hệt.
- Mỗi ô có 100 câu VIVOS và 100 clip chỉ có nhiễu. `ghost_texts` là số clip nhiễu ra chữ.

| Ô | webrtc, không lọc | webrtc + lọc | Silero, không lọc | **Silero + lọc (mặc định)** |
|---|---|---|---|---|
| DEMAND 20 / 10 / 5 / 0 dB | 96 / 105 / 109 / 101 | 96 / 103 / 108 / 101 | 24 / 24 / 26 / 27 | **22 / 24 / 26 / 26** |
| MUSAN 20 / 10 / 5 / 0 dB | 141 / 117 / 115 / 115 | 141 / 117 / 115 / 115 | 0 / 3 / 4 / 10 | **0 / 3 / 4 / 10** |

- Silero là phần làm giảm câu ma. Với PhoWhisper, bộ lọc hầu như không giúp được thêm, vì `no_speech_prob` của nó luôn bằng 0.
- Với Whisper `small`, Silero + lọc còn 4 / 4 / 5 / 4 (DEMAND) và 0 / 0 / 0 / 1 (MUSAN) câu ma (`results/guard_*.csv`).
- 22–26 câu ma còn lại ở DEMAND là tiếng người nói ở nền (quán cà phê, phòng họp). Silero nghe đúng là giọng người.

WER (%) câu thật, PhoWhisper-small, `results/guard2_vivos_*.csv` (10/11, M1, seed 0, n = 100):

| Ô | webrtc, không lọc | Silero + lọc |
|---|---|---|
| VIVOS sạch | 6,85 | **5,62** |
| DEMAND 20 / 10 / 5 / 0 dB | 6,03 / 6,24 / 7,36 / 13,09 | 6,75 / 7,16 / 8,59 / 12,07 |
| MUSAN 20 / 10 / 5 / 0 dB | 10,43 / 6,85 / 13,70 / 14,83 | 5,93 / 6,75 / 7,87 / 14,83 |

**Danh sách đen** có 9 cụm, mỗi cụm ≥ 4 từ (`plan-hallucination-guard.md`, 09/11).
- Thu từ 200 file MUSAN (nhiễu và nhạc) không trùng với 20 file nhiễu dùng để đo: 913 câu ma khác nhau (`results/hallucination_candidates.tsv`), chọn ra 9 cụm.
- Không khớp câu nào trong 13277 câu thật của VIVOS và FLEURS.
- Vì cùng nguồn MUSAN, số câu ma trên MUSAN có thể lạc quan hơn so với nhiễu thật.

**Token rác** ("unk", "ofc", file `src/audio_translator/junk_tokens_vi.txt`):

| Token | Gặp ở đâu | WER trước → sau khi bỏ | Nguồn |
|---|---|---|---|
| "unk" | 3/1389 dòng `results/mt_asr_cache_vi.tsv`; bench kẹt: DEMAND 2/632 đoạn, MUSAN 1/534 đoạn (đều ở 0–5 dB); 3 đoạn trong log thật; 0 lần trong câu tham chiếu VIVOS / FLEURS | DEMAND 0 dB 11,76 → 11,66; các ô khác không đổi | `plan-speaker-indicator.md` (14/11) |
| "ofc" | 1/244 đoạn FLEURS sạch; 1 đoạn trong log thật; 0 lần trong tham chiếu | FLEURS sạch 15,65 → 15,62; các ô khác không đổi | `plan-polish.md` (14/11) |

### 2.3 Pre-roll 300 ms và 600 ms

**Nguồn và cấu hình:**
- File `results/preroll_vivos_demand.csv`, `results/preroll_vivos_musan.csv`, `results/preroll_fleurs_demand.csv`, đo 16/11/2026 trên M1 bằng `eval/preroll_bench.py`.
- Một luồng liên tục ghép VIVOS (200 câu) hoặc FLEURS (100 câu), chạy qua đúng Segmenter + Silero + bộ lọc + PhoWhisper-small như app.
- Seed 0, decoder có seed. "Tốt nhất có thể" là khi nhận dạng nguyên câu, không qua cắt đoạn.

| Ô | Mất chữ đầu câu (%): tốt nhất / 300 / **600** | WER: 300 → **600** | ASR P95: 300 → **600** |
|---|---|---|---|
| VIVOS sạch | 8,0 / 9,5 / **7,0** | 7,56 → **7,11** | 1,6 → 1,3 s |
| VIVOS DEMAND 10 / 5 dB | 8,5–9,0 / 14,0–14,5 / **6,5–8,0** | 9,27 → **7,75**; 10,60 → **9,37** | 5,2 → 1,5 s; 6,7 → 1,4 s |
| VIVOS MUSAN 10 / 5 dB | 7,5–8,0 / 15,5–19,0 / **7,0–8,5** | 8,64 → **7,70**; 9,96 → **8,93** | 1,6–1,9 → 1,3–1,4 s |
| FLEURS sạch | 20 / 27 / **13** | 16,17 → **15,39** | 2,4 → 2,5 s |
| FLEURS DEMAND 10 / 5 dB | 17 / 30–31 / **18–21** | 19,55 → **18,77**; 20,96 → **20,47** | 6,6 → 2,2 s; 7,5 → 2,4 s |

- Ở seed 0, WER tốt hơn ở mọi ô, và ASR P50 giảm 2–6%.
- Chạy lại ô FLEURS DEMAND 10 dB với seed khác (`results/preroll_fleurs_demand10_seed1.csv`, `…_seed2.csv`):
  - seed 1: WER 16,70 → 16,34;
  - seed 2: WER 17,68 → 18,41 (+0,73);
  - câu ma: 3 → 1 (seed 1), 0 → 0 (seed 2).
  - Vậy WER ở ô này dao động khoảng ±0,7 điểm giữa các seed.
- Đã thử thêm 450 và 900 ms; không mức nào tốt hơn 600 (`plan-first-word-preroll.md`).
- Mặc định 600 ms từ 16/11/2026.

### 2.4 Số luồng CPU cho ASR (M6)

**Nguồn và cấu hình:**
- File `results/asr_threads_m6.csv`, chữ từng đoạn ở `results/asr_threads_m6_segments.tsv`. Đo 04/12/2026 trên M6 bằng `eval/asr_bench.py --asr-threads N`.
- 50 câu VIVOS test sạch, `phowhisper-small`, Silero + bộ lọc như app, seed 0.
- Mỗi cấu hình chạy 2 vòng, vòng sau theo thứ tự ngược lại. Số dưới đây gộp 2 vòng (100 đoạn mỗi cấu hình).

| Số luồng | ASR P50 (ms) | TB | P95 | P50 so với mặc định | WER (%) |
|---|---|---|---|---|---|
| 0 (mặc định = 4) | 1054 | 1190 | 1284 | – | 5,46 |
| 4 | 1057 | 1200 | 1230 | +0,3% | 5,46 |
| 6 | 924 | 1073 | 1126 | −12,3% | 5,46 |
| 8 | 915 | 1087 | 1157 | −13,1% | 5,46 |

- Chữ nhận dạng giống hệt nhau ở cả 8 lượt chạy (400 đoạn).
- Giá trị `cpu_threads=0` nghĩa là 4 luồng, hoặc theo biến `OMP_NUM_THREADS` nếu có đặt; điều này kiểm tra bằng cách đếm luồng của tiến trình. `num_workers=1`.
- Khôi phục dấu câu và dịch cũng dùng mặc định 4 luồng.
- 6–8 luồng nhanh hơn 12–13%, chưa tới ngưỡng 15% đặt ra trước khi đo, nên **giữ 4 luồng**.

### 2.5 PhoWhisper-small và PhoWhisper-medium trên giọng thật (M6)

**Nguồn và cấu hình:**
- Log `~/gr2_manual/m6_small_20261204_2125.csv` và `~/gr2_manual/m6_medium_20261204_2127.csv`, đo 04/12/2026 trên M6.
- App thật, không gọi, cấu hình mặc định, chỉ đổi model. Cùng 8 câu do một người đọc, 8 đoạn mỗi log.

| | `phowhisper-small` | `phowhisper-medium` |
|---|---|---|
| ASR P50 / P95 | **1031 / 1062 ms** | 3023 / 3100 ms |
| TTS P50 | 1173 ms | 1060 ms |
| e2e P50 / P95 | **2891 / 3302 ms** | 5077 / 8811 ms |
| Chữ nhận dạng | giống medium ở 6/8 câu | 2 câu khác small, mỗi câu một từ |

- Medium chậm gấp khoảng 3 lần mà chữ gần như giống small.
- P95 của medium bị đẩy lên bởi một lần TTS mất 5877 ms ở giữa phiên. Lần chậm này do DNS, không do model (mục 4.4).

### 2.6 Ba con số WER của PhoWhisper-small trên FLEURS

Ba số này đo theo ba cách khác nhau, không mâu thuẫn. Khi đưa vào báo cáo, cần ghi rõ cách đo đi kèm:

| WER | Cách đo | Nguồn |
|---|---|---|
| 16,73% | 100 câu, từng câu một clip, webrtc, không lọc (01/11) | `results/asr_fleurs_demand.csv` |
| 13,03% | nhận dạng cả bản ghi, 347 câu (01/11) | `results/mt_vi_en_models.csv`, cột `src_wer` |
| 15,87% | như app: cắt đoạn bằng webrtc + Segmenter rồi nhận dạng từng đoạn, 347 câu → 761 đoạn (09/11) | `results/mt_vi_en_restore.csv` (`asr_seg`) |
| ≈ 15,9% | như trên với Silero + lọc: 843 đoạn (10/11) | `results/mt_vi_en_seg_silero.csv` |

### 2.7 Nhận dạng tiếng Anh (cặp Anh → Việt)

**Nguồn và cấu hình:**
- File `results/asr_fleurs_en_demand.csv`, đo 06/12/2026 trên M6 bằng `eval/asr_bench.py`. FLEURS `en_us`, 100 câu mỗi ô, seed 0, decoder có seed, Silero + bộ lọc, beam 5, int8.
- WER ghi "thô / sau bộ chuẩn hóa tiếng Anh của Whisper". Bộ chuẩn hóa coi "100%" và "one hundred percent" là một.

| Model | WER sạch | WER DEMAND 10 dB | WER DEMAND 5 dB | ASR P50 / P95, ô sạch (ms) | RTF |
|---|---|---|---|---|---|
| **`small.en`** (mặc định) | 7,01 / **6,43** | 8,97 / 8,46 | 12,11 / 11,58 | 1079 / 1371 | 0,154 |
| `small` | 7,56 / 6,92 | 9,70 / 9,14 | 11,98 / 11,54 | 1100 / 1455 | 0,161 |
| `large-v3-turbo` | 6,06 / 5,48 | 6,56 / 6,06 | 9,70 / 9,14 | 5015 / 5297 | 0,699 |

- **Quy tắc chọn, đặt trước khi đo:** P50 ≤ 1,2 lần PhoWhisper-small trên FLEURS vi (1151 ms, `results/asr_fleurs_vi_ref_m6.csv`, nên trần là 1381 ms), rồi lấy WER sạch thấp nhất; chênh dưới 0,5 điểm thì dùng ô nhiễu để phân xử.
  - `large-v3-turbo` bị loại vì chậm gấp 4,4 lần.
  - `small.en` và `small` chênh 0,49 điểm khi sạch; trung bình hai ô nhiễu là 10,02 và 10,34, nên chọn `small.en`.
- **Câu ma** (`results/asr_fleurs_en_{demand,musan}_filters.csv`, 06/12, M6; 100 clip chỉ có nhiễu mỗi ô, `small.en`, tắt lọc → bật lọc):
  - DEMAND 10 / 5 dB: 20 / 21 → **15 / 16**, trong đó 11 / 15 là chép lại lời người nói ở nền;
  - MUSAN 10 / 5 dB: 0 / 1 → **0 / 0**.
- **Câu ngắn nói thật** ("Thank you.", "Okay.", …; `results/short_phrases_en_small.en.csv`, 06/12, M6): 0/48 câu bị bộ lọc bỏ.
- **Pre-roll 300 → 600 ms** (`results/preroll_fleurs_en_demand.csv`, 06/12, M6): mất từ đầu câu 6 → **3%** (sạch), 9 → **8%** (DEMAND 10 dB); WER 6,65 → 6,56 và 8,33 → 8,33.

### 2.8 Tên riêng khi nói tiếng Anh: kiểm tra hai lượt

**Vấn đề:** người Việt nói tên riêng trong câu tiếng Anh thì `small.en` hay viết sai, ví dụ "SOICD" (SoICT), "Chun-Hai Aang" (Tran Hai Anh).

**Cách làm (`verify`):** lượt 1 nhận dạng không gợi ý. Đoạn nào có cụm nghe gần giống một tên trong bảng thuật ngữ thì nhận dạng lại với tên đó làm gợi ý. Kết quả lượt 2 chỉ được dùng khi có đúng tên, không mất tên đã có ở lượt 1, và phần còn lại của câu gần như không đổi.

**Đã thử gợi ý thẳng trước (06/12, M6, `results/asr_names_en.csv`, 44 bản ghi, 36 lần nhắc tên; sạch / DEMAND 10 dB):** tên tìm được 16 / 10 khi tắt, 28 / 27 với `hotwords`, 30 / 29 với `prompt`. Cả hai bị loại, vì Whisper chèn tên vào câu FLEURS không có tên.

**Kết quả `verify` trên bộ bản ghi mới** (09/12/2026, M6, `results/asr_names_en_verify.csv`). Bộ này có 24 bản ghi giọng tác giả, 18 lần nhắc tên, 8 bản ghi câu bẫy; câu và tiêu chí được chốt trước khi đo:

| Sạch / DEMAND 10 dB | Tắt | **`verify`** (mặc định) | `verify_all` (gợi ý đủ các tên) |
|---|---|---|---|
| Tên tìm được (trên 18) | 5 / 5 | **13 / 9** | 12 / 10 |
| Tên sai | 0 / 0 | 0 / 0 | 0 / 0 |
| Câu bẫy: chạy lượt 2 / được nhận | – | 6 / 0 và 6 / 0 | 6 / 0 và 6 / 0 |
| Thời gian lượt 2, trung bình | – | 968 / 992 ms | 1036 / 1023 ms |
| WER chuẩn hóa | 30,1 / 33,0 | **18,9 / 28,2** | 20,9 / 27,7 |

- **Bộ thiết kế** (dùng để chọn luật, nên chỉ để tham khảo; 09/12, `results/asr_names_en_verify_design.csv`): 16 / 10 → 27 / 25 trên 36.
- **Không hại câu thường** (FLEURS en 100 câu, 09/12, `results/asr_fleurs_en_{demand,musan}_verify.csv`): lượt 2 không chạy lần nào, số câu ma không đổi. ASR P50 ở DEMAND sạch / 10 / 5 dB là 1145 / 1122 / 1147 → 1189 / 1223 / 1187 ms. Phần chênh này chủ yếu là dao động giữa hai lần chạy, vì bước tìm cụm gần giống chỉ tốn khoảng 4 ms.
- **Thử thật trong app** (09/12, giọng tác giả, 15 đoạn; log `latency_en_vi_20261209_2325.csv`, ngoài repo; số ở README mục 4 và `plan-en-asr-hotwords.md` §17): tên tìm được 3/11 → 5/11, không chèn tên vào câu bẫy nào. Lượt 2 mất trung vị 925 ms.
- **Giới hạn:** tên chỉ được sửa khi lượt 1 đã viết gần giống. Trong lần thử thật, 5/11 lần nhắc tên bị nghe sai quá xa, ví dụ HUST thành "a post". Bộ lọc cũng có lúc bỏ hết chữ của câu: 2/68 bản ghi.
- Việt → Anh không chạy lượt 2.

## 3. Dịch máy (MT)

### 3.1 BLEU / chrF theo bộ dịch

**Nguồn và cấu hình:**
- File `results/mt_vi_en_models_reviewed.csv`, số đã duyệt ngày 16/11/2026 (commit `6c664e4`). Điểm chấm lại trên bản dịch đã chạy ngày 01/11 trên M1.
- NLLB và M2M100 dịch với beam 4.
- Google bị chặn (HTTP 429) suốt lượt đo, nên không có số.

| Bộ, đầu vào | n | Argos | NLLB-200-600M | M2M100-418M |
|---|---|---|---|---|
| FLEURS, câu chuẩn (`text`) | 347 | 27,83 / 55,37 | **34,60 / 60,10** | 27,29 / 54,91 |
| FLEURS, viết thường bỏ dấu (`text_norm`) | 347 | 18,14 / 49,70 | **25,02 / 54,24** | 19,15 / 50,61 |
| Câu tự viết, `text` | 25 | 42,49 / 59,27 | **51,19 / 68,55** | 44,59 / 63,67 |
| Câu tự viết, `text_norm` | 25 | 31,46 / 54,09 | **35,57 / 57,50** | 31,05 / 55,44 |

Với chữ ASR làm đầu vào (FLEURS 347, nhận dạng cả bản ghi), file `results/mt_vi_en_models.csv` (01/11, chưa duyệt; FLEURS không có phần cần duyệt):

| Đầu vào | Argos | NLLB | M2M100 |
|---|---|---|---|
| Chữ `small` (WER 21,02%) | 12,69 / 41,67 | **16,86 / 44,23** | 12,86 / 41,61 |
| Chữ `phowhisper-small` (WER 13,03%) | 15,75 / 45,44 | **21,33 / 49,37** | 11,85 / 44,84 |

### 3.2 Tác dụng của khôi phục chữ hoa và dấu câu

**Thông tin bị mất ở đâu (oracle):**
- File `results/mt_vi_en_oracle.csv`, đo 09/11 trên M1 bằng `eval/mt_oracle_ablation.py`. FLEURS 347 câu, BLEU.
- Câu chuẩn được bớt dần thông tin cho tới khi giống chữ ASR.

| Câu đưa vào dịch | Argos | NLLB |
|---|---|---|
| Viết thường, không dấu câu (`norm`) | 18,14 | 25,02 |
| + chữ hoa đầu câu, dấu chấm cuối (`sent`) | 18,91 | 25,50 |
| + chữ hoa thật, ví dụ tên riêng (`case+sent`) | 21,43 | 28,85 |
| + dấu câu thật (`punct+sent`) | 24,12 | 31,00 |
| Câu chuẩn (`full`) | 27,83 | 34,60 |

**Khôi phục bằng `vibert-capu`:**
- File `results/mt_vi_en_restore.csv`, đo 09/11 trên M1 khi máy rảnh. PhoWhisper-small, FLEURS 347 câu, BLEU / chrF.

| Đầu vào | Bộ dịch | `off` | `sent` | `vibert-capu` |
|---|---|---|---|---|
| `text_norm` | Argos | 18,1 / 49,7 | 18,9 / 50,1 | **24,9 / 53,8** |
| | NLLB | 25,0 / 54,2 | 25,5 / 55,5 | **30,4 / 58,3** |
| Chữ ASR cả bản ghi (`asr`) | Argos | 15,8 / 45,4 | 16,3 / 45,9 | **18,8 / 47,8** |
| | NLLB | 21,3 / 49,4 | 21,4 / 49,5 | **23,1 / 51,1** |
| Như app, cắt đoạn webrtc (`asr_seg`, 761 đoạn) | Argos | 13,0 / 43,7 | 13,5 / 44,3 | **15,8 / 46,1** |
| | NLLB | 16,6 / 46,5 | 16,7 / 46,6 | **18,2 / 48,0** |

- Với cấu hình mặc định hiện tại (Silero + lọc), file `results/mt_vi_en_seg_silero.csv` (10/11, M1, 843 đoạn, trung bình 13,3 từ mỗi đoạn): Argos đạt **12,35 / 43,37 → 15,15 / 45,47** BLEU / chrF (`off` → `vibert-capu`).
- **Mất điểm do cắt đoạn:** Argos có khôi phục đạt 18,8 khi nhận dạng cả bản ghi, 15,8 khi cắt đoạn webrtc, 15,15 khi cắt đoạn Silero.
- Thời gian khôi phục: 22 / 44 ms (TB / P95, webrtc), 23 / 47 ms (Silero).

### 3.3 Bảng thuật ngữ trước và sau

**Nguồn và cấu hình:**
- File `results/mt_glossary_vi_en_reviewed.csv`, đo 16/11 trên M1 bằng `eval/glossary_bench.py`. Dạng giữ chỗ `zqx` (mặc định của app).
- Bộ thuật ngữ: 27 câu, trong đó 20 câu có thuật ngữ, tổng 25 thuật ngữ.

| Bộ dịch | Thuật ngữ dịch đúng: trước → sau | BLEU / chrF bộ thuật ngữ: trước → sau | Câu tự viết (25) BLEU: trước → sau | Số lần fallback |
|---|---|---|---|---|
| Argos | 0% → **100%** | 19,98 / 45,24 → **58,08 / 76,24** | 42,49 → 44,38 | 0 |
| NLLB | 12% → **100%** | 28,34 / 54,40 → **58,91 / 75,54** | 51,19 → 53,55 | 0 |
| M2M100 | 8% → **100%** | 27,31 / 53,81 → **56,37 / 74,63** | 44,59 → 47,19 | 0 |

- FLEURS 100 câu không có câu nào chứa thuật ngữ, nên điểm không đổi: Argos 27,70, NLLB 33,48, M2M100 27,06 (`results/mt_glossary_vi_en.csv`, 15/11). Không có lần nào dấu giữ chỗ lọt ra bản dịch (0 leak).
- So sánh các dạng giữ chỗ khác (`x`, `bracket`, `under`, `inline`) có trong cùng file. Với Argos, `under` thất bại ở 20/20 câu, còn `inline` chỉ đúng 32% thuật ngữ.
- Trong log thật: 10 đoạn có thuật ngữ được thay, 0 lần fallback (`glossary_20261115_2219/2222`, `preroll600_20261116_1400/1404`, `m6_small_20261204_2125`, `m6_medium_20261204_2127`, `m6_meet_20261204_2202`).

### 3.4 Độ trễ dịch đo bằng bench

| Đo | Argos | NLLB | M2M100 | Nguồn |
|---|---|---|---|---|
| Máy rảnh, 50 câu FLEURS nguyên câu, chữ PhoWhisper, beam 4, TB / P95 | **226 / 412 ms** | 1108 / 1560 ms (beam 1: 779 / 1145 ms, BLEU −0,8) | 863 / 1285 ms | `plan-mt-multilingual-models.md`, README §6.2 (01/11, M1; **không có file trong `results/`**) |
| Như app, mỗi đoạn, webrtc (761 đoạn) | 110 / 239 ms (97 / 214 ms khi có `vibert-capu`) | 586 / 1233 ms (552 / 1160 ms khi có `vibert-capu`) | – | `results/mt_vi_en_restore.csv` (09/11, M1) |
| Như app, Silero (843 đoạn), có `vibert-capu` | 95 / 215 ms | – | – | `results/mt_vi_en_seg_silero.csv` (10/11, M1) |

- Mục tiêu ≤ 500 ms mỗi đoạn: Argos đạt, NLLB không đạt.
- Trong app thật, MT P50 là 86–95 ms trên M1 và 44–52 ms trên M6 (mục 4.2).

### 3.5 Lỗi dịch điển hình còn lại của Argos

Từ câu tự viết (bộ công khai trong repo), file `results/mt_vi_en_models_reviewed_samples.tsv` (đầu vào `text`):

| Loại lỗi | Ví dụ (id câu) |
|---|---|
| Sai thì | c01 "I was" (đúng: "am"); c07 "began … ended"; c08 "was". Bench khôi phục cho thấy chữ hoa đầu câu và dấu chấm cuối càng đẩy Argos sang thì quá khứ: bộ tự viết `text_norm` 31,5 → 28,2 BLEU với `sent` (README §6.2). |
| Tên riêng bị dịch theo nghĩa | c05 "Hoàn Kiếm" → "Lake Complete Sword"; c04, c15 "Hải Phòng" → "the Customs"; c24 "Hoàng Anh Gia Lai" → "Royal Lai", "Hà Nội FC" → "Heoi FC"; c25 "Bạch Mai" → "White Mai"; c01 "Bách khoa" → "Encyclopedia" |
| Số và đơn vị | c12 "12 triệu 500 nghìn đồng" → "$120,000"; c18 "ký" → "pounds"; c09 "6 giờ kém 15" → "6" |
| Mất tên người | c02: tên riêng thành "He" |

Từ log app thật. Chỉ ghi từ bị dịch sai, không chép câu:
- **"mẹ" → "me":** dịch sai trong `m6_small_20261204_2125` (đoạn 4); medium dịch thành "you" (`m6_medium_20261204_2127`). Cùng từ này được dịch đúng thành "mother" trong `demo_meet_20261118_1431` (đoạn 4), nên lỗi phụ thuộc ngữ cảnh.
- **"Tràng Tiền" → "money":** 6 trên 7 lần xuất hiện (`latency_cli` đoạn 3, `latency_light_20261114_1352` đoạn 4, `m6_cli_20261204_2112` đoạn 4, `m6_medium_20261204_2127` đoạn 7, `m6_small_20261204_2125` đoạn 7, `preroll600_20261116_1400` đoạn 3).
- **"(công viên) Thống Nhất" → "United Park":** `preroll600_20261116_1404` đoạn 2.
- Bảng thuật ngữ sửa được loại lỗi tên riêng này cho các tên đã có trong bảng (mục 3.3).

### 3.6 Anh → Việt

**Nguồn và cấu hình:**
- File `results/mt_en_vi.csv`, đo 06/12/2026 trên M6 bằng `eval/mt_bench.py`. FLEURS en→vi, 100 câu, seed 0.
- "Chữ ASR" là chữ của `small.en` qua bộ cắt đoạn của app (118 đoạn), WER nguồn 7,88%.
- Google bị chặn cả ba lần thử trong ngày, nên không có số.

| Bộ dịch | Câu chuẩn, BLEU / chrF | Chữ ASR, BLEU / chrF | P50 / P95 mỗi câu, câu chuẩn (ms) |
|---|---|---|---|
| **Argos** (mặc định) | 32,96 / 52,50 | 27,88 / 48,64 | **117 / 213** |
| NLLB-600M | **39,29 / 57,03** | **32,49 / 52,54** | 577 / 1060 |
| M2M100-418M | 32,49 / 51,67 | 27,10 / 48,00 | 472 / 986 |

- NLLB hơn Argos 4,6 BLEU trên chữ ASR, nhưng chậm thêm khoảng 0,45 s mỗi câu và giấy phép phi thương mại. Argos là mặc định; NLLB chọn được bằng `--translator nllb-600m`.

### 3.7 Việt → Pháp, Trung, Nhật, Hàn

**Nguồn và cấu hình:**
- File `results/mt_vi_{fr,zh,ja,ko}.csv`, so sánh có khoảng tin cậy ở `results/mt_vi_x_compare.csv`. Đo 10/12/2026 trên M6.
- 100 câu FLEURS, giống nhau cho cả bốn cặp. Đầu vào như app: chữ `phowhisper-small` qua bộ cắt đoạn (222 đoạn), có `vibert-capu`, WER nguồn 15,1%.
- Argos không có gói dịch thẳng, nên dịch qua tiếng Anh.

Mỗi ô: **chrF / BLEU / P50 / P95 (ms mỗi đoạn)**. In đậm là bộ dịch mặc định của cặp.

| Cặp | Argos qua tiếng Anh | NLLB-600M | M2M100-418M |
|---|---|---|---|
| Pháp (BLEU `13a`) | 43,31 / 14,41 / 96 / 242 | **45,00 / 16,50 / 299 / 765** | 43,51 / 14,83 / 227 / 612 |
| Trung (BLEU `zh`) | 15,45 / 16,60 / 87 / 206 | 15,52 / 17,17 / 238 / 554 | **15,69 / 16,77 / 186 / 465** |
| Nhật (BLEU `char`) | 18,19 / 18,77 / 93 / 246 | 17,60 / 19,39 / 204 / 536 | **20,37 / 22,67 / 212 / 566** |
| Hàn (BLEU `char`) | 15,40 / 16,76 / 88 / 216 | 19,40 / 22,32 / 223 / 598 | **20,05 / 21,69 / 216 / 538** |

- **Chỉ so trong cùng một hàng.** BLEU của bốn ngôn ngữ tính theo đơn vị khác nhau (từ, chữ, ký tự), nên không so được giữa các cặp.
- **Chọn theo chrF, với khoảng tin cậy 95%:**
  - Pháp: NLLB hơn cả hai bộ kia (M2M100 −2,76 đến −0,22; Argos −3,38 đến −0,10).
  - Nhật: M2M100 hơn cả hai (Argos −3,62 đến −0,75; NLLB −4,02 đến −1,40).
  - Hàn: M2M100 và NLLB ngang nhau (−1,95 đến 0,61); Argos kém rõ.
  - Trung: ba bộ ngang nhau. Theo quy tắc thì lấy bộ nhanh nhất là Argos, nhưng đã chọn M2M100, vì Argos tự thêm chữ không ai nói ở 2/100 câu.
- **Chữ phồn thể lẫn trong bản dịch tiếng Trung:** M2M100 5/100 câu, NLLB 2, Argos 1. Chỉ thấy trên màn hình, không ảnh hưởng giọng đọc.
- **Số đọc thành lời bị dịch sai ở cả bốn cặp, với mọi bộ dịch.** PhoWhisper viết năm 1940 là "một ngàn, chín trăm, bốn mươi" (`plan-pairs-vi-x.md` §16).
- Chưa có người bản ngữ đánh giá. 10 câu mẫu mỗi cặp: `results/mt_vi_x_samples_10.md`.

### 3.8 Bảng thuật ngữ của năm cặp mới

**Nguồn và cấu hình:** `results/mt_glossary_en_vi.csv` (06/12) và `results/mt_glossary_vi_{fr,zh,ja,ko}.csv` (10/12), đo trên M6 bằng `eval/glossary_bench.py`. "Còn nguyên" là số câu mà dấu giữ chỗ sống sót qua bộ dịch; câu không còn nguyên thì dịch lại không dùng bảng.

| Cặp | Bộ dịch, dạng giữ chỗ | Thuật ngữ đúng: trước → sau | Câu còn nguyên | Dấu giữ chỗ lọt ra |
|---|---|---|---|---|
| **Anh → Việt** | **Argos, `zqx`** | 20,7 → **100%** (29 thuật ngữ) | 23/23 | 0 |
| | NLLB, `zqx` | 24,1 → 100% | 23/23 | 0 |
| | M2M100, `zqx` | 24,1 → 93,1% | 21/23 | 0 |
| **Việt → Pháp** | **NLLB, `zqx`** | 0 → **100%** (73 thuật ngữ) | 60/60 | 0 |
| **Việt → Trung** | **M2M100, `x`** | 0 → **100%** | 60/60 | 0 |
| **Việt → Nhật** | **M2M100, `zqx`** | 0 → **100%** | 60/60 | 0 |
| **Việt → Hàn** | **M2M100, `zqx`** | 0 → **100%** | 60/60 | 0 |

- BLEU của bộ thuật ngữ Anh → Việt với Argos: 31,10 → 52,87. Bộ vi→X không có bản tham chiếu, nên không có BLEU.
- Câu không có thuật ngữ: bản dịch giống hệt khi bật và tắt bảng, kể cả 100 câu FLEURS của mỗi cặp.
- Tiếng Trung dùng dạng `x`, vì với Argos (bộ dịch thay thế khi M2M100 chưa convert) dạng `zqx` chỉ còn nguyên ở 38/60 câu, còn `x` ở 59/60.
- **Ngữ pháp quanh tên** (kiểm tay, `plan-pairs-vi-x.md` §14.2): tiểu từ tiếng Hàn sai ở 19/26 câu kiểm tra được; mạo từ tiếng Pháp thiếu hoặc sai ở khoảng 24/41 câu có tên trường.

## 4. Độ trễ trong app thật

### 4.1 Định nghĩa

Mỗi đoạn được phát ra là một dòng trong latency log (`--latency-log`). Tổng hợp bằng `eval/latency_report.py`, chỉ tính các đoạn đã phát.

- `segment_ms`: từ hết tiếng nói đến lúc cắt đoạn. Gồm 600 ms chờ im lặng để biết câu đã hết.
- `asr_ms`, `restore_ms`, `mt_ms`, `tts_ms`: thời gian của từng khâu. `*_wait_ms` là thời gian chờ trong hàng đợi.
- `e2e_ms` = lúc mẫu âm thanh dịch đầu tiên ra loa ảo − lúc hết tiếng nói. Mốc ra loa được ghi trong callback đầu ra.
- **`playout_wait_ms`**: từ lúc TTS xong (âm thanh dịch đã sẵn sàng) đến lúc mẫu đầu tiên được phát. Gồm ba phần:
  1. chờ bản dịch trước **còn đang phát**: các clip phát lần lượt, không chồng lên nhau. Đây là phần chính khi nói liên tục;
  2. chờ một đoạn trước nó chưa xong: phát theo thứ tự `segment_id`, chờ tối đa 5 s rồi bỏ qua;
  3. tối đa một khối âm thanh đầu ra, bình thường 5–20 ms.
- **Độ trễ xử lý** = `processing_ms` = `e2e_ms` − `playout_wait_ms`: từ hết tiếng nói đến khi bản dịch sẵn sàng. Đây là độ trễ của chính pipeline, không phụ thuộc người nói nhanh hay chậm. Cột này được tính trong `eval/latency_report.py` (thêm ở nhánh này).
- **Độ trễ khi nói liên tục** = `e2e_ms`: cộng thêm thời gian chờ bản dịch trước phát xong. Đây là độ trễ người nghe thật sự gặp.

### 4.2 Theo máy và chế độ chạy

Cấu hình của mọi log: `phowhisper-small` (trừ cột medium), Silero, bộ lọc bật, `vibert-capu`, Argos, chống kẹt tắt (hoặc chưa có cột này). Mọi log có 0 đoạn bị bỏ. Ô ghi **P50 / P95 (n)**, đơn vị ms.

| Khâu | M1 CLI | M1 GUI, không gọi | M1 qua Meet | M6 không gọi | M6 qua Meet | M6 medium, không gọi |
|---|---|---|---|---|---|---|
| Đoạn đã phát (số phiên) | 31 (4) | 21 (6) | 55 (8) | 15 (3) | 16 (1) | 8 (1) |
| `segment_ms` | 601 / 606 | 601 / 602 | 601 / 607 | 601 / 614 | 601 / 604 | 601 / 601 |
| `asr_ms` | **1353 / 2204** | 1125 / **2540** | **1268 / 2265** | 1039 / 1355 | 1034 / 1381 | **3023 / 3100** |
| `restore_ms` | 31 / 55 | 35 / 62 | 30 / 62 | 17 / 37 | 16 / 23 | 17 / 30 |
| `mt_ms` | 95 / 254 | 86 / 268 | 86 / 233 | 52 / 99 | 44 / 64 | 54 / 64 |
| `tts_ms` | 1035 / 1603 | **1134** / 1774 | 1022 / 1936 | **1208 / 5021** | **1183 / 2377** | 1060 / 4410 |
| `playout_wait_ms` | 9 / 18 | 9 / 21 | 10 / 1847 | 6 / 149 | 324 / 3150 | 8 / 1940 |
| **`processing_ms`** (độ trễ xử lý) | 3167 / 4912 | 3006 / 4986 | 2948 / 4799 | 3015 / 6919 | 2932 / 4420 | 4819 / 8116 |
| **`e2e_ms`** (khi nói liên tục) | 3285 / 4925 | 3027 / 4997 | 3039 / 5748 | 3030 / 6932 | 3711 / 6103 | 5077 / 8811 |
| e2e TB / max | 3493 / 8328 | 3405 / 5032 | 3553 / 7936 | 3480 / 6987 | 3946 / 6527 | 5844 / 9542 |

- Thời gian chờ trong hàng đợi ASR, MT và TTS gần như bằng 0 ở mọi nhóm (P50 = 0). Riêng medium có `tts_wait_ms` P95 54 ms.
- **Log của từng nhóm** (đều trong `~/gr2_manual/`):
  - M1 CLI: `latency_cli.csv` (11/11), `cu/demo_cli.csv` (12/11), `preroll600_20261116_1400.csv`, `preroll600_20261116_1404.csv`.
  - M1 GUI, không gọi: `latency_light_20261114_1352.csv`, `latency_light_20261114_1358.csv`, `glossary_20261115_2219.csv`, `glossary_20261115_2222.csv`, `antistall_20261119_1222.csv`.
  - M1 qua Meet: `latency_meet.csv` (11/11, 2 phiên), `cu/demo_meet.csv` (12/11), `latency_meet_20261114_1426.csv`, `latency_compact_20261114_1518.csv`, `latency_compact_20261114_1525.csv`, `latency_compact_20261114_1531.csv`, `demo_meet_20261118_1431.csv`.
  - M6 không gọi: `m6_cli_20261204_2112.csv` (CLI, 5 đoạn), `m6_small_20261204_2124.csv` (2 đoạn), `m6_small_20261204_2125.csv` (8 đoạn). Log không ghi app chạy qua CLI hay GUI.
  - M6 qua Meet: `m6_meet_20261204_2202.csv`. Đây là log duy nhất có cột `asr_threads`, giá trị 4.
  - M6 medium: `m6_medium_20261204_2127.csv`.
- **Log M1 trải qua nhiều phiên bản app:**
  - pre-roll 300 ms đến hết 15/11, 600 ms từ các log `preroll600_*` ngày 16/11;
  - bỏ token "unk" từ khoảng 14/11;
  - bảng thuật ngữ từ 15/11.
  - Vì vậy nhóm M1 là cấu hình "gần mặc định", không hoàn toàn đồng nhất.
- **Log không đưa vào nhóm nào:**
  - `latency_cap_20261114_1343.csv` (chạy để thử trần token; log chưa có cột `asr_decode`);
  - `latency_cap_20261114_1403.csv` (chạy thử trần token; log ghi `asr_decode=cap15+16` vì chạy trước khi sửa lỗi ở commit `6b8fbe4`, xem mục 8, điểm 9);
  - `latency_wait_20261114_1441.csv` (không rõ chế độ chạy; 7 đoạn, 2 phiên);
  - `antistall_20261118_1425.csv` và `demo_zoom.csv` (chỉ có dòng tiêu đề).
- Riêng `m6_small_20261204_2125.csv` (8 câu) cho e2e P50 / P95 là 2891 / 3302 ms. Đây là con số trong README §6.1 và §6.4. Gộp cả 3 log M6 không gọi thì P95 là 6932 ms, vì câu đầu của hai phiên gặp TTS chậm (mục 4.4).

### 4.3 Độ trễ xử lý và độ trễ khi nói liên tục

- Khi không gọi, người thử nói từng câu rồi chờ, nên `playout_wait_ms` nhỏ (P95 18–149 ms), và e2e ≈ độ trễ xử lý.
- Qua Meet, người nói nói liên tục hơn. `playout_wait_ms` P95 lên 1847 ms (M1) và 3150 ms (M6), P50 trên M6 là 324 ms.
  - M1 qua Meet: độ trễ xử lý P95 là 4799 ms, độ trễ khi nói liên tục P95 là 5748 ms.
  - M6 qua Meet: độ trễ xử lý P50 / P95 là 2932 / 4420 ms, độ trễ khi nói liên tục là 3711 / 6103 ms.
  - Phần chênh là thời gian chờ bản dịch trước phát xong. Câu tiếng Anh tổng hợp dài hơn khoảng nghỉ giữa hai câu nói.
- Độ trễ xử lý P50 khoảng 2,9–3,2 s trên cả hai máy, trong đó có 0,6 s chờ im lặng (`segment_ms`).

### 4.4 Khâu chậm nhất

- **Trên M6, khâu chậm nhất là TTS (dịch vụ cloud), không phải ASR:**
  - không gọi: TTS P50 / P95 1208 / 5021 ms, ASR 1039 / 1355 ms;
  - qua Meet: TTS 1183 / 2377 ms, ASR 1034 / 1381 ms.
  - TTS cũng là khâu dao động nhiều nhất: max 5453 ms (`m6_cli_20261204_2112`), 4836 ms (`m6_small_20261204_2124`), 4231 ms (Meet), 5877 ms (medium).
- **Trên M1, ASR chậm nhất:**
  - ASR P50 / P95 là 1268 / 2265 ms (Meet) và 1353 / 2204 ms (CLI);
  - TTS là 1022 / 1936 ms và 1035 / 1603 ms.
- Từ M1 sang M6: ASR P50 nhanh hơn khoảng 20%, khôi phục và dịch nhanh gần gấp đôi, còn TTS không nhanh hơn, vì phụ thuộc mạng và máy chủ.
- **TTS chậm theo lần gọi trong log thật** (gọi là chậm khi ≥ 3 s):
  - M6: 4/39 lần gọi, trong đó có câu đầu của 2/5 phiên (5453 và 4836 ms).
  - M1: **0/130** lần gọi, trên 22 phiên từ 11/11 đến 19/11; lần chậm nhất là 2724 ms.
  - Vậy TTS chậm là hiện tượng của mạng lúc đo ngày 04/12 (xem bench dưới đây), không phải của máy M6.

**Bench Edge TTS:**
- File `results/tts_edge_m6.csv`, đo 04/12/2026 trên M6 bằng `eval/tts_bench.py`.
- 5 phiên × 6 lần gọi. Mỗi phiên chạy trong một tiến trình mới, như khi mở app. Các lần gọi cách nhau 5 s, các phiên cách nhau 75 s. Giọng `en-US-AriaNeural`, câu tiếng Anh ngắn.

| | n | P50 | TB | P95 | Max | Số lần ≥ 3 s |
|---|---|---|---|---|---|---|
| Lần gọi đầu mỗi phiên | 5 | 985 ms | 2510 ms | 4949 ms | 5003 ms | 2/5 |
| Các lần gọi sau | 25 | 859 ms | 1168 ms | 3330 ms | 4579 ms | 2/25 |

- Cả 4 lần chậm (3830–5003 ms) đều mất 3095–4096 ms để **phân giải DNS** tên máy chủ TTS. Máy chủ luôn trả byte âm thanh đầu tiên trong vòng 527 ms sau khi kết nối xong (`first_audio_ms`).
- Lần gọi đầu không chậm một cách nhất quán: 3/5 phiên bình thường. Phần chậm thêm cố định ở lần đầu chỉ là import `edge_tts`, khoảng 60 ms.
- Hỏi thẳng từng DNS server (đo tay ngày 04/12, không có file; ghi ở README §6.4):
  - DNS IPv6 của nhà mạng chậm hoặc hết giờ ở 2/6 lần;
  - router 0/3 lần.
  - Bản ghi địa chỉ có TTL 60 s, nên lần tra lại có thể rơi vào giữa phiên.
- edge-tts mở kết nối WebSocket mới cho mỗi lần gọi, nên "mở sẵn kết nối" không có tác dụng và đã không làm.

### 4.5 Độ tin cậy của giọng đọc Edge

**Vấn đề:** Edge TTS là dịch vụ qua mạng, không chính thức. Có lúc dịch vụ nhận yêu cầu rồi đóng kết nối mà không gửi âm thanh (`NoAudioReceived`), có lúc trả rất chậm. Trước đây câu đó bị mất và các câu sau phải chờ.

**HoaiMy (giọng tiếng Việt) là giọng kém tin cậy nhất, và thay đổi theo ngày** (một yêu cầu mỗi câu, M6):

| Ngày | Đo | Số câu mất | Nguồn |
|---|---|---|---|
| 05/12 | HoaiMy, 30 lần gọi | 2 (6,7%) | `results/tts_edge_vi_m6.csv` |
| 05/12 | NamMinh, 30 lần gọi | 17 (56,7%) | như trên |
| 06/12 | HoaiMy, 90 câu mới, ba nhịp gọi | 70 (77,8%) | `results/tts_probe_spacing_fresh.csv` |
| 06/12 | Aria, 90 câu mới, cùng lúc | 0 | như trên |
| 06/12 | HoaiMy, 55 câu mới | **45 (81,8%)** | `results/tts_policies_m6.csv`, cách (a) |

- **Không phải do cách gọi của app:**
  - gọi liền nhau, cách 5 s hay 30 s đều lỗi: 22, 25 và 23 trên 30 (`results/tts_probe_spacing_fresh.csv`);
  - thêm chữ hoa và dấu câu không giúp được: câu đã lỗi vẫn lỗi 19/20 (`results/tts_textform.csv`).

**Năm cách gọi** (06/12/2026, M6, `eval/tts_retry_bench.py`; mỗi ô 55 câu dịch vụ chưa từng đọc; `results/tts_policies_m6.csv`, `results/tts_engine_macos_m6.csv`). TTS ghi P50 / P95 / max, ms:

| Cách | Aria: mất | Aria: TTS | HoaiMy: mất | HoaiMy: TTS |
|---|---|---|---|---|
| (a) một yêu cầu, như trước đây | 0 | 1400 / 2020 / 3190 | **45** | 10740 / 20404 / 24227 (10 câu đọc được) |
| (b) hủy và gửi lại sau 2,5 s | 0 | 1394 / 2140 / 2239 | 55 | – |
| (c) gửi thêm yêu cầu song song sau 2,5 s | 0 | 1577 / 2262 / 2714 | 54 | – |
| (d) như (c) + giọng macOS dự phòng | 0 | 1429 / 2036 / 2567 | **0** (Linh đọc thay cả 55) | 6005 / 8046 / 8198 |
| (e) chỉ giọng macOS (Samantha / Linh) | 0 | 735 / 761 / 919 | **0** | **493 / 515 / 523** |

- **Sau khi sửa (d) để chuyển sang giọng dự phòng ngay sau lần `NoAudioReceived` đầu tiên** (`results/tts_d_first_noaudio_m6.csv`, 06/12, 30 câu mới): mất 0, Linh đọc thay 29/30, TTS 3486 / 6333 / 6843 ms.
- **Kết luận:** Anh → Việt dùng (e) với Linh. Việt → Anh dùng (d) với Aria, dự phòng Samantha; khi Edge bình thường, (d) không làm chậm thêm.

**Giọng Edge của bốn cặp vi→X** (10/12/2026, M6, `results/tts_edge_pairs_m6.csv`; 30 câu mới mỗi giọng, một yêu cầu mỗi câu): **0 câu mất ở cả năm giọng**.

| | Aria (đối chứng) | Yvette (fr) | Xiaoxiao (zh) | Nanami (ja) | SunHi (ko) |
|---|---|---|---|---|---|
| TTS P50 / P95 / max (ms) | 1284 / 1920 / 1980 | 1405 / 2606 / 6212 | 1268 / 1842 / 2381 | 1894 / 3267 / 4235 | 1788 / 2824 / 3041 |

### 4.6 Giới hạn 5,5 s cho cả câu

**Vấn đề:** cách (d) giới hạn từng yêu cầu (5 s), không giới hạn cả câu. Trong ba lần đo sáu cặp ngày 10/12 (mục 4.8), ba câu Edge hỏng được giọng macOS đọc sau 9017, 9019 và 11930 ms.

**Luật** (duyệt 11/12/2026, áp dụng cho mọi cặp dùng Edge có giọng dự phòng): sau 5,5 s kể từ yêu cầu đầu tiên mà không yêu cầu nào có âm thanh thì giọng macOS đọc ngay. Yêu cầu đã có âm thanh thì được đọc tiếp.

**Vì sao 5,5 s** (10/12/2026, M6, `results/tts_first_audio_m6.csv`): 750 câu Edge chưa từng đọc, 150 câu mỗi giọng, gọi theo cách (d) không có dự phòng, 0 câu mất. Thời gian tới âm thanh đầu tiên, ms:

| Giọng | P50 | P95 | P99 | Max |
|---|---|---|---|---|
| Aria (en) | 1010 | 1647 | 2119 | 2488 |
| Yvette (fr) | 1292 | 3223 | 3668 | 4106 |
| Xiaoxiao (zh) | 974 | 1471 | 1725 | 2051 |
| Nanami (ja) | 1089 | 1621 | 1777 | 5825 |
| SunHi (ko) | 1254 | 2162 | 2760 | 3007 |
| **Cả năm** | **1091** | **2253** | **3250** | **5825** |

- 5,5 s = 2,5 s (lúc gửi yêu cầu thứ hai) + khoảng 3,0 s (P99 của một yêu cầu). Số câu đang chạy tốt bị cắt nhầm: giới hạn 3 s là 8/750, 4 s là 1/750, **5,5 s là 0/750**.
- Câu 5825 ms có yêu cầu đầu đứng giữa chừng tới 5 s. Với luật mới, giọng macOS đọc câu này.

**Thời gian chờ khi Edge treo** (10/12/2026, M6, `results/tts_hang_m6.csv`; Edge **mô phỏng**, giọng macOS thật, 42 lượt; trung vị `tts_ms`):

| Kiểu treo | Trước | Có giới hạn 5,5 s |
|---|---|---|
| Không trả lời (vi→fr, 6 lượt mỗi cột) | 8182 ms | **6162 ms** |
| Có âm thanh rồi đứng giữa chừng (vi→ja, 3 lượt) | 10903 ms | **5884 ms** |
| Kẹt ở bước tra DNS (vi→en, zh, ja, ko, 12 lượt) | 8208 ms | **6193 ms** |

### 4.7 Giọng macOS

Offline, 0 câu lỗi ở mọi phép đo. Đo trên M6: `results/tts_macos_m6.csv` (06/12, 30 câu ngắn + 30 câu dài mỗi giọng, không tính lần gọi đầu) và `results/tts_macos_pairs_m6.csv` (10/12, 30 câu ngắn + 30 câu dài + 20 câu có thuật ngữ mỗi giọng). P50 / P95, ms:

| Giọng | Câu ngắn | Câu dài | Lỗi |
|---|---|---|---|
| Linh (vi) | 432 / 437 | 471 / 480 | 0/60 |
| Samantha (en) | 698 / 710 | 741 / 783 | 0/60 |
| Thomas (fr) | 672 / 730 | 724 / 778 | 0/80 |
| Tingting (zh) | 650 / 700 | 694 / 746 | 0/80 |
| Kyoko (ja) | 958 / 1021 | 1032 / 1122 | 0/80 |
| Yuna (ko) | 722 / 771 | 778 / 829 | 0/80 |

- Câu đầu tiên một giọng macOS đọc sau khi mở app lâu hơn khoảng 1 s (1648 ms với Thomas, `results/tts_hang_m6.csv`).
- Đây là thời gian tạo âm thanh, không phải đánh giá độ tự nhiên. Chưa có phép đo nào cho người nghe chấm giọng.

### 4.8 Độ trễ của sáu cặp

**Cách đo:** `eval/pair_latency_bench.py`, M6. Pipeline thật của app (Segmenter, ASR, dịch, TTS, phát), đầu vào là bản ghi FLEURS phát theo thời gian thực, các cặp chạy xen kẽ, 4 vòng × 10 bản ghi mỗi cặp. Số chính là **độ trễ xử lý** (`e2e_ms` − `playout_wait_ms`, mục 4.1). Tiêu chí: P50 ≤ 1,2 lần Việt → Anh **trong cùng lần đo**.

**Hai cặp đầu** (06/12/2026, `results/pair_latency_m6/`):

| Cặp | Đoạn đã phát | Giọng dự phòng đọc | TTS P50 / P95 (ms) | Xử lý P50 / P95 (ms) | So với vi→en |
|---|---|---|---|---|---|
| Việt → Anh (Aria) | 103 | 0 | 1178 / 1821 | 3249 / 10059 | 1,00 |
| Anh → Việt, HoaiMy + (d) | 48 | 42 | 6038 / 8021 | 8012 / 10365 | 2,47, không đạt |
| **Anh → Việt, Linh** | 48 | – | 458 / 520 | **2258 / 2735** | **0,69** |

**Sáu cặp** (10/12/2026). In đậm là cấu hình mặc định của cặp:

| Cặp | Giọng Edge, câu Edge chưa đọc (`pair_latency_six_edge_new_m6`): P50 / P95 (ms), tỉ lệ | Giọng macOS (`pair_latency_six_macos_m6`): P50 / P95 (ms), tỉ lệ |
|---|---|---|
| Việt → Anh (Aria ở cả hai cột) | **3150 / 15043, 1,00** | 2857 / 9745, 1,00 |
| Anh → Việt (Linh ở cả hai cột) | **2396 / 4073, 0,76** | 2406 / 3485, 0,84 |
| Việt → Pháp | 3935 / 16336, 1,25 (không đạt) | **2976 / 9579, 1,04** |
| Việt → Trung | **3381 / 15016, 1,07** | 2850 / 8640, 1,00 |
| Việt → Nhật | **3394 / 14007, 1,08** | 3141 / 9310, 1,10 |
| Việt → Hàn | **3457 / 14702, 1,10** | 2974 / 9985, 1,04 |
| Số đoạn mỗi cặp (nguồn tiếng Việt / Anh → Việt) | 82 / 49 | 103 / 48 |

- **Thời gian từng khâu, P50, cột Edge (ms):**

  | Cặp | `segment_ms` | `asr_ms` | `restore_ms` | `mt_ms` | `tts_ms` |
  |---|---|---|---|---|---|
  | Việt → Anh | 721 | 1085 | 18 | 46 | 1204 |
  | Anh → Việt (Linh) | 669 | 1046 | – | 98 | 515 |
  | Việt → Pháp (Yvette) | 676 | 1092 | 18 | 308 | 1596 |
  | Việt → Trung | 672 | 1088 | 18 | 199 | 1295 |
  | Việt → Nhật | 673 | 1104 | 18 | 229 | 1339 |
  | Việt → Hàn | 677 | 1097 | 18 | 220 | 1376 |

  Với cấu hình mặc định Thomas, Việt → Pháp có `mt_ms` 320 và `tts_ms` 661 (cột macOS).
- **Không mất đoạn nào:** 0/1358 đoạn của bốn cặp mới (ba lần đo ngày 10/12, kể cả `pair_latency_six_m6`, xem mục 8, điểm 16), 0 dấu giữ chỗ lọt ra, 0 lần phải dùng Google.
- **P95 cao (9–16 s) ở mọi cặp nguồn tiếng Việt**, kể cả Việt → Anh: vài đoạn PhoWhisper phải giải mã lại nhiều lần (mục 5), cùng các đoạn đó ở mọi cặp. Không phải do dịch hay giọng đọc.
- **Đổi cặp khi đang chạy:** lần đầu 0,4–0,8 s, riêng sang Anh → Việt 1,3–5,7 s vì phải nạp model nhận dạng khác; từ lần thứ hai ≤ 0,44 s.
- **RAM (đỉnh RSS):** 1,1 GB khi chỉ có Việt → Anh; 2,1 GB với hai cặp; **2,5–2,8 GB** khi đã dùng cả sáu cặp.
- Đây là bench với giọng đọc FLEURS, không phải giọng nói thật. Số đo trong app thật ở mục 4.2 (Việt → Anh) và 4.9 (các cặp mới).

### 4.9 App thật với các cặp mới

**Nguồn:** log `--latency-log` của app thật, M6, một người nói, micro thật. Các log này ở `~/gr2_manual/`, ngoài repo:
- 11/12/2026: `latency_vix_20261211_1106.csv`, `latency_vix2_20261211_1112.csv`, `latency_six_20261211_1115.csv` (31 đoạn, 17 phiên; mỗi lần đổi cặp là một phiên mới);
- Anh → Việt còn có: `enviet_20261206_2133.csv`, `enviet2_20261206_2142.csv`, `enviet2_20261206_2144.csv` (06/12), `latency_en_vi_20261209_2325.csv` (09/12).

Log không ghi có gọi qua Meet hay không. P50 / P95, ms:

| Cặp | Đoạn (phiên) | ASR | Dịch | TTS | Độ trễ xử lý | e2e |
|---|---|---|---|---|---|---|
| Anh → Việt (Linh) | 30 (6) | 902 / 1906 | 41 / 94 | 450 / 699 | **2081** / 3024 | 2131 / 3438 |
| Việt → Pháp (Thomas) | 5 (4) | 1099 / 1367 | 317 / 716 | 1507 / 1615 | **3683** / 4242 | 3694 / 4248 |
| Việt → Trung (Xiaoxiao) | 11 (5) | 1066 / 1291 | 176 / 220 | 1457 / 2075 | **3334** / 3943 | 3342 / 3953 |
| Việt → Nhật (Nanami) | 4 (3) | 1042 / 1259 | 209 / 314 | 1260 / 1834 | **3083** / 4025 | 3092 / 4035 |
| Việt → Hàn (SunHi) | 6 (3) | 1065 / 5066 | 202 / 329 | 1173 / 1377 | **3421** / 7097 | 3428 / 7550 |

- Cả 67 đoạn trong bảy log trên (gồm 9 đoạn Việt → Anh và 2 đoạn Anh → Việt đọc bằng giọng cloud) đều được phát, không mất đoạn nào.
- **n rất nhỏ**, nhất là Pháp và Nhật. Chỉ dùng để cho thấy app thật cùng cỡ với bench (mục 4.8), không dùng để so các cặp với nhau.
- Việt → Pháp chậm hơn bench (2976 ms), vì 3/5 đoạn có `tts_ms` 1507–1635 ms, đều là câu đầu của một phiên; hai đoạn còn lại 619 và 632 ms.
- P95 của Việt → Hàn là do một đoạn mất 6274 ms nhận dạng.
- **Mất mạng thật:** 6 đoạn ở hai lần chạy có lỗi DNS ngay lập tức (2–3 ms), tức là máy không có mạng. Cả 6 đoạn được giọng macOS đọc, không phải chờ giới hạn 5,5 s:
  - 06/12: 2 câu Việt → Anh bằng Samantha (`tts_ms` 842 và 682 ms), 1 câu Anh → Việt đang chọn giọng cloud, bằng Linh (462 ms);
  - 11/12: 3 câu Việt → Trung bằng Tingting (1457, 642 và 977 ms; e2e 2,7–3,1 s).
- **Edge treo thật (06/12, trước khi có giới hạn 5,5 s):** 1 câu Anh → Việt với HoaiMy mất 7300 ms rồi Linh đọc; 1 câu Việt → Anh mất 6203 ms rồi Aria đọc được ở yêu cầu thứ hai.

## 5. Chống kẹt nhận dạng

**Vấn đề:** Whisper có lúc giải mã lại tới 6 lần (temperature 0 → 1,0). Mỗi lần bị loại lại chạy tới giới hạn token, nên một đoạn có thể mất 20–36 s.
- Bench cấu hình gốc (A): đoạn giọng thật lâu nhất mất 35875 ms (FLEURS sạch), đoạn chỉ có nhiễu 21675 ms (`results/stall_*.csv`, `results/antistall_*.csv`, 14/11).
- Trong một phiên Meet ngày 12/11/2026, khoảng 13:50 (M1, `phowhisper-small`, Silero, lọc bật, `vibert-capu`, Argos; 9 đoạn, đều được phát), một đoạn mất **20031 ms** nhận dạng. Các câu sau phải chờ: e2e lâu nhất 21973 ms, P95 19761 ms.
  - Nguồn: `plan-speaker-indicator.md`, mục "Evidence for the 20 s stall". Số do người dùng chép lại từ log.
  - **Log gốc không còn:** file bị ghi đè khi dọn log (mục 8, điểm 10).

**Cấu hình và quy tắc đo:**
- 11 ô (VIVOS × DEMAND sạch / 20 / 10 / 5 / 0 dB, VIVOS × MUSAN sạch / 20 / 10 / 5 / 0 dB, FLEURS sạch). M1, `phowhisper-small`, Silero + lọc, seed 0, decoder có seed, n = 100 câu mỗi ô.
- C3 và C4 chỉ đo 5 ô quyết định: VIVOS sạch, DEMAND 5 / 0 dB, MUSAN 5 dB, FLEURS sạch.
- (A) là mặc định khi đó: WER VIVOS sạch 5,73%, FLEURS sạch 15,49%.
- **Quy tắc bật mặc định:** mọi ô ΔWER ≤ +0,1; trung bình ≤ 0; VIVOS sạch và FLEURS sạch ≤ 0 (`plan-asr-anti-stall.md`).

| Cấu hình | Cách làm | ΔWER trung bình | Ô tệ nhất | ASR lâu nhất, giọng thật | Nguồn |
|---|---|---|---|---|---|
| (A) gốc | không giới hạn | – | – | 35875 ms | `results/antistall_*.csv` |
| (B) | trần 15 token/s + 32 cho mọi lượt + bỏ đuôi rác | +0,517 (11 ô) | DEMAND 0 dB +1,94; VIVOS sạch +1,12 | 2874 ms | `results/antistall_*.csv` (14/11) |
| (C) | trần chỉ cho các lượt giải mã lại | +0,261 (11 ô) | VIVOS sạch +1,12 | 8503 ms | như trên |
| (C+) | (C) + trần rộng cho lượt T=0 (≥ 100 token) | +0,168 (11 ô) | DEMAND 5 dB +1,64; 0 dB +1,43 | 2876 ms | như trên |
| (C2) | (C+) + ngân sách 4 s mỗi đoạn | +0,168 (11 ô) | như (C+); ngân sách không bao giờ kích hoạt | 2869 ms | như trên |
| (C3a) | (C+) + giải mã lại khi lượt T=0 bị cắt | +0,514 (5 ô) | VIVOS sạch +1,12 | 4769 ms | `results/antistall_step1_c3_c4.csv` (15/11) |
| (C3b) | (C3a) + giải mã lại khi lượt T=0 bị lặp | +0,316 (5 ô) | VIVOS sạch +1,12; DEMAND 0 dB +0,81 | 4732 ms | như trên |
| (C4a) | trần 20 token thực/s + 32 cho mọi lượt, không chấp nhận lượt bị cắt, ngân sách 4 s | +0,81 (5 ô) | DEMAND 0 dB +2,96 (mất trọn vài câu) | 9586 ms | như trên |
| (C4b) | (C4a) + quy tắc chống lặp ở T=0 | +0,48 (5 ô) | DEMAND 0 dB +2,25 | 8307 ms | như trên |

- **Kết luận: không cấu hình nào đạt quy tắc.** Mặc định giữ (A), tức chống kẹt tắt.
  - Trung bình của B, C, C+, C2 tính trên 11 ô; của C3, C4 tính trên 5 ô, nên không so trực tiếp được với nhau.
- **Phát hiện phụ:** CTranslate2 chỉ sinh `max_length // 2` token, nên các trần token trước C4 thực tế chỉ dùng khoảng một nửa số token định đặt.
- **Pre-roll 600 ms** (từ 16/11) đã giảm ASR P95 trong nhiễu từ 5–7,5 s xuống 1,4–2,4 s (mục 2.3), vì câu bị cắt mất đầu dễ làm Whisper rơi vào vòng lặp.
- **Ô trên giao diện** "Chống kẹt nhận dạng (thử nghiệm)" (`plan-gui-anti-stall.md`, quyết định 17/11/2026):
  - mặc định tắt; khi tích thì dùng preset `c4b`;
  - có hiệu lực từ lần Bắt đầu sau;
  - CLI có `--asr-anti-stall {off,c4a,c4b}`;
  - latency log ghi cột `asr_anti_stall`.
  - Mọi log thật từ 18/11 ghi `off`.

## 6. Các quyết định, hạn chế và hướng mở rộng

### 6.1 Quyết định

| Quyết định | Ngày | Lý do (số) | Nguồn |
|---|---|---|---|
| **Không gom đoạn trước khi dịch** | 17/11/2026 | Gom đoạn phải chờ câu sau nên tăng độ trễ. Giảng viên đã duyệt độ trễ hiện tại, và chất lượng dịch khi dùng thật đạt yêu cầu. Cái giá đã biết: cắt đoạn làm Argos mất khoảng 3 BLEU (18,8 cả bản ghi → 15,8 webrtc / 15,15 Silero, mục 3.2). Ghi là hướng mở rộng. | `plan-gui-anti-stall.md`, README §8 mục 4 |
| **Chống kẹt tắt mặc định**, là ô thử nghiệm trên giao diện (`c4b`) | 17/11/2026 | 8 cấu hình, không cấu hình nào đạt quy tắc WER (mục 5); pre-roll 600 ms đã giảm P95 trong nhiễu | `plan-asr-anti-stall.md`, `plan-gui-anti-stall.md` |
| **Giữ `phowhisper-small`** | 04/12/2026 | Trên M6, medium chậm gấp 3 lần (ASR P50 3,02 s so với 1,03 s) mà chữ giống small ở 6/8 câu (mục 2.5). Trên bench, medium tốt hơn 3,8 điểm WER FLEURS nhưng tốn thêm khoảng 2 s mỗi câu. | README §4, §6.4 |
| **Giữ 4 luồng CPU** | 04/12/2026 | 6–8 luồng chỉ nhanh hơn 12–13% (< 15%), khoảng 0,13 s mỗi câu (≈ 4% e2e). Không thêm chế độ tự chọn số luồng; có cờ `--asr-threads` để thử. | `results/asr_threads_m6.csv`, README §6.4 |
| Silero + bộ lọc câu ma | 10/11/2026 | Câu ma 96–141 → 0–26 mỗi 100 clip nhiễu; WER VIVOS sạch 6,85 → 5,62 | `plan-guard-defaults.md`, `results/guard2_*.csv` |
| Argos + `vibert-capu` (`--restore auto`), NLLB chỉ khi chọn | 09/11/2026 | Argos + khôi phục đạt ≤ 500 ms mỗi đoạn; NLLB tốt hơn nhưng không đạt (552 / 1160 ms) và giấy phép CC-BY-NC | `plan-mt-multilingual-models.md` |
| Pre-roll 600 ms | 16/11/2026 | Mục 2.3 | `plan-first-word-preroll.md` |
| Không "mở sẵn kết nối" TTS | 04/12/2026 | Lần gọi đầu không chậm nhất quán (3/5 phiên bình thường); edge-tts mở kết nối mới mỗi lần gọi | `results/tts_edge_m6.csv` |
| **Nhận dạng tiếng Anh bằng `small.en`** | 06/12/2026 | WER 6,43%, P50 1079 ms; `large-v3-turbo` tốt hơn 1 điểm nhưng chậm gấp 4,4 lần (mục 2.7) | `plan-pair-en-vi.md` §9, §12 |
| **Anh → Việt: Argos và giọng Linh** | 06/12/2026 | HoaiMy mất 81,8% câu mới; Linh mất 0, 0,49 s mỗi câu; độ trễ 0,69 lần Việt → Anh (mục 4.5, 4.8) | `plan-pair-en-vi.md` §12 |
| **Giọng macOS dự phòng cho mọi giọng Edge** (cách (d)) | 06/12/2026 | 0 câu mất; không làm chậm khi Edge bình thường (Aria P50 1429 so với 1400 ms) | `plan-pair-en-vi.md` §5.1, §12 |
| **Kiểm tra tên riêng hai lượt (`verify`)** cho nguồn tiếng Anh | 09/12/2026 | Tên tìm được 5 → 13 trên 18 (sạch), 0 tên sai, FLEURS không đổi (mục 2.8). Gợi ý thẳng bị loại vì chèn tên vào câu thường | `plan-en-asr-hotwords.md` §16 |
| **Bộ dịch theo cặp:** NLLB cho Pháp, M2M100 cho Trung, Nhật, Hàn | 10/12/2026 | chrF cao nhất hoặc ngang cao nhất (mục 3.7); Trung chọn M2M100 vì Argos tự thêm chữ | `plan-pairs-vi-x.md` §12, §14 |
| **Việt → Pháp đọc bằng Thomas (macOS)** | 10/12/2026 | Với Yvette (Edge), độ trễ là 1,25 lần Việt → Anh, quá giới hạn 1,2; với Thomas là 1,04 | `plan-pairs-vi-x.md` §14.5, §14.6 |
| **Giới hạn 5,5 s cho cả câu** khi Edge không trả âm thanh | 11/12/2026 | 0/750 câu bị cắt nhầm; chờ lâu nhất khi Edge treo giảm từ 8–11 s xuống khoảng 6 s (mục 4.6) | `plan-pairs-vi-x.md` §15 |

### 6.2 Hạn chế đã biết

**Nhận dạng:**
- **Tiếng người nói ở nền vẫn bị dịch:** 22–26/100 clip DEMAND chỉ có nhiễu vẫn ra chữ với nguồn tiếng Việt (mục 2.2), 15–16/100 với nguồn tiếng Anh (mục 2.7). Chưa có cách chỉ nghe người dùng.
- **ASR còn sai** dấu thanh và tên riêng: WER FLEURS tiếng Việt 16,7%. Nghe sai thì mọi cặp dịch sai theo.
- **Kẹt nhận dạng vẫn còn:** vài đoạn mất 8–12 s, làm P95 độ trễ xử lý lên 9–16 s ở mọi cặp nguồn tiếng Việt (mục 4.8). Chống kẹt chưa có cách đạt tiêu chí WER; khi bật, có thể mất câu trong nhiễu rất nặng (mục 5).
- **Tên riêng trong câu tiếng Anh của người Việt:** `verify` chỉ sửa được khi lượt 1 đã viết gần giống; trong lần thử thật tìm được 5/11 (mục 2.8). Câu chạy lượt 2 chậm thêm khoảng 1 s.

**Dịch:**
- **Cắt đoạn làm mất điểm dịch:** khoảng 3 BLEU (mục 3.2). Đã chọn không gom đoạn.
- **Argos sai** thì, tên riêng, số và đơn vị (mục 3.5). Bảng thuật ngữ chỉ sửa được tên đã có trong bảng.
- **Số đọc thành lời** bị dịch sai ở cả bốn cặp Pháp, Trung, Nhật, Hàn (mục 3.7).
- **Ngữ pháp quanh tên riêng** sai: tiểu từ tiếng Hàn 19/26 câu, mạo từ tiếng Pháp khoảng 24/41 câu (mục 3.8). Bản dịch tiếng Trung lẫn chữ phồn thể ở 5/100 câu.
- **Bốn cặp Việt → Pháp, Trung, Nhật, Hàn chưa được người bản ngữ đánh giá**, và chỉ có một chiều. Các bộ lọc nhận dạng tách từ theo dấu cách, nên chưa dùng được cho nguồn tiếng Trung, Nhật, Hàn.
- **NLLB có giấy phép phi thương mại** (CC-BY-NC-4.0), mà đang là mặc định của Việt → Pháp. Dùng thương mại thì phải đổi sang M2M100.

**Giọng đọc và mạng:**
- **Edge TTS và Google là dịch vụ không chính thức, cần internet.** Edge có lúc không trả âm thanh hoặc chậm vì DNS (mục 4.4, 4.5). Nay giọng macOS đọc thay, nên câu không mất, nhưng người nghe thấy đổi giọng giữa chừng. Mất mạng hẳn thì không chậm thêm (mục 4.9); dịch vụ treo thì câu đó chậm tới khoảng 6 s (mục 4.6). Google từng chặn (HTTP 429).
- **Giọng dự phòng phụ thuộc giọng đã cài trên máy Mac.** Thiếu giọng thì cặp đó đọc bằng Edge, không có dự phòng.
- **Nghi có vòng lặp âm thanh khi dùng loa ngoài:** micro thu lại tiếng phát ra. Cần đeo tai nghe; chưa kiểm chứng lại.
- **Chỉ chạy trên macOS** (BlackHole, `say`).

**Giới hạn của phép đo:**
- log thật của Việt → Anh ít: 107 đoạn trên M1, 39 đoạn trên M6 (04/12), một người nói, câu tự đọc;
- log thật của các cặp mới còn ít hơn: 30 đoạn Anh → Việt, và **26 đoạn cho cả bốn cặp Pháp, Trung, Nhật, Hàn** (mục 4.9). Số chính của chúng là bench;
- việc rút thiết bị khi đang chạy mới được kiểm bằng test tự động; chưa có kết quả thử thật nào được ghi lại;
- bộ tên riêng tiếng Anh chỉ có một người nói;
- phần lớn bench chỉ một seed;
- mỗi ô chỉ một bộ nhiễu;
- bench chạy với giọng đọc (VIVOS, FLEURS), không phải hội thoại.

### 6.3 Hướng phát triển

**Đã làm từ lần tổng hợp trước:** đa ngôn ngữ. `plan-multilingual-readiness.md` (19/11) nêu sáu cặp ứng viên; năm cặp đã xong: Anh → Việt (06/12), Việt → Pháp, Trung, Nhật, Hàn (11/12). Cặp Trung → Việt chưa làm. TTS offline cũng đã có, bằng giọng macOS.

**Chưa làm, theo thứ tự đề xuất:**
1. **Đổi số đọc thành lời sang chữ số trước khi dịch** ("một ngàn, chín trăm, bốn mươi" → "1940"). Lỗi này gặp ở cả bốn cặp mới, và sửa một chỗ thì cả bốn cùng được lợi (`plan-pairs-vi-x.md` §16).
2. **Chống kẹt nhận dạng mà không làm đổi chữ.** Đây là nguyên nhân chính của P95 9–16 s.
3. **Người bản ngữ đánh giá** 10 câu mẫu mỗi cặp (`results/mt_vi_x_samples_10.md`), và đo thêm trong cuộc gọi thật cho năm cặp mới, hiện mới có 56 đoạn (mục 4.9; kịch bản (i)–(r) trong `docs/manual_test.md`).
4. **Chiều ngược lại** (nguồn tiếng Pháp, Trung, Nhật, Hàn) và thêm ngôn ngữ đích. Nguồn tiếng Trung, Nhật, Hàn cần viết lại các bộ lọc đang tách từ theo dấu cách.
5. **Chỉ nghe người dùng:** bỏ tiếng người nói ở nền.
6. **Lọc nhiễu bằng GTCRN** (model nhỏ, chạy streaming): chưa làm, mới có plan (`plan-noise-suppression-phase2-gtcrn.md`). Hiện chỉ có logMMSE, tắt mặc định. Giấy phép của file trọng số GTCRN cần làm rõ trước.
7. **Gom đoạn ngắn** hoặc dịch khi đã đủ câu, để lấy lại khoảng 3 BLEU, đổi lại độ trễ cao hơn.
8. **Giảm độ trễ:** phát TTS dần theo từng phần; chỉnh thời gian chờ im lặng hoặc beam.
9. **Giữ câu tiếng Anh của người Việt mà bộ lọc đang bỏ hết chữ** (2/68 bản ghi), mà không làm tăng câu ma.
10. **Chọn chạy tại máy hay trên cloud/GPU** cho từng khâu (Edge–Cloud); hỗ trợ Windows (VB-CABLE, cần giọng dự phòng khác `say`).

## 7. Danh sách hình và bảng cho báo cáo

- Mọi lệnh chạy từ thư mục repo.
- Bench cần dữ liệu ở `~/data/` (VIVOS, FLEURS, DEMAND, MUSAN) và chạy lại sẽ mất nhiều giờ. Số trong tài liệu này lấy từ file đã có.
- Repo chưa có script vẽ hình. Mỗi hình dưới đây ghi các cột CSV cần vẽ.

| # | Hình / bảng | Dữ liệu | Lệnh tạo lại |
|---|---|---|---|
| B1 | Cấu hình máy và phần mềm (mục 1.1, 1.2) | `may_cu_M1.txt`, `uv.lock` | `sw_vers; sysctl hw.model hw.memsize hw.ncpu hw.perflevel0.physicalcpu hw.perflevel1.physicalcpu`; `uv tree --depth 1` |
| B2, H1 | WER / CER theo model × nhiễu (mục 2.1); hình: WER theo SNR, mỗi model một đường, cột `model`, `snr_db`, `wer`, lọc `prompt=off` | `results/asr_vivos_demand.csv`, `asr_vivos_musan.csv`, `asr_fleurs_demand.csv` | `uv run --group eval python eval/asr_bench.py --corpus vivos --vivos-dir ~/data/vivos --noise-dir ~/data/demand_ch01 --out results/asr_vivos_demand.csv` (tương tự `--noise-dir ~/data/musan/noise` và `--corpus fleurs --fleurs-dir ~/data/fleurs_vi`) |
| B3, H2 | Câu ma theo VAD × bộ lọc (mục 2.2); hình: cột `ghost_texts` theo `snr_db`, 4 nhóm `vad`/`filter` | `results/guard2_vivos_demand.csv`, `guard2_vivos_musan.csv` | `asr_bench.py` như B2, thêm `--models phowhisper-small --vads webrtc,silero --filters off,on --out results/guard2_vivos_demand.csv` |
| B4 | Pre-roll 300 / 600 (mục 2.3) | `results/preroll_*.csv` | `caffeinate -i uv run --group eval python eval/preroll_bench.py --corpus vivos --vivos-dir ~/data/vivos --noise-dir ~/data/demand_ch01 --snrs clean,10,5 --out results/preroll_vivos_demand.csv --samples results/preroll_vivos_demand_samples.tsv` (tương tự MUSAN, FLEURS) |
| B5 | Số luồng ASR trên M6 (mục 2.4) | `results/asr_threads_m6.csv` | `uv run --group eval python eval/asr_bench.py --corpus vivos --vivos-dir ~/data/vivos --limit 50 --models phowhisper-small --vads silero --filters on --asr-threads N` với N = 0, 4, 6, 8, hai vòng |
| B6 | small và medium trên giọng thật, M6 (mục 2.5) | log ngoài repo | `uv run python eval/latency_report.py ~/gr2_manual/m6_small_20261204_2125.csv --markdown`, rồi như vậy với `m6_medium_20261204_2127.csv` |
| B7, H3 | BLEU / chrF theo bộ dịch (mục 3.1); hình: cột nhóm theo đầu vào | `results/mt_vi_en_models_reviewed.csv`, `results/mt_vi_en_models.csv` | `uv run --group eval python eval/mt_bench.py --src vi --tgt en --fleurs-src-dir ~/data/fleurs_vi --fleurs-tgt-tsv ~/data/fleurs_en/test.tsv --custom-tsv eval/data/mt_custom_vi_en.tsv --asr-cache results/mt_asr_cache_vi.tsv --backends argos,nllb-600m,m2m100-418m --out results/mt_vi_en_models.csv` |
| B8, H4 | Oracle: BLEU theo mức thông tin (mục 3.2); hình: bậc thang `norm` → `full` | `results/mt_vi_en_oracle.csv` | `uv run --group eval python eval/mt_oracle_ablation.py --fleurs-src-dir ~/data/fleurs_vi --fleurs-tgt-tsv ~/data/fleurs_en/test.tsv --backends argos,nllb-600m --out results/mt_vi_en_oracle.csv` |
| B9 | Khôi phục `off` / `sent` / `vibert-capu` (mục 3.2) | `results/mt_vi_en_restore.csv`, `results/mt_vi_en_seg_silero.csv` | `mt_bench.py` như B7, thêm `--conditions text,text_norm,asr,asr_seg --restore off,sent,vibert-capu` |
| B10 | Bảng thuật ngữ trước / sau (mục 3.3) | `results/mt_glossary_vi_en_reviewed.csv` | `uv run --group eval python eval/glossary_bench.py --fleurs-src-dir ~/data/fleurs_vi --fleurs-tgt-tsv ~/data/fleurs_en/test.tsv --limit 100 --out results/mt_glossary_vi_en.csv --samples results/mt_glossary_vi_en_samples.tsv` |
| B11 | Lỗi điển hình của Argos (mục 3.5) | `results/mt_vi_en_models_reviewed_samples.tsv` | (đọc file mẫu) |
| B12, H5 | Độ trễ theo khâu, theo máy và chế độ (mục 4.2); hình: cột chồng P50 các khâu, mỗi nhóm một cột, thêm vạch e2e P95 | log ngoài repo | mỗi nhóm một lệnh, ví dụ M1 qua Meet: `uv run python eval/latency_report.py ~/gr2_manual/latency_meet.csv ~/gr2_manual/cu/demo_meet.csv ~/gr2_manual/latency_meet_20261114_1426.csv ~/gr2_manual/latency_compact_20261114_15{18,25,31}.csv ~/gr2_manual/demo_meet_20261118_1431.csv --markdown`; danh sách file mỗi nhóm ở mục 4.2 |
| B13 | Bench Edge TTS (mục 4.4) | `results/tts_edge_m6.csv` | tóm tắt: `uv run python eval/tts_bench.py --summary results/tts_edge_m6.csv`; đo lại: `uv run python eval/tts_bench.py --sessions 5 --calls 6 --gap-s 5 --session-gap-s 75 --out results/tts_edge_m6.csv` |
| B14 | 8 cấu hình chống kẹt (mục 5) | `results/antistall_*.csv`, `results/antistall_step1_c3_c4.csv` | `asr_bench.py` với `--asr-anti-stall`, các cờ trần token / ngân sách ghi trong `plan-asr-anti-stall.md` |
| B15 | Cấu hình sáu cặp (mục 1.3) | `src/audio_translator/languages.py` | `uv run audio-translator --cli --list-pairs` |
| B16, H7 | WER tiếng Anh theo model (mục 2.7); hình: như H1, cột `model`, `snr_db`, `wer` | `results/asr_fleurs_en_demand.csv` | `uv run --group eval python eval/asr_bench.py --corpus fleurs --fleurs-dir ~/data/fleurs_en --language en --models small,small.en,large-v3-turbo --vads silero --filters on --noise-dir ~/data/demand_ch01 --snrs clean,10,5 --out results/asr_fleurs_en_demand.csv` |
| B17, H8 | Tên riêng: tắt / `verify` / `verify_all` (mục 2.8); hình: cột nhóm số tên tìm được, sạch và 10 dB | `results/asr_names_en_verify.csv` | cần bản ghi ngoài repo: `uv run --group eval python eval/names_bench.py --clips-dir ~/gr2_manual/names_en_verify --noise-dir ~/data/demand_ch01 --snrs clean,10 --hint-modes off,verify,verify_all --out results/asr_names_en_verify.csv` |
| B18 | Dịch Anh → Việt (mục 3.6) | `results/mt_en_vi.csv` | `mt_bench.py` với `--src en --tgt vi --fleurs-src-dir ~/data/fleurs_en --fleurs-tgt-tsv ~/data/fleurs_vi/test.tsv --asr-models small.en --limit 100 --out results/mt_en_vi.csv` |
| B19, H9 | Dịch Việt → Pháp, Trung, Nhật, Hàn (mục 3.7); hình: mỗi cặp một ô riêng, chrF theo bộ dịch, có khoảng tin cậy | `results/mt_vi_{fr,zh,ja,ko}.csv`, `results/mt_vi_x_compare.csv` | lệnh đầy đủ ở đầu file `eval/mt_bench.py`; so sánh: `uv run --group eval python eval/mt_compare.py results/mt_vi_*_samples.tsv --out results/mt_vi_x_compare.csv` |
| B20 | Thuật ngữ năm cặp mới (mục 3.8) | `results/mt_glossary_en_vi.csv`, `results/mt_glossary_vi_{fr,zh,ja,ko}.csv` | `glossary_bench.py` như B10, thêm `--src en --tgt vi` (hoặc `--tgt fr`, …) |
| B21, H10 | Năm cách gọi giọng đọc (mục 4.5); hình: số câu mất trên 55, hai giọng × năm cách | `results/tts_policies_m6.csv`, `results/tts_engine_macos_m6.csv` | `uv run python eval/tts_retry_bench.py --offset 30 --sentences 55 --vivos-prompts ~/data/vivos/train/prompts.txt --vivos-offset 6000 --out results/tts_policies_m6.csv` |
| B22 | Giọng Edge và macOS của bốn cặp (mục 4.5, 4.7) | `results/tts_edge_pairs_m6.csv`, `results/tts_macos_pairs_m6.csv`, `results/tts_macos_m6.csv` | `uv run --group eval python eval/tts_pairs_bench.py edge --texts results/tts_pairs_texts.tsv --out results/tts_edge_pairs_m6.csv` (tương tự `macos`) |
| B23, H11 | Âm thanh đầu tiên của Edge (mục 4.6); hình: đường phân phối tích lũy mỗi giọng, vạch đứng ở 5,5 s | `results/tts_first_audio_m6.csv`, cột `requests` | `eval/tts_pairs_bench.py first-audio`, rồi `… limit` (mô tả ở đầu file) |
| B24 | Thời gian chờ khi Edge treo (mục 4.6) | `results/tts_hang_m6.csv` | `uv run --group eval python eval/tts_hang_bench.py --limit 5.5 --out results/tts_hang_m6.csv` |
| B25, H12 | Độ trễ sáu cặp (mục 4.8); hình: cột chồng P50 từng khâu, mỗi cặp một cột | `results/pair_latency_six_edge_new_m6/summary.json`, `results/pair_latency_six_macos_m6/summary.json` | `caffeinate -i uv run --group eval python eval/pair_latency_bench.py --rounds 4 --clips 10 --pairs vi-en,en-vi,vi-fr,vi-zh,vi-ja,vi-ko --out-dir results/pair_latency_six_m6`; bản câu mới thêm `--offset 220` |
| B26 | Các phép đo trên M6 (mục 1.5) | – | – |
| B27 | App thật với các cặp mới (mục 4.9) | log ngoài repo | `uv run python eval/latency_report.py <các log ở mục 4.9> --markdown`; script gộp mọi cặp trong file, nên muốn tách theo cặp thì lọc cột `pair` trước |
| H6 | Sơ đồ pipeline và kiến trúc 8 module | README §1, §2 | – |

## 8. Mâu thuẫn và điểm cần lưu ý giữa các file

1. **README nói máy 8 GB "chưa đo" độ trễ app thật** (§6.1: "Trên máy 8 GB chưa đo"; §8 mục 2; §9 "[ ] Chạy đo thật theo docs/manual_test.md").
   - Thực tế có 21 file log M1 từ 11/11 đến 19/11. 16 file có cấu hình gần mặc định (107 đoạn) được tính ở mục 4.2.
   - **Đã sửa** trong README và README.en: bảng độ trễ thật theo máy và chế độ chạy, gồm số M1 (16 log, 107 đoạn), số gộp M6 (4 log, 31 đoạn), và tách độ trễ xử lý với độ trễ khi nói liên tục.
2. **Cùng cấu hình danh nghĩa, ba file cho WER khác nhau** (PhoWhisper-small, webrtc, không lọc, không câu mồi, n = 100):
   - VIVOS + DEMAND 0 dB: 10,43 (`asr_vivos_demand.csv`, 01/11), 11,25 (`guard_vivos_demand.csv`, 09/11), 13,09 (`guard2_vivos_demand.csv`, 10/11).
   - VIVOS + MUSAN 20 dB: 8,59 / 9,41 / 10,43.
   - Ô sạch thì trùng nhau (6,85).
   - Nguyên nhân chính: decoder không seed ở hai file đầu, nên lượt giải mã lại trong nhiễu cho chữ khác nhau.
   - Tương tự với Whisper `small`, không lọc, giữa `denoise_*_small.csv` (31/10) và `asr_vivos_*.csv` (01/11): VIVOS sạch 21,88 so với 22,19; DEMAND 0 dB 31,80 so với 30,78; MUSAN 10 / 5 dB 23,21 / 24,44 so với 22,19 / 26,58.
   - Cũng vì vậy, `guard_vivos_*.csv` (09/11) cho thấy PhoWhisper với Silero + lọc tệ hơn webrtc +2,2 điểm (DEMAND 5 dB) và +4,1 điểm (MUSAN 0 dB). Đo lại bằng `guard2_vivos_*.csv` (10/11, có seed và thêm bước gộp chữ lặp) thì chỉ còn +1,2 và 0. README §4 ghi cả hai lần đo, có chú thích.
   - → Trong báo cáo, số các ô có nhiễu chỉ nên so trong cùng một file.
3. **Hai lần đo mặc định "Silero + lọc" lệch nhau** dù đều có seed:
   - VIVOS sạch 5,62 (`guard2`, 10/11) so với 5,73 (hàng (A) của `antistall_*`, 14/11);
   - DEMAND 20 / 5 dB 6,75 / 8,59 so với 6,85 / 8,69;
   - DEMAND 0 dB 12,07 so với 11,66 (11,76 trước khi bỏ "unk").
   - Các ô MUSAN trùng nhau.
   - Lệch khoảng 1 từ mỗi ô, chưa giải thích được. Code thay đổi giữa hai ngày (đèn báo, token rác) có thể là nguyên nhân, nhưng chưa kiểm chứng.
   - Số WER 5,46% trên M6 (mục 2.4) đo trên 50 câu, không so được với hai số này.
4. **Ba con số WER FLEURS của PhoWhisper-small** (16,7 / 13,0 / 15,9%) là ba cách đo khác nhau (mục 2.6).
   - README §8 mục 5 dùng 16,7%; `plan-multilingual-readiness.md` cũng dùng 16,7%.
   - Khi đặt cạnh BLEU, phải dùng 13,0% (cả bản ghi) hoặc 15,9% (cắt đoạn).
5. **Hai con số độ trễ NLLB:**
   - 1108 / 1560 ms: máy rảnh, 50 câu FLEURS nguyên câu, beam 4. README §6.2. Số này **không có file trong `results/`**, chỉ ghi trong `plan-mt-multilingual-models.md`; số của Argos (226 / 412) và M2M100 (863 / 1285) cũng vậy.
   - 552 / 1160 ms: mỗi đoạn như app, có `vibert-capu`. `results/mt_vi_en_restore.csv`; `plan-multilingual-readiness.md` dùng số này.
   - Cả hai đều đúng, nhưng phải ghi rõ cách đo.
6. **Câu tự viết trước và sau khi duyệt tham chiếu (16/11):**
   - `results/mt_vi_en_models.csv`: NLLB 52,00 / 68,89, M2M100 44,85 / 63,83, Argos 42,49 / 59,25.
   - `results/mt_vi_en_models_reviewed.csv`: 51,19 / 68,55, 44,59 / 63,67, 42,49 / 59,27.
   - Báo cáo dùng số đã duyệt.
7. **Độ trễ dịch trong các CSV MT** thay đổi theo tải máy lúc chạy: Argos `text` 308 / 368 / 194 / 187 ms TB ở các lần chạy khác nhau. Chỉ số đo khi máy rảnh (mục 3.4) mới dùng làm độ trễ.
8. **Bất thường M2M100** (`mt_vi_en_models.csv`): với chữ PhoWhisper, BLEU thấp hơn với chữ `small` (11,85 so với 12,86), trong khi chrF lại cao hơn (44,84 so với 41,61). Chưa giải thích được.
9. **Log `latency_cap_20261114_1403.csv` ghi `asr_decode=cap15+16`**, trong khi bench đã đo trần `cap15+32`.
   - Đây không phải chạy nhầm cờ. Log được ghi lúc 14:03–14:05 ngày 14/11, trước khi sửa lỗi ở commit `6b8fbe4` (14:07 cùng ngày). Trước bản sửa, phần cố định của trần token trong app mặc định là 16 thay vì 32, nên `--asr-max-tokens-per-s 15` thực tế chạy `cap15+16`.
   - Chính log này đã giúp phát hiện lỗi đó.
   - Log không đưa vào mục 4, vì là lượt chạy thử trần token, không phải cấu hình mặc định.
10. **Log bị mất hoặc trống:**
    - Log gốc của phiên Meet có đoạn kẹt 20031 ms (12/11) đã bị ghi đè khi dọn log: một lệnh `mv` lúc dọn log đã chuyển một log khác vào đúng tên `~/gr2_manual/cu/demo_meet.csv` (`plan-speaker-indicator.md`). Số 20031 ms và các số khác của phiên đó chỉ còn trong `plan-speaker-indicator.md`, do người dùng chép lại (mục 5). File `cu/demo_meet.csv` hiện có là log của lượt chạy sau (7 đoạn), được tính trong nhóm M1 qua Meet. Từ đó kịch bản thử đặt tên log theo ngày giờ để không ghi đè.
    - `antistall_20261118_1425.csv` và `demo_zoom.csv` chỉ có dòng tiêu đề.
    - `latency_wait_20261114_1441.csv` không rõ chạy qua CLI, GUI hay Meet.
11. **README §6.4 nói "câu đầu chậm ở 2/4 lượt chạy".** Đoạn này viết trước khi có `m6_meet_20261204_2202.csv`; tính cả log này thì là 2/5 phiên, và 4/39 lần gọi TTS ≥ 3 s. **Đã sửa** trong README §6.4.
12. **TTS chậm chỉ thấy trên M6.** Log M1 có 0/130 lần gọi ≥ 3 s, M6 có 4/39. Kết luận "TTS chậm nhất trên M6" đúng với mạng lúc đo ngày 04/12, chưa chắc đúng ở mạng khác. README §6.1, §6.4, §8 và README.en nay ghi rõ TTS chậm phụ thuộc mạng lúc đo.
13. **e2e của M6 không gọi:** README §6.1 ghi 2,89 / 3,30 s. Số này chỉ từ một log 8 câu (`m6_small_20261204_2125`). Gộp cả 3 log không gọi (15 đoạn) thì P50 / P95 là 3,03 / 6,93 s (mục 4.2). **Đã sửa:** README §6.1 và README.en dùng số gộp 4 log M6 (31 đoạn) và ghi n; bảng small / medium ở §6.4 ghi rõ là so sánh trên cùng 8 câu (n = 8).
14. **Chú thích ô chống kẹt trên GUI** từng ghi "khoảng 36 s xuống khoảng 7,5 s". 7,5 s là ô FLEURS sạch của C4b; lâu nhất của C4b trên 5 ô là 8,3 s (VIVOS sạch 8280 ms, DEMAND 0 dB 8307 ms). **Đã sửa** thành "khoảng 7,5–8,3 s" trong `gui_strings.py`, test, README, README.en và `docs/demo_checklist.md`. Các plan giữ nguyên vì là ghi chép lịch sử.
15. **`may_cu_M1.txt` ghi lúc chuyển máy (04/12)**, nên phiên bản macOS trong đó (27.2.1, build 26B131) có thể khác lúc đo tháng 11. Hai máy cùng phiên bản 27.2.1 nhưng khác build (26B131 và 26B7131).
16. **Độ trễ vi→en khác nhau giữa các lần đo:** 3249 ms (06/12), 2857 và 3150 ms (hai lần ngày 10/12). Vì vậy tỉ lệ giữa các cặp chỉ tính trong cùng một lần đo.
    - Edge trả lời câu đã từng đọc sớm hơn khoảng 0,3 s. `pair_latency_six_macos_m6` dùng bản ghi mà Edge đã đọc khi chạy vi→en, nên 2857 ms hơi đẹp, và các tỉ lệ ở cột macOS khắt khe hơn thực tế.
    - `results/pair_latency_six_m6/` là lần đo đầu ngày 10/12, có cùng vấn đề. **Không dùng trong báo cáo.**
17. **Tỉ lệ của Việt → Nhật chưa chắc chắn bằng các cặp khác.** Số chính thức là 1,08 (82 đoạn, 10/12, khoảng tin cậy 1,04–1,19). Một lần kiểm ngắn ngày 11/12 sau khi thêm giới hạn 5,5 s cho 1,27, nhưng chỉ có 9 đoạn và file không lưu trong repo. Nên đo lại nếu cần dẫn số này riêng.
18. **Các số độ trễ của mục 4.8 đo trước khi có giới hạn 5,5 s.** Giới hạn chỉ tác động vào câu Edge hỏng (3 câu trong cả ba lần đo), nên P50 không đổi; max của `tts_ms` (9–12 s) sẽ thấp hơn.
19. **BLEU không so được giữa các ngôn ngữ đích** (mục 3.7). 22,67 của tiếng Nhật không có nghĩa là dịch tốt hơn 16,50 của tiếng Pháp. Cũng không so với BLEU Việt → Anh ở mục 3.1: khác số câu, khác đầu vào.
20. **HoaiMy mất 6,7% hay 81,8%?** Cả hai đều đúng: 05/12 và 06/12 (mục 4.5). Khi dẫn 81,8% phải ghi ngày đo và "câu chưa từng gửi". Không có phép đo nào sau 06/12.
21. **Số của `verify` trên bộ thiết kế** (27/25 trên 36) đo lúc chưa khớp dạng viết tắt có dấu chấm ("S.O.I.C.T."). Tính lại với bảng hiện tại thì số tên không đổi, số lượt 2 được nhận giảm từ 11 / 15 xuống 10 / 14 (README mục 4). Báo cáo nên dùng bộ mới (13/9 trên 18).
22. **ASR P50 của `small.en` có nhiều giá trị:** 1079 ms (chọn model, 06/12), 1145 ms (lần chạy `verify`, 09/12), 1644 ms ở file `asr_fleurs_en_musan_filters.csv` (cả lần chạy đó chậm hơn, không rõ lý do). Dùng 1079 ms.
23. **"WER tiếng Anh 6,43%" không so trực tiếp với "WER tiếng Việt 16,7%":** khác ngôn ngữ, khác bộ chuẩn hóa, và số tiếng Anh đo trên giọng bản ngữ của FLEURS. Với giọng tác giả nói tiếng Anh có tên riêng, WER là 18,9–33,0% (mục 2.8).
