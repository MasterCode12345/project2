# Kịch bản thử thật: Việt ⇄ Anh, Việt → Pháp / Trung / Nhật / Hàn

Các lần thử với micro thật: (a) CLI không gọi, (b) qua Google Meet với điện thoại, (c) môi trường ồn, (d) đèn báo cho người nói, (e) giới hạn token (tùy chọn), (f) chế độ thu gọn trong cuộc gọi, (g) bảng thuật ngữ, (h) chữ đầu câu, (i) người nói tiếng Anh (cặp Anh → Việt), (j) đổi cặp ngôn ngữ giữa cuộc gọi, (k) đổi giọng đọc, (l) rút mạng giữa chừng, (m) ghi âm tên riêng cho bench, (n) Việt → Pháp, (o) Việt → Trung, (p) Việt → Nhật, (q) Việt → Hàn, (r) đổi qua lại giữa các cặp mới, (s) giao diện và bàn phím, (t) bản .app cài từ file .dmg, (u) tai nghe Bluetooth rớt rồi nối lại. Mỗi lần thử ghi một file độ trễ (`--latency-log`) và một bảng kết quả điền tay. Làm xong, gửi lại các file ở mục [Gửi lại](#gửi-lại).

> ⚠️ **Luôn đeo tai nghe.** Nếu loa Mac phát ra tiếng (của Meet hay của bất kỳ ứng dụng nào), micro sẽ thu lại và app sẽ dịch chính tiếng đó. Đây là vòng lặp âm thanh đã gặp trước đây (README mục 8). Trong kịch bản (b), điện thoại nghe cũng phải để xa Mac hoặc đeo tai nghe.

## Chuẩn bị (một lần)

```sh
cd ~/GR2
git switch main && git pull
uv sync
mkdir -p ~/gr2_manual
uv run audio-translator --cli --list-devices
uv run audio-translator --cli --list-models
say -v '?' | grep -E '^(Linh|Samantha|Thomas|Tingting|Kyoko|Yuna) '
```

- `~/gr2_manual` nằm **ngoài repo**, vì file đo có chữ bạn nói.
- `--list-devices` phải thấy "BlackHole 2ch" ở output; `--list-models` phải thấy `phowhisper-small` là "downloaded" (đã convert).
- Lệnh `say` phải in sáu dòng: Linh (`vi_VN`), Samantha (`en_US`), Thomas (`fr_FR`), Tingting (`zh_CN`), Kyoko (`ja_JP`), Yuna (`ko_KR`). Thiếu giọng nào thì cài trong System Settings → Accessibility → Spoken Content → System Voice → Manage Voices, hoặc cứ để thiếu nếu muốn thử cảnh báo "Máy này không có giọng … của macOS".
- **Chép lệnh vào zsh:** các khối lệnh trong tài liệu này không có chú thích `#`. zsh khi gõ lệnh không hiểu `#` là chú thích, nên một dòng như `lệnh  # ghi chú (d)` sẽ báo `number expected` và lệnh không chạy. Nếu chép lệnh từ nơi khác, bỏ phần sau `#`, hoặc chạy `setopt interactivecomments` một lần.

- Cấu hình mặc định của app hiện nay:
  - ASR: `phowhisper-small` cho tiếng Việt (dùng tạm `small` nếu chưa convert), `small.en` cho tiếng Anh;
  - VAD: Silero;
  - bộ lọc câu ma: bật;
  - khôi phục dấu câu: `vibert-capu` (`--restore auto`);
  - dịch: Argos offline, dự phòng Google; riêng Việt → Pháp dùng NLLB-600M, Việt → Trung / Nhật / Hàn dùng M2M100 (convert một lần, README mục 4 bước 4);
  - giọng đọc (ô **Giọng đọc** trong Cài đặt, hoặc `--tts-engine`):
    - Việt → Anh: Aria (Edge, cần internet); câu nào Edge không trả âm thanh thì Samantha (macOS) đọc thay;
    - Anh → Việt: Linh (macOS, offline, không cần internet);
    - Việt → Pháp: Thomas (macOS, offline);
    - Việt → Trung / Nhật / Hàn: Xiaoxiao / Nanami / SunHi (Edge), dự phòng Tingting / Kyoko / Yuna (macOS).
  - Đầu mỗi phiên, Nhật ký kỹ thuật có một dòng `INFO: Speech: …` ghi giọng đang đọc.
- Nếu app báo *"Model 'phowhisper-small' chưa được convert, đang dùng tạm 'small'"*, hãy dừng lại và convert trước (lệnh nằm ngay trong thông báo). Nếu không, số đo sẽ là của `small`. Cột `asr_model` trong file log luôn ghi đúng model đã thật sự chạy.
- Lần chạy đầu có thể mất thêm vài giây để nạp model. Câu đầu tiên của mỗi lần thử nên là một câu chào ngắn để "khởi động"; câu này không tính vào kết quả.
- **Không ghi đè log cũ.** Mỗi lần chạy, đặt tên file log có ngày giờ (biến `LOG` ở từng kịch bản bên dưới), ví dụ `~/gr2_manual/latency_meet_20261113_1350.csv`. Không dùng `mv` hay `cp` để đổi tên file đè lên file đã có: một lần như vậy đã làm mất log Meet có đoạn ASR 20 giây. Nếu chạy lại một kịch bản, cứ để file mới có tên mới. `--latency-log` chỉ nối thêm vào cuối file, không bao giờ xóa dữ liệu cũ.
- Mỗi kịch bản chạy trong **một phiên** (Bắt đầu một lần, Dừng một lần), để `session_id` trong file log không bị lẫn.

## Cách đọc bảng độ trễ

```sh
uv run python eval/latency_report.py "$LOG"
uv run python eval/latency_report.py "$LOG" --markdown
```

Thêm `--markdown` để in dạng bảng, dán thẳng vào báo cáo.

Script in số đoạn đã phát và đã bỏ, cấu hình đã chạy (`asr_decode=base` nghĩa là giải mã mặc định; `cap15+32` nghĩa là đã bật giới hạn token), rồi in bảng TB / P50 / P95 / Max (ms) cho từng khâu:

| Cột | Nghĩa |
|---|---|
| `segment_ms` | từ lúc hết nói tới lúc cắt đoạn, **gồm cả 600 ms chờ im lặng** để biết câu đã kết thúc |
| `asr_wait_ms`, `mt_wait_ms`, `tts_wait_ms` | thời gian chờ trong hàng đợi (lớn ⇒ khâu trước bị nghẽn) |
| `asr_ms` | nhận dạng (PhoWhisper) |
| `restore_ms` | khôi phục chữ hoa và dấu câu |
| `mt_ms` | dịch |
| `tts_ms` | tổng hợp giọng nói (Edge, qua mạng) |
| `playout_wait_ms` | từ lúc có âm thanh tới lúc âm thanh bắt đầu phát vào BlackHole |
| **`e2e_ms`** | **độ trễ đầu cuối: âm thanh dịch bắt đầu phát − lúc bạn ngừng nói** |

Cuối bảng là các đoạn bị bỏ, kèm lý do:
- `no_speech`: bộ lọc chặn, ví dụ câu ma; cột `detail` của file CSV cho biết bị chặn vì `blacklist`, `no_speech_prob`…
- `mt_error`, `tts_error`: lỗi dịch, lỗi TTS (thường do mạng).
- `overload`, `playout_*`: quá tải hoặc phát trễ.

Sau đó là số đoạn theo **mức đèn cao nhất** trong lúc xử lý (cột `health_max`, `health_reason` của file CSV), xem kịch bản (d). Cột `health_reasons` ghi **mọi** lý do đèn đã báo trong lúc xử lý từng đoạn, theo thứ tự thời gian.

---

## (a) CLI, không gọi, phòng yên tĩnh

Mục đích: số đo cơ sở, khi không có Chrome hay Meet tranh CPU.

```sh
LOG=~/gr2_manual/latency_cli_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --cli --output "BlackHole 2ch" --latency-log "$LOG"
```

- Muốn **nghe** bản dịch: mở QuickTime Player → *File → New Audio Recording* → bấm mũi tên cạnh nút ghi âm và chọn nguồn **BlackHole 2ch** → bấm ghi. Cuối buổi phát lại bằng tai nghe.
- Terminal in mỗi câu dạng `[n] VI: … | EN: … | latency …`.
- Đọc từng câu dưới đây, ngắt khoảng 2 giây giữa các câu, nói tự nhiên ở khoảng cách bình thường tới micro.

**10 câu (dùng lại cho kịch bản c):**
1. Xin chào, hôm nay bạn có khỏe không?
2. Tôi là sinh viên năm ba của Đại học Bách khoa Hà Nội.
3. Cuộc họp sẽ bắt đầu lúc ba giờ chiều thứ Năm.
4. Ngày mai trời nắng hay mưa?
5. Giá vé máy bay từ Hà Nội vào Thành phố Hồ Chí Minh là một triệu hai trăm nghìn đồng.
6. Em đã gửi báo cáo qua email cho thầy Nguyễn Văn An rồi ạ.
7. Chúng tôi cần thêm hai tuần để hoàn thành phần kiểm thử.
8. Bạn có thể nói chậm lại một chút được không?
9. Công ty Viettel vừa mở văn phòng mới ở Đà Nẵng vào tháng Mười năm hai nghìn hai mươi lăm.
10. Cảm ơn mọi người đã lắng nghe, hẹn gặp lại vào tuần sau.

Bấm `Ctrl+C` để dừng, rồi chạy `uv run python eval/latency_report.py "$LOG"`.

## (b) Google Meet, người nghe là điện thoại

Mục đích: độ trễ và độ dễ hiểu khi gọi thật, có Chrome chạy song song. Chạy **bằng giao diện**, ghi log qua dòng lệnh:

```sh
LOG=~/gr2_manual/latency_meet_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Trong GUI mở **Cài đặt**, chọn Micro là micro của Mac (hoặc micro tai nghe) và Đầu ra là **BlackHole 2ch**, nhưng **chưa bấm Bắt đầu**.
2. Trên Mac, vào Meet bằng Chrome. Trong *Settings → Audio* của Meet:
   - **Microphone = BlackHole 2ch**;
   - Speakers = tai nghe;
   - tắt *Noise cancellation* nếu có, vì nó có thể cắt mất giọng TTS.
3. Trên điện thoại, vào cùng cuộc họp, **tắt micro** của điện thoại và đeo tai nghe (hoặc để ở phòng khác).
4. Bấm **Bắt đầu** trong GUI. Nếu thấy băng đỏ báo *"…chưa được convert…"* thì dừng lại và xem mục Chuẩn bị.
5. Đọc 10 câu dưới đây. Người cầm điện thoại ghi lại câu tiếng Anh nghe được, hoặc bạn tự ghi âm màn hình điện thoại.
6. Bấm **Dừng** rồi đóng cửa sổ, sau đó chạy `uv run python eval/latency_report.py "$LOG"`.

**10 câu (kiểu hội thoại khi gọi):**
1. Alo, bạn có nghe rõ tôi nói không?
2. Hôm nay mình họp nhanh khoảng mười lăm phút thôi nhé.
3. Tuần trước nhóm mình đã xong phần nhận dạng giọng nói.
4. Bây giờ tôi sẽ chia sẻ màn hình để mọi người cùng xem.
5. Độ trễ hiện tại khoảng hai đến ba giây mỗi câu.
6. Anh Minh ơi, anh gửi giúp em file thiết kế được không?
7. Hạn nộp báo cáo là ngày hai mươi tháng Mười Hai.
8. Nếu có câu hỏi thì mọi người cứ nhắn vào khung chat.
9. Tôi nghĩ chúng ta nên thử thêm với môi trường ồn.
10. Vậy thôi, cảm ơn mọi người, chào nhé.

## (c) Môi trường ồn

Mục đích: xem bộ chống câu ma (Silero và bộ lọc) có chặn được nhiễu thật không, và nhiễu làm câu nói bị nhận sai đến đâu.

```sh
LOG=~/gr2_manual/latency_noisy_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --cli --output "BlackHole 2ch" --latency-log "$LOG"
```

1. Tạo nhiễu từ một thiết bị khác, đặt cách micro khoảng 1 m:
   - một video "tiếng quán cà phê" (café ambience) trên YouTube ở mức nghe rõ nhưng vẫn nói chuyện được; hoặc
   - quạt hay máy lọc không khí bật số to.

   Ghi lại bạn đã dùng nguồn nhiễu nào.
2. **60 giây đầu: không nói gì.** Đếm xem app có phát ra câu nào không. Mỗi câu phát ra lúc này là một câu ma lọt qua. Các đoạn bị chặn sẽ hiện trong log với lý do `no_speech`.
3. Sau đó đọc lại đúng **10 câu của kịch bản (a)**, giữ nguyên nhiễu.
4. `Ctrl+C`, rồi chạy `uv run python eval/latency_report.py "$LOG"`.

## (d) Đèn báo cho người nói

Mục đích: kiểm tra đèn **xanh / vàng / đỏ** có báo đúng lúc không. Đèn chỉ để quan sát; app vẫn xử lý như bình thường.

Đèn có ba tín hiệu, và đèn hiện mức cao nhất trong ba tín hiệu đó. Nếu nhiều tín hiệu cùng mức, lý do chính được chọn theo thứ tự dồn hàng > câu dài > chất lượng. Các lý do khác đang bật hiện ở dòng nhỏ bên dưới và trong tooltip.

| Tín hiệu | Vàng | Đỏ |
|---|---|---|
| Câu đang nói dài | ≥ 8 s: "Câu dài, hãy ngắt nghỉ" | ≥ 12 s: "Dừng lại một chút" (app tự cắt ở 15 s) |
| Hệ thống bị dồn | ≥ 1 câu chờ nhận dạng, hoặc nhận dạng > 3 s: "Đang xử lý, nói chậm lại" | ≥ 2 câu chờ, hoặc nhận dạng > 6 s: "Dừng nói, chờ hệ thống bắt kịp" |
| Bản dịch phải chờ phát | câu dịch mới phải chờ câu đang phát > 4 s: "Đang phát bản dịch, chờ một chút" | > 8 s |
| Câu vừa xong không rõ (giữ 4 s) | bị bộ lọc chặn; nhận dạng ≥ 1,5 s **và** ≥ 1,5 lần độ dài câu; hoặc phải giải mã lại: "Câu vừa rồi nghe không rõ, hãy nói lại" | – |

Đèn lên mức ngay lập tức, nhưng chỉ hạ mức sau khi mức thấp hơn giữ được 1 s.

Chạy bằng **giao diện** để nhìn thấy đèn; CLI chỉ in một dòng `[đèn] …` khi đèn đổi mức:

```sh
LOG=~/gr2_manual/latency_light_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

Dùng phòng yên tĩnh và đeo tai nghe. Có thể không cần gọi Meet. Bấm **Bắt đầu**.

1. **Câu rất dài.** Đọc liền một mạch, không nghỉ, khoảng 20 giây, ví dụ: *"Hôm nay tôi muốn trình bày về đồ án tốt nghiệp của nhóm, gồm phần nhận dạng giọng nói tiếng Việt, phần dịch sang tiếng Anh, phần tổng hợp giọng nói và phần phát vào micro ảo, sau đó là kết quả đo độ trễ và chất lượng dịch trên nhiều bộ dữ liệu khác nhau…"*

   Kỳ vọng:
   - xanh → **vàng ở khoảng 8 s** → **đỏ ở khoảng 12 s**;
   - ở 15 s app tự cắt, đèn về xanh (câu mới bắt đầu), rồi lại vàng nếu bạn vẫn nói tiếp.

   Ghi lại đèn đổi màu lúc nào, so với lúc bạn bắt đầu nói.
2. **Nói liên tục nhiều câu.** Đọc nhanh 5 câu của (a), mỗi câu chỉ nghỉ khoảng nửa giây. Kỳ vọng: **vàng** "Đang xử lý…" khi có câu chờ, có thể **đỏ** nếu chờ từ 2 câu. Dừng lại thì đèn về xanh sau khi hệ thống xử lý xong.
3. **Chờ phát.** Nói liền 2–3 câu dài, mỗi câu khoảng 8–10 s, rồi ngay sau đó một câu ngắn ("Cảm ơn bạn."). Bản dịch của câu dài sẽ phát lâu. Kỳ vọng: khi câu ngắn đã dịch xong nhưng còn phải chờ, đèn chuyển **vàng** (chờ > 4 s) hoặc **đỏ** (chờ > 8 s) "Đang phát bản dịch, chờ một chút", và về xanh khi câu ngắn bắt đầu phát. Một câu dài đứng một mình thì đèn không đổi màu vì chờ phát, vì không có câu nào phải chờ.
4. **Âm thanh không rõ.** Gần micro: lẩm bẩm không thành lời, ho, gõ bàn, hoặc mở một đoạn nhạc có lời khoảng 5 giây. Kỳ vọng: **vàng** "Câu vừa rồi nghe không rõ…" trong khoảng 4 s; hoặc đỏ "Dừng nói…" nếu nhận dạng bị kẹt lâu.
5. Bấm **Dừng**: dải đèn và đèn tròn chuyển xám, câu đèn ghi "Chưa chạy". Bấm **Bắt đầu** lại: đèn bắt đầu từ xanh.

Sau đó chạy `uv run python eval/latency_report.py "$LOG"`. Cuối báo cáo có số đoạn theo mức đèn cao nhất.

## (e) Tùy chọn: thử chống kẹt nhận dạng (thử nghiệm, mặc định tắt)

Mục đích: xem chống kẹt có làm hết các lần nhận dạng 10–20 s trong app thật không, và chữ nhận dạng có bị thêm đuôi lạ ("a.", "…") không. Bench (`results/antistall_*.csv`, `plan-asr-anti-stall.md`) cho thấy hết kẹt (lâu nhất khoảng 3–5 s), nhưng WER vẫn tệ hơn mặc định ở vài ô, nên chưa bật.

```sh
LOG=~/gr2_manual/latency_antistall_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --asr-anti-stall c4a --latency-log "$LOG"
```

- Cờ `--asr-anti-stall` (`off` / `c4a` / `c4b`) dùng được cả với giao diện lẫn `--cli`.
- Đọc lại 10 câu của (a), rồi chạy `uv run python eval/latency_report.py "$LOG"`.
- Dòng `config:` phải ghi `asr_decode=cap20+32,budget4s,reject:trunc`. Nếu ghi `base` thì chống kẹt chưa được bật.

**Bật/tắt bằng ô trên giao diện** (không cần cờ):

```sh
LOG=~/gr2_manual/latency_antistall_gui_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Mở **Cài đặt**: ô **Chống kẹt nhận dạng (thử nghiệm)** phải đang **tắt**. Rê chuột lên ô để đọc tooltip.
2. **Phiên 1:** bấm **Bắt đầu**, đọc 2 câu của (a), bấm **Dừng**. Trong lúc chạy, ô phải bị khóa (màu xám).
3. **Phiên 2:** đánh dấu ô, bấm **Bắt đầu**, đọc 2 câu, bấm **Dừng**. App không được nạp lại model (không có dòng "Đang tải model…").
4. **Phiên 3:** bỏ đánh dấu, bấm **Bắt đầu**, đọc 2 câu, bấm **Dừng**, rồi đóng app.
5. Chạy `uv run python eval/latency_report.py "$LOG"`: phải có dòng `anti-stall per session: 1=off, 2=c4b, 3=off`. Dòng `config:` của phiên 2 ghi `asr_decode=cap20+32,budget4s,reject:trunc+loop anti_stall=c4b`.
6. Mở lại app với `--asr-anti-stall c4a`: ô phải hiện đã chọn. Bắt đầu một phiên mà không bấm vào ô thì báo cáo ghi `anti_stall=c4a`.

## (f) Chế độ thu gọn trong cuộc gọi Meet

Mục đích: dùng app ngay trong cuộc gọi mà không che màn hình Meet, và ghi lại cửa sổ nổi có hiện được khi Meet ở chế độ toàn màn hình hay không.

```sh
LOG=~/gr2_manual/latency_compact_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Vào Meet bằng Chrome, chọn Microphone = **BlackHole 2ch**. Điện thoại tắt micro, để xa Mac. Đeo tai nghe.
2. Trong app bấm **Thu gọn**. Thanh thu gọn (dải đèn, chấm đèn, trạng thái ngắn, câu dịch gần nhất, nút Bắt đầu và nút Mở rộng chỉ có icon; rê chuột lên nút thấy tên) hiện ở **góc trên bên phải** màn hình.
3. Bấm nút Bắt đầu (icon tam giác) ngay trên thanh thu gọn. Nó dùng đúng các cài đặt đang chọn.
4. **Meet ở cửa sổ thường:** bấm vào cửa sổ Meet. Thanh thu gọn phải **vẫn nằm trên** Meet. Đọc 3–4 câu của (b): dải đèn và chấm đổi màu, câu tiếng Anh mới hiện ra (cắt bằng "…"), rê chuột lên để xem đủ câu.
5. **Meet toàn màn hình:** bấm nút toàn màn hình của Chrome (hoặc Ctrl+Cmd+F), rồi đọc thêm 2 câu. Ghi lại thanh thu gọn **có hiện** hay **bị che**. Trên macOS, cửa sổ nổi có thể không hiện trên ứng dụng toàn màn hình; đây là hạn chế đã biết, app không xử lý.
6. Thoát toàn màn hình. Bấm nút Dừng (icon vuông) trên thanh thu gọn (nút bị khóa trong lúc đang dừng), rồi bấm **Mở rộng**: cửa sổ chính hiện lại với đủ các câu trong dải chữ chạy.
7. Thử **Cmd+Q** khi đang ở chế độ thu gọn: app phải tắt hẳn, không treo.

Sau đó chạy `uv run python eval/latency_report.py "$LOG"`.

## (g) Bảng thuật ngữ (tên riêng)

Mục đích: kiểm tra tên riêng được dịch đúng tên chính thức trong app thật.

```sh
LOG=~/gr2_manual/latency_glossary_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Đọc 4 câu:
   - "Tôi là Trần Trung Nghĩa, sinh viên Trường Công nghệ Thông tin và Truyền thông."
   - "Giảng viên hướng dẫn của tôi là thầy Trần Hải Anh."
   - "Tôi học ở Đại học Bách khoa Hà Nội."
   - "Bách khoa toàn thư rất hữu ích." Câu này **không** được đổi thành tên trường.
2. Ở dải chữ chạy, dòng tiếng Anh phải có:
   - "Tran Trung Nghia";
   - "School of Information and Communication Technology";
   - "Tran Hai Anh";
   - "Hanoi University of Science and Technology".

   Không được thấy chữ "ZQX" ở đâu cả, kể cả trong giọng đọc.
3. `uv run python eval/latency_report.py "$LOG"` phải in dòng `glossary: … segment(s) with terms translated`. Cột `glossary` trong file CSV ghi tên đã dùng.
4. **Thêm tên của bạn:**
   - Tạo file `~/thuat_ngu.tsv` với một dòng `Nguyễn Văn An<TAB>Nguyen Van An` (phím Tab giữa hai tên).
   - Chạy `uv run audio-translator --glossary ~/thuat_ngu.tsv`, rồi nói một câu có tên đó.
   - Nếu gõ sai đường dẫn, app phải báo đỏ "Không tìm thấy file thuật ngữ…" và không bắt đầu phiên.

## (h) Chữ đầu câu (pre-roll 600 ms)

Mục đích: kiểm tra chữ đầu của câu bắt đầu bằng âm nhẹ không còn bị mất. Mặc định từ nay là 600 ms; 300 ms là cách cũ.

```sh
LOG=~/gr2_manual/latency_preroll600_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --cli --latency-log "$LOG"
```

1. Đọc 6 câu dưới đây. Trước mỗi câu, im lặng khoảng 2 giây. Bắt đầu câu **nhẹ giọng** như khi nói bình thường, không nhấn chữ đầu.
   - "Âm thầm chắt chiu nuôi tôi khôn lớn."
   - "Mặc dù trời mưa, chúng tôi vẫn đi học."
   - "Không nên chỉ dựa vào một nguồn tài liệu."
   - "Màu son này trông rất hợp với bạn."
   - "Nó liên quan đến đồ án tốt nghiệp của tôi."
   - "Vì vậy chúng ta cần thử thêm một lần nữa."
2. Ở mỗi dòng `VI:` trên terminal, kiểm tra **chữ đầu tiên** có đúng không, chứ không chỉ còn một phụ âm lẻ như "m", "n" hay mất hẳn.
3. Bấm `Ctrl+C` để dừng. Chạy lại đúng 6 câu đó với cách cũ để so sánh:

   ```sh
   LOG=~/gr2_manual/latency_preroll300_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
   uv run audio-translator --cli --pre-roll-ms 300 --latency-log "$LOG"
   ```
4. Ghi vào bảng kết quả số câu đúng chữ đầu ở mỗi lần chạy. Kỳ vọng: 600 ms đúng bằng hoặc nhiều hơn 300 ms. Đèn "câu dài" vẫn bật vàng ở khoảng 8 s như trước.

## (i) Người nói tiếng Anh (Anh → Việt)

Mục đích: người nói tiếng Anh vào micro, người bên kia nghe tiếng Việt. Kiểm tra nhận dạng tiếng Anh, tên riêng, các câu ngắn nói thật (không bị lọc nhầm là câu ma) và giọng tiếng Việt.

```sh
LOG=~/gr2_manual/latency_en_vi_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Ở cột **Kênh ngôn ngữ** bên trái, bấm kênh **Anh → Việt** (dòng phụ của kênh ghi "Giọng máy tính"). Mở **Cài đặt**: ô Model chỉ còn các model nghe được tiếng Anh (có `small.en`, không có `phowhisper-…`).
2. Bấm **Bắt đầu**. Lần đầu có thể thấy "Đang tải model nhận dạng…" vài giây.
3. Đọc 6 câu, im khoảng 2 giây giữa các câu:
   - "Hello everyone, my name is Tran Trung Nghia."
   - "I am a student at HUST, in SoICT."
   - "My supervisor is Mr. Tran Hai Anh."
   - "The meeting starts at three thirty on Friday, December twelfth."
   - "Our model reached ninety five percent accuracy on two thousand sentences."
   - "I love the hustle and bustle of Hanoi." Câu này **không** được đổi thành tên trường.
4. Ở dải chữ chạy, dòng tiếng Việt phải có "Trần Trung Nghĩa", "Đại học Bách khoa Hà Nội", "Trường Công nghệ Thông tin và Truyền thông", "Trần Hải Anh". Không được thấy chữ "ZQX" (hay dạng giữ chỗ khác) ở đâu cả, kể cả trong giọng đọc.
5. **Câu ngắn nói thật:** nói riêng từng câu, im 3 giây giữa các câu: "Thank you.", "Okay.", "Yes.", "No.", "Bye.", "Sorry?", "Really?", "Good morning." Mỗi câu phải được dịch và đọc ra. Câu nào bị bỏ thì ghi lại. File log ghi lý do ở cột `detail` (ví dụ `blacklist_short`).
6. **Im lặng có tiếng ồn:** để quạt hoặc nhạc nhỏ trong 60 giây, không nói gì. Đếm số câu bị đọc ra (kỳ vọng 0).
7. **Giọng đọc:** mặc định của cặp này là **Linh** (giọng có sẵn của macOS, offline). Mở Nhật ký kỹ thuật: phải có dòng `INFO: Speech: Linh (macOS, offline)`. Ghi lại: Linh có dễ nghe không, có câu nào bị mất không. Giọng cloud HoaiMy thử ở kịch bản (k).

   Muốn nghe thêm giọng nam của Edge (sẽ thấy câu bị bỏ hoặc Linh đọc thay, vì NamMinh lỗi 17/30 lần gọi khi đo):

   ```sh
   uv run audio-translator --tts-engine edge --tts-voice vi-VN-NamMinhNeural --latency-log "$LOG"
   ```

   Giọng chỉ được dùng cho cặp có đích là tiếng Việt; cặp Việt → Anh vẫn đọc bằng giọng tiếng Anh. Hai file mẫu `results/voice_samples_vi/HoaiMy.mp3` và `NamMinh.mp3` (cùng một đoạn, có tên riêng và số) để so giọng mà không cần chạy app.
8. Bản CLI của cùng phép thử: `uv run audio-translator --cli --source en --target vi --latency-log "$LOG"`.
9. **Tên riêng khi nói tiếng Anh** (kiểm tra hai lượt `verify`, mặc định của Anh → Việt từ 09/12; README, mục "Tên riêng khi nhận dạng tiếng Anh"). Chạy app như ở đầu mục (không cần cờ), bấm kênh **Anh → Việt**, mở **Nhật ký kỹ thuật**.

   a. **Dòng khởi động:** có `INFO: ASR hint: verify, 7 terms`.

   b. **Câu có tên** (khác các câu đã ghi cho bench). Đọc từng câu, im khoảng 2 giây giữa các câu:
      - "Could you forward this email to Tran Trung Nghia?"
      - "I asked Tran Hai Anh about the deadline."
      - "Our team from HUST won the robotics contest."
      - "Tran Hai Anh teaches several courses at SoICT."
      - "Her brother works at Vietnam National University."
      - "My name is Tran Trung Nghia, and I study at Hanoi University of Science and Technology."

      Kỳ vọng:
      - Bản dịch có tên tiếng Việt: "Trần Trung Nghĩa", "Trần Hải Anh", "Đại học Bách khoa Hà Nội", "Trường Công nghệ Thông tin và Truyền thông", "Đại học Quốc gia".
      - Câu nào lượt 1 nghe sai tên thì có thêm một dòng `Segment N: name check accepted: Tran Hai Anh<-Chen Hayang` (hoặc `rejected (lý do): …`). Câu nghe đúng ngay từ lượt 1 thì không có dòng này.
      - Ghi lại tên nào vẫn sai. Bench và lượt thử 09/12 cho thấy "Chen Chung here", "Christian Hang", "Janshun Gia", "Shanghai Ain" không đủ gần để kích hoạt.
      - Whisper có thể viết "S.O.I.C.T." hay "H.U.S.T.": bảng vẫn khớp (cột `glossary` của log có `SoICT` / `HUST`), và dấu chấm cuối câu còn nguyên.
      - Câu có hai tên (câu 4): nếu lượt 2 sửa được một tên nhưng làm mất tên lượt 1 đã có, phải thấy `name check rejected (term_lost: …)`, và bản dịch giữ tên của lượt 1. Không bao giờ được thấy một lượt 2 `accepted` mà bản dịch có ít tên hơn lượt 1 (so cột `glossary` với chữ ở `asr_verify_other`).

   c. **Câu bẫy** (không có tên riêng nào). Bản dịch **không** được có tên trường hay tên người:
      - "Who will host the meeting tomorrow?" ("host" không được thành HUST)
      - "I fell asleep on the train in the morning." ("train" không thành Tran)
      - "She studies at a national university in Japan."
      - "I visited the University of Science and Technology in Hong Kong."
      - "Social media is very popular among students." (không thành SoICT)

      Các câu này có thể có dòng `name check rejected (term_missing: …)`. Đó là đúng: lượt 2 đã chạy nhưng bị từ chối, và câu vẫn giữ chữ của lượt 1.

   d. **Chậm thêm ở câu bị kích hoạt:** sau phiên, mở file log. Câu có `asr_verify` = `accepted` hoặc `rejected` có `asr_verify_ms` khoảng 1000 ms. `asr_ms` của câu đó lớn hơn câu không kích hoạt khoảng chừng ấy. Ghi lại vài giá trị.

   e. **Hàng chờ dồn:** đọc liền 4 câu có tên ở b, không nghỉ. Khi đèn chuyển **vàng** hoặc **đỏ** "Đang xử lý…", câu nào nghe sai tên và được nhận dạng xong lúc vẫn còn câu khác đang chờ phải có dòng `name check skipped (busy: N queued)` (hoặc `(busy: pass 1 … s)` nếu lượt 1 mất hơn 3 s), và cột `asr_verify` = `skipped`. Câu vẫn được dịch (bằng chữ của lượt 1). Riêng "Tran Chung Nghia" vẫn ra "Trần Trung Nghĩa" nhờ cách viết thay thế trong bảng.

   f. **Im lặng 30 giây** (có quạt hoặc nhạc nhỏ): không có tên nào được đọc ra, không có dòng `name check`.

   g. **Câu bị bộ lọc bỏ hết chữ** (hạn chế đã biết: 2/68 bản ghi, đều có "Tran Hai Anh"). Nói "My supervisor is Tran Hai Anh." 3 lần. Lần nào không có bản dịch thì xem log: dòng có `reason` = `no_speech`, `detail` bắt đầu bằng `avg_logprob`. Ghi lại số lần.

   h. **So với tắt** (không bắt buộc): chạy lại b và c với
      ```sh
      uv run audio-translator --asr-hints off --latency-log "$LOG"
      ```
      Đếm tên đúng. Muốn thử cách gợi ý đủ 7 tên, dùng `--asr-hints verify_all`. Hai cách gợi ý thẳng `hotwords` và `prompt` vẫn chọn được, nhưng đã trượt tiêu chí: chèn tên vào câu thật.

   i. **Việt → Anh** (cột Kênh ngôn ngữ): không có dòng `ASR hint` hay `name check`; các cột `asr_verify*` của log để trống.

Sau đó chạy `uv run python eval/latency_report.py "$LOG"`.

## (j) Đổi cặp ngôn ngữ giữa cuộc gọi

Mục đích: đổi Việt → Anh sang Anh → Việt (và ngược lại) **khi đang chạy**, trong cuộc gọi Meet thật.

```sh
LOG=~/gr2_manual/latency_switch_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Vào Meet như (b), Microphone = **BlackHole 2ch**, đeo tai nghe. Trong app bấm kênh **Việt → Anh**, bấm **Bắt đầu**, nói 2 câu tiếng Việt.
2. Nói một câu tiếng Việt dài. **Trong lúc bản dịch tiếng Anh đang phát**, bấm kênh **Anh → Việt**. Kỳ vọng:
   - câu tiếng Anh đang phát **dừng ngay**, phần còn lại không phát nữa;
   - cột Kênh ngôn ngữ và nút Dừng bị khóa (mờ) cho tới khi đổi xong; bấm thêm một kênh khác lúc này thì không có gì xảy ra;
   - lần đổi đầu tiên: dòng trạng thái "Đang tải model nhận dạng…", đèn xám, rồi đèn xanh;
   - dải chữ chạy có một dòng ngăn "Đổi sang Anh → Việt" dưới các câu cũ (bấm **Sao chép tất cả** thì dòng ngăn trong chữ chép ra là "— Anh → Việt —").
3. Nói 2 câu tiếng Anh: điện thoại phải nghe tiếng Việt.
4. Bấm lại kênh **Việt → Anh** rồi đổi tiếp qua lại thêm 2 lần, mỗi lần nói một câu. Từ lần thứ hai trở đi, việc đổi phải nhanh (không còn "Đang tải model…", vì model đã nằm trong RAM).
5. **Rút thiết bị khi đổi:** nếu micro là tai nghe USB hoặc Bluetooth, rút (tắt) nó ra rồi đổi cặp. App phải báo đỏ, về trạng thái Đã dừng, cột kênh dùng được. Cắm lại, bấm **Bắt đầu**: chạy lại bình thường với cặp đang chọn.
6. **Giọng đi theo cặp:** sau mỗi lần đổi, Nhật ký kỹ thuật có một dòng `Speech: …` mới: Việt → Anh là `en-US-AriaNeural (Edge TTS, …, backup: Samantha (macOS))`, Anh → Việt là `Linh (macOS, offline)`. Kênh đang chọn ghi đúng giọng ở dòng phụ ("Giọng cloud" ở Việt → Anh, "Giọng máy tính" ở Anh → Việt), và trong Cài đặt dòng dưới hai ô Bộ dịch, Giọng đọc đổi theo: "Việt → Anh: Argos, giọng cloud", "Anh → Việt: Argos, giọng máy tính". Hai ô vẫn ghi "Theo kênh" (bị khóa khi đang chạy).
7. Bấm **Dừng**, chạy `uv run python eval/latency_report.py "$LOG"`: mỗi lần đổi là một phiên mới, cột `pair` của file CSV ghi `vi-en` hoặc `en-vi` đúng theo phiên.

## (k) Đổi giọng đọc

Mục đích: ô **Giọng đọc** trong Cài đặt chọn được giọng máy tính (macOS) hoặc giọng cloud (Edge), và lựa chọn được giữ khi đổi cặp. Không cần Meet; nghe bằng tai nghe qua BlackHole như (a), hoặc nhìn Nhật ký kỹ thuật.

```sh
LOG=~/gr2_manual/latency_voice_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Mở **Cài đặt**: ô Giọng đọc ghi **"Theo kênh"**. Kênh **Việt → Anh**: dòng phụ của kênh ghi "Giọng cloud", dòng dưới hai ô ghi "Việt → Anh: Argos, giọng cloud". Bấm kênh **Anh → Việt** (khi đang dừng): dòng đổi thành "Anh → Việt: Argos, giọng máy tính". Chưa chọn gì thì mỗi kênh dùng giọng của nó.
2. Ở kênh Anh → Việt, chọn **Giọng cloud**: mọi kênh trong cột đều ghi "Giọng cloud". Bấm **Bắt đầu**: dòng `Speech:` ghi `vi-VN-HoaiMyNeural (Edge TTS, network; hedge at 2.5 s, cap 5 s per request, backup: Linh (macOS) after 5.5 s without audio)`. Ô Giọng đọc bị khóa khi đang chạy.
3. Nói 6–10 câu tiếng Anh. HoaiMy hay không trả âm thanh: câu đó Linh đọc thay **ngay** sau lần lỗi đầu (bench: P50 khoảng 3,5 s từ lúc dịch xong, có câu 6–7 s khi yêu cầu bị treo; trước đây khoảng 6 s), Nhật ký kỹ thuật ghi `read with the backup voice Linh (macOS)`. Đếm số câu Linh đọc thay; nghe xem đổi giọng giữa các câu có khó chịu không.
4. Bấm **Dừng**, bấm kênh **Việt → Anh**: ô Giọng đọc vẫn là "Giọng cloud" (lựa chọn đã giữ). Chọn **Giọng máy tính**, bấm Bắt đầu: dòng `Speech:` ghi `Samantha (macOS, offline)`. Nói 2 câu tiếng Việt, nghe giọng Samantha. Bấm **Dừng**, chọn lại **Theo kênh**: dòng phụ của các kênh về mặc định (Anh → Việt và Việt → Pháp giọng máy tính, các kênh khác giọng cloud).
5. Đóng app, mở lại: ô Giọng đọc về lại "Theo kênh" (lựa chọn không được lưu qua lần mở app; chỉ mục Giao diện được lưu, xem (s)).
6. **Máy thiếu giọng (tùy chọn, chỉ khi máy chưa cài Linh):** chọn Anh → Việt, bấm Bắt đầu: băng vàng "Máy này không có giọng Linh của macOS: đang đọc bằng giọng cloud vi-VN-HoaiMyNeural (cần mạng)" hiện **một lần**, và dòng `Speech:` ghi HoaiMy. Dừng rồi Bắt đầu lại: băng không hiện lại. Máy đã có Linh thì bỏ qua bước này.

## (l) Rút mạng giữa chừng

Mục đích: mất mạng trong lúc đang chạy. Việt → Anh phải chuyển sang Samantha cho các câu Edge không đọc được; Anh → Việt với Linh vẫn chạy bình thường.

```sh
LOG=~/gr2_manual/latency_offline_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Kênh **Việt → Anh**, giọng "Theo kênh". Bấm **Bắt đầu**, nói 2 câu tiếng Việt: Aria đọc.
2. **Tắt Wi-Fi** (và rút cáp mạng nếu có). Nói 4 câu tiếng Việt, im khoảng 3 giây giữa các câu. Kỳ vọng:
   - mỗi câu vẫn được đọc, bằng giọng **Samantha**; Nhật ký kỹ thuật ghi `read with the backup voice Samantha (macOS)`;
   - đèn không chuyển vàng vì giọng đọc (người nghe vẫn nghe được câu);
   - bản dịch vẫn có (Argos offline). Nếu thấy băng "Đang dịch bằng Google…" thì ghi lại.
   Ghi lại mỗi câu mất bao lâu từ lúc nói xong tới lúc nghe Samantha. Phần giọng đọc của một câu không được chờ quá khoảng 5,5 giây cộng thời gian Samantha đọc (cột `tts_ms` dưới 7500 ms).
3. Vẫn tắt mạng, bấm kênh **Anh → Việt** (đang chạy cũng được). Nói 4 câu tiếng Anh: Linh đọc như thường, không có cảnh báo về giọng, độ trễ như khi có mạng.
4. **Bật lại Wi-Fi**, bấm kênh **Việt → Anh**, nói 2 câu: Aria đọc lại (không còn dòng "backup voice").
5. Bấm **Dừng**, chạy `uv run python eval/latency_report.py "$LOG"`. Cột `detail` của các câu lúc mất mạng có `backup voice Samantha (macOS)`.

---

## (m) Ghi âm tên riêng cho bench nhận dạng tiếng Anh

Mục đích: ghi giọng bạn đọc 22 câu tiếng Anh, 17 câu có tên riêng và 5 câu bẫy không có tên, mỗi câu 2 lần (44 file). Bench dùng các file này để đo việc gợi ý tên riêng cho Whisper (`plan-en-asr-hotwords.md`). File **không vào repo**: chúng nằm ở `~/gr2_manual/names_en/`, và script từ chối mọi thư mục nằm trong repo. Mất khoảng 10–15 phút.

```sh
cd ~/GR2 && git switch feat/en-asr-hotwords && git pull
uv run python eval/record_names.py --list-devices
uv run python eval/record_names.py --input "Micrô MacBook Pro"
```

1. **Chọn micro bạn dùng khi gọi thật** (tên lấy từ `--list-devices`, ghi một phần tên cũng được). Không chọn BlackHole: đó là micro ảo chứa giọng dịch của app, script sẽ từ chối.
2. **Ngồi phòng yên tĩnh.** Tắt quạt và nhạc.
3. **Nói như khi gọi thật:** tiếng Anh như bình thường, tốc độ bình thường, không đánh vần, không cố phát âm chuẩn. "HUST", "SoICT" đọc đúng như khi bạn nói với người khác.
4. **Với mỗi câu:**
   - script in câu ra;
   - bấm **Enter** để bắt đầu, chờ khoảng nửa giây rồi đọc;
   - đọc xong bấm **Enter** để dừng;
   - script in độ dài và độ lớn, kèm cảnh báo nếu quá ngắn, quá nhỏ hay bị vỡ tiếng;
   - bấm **Enter** để giữ, `p` để nghe lại, `r` để ghi lại, `s` để bỏ qua câu đó.
5. **Lượt 2** đọc cùng các câu theo thứ tự xáo trộn.
6. **Dừng giữa chừng:** dừng lúc nào cũng được (Ctrl+C hoặc `q`). Chạy lại đúng lệnh trên thì script chỉ ghi các file còn thiếu.
7. **Ghi lại một file:** `uv run python eval/record_names.py --input "…" --redo n07-2`.
8. **Kiểm tra:** `uv run python eval/record_names.py --check` phải ghi `44/44 file đã ghi`, không có dòng ⚠.
9. Báo cho tôi khi xong. Không cần gửi file: bench đọc thẳng thư mục đó.

## (n) Việt → Pháp

```sh
LOG=~/gr2_manual/latency_vi_fr_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Bấm kênh **Việt → Pháp** (dòng phụ ghi "Giọng máy tính"). Mở **Cài đặt**: hai ô Bộ dịch và Giọng đọc ghi "Theo kênh", dòng dưới ghi **"Việt → Pháp: NLLB-600M, giọng máy tính"**. Bấm **Bắt đầu**.
2. Nhật ký kỹ thuật có dòng `Speech:` `Thomas (macOS, offline)`. Không có băng vàng. Nếu thấy "NLLB-600M chưa được convert trên máy này", dừng lại và convert (README mục 4, bước 4).
3. Đọc 8 câu, im khoảng 2 giây giữa các câu. **Bốn kịch bản (n)–(q) dùng chung 8 câu này:**
   1. "Xin chào mọi người, tôi tên là Trần Trung Nghĩa."
   2. "Tôi là sinh viên Đại học Bách khoa Hà Nội."
   3. "Thầy Trần Hải Anh là giảng viên hướng dẫn của tôi."
   4. "Bạn tôi học ở Đại học Quốc gia Hà Nội."
   5. "Hôm nay chúng ta họp lúc ba giờ chiều."
   6. "Ứng dụng này dịch tiếng nói trong cuộc gọi trực tuyến."
   7. "Bạn có thể nhắc lại câu hỏi được không?"
   8. "Cảm ơn mọi người, hẹn gặp lại tuần sau."
4. Kiểm tra trên màn hình:
   - câu 1 có "Tran Trung Nghia", câu 3 có "Tran Hai Anh" (chữ Latin, không dấu);
   - câu 2 có “Institut polytechnique de Hanoï”, câu 4 có “Vietnam National University, Hanoi”;
   - không có "ZQX", "X1" hay dấu ngoặc vuông ở câu nào, và giọng đọc cũng không đọc ra các chữ đó.
5. Nghe: câu nào cũng được đọc, đúng giọng máy tính, đọc hết câu.
6. Để ý riêng cặp này: nghe xem có mạo từ sai quanh tên trường không (“le Institut…”): đây là hạn chế đã biết, chỉ cần ghi lại.
7. Nhờ một người biết tiếng Pháp đọc bản dịch (nút **Sao chép tất cả**), cho điểm từng câu: hiểu đúng / hiểu được phần chính / sai nghĩa.
8. Bấm **Dừng**, chạy `uv run python eval/latency_report.py "$LOG"`. Cột `pair` là `vi-fr`, `translator` là `nllb-600m`.

## (o) Việt → Trung (giản thể)

```sh
LOG=~/gr2_manual/latency_vi_zh_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Bấm kênh **Việt → Trung** (dòng phụ ghi "Giọng cloud"). Mở **Cài đặt**: hai ô ghi "Theo kênh", dòng dưới ghi **"Việt → Trung: M2M100-418M, giọng cloud"**. Bấm **Bắt đầu**.
2. Nhật ký kỹ thuật có dòng `Speech:` `zh-CN-XiaoxiaoNeural (Edge TTS, …, backup: Tingting (macOS) after 5.5 s without audio)`. Không có băng vàng. Nếu thấy "M2M100-418M chưa được convert trên máy này", dừng lại và convert (README mục 4, bước 4).
3. Đọc 8 câu ở bước 3 của kịch bản (n).
4. Kiểm tra trên màn hình:
   - câu 1 có "Tran Trung Nghia", câu 3 có "Tran Hai Anh" (chữ Latin, không dấu);
   - câu 2 có “Hanoi University of Science and Technology”, câu 4 có “Vietnam National University, Hanoi”;
   - không có "ZQX", "X1" hay dấu ngoặc vuông ở câu nào, và giọng đọc cũng không đọc ra các chữ đó.
5. Nghe: câu nào cũng được đọc, đúng giọng cloud, đọc hết câu.
6. Để ý riêng cặp này: tìm chữ phồn thể lẫn trong bản dịch (ví dụ 這, 們, 國, 與). Hạn chế đã biết, khoảng 5/100 câu; chỉ ảnh hưởng chữ hiện trên màn hình. Ghi lại câu nào bị, và nghe xem giọng có đọc bình thường không.
7. Nhờ một người biết tiếng Trung đọc bản dịch (nút **Sao chép tất cả**), cho điểm từng câu: hiểu đúng / hiểu được phần chính / sai nghĩa.
8. Bấm **Dừng**, chạy `uv run python eval/latency_report.py "$LOG"`. Cột `pair` là `vi-zh`, `translator` là `m2m100-418m`.

## (p) Việt → Nhật

```sh
LOG=~/gr2_manual/latency_vi_ja_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Bấm kênh **Việt → Nhật** (dòng phụ ghi "Giọng cloud"). Mở **Cài đặt**: hai ô ghi "Theo kênh", dòng dưới ghi **"Việt → Nhật: M2M100-418M, giọng cloud"**. Bấm **Bắt đầu**.
2. Nhật ký kỹ thuật có dòng `Speech:` `ja-JP-NanamiNeural (Edge TTS, …, backup: Kyoko (macOS) after 5.5 s without audio)`. Không có băng vàng. Nếu thấy "M2M100-418M chưa được convert trên máy này", dừng lại và convert (README mục 4, bước 4).
3. Đọc 8 câu ở bước 3 của kịch bản (n).
4. Kiểm tra trên màn hình:
   - câu 1 có "Tran Trung Nghia", câu 3 có "Tran Hai Anh" (chữ Latin, không dấu);
   - câu 2 có “Hanoi University of Science and Technology”, câu 4 có “ベトナム国家大学ハノイ校”;
   - không có "ZQX", "X1" hay dấu ngoặc vuông ở câu nào, và giọng đọc cũng không đọc ra các chữ đó.
5. Nghe: câu nào cũng được đọc, đúng giọng cloud, đọc hết câu.
6. Để ý riêng cặp này: Kyoko (giọng dự phòng) đánh vần “Anh” thành A-N-H; nghe xem Nanami đọc tên người thế nào.
7. Nhờ một người biết tiếng Nhật đọc bản dịch (nút **Sao chép tất cả**), cho điểm từng câu: hiểu đúng / hiểu được phần chính / sai nghĩa.
8. Bấm **Dừng**, chạy `uv run python eval/latency_report.py "$LOG"`. Cột `pair` là `vi-ja`, `translator` là `m2m100-418m`.

## (q) Việt → Hàn

```sh
LOG=~/gr2_manual/latency_vi_ko_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Bấm kênh **Việt → Hàn** (dòng phụ ghi "Giọng cloud"). Mở **Cài đặt**: hai ô ghi "Theo kênh", dòng dưới ghi **"Việt → Hàn: M2M100-418M, giọng cloud"**. Bấm **Bắt đầu**.
2. Nhật ký kỹ thuật có dòng `Speech:` `ko-KR-SunHiNeural (Edge TTS, …, backup: Yuna (macOS) after 5.5 s without audio)`. Không có băng vàng. Nếu thấy "M2M100-418M chưa được convert trên máy này", dừng lại và convert (README mục 4, bước 4).
3. Đọc 8 câu ở bước 3 của kịch bản (n).
4. Kiểm tra trên màn hình:
   - câu 1 có "Tran Trung Nghia", câu 3 có "Tran Hai Anh" (chữ Latin, không dấu);
   - câu 2 có “하노이 과학기술대학교”, câu 4 có “Vietnam National University, Hanoi”;
   - không có "ZQX", "X1" hay dấu ngoặc vuông ở câu nào, và giọng đọc cũng không đọc ra các chữ đó.
5. Nghe: câu nào cũng được đọc, đúng giọng cloud, đọc hết câu.
6. Để ý riêng cặp này: tiểu từ sau tên trường (은/는, 이/가, 을/를) hay sai: hạn chế đã biết, chỉ cần ghi lại.
7. Nhờ một người biết tiếng Hàn đọc bản dịch (nút **Sao chép tất cả**), cho điểm từng câu: hiểu đúng / hiểu được phần chính / sai nghĩa.
8. Bấm **Dừng**, chạy `uv run python eval/latency_report.py "$LOG"`. Cột `pair` là `vi-ko`, `translator` là `m2m100-418m`.

## (r) Đổi qua lại giữa các cặp mới khi đang chạy

Mục đích: sáu cặp dùng chung một phiên app, đổi cặp không làm kẹt và giọng luôn đúng ngôn ngữ.

```sh
LOG=~/gr2_manual/latency_six_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Bắt đầu với kênh **Việt → Anh**, nói một câu. Lần lượt đổi sang Pháp, Trung, Nhật, Hàn, rồi Anh → Việt, mỗi cặp nói một câu đúng ngôn ngữ nguồn. Không bấm Dừng.
2. Sau mỗi lần đổi: câu đang phát dừng ngay, dải chữ chạy có dòng ngăn mới ("Đổi sang Việt → Pháp"…), câu tiếp theo được đọc bằng ngôn ngữ của cặp mới. Ba ô số liệu ở đáy không về 0: "Số câu đã dịch" đếm tiếp từ lúc bấm Bắt đầu.
3. Lần đầu đổi sang Pháp (nạp NLLB) và sang Trung (nạp M2M100) có thể mất khoảng một giây. Trung → Nhật → Hàn gần như tức thì vì dùng chung M2M100.
4. Dòng dưới hai ô **Bộ dịch** và **Giọng đọc** trong Cài đặt đổi theo kênh: "Việt → Pháp: NLLB-600M, giọng máy tính"; Trung, Nhật, Hàn là M2M100-418M và giọng cloud. Dòng phụ của mỗi kênh trong cột ghi đúng giọng đó.
5. **Mất mạng:** ở cặp Việt → Trung, tắt Wi-Fi, nói 2 câu: Tingting đọc thay, mỗi câu chờ không quá khoảng 5,5 giây cộng thời gian đọc. Đổi sang Việt → Pháp: Thomas đọc như thường. Bật lại Wi-Fi.
6. Bấm **Dừng**. Trong file log, cột `pair` có đủ sáu giá trị.

## (s) Giao diện (theme), bàn phím, cửa sổ Nhật ký kỹ thuật

Mục đích: mục **Giao diện** trong Cài đặt đổi được theme sáng và tối, đi theo macOS khi chọn "Theo hệ thống", và lựa chọn được lưu; dùng được app bằng bàn phím. Không cần Meet và không cần nói. Ảnh để so: `docs/ui/` (ví dụ `full-light-green.png`, `full-dark-green.png`, `settings-dark.png`).

```sh
uv run audio-translator
```

1. Mở **Cài đặt**: mục Giao diện có ba nút **Theo hệ thống / Sáng / Tối**, "Theo hệ thống" đang chọn (lần đầu chạy). App có màu giống chế độ hiện tại của macOS.
2. Bấm **Tối**: cả cửa sổ đổi sang nền tối ngay, chữ vẫn đọc rõ (kể cả chữ xám ở dòng phụ, nút **Sao chép tất cả**, dòng khóa màu vàng khi đang chạy). Bấm **Sáng**: về nền sáng.
3. Bấm **Theo hệ thống**. Mở **Cài đặt hệ thống → Giao diện** của macOS, đổi Sáng ↔ Tối **trong lúc app đang mở**: app đổi theo ngay, không cần mở lại. Chọn **Sáng** trong app rồi đổi macOS sang Tối: app phải **giữ** sáng.
4. **Đổi khi đang chạy:** bấm **Bắt đầu**, mở Cài đặt. Các ô Micro, Đầu ra, Model, Bộ dịch, Giọng đọc, Lọc nhiễu, Chống kẹt bị khóa, có dòng "Đang chạy: thay đổi áp dụng từ lần Bắt đầu sau." Mục Giao diện vẫn bấm được và đổi theme ngay; đèn và câu dịch không bị gián đoạn. Bấm **Dừng**.
5. **Lưu lựa chọn:** chọn **Tối**, đóng app (Cmd+Q), mở lại: app mở bằng theme tối, Cài đặt ghi Tối. (Lựa chọn nằm trong `~/Library/Preferences/com.audio-translator.gui.plist`.) Chọn lại **Theo hệ thống** khi thử xong.
6. **Thanh thu gọn theo theme:** ở theme tối, bấm **Thu gọn**: thanh cũng nền tối. Bấm **Mở rộng**.
7. **Ngăn Cài đặt:** bấm **Cài đặt**: ngăn trượt ra từ bên phải, nút Cài đặt hiện ở trạng thái đang bấm. Đóng lần lượt bằng nút ×, phím **Esc**, và bấm lại nút Cài đặt. Kéo nhỏ cửa sổ: ngăn vẫn bám mép phải.
8. **Bàn phím:** bấm vào nền cửa sổ rồi bấm **Tab** nhiều lần: viền focus đi qua 6 kênh, Cài đặt, Nhật ký kỹ thuật, Bắt đầu, Thu gọn, Sao chép tất cả, Xóa. Đứng ở một kênh, bấm **Space**: kênh được chọn. Đứng ở Cài đặt, bấm Space: ngăn mở, Tab đi tiếp qua các ô trong ngăn; bấm **Esc**: ngăn đóng, focus về nút Cài đặt.
9. **Cửa sổ Nhật ký kỹ thuật:** bấm **Nhật ký kỹ thuật** ở cột trái: một cửa sổ riêng mở ra (kéo đi được, không luôn nổi), có các dòng model/INFO. Đóng nó rồi gây một lỗi (ví dụ chọn Đầu ra là "(chọn đầu ra)" rồi bấm Bắt đầu): băng đỏ hiện, bấm **Chi tiết** thì cửa sổ nhật ký mở lại.
10. **Cỡ nhỏ nhất:** kéo cửa sổ nhỏ hết mức (760×560): đủ 6 kênh, nút Bắt đầu và Thu gọn không bị cắt, ba ô số liệu đủ chữ.
11. **Cửa sổ rất rộng:** phóng to toàn màn hình (nút xanh lá ở góc cửa sổ) khi đã có vài câu, có một câu dài: cột chữ (câu dịch, câu gốc, độ trễ, dòng ngăn, đường kẻ) không rộng quá khoảng 960 px và căn trái, câu dài xuống dòng trong cột; bên phải để trống. Chữ "Xóa" kết thúc thẳng với cột độ trễ; ba ô số liệu ở đáy chia đều trong chiều rộng cột. Thu nhỏ lại: cột co theo cửa sổ như trước. So với `docs/ui/wide-light.png`.
12. **Ba ô số liệu tính cả lượt chạy:** bấm **Bắt đầu** ở kênh Việt → Anh, nói 2 câu; bấm kênh **Việt → Pháp**, nói 1 câu. Sau khi đổi kênh, ba ô không về "–" / 0; sau câu tiếng Pháp, "Số câu đã dịch" là 3 và "Trung vị" tính trên cả ba câu. Rê chuột lên ô **Trung vị**: tooltip "Tính từ lúc bấm Bắt đầu, gồm mọi kênh". Bấm **Xóa**: ba ô về "–", "–", 0; nói 1 câu: 1. Bấm **Dừng**: số liệu vẫn còn. Bấm **Bắt đầu**: ba ô về "–", "–", 0, các câu cũ vẫn còn trên dải chữ.

## (t) Bản .app: cài từ .dmg, mở lần đầu, quyền micro, sáu kênh, rút mạng, rút tai nghe

Mục đích: bản `Audio Translator.app` (cài từ file .dmg, mở bằng bấm đúp) chạy như `uv run`, và độ trễ không kém hơn. Kết quả bước 1–13 quyết định buổi demo 27/12 dùng .app hay `uv run` (cổng 22/12). Bước 14–16 không thuộc cổng: chỉ làm khi còn thời gian.

**Chuẩn bị:**

```sh
cd ~/GR2
uv run --group package python macos_app/build.py
```

- Build phải in "xong" ở bước 8. Ghi lại sha256 của DMG mà lệnh in ra. Cách build và cách tạo chứng chỉ: [docs/build_app.md](build_app.md).
- Tai nghe có micro; BlackHole 2ch đã cài.
- Muốn thấy đúng trạng thái "lần đầu": xóa quyền micro cũ và bản app cũ trong Applications. **Không** xóa `~/.cache/audio-translator`.

```sh
tccutil reset Microphone com.audio-translator.gui
rm -rf "/Applications/Audio Translator.app"
```

- Đóng mọi cửa sổ `uv run audio-translator`.
- Nếu app chưa được ký bằng chứng chỉ "Audio Translator Dev" (build in "giữ chữ ký ad-hoc"): không build lại từ bước 1 tới bước 11, nếu không bước 11 sẽ bị hỏi lại quyền micro.

**Trên tài khoản chính:**

1. Bấm đúp file `dist/AudioTranslator-0.1.0-arm64.dmg`. Cửa sổ có `Audio Translator`, lối tắt Applications và "Đọc trước khi cài.txt" (mở tệp này: chữ tiếng Việt hiện đúng). Kéo app vào Applications, rồi đẩy DMG ra.
2. Mở app từ Launchpad hoặc Finder → Applications. Ghi lại: có hộp Gatekeeper không (trên máy build thì không được có); thời gian từ lúc bấm đúp tới lúc thấy cửa sổ, ở lần mở đầu và lần mở thứ hai (đóng bằng Cmd+Q giữa hai lần, chưa bấm Bắt đầu).
3. Thanh menu ghi "Audio Translator"; Dock có icon xanh hai bong bóng lời thoại; theme đúng lựa chọn "Giao diện" đã lưu khi dùng `uv run`.
4. Cài đặt: Micro là micro của tai nghe, Đầu ra là BlackHole 2ch. Danh sách thiết bị giống kết quả của `uv run audio-translator --cli --list-devices`.
5. Chọn kênh Việt → Anh, bấm **Bắt đầu**. macOS hỏi quyền micro cho "Audio Translator", kèm câu "Audio Translator cần micro để nghe giọng nói và dịch…" → **Cho phép**. Nói "Xin chào các bạn": có bản dịch, giọng Aria đọc. Nếu thanh tín hiệu đứng yên sau khi cho phép thì bấm Dừng rồi Bắt đầu, và ghi lại.
6. Sáu kênh, mỗi kênh 2 câu (dùng câu của (r)), không bấm Dừng:
   - Việt → Anh;
   - Anh → Việt: Linh đọc tiếng Việt đúng dấu (phép kiểm mã hóa chữ của `say` khi app mở bằng Finder);
   - Việt → Pháp: giọng Thomas;
   - Việt → Trung, Nhật, Hàn: giọng Edge.
   Nhật ký kỹ thuật không có dòng "chưa convert", không có dòng báo đang dùng Argos thay NLLB hay M2M100. Không có băng vàng hay băng đỏ.
7. **App Nap:** bấm **Dừng**, rồi Cmd+Q. Mở lại app (không bị hỏi lại quyền micro). Lần mở này ghi một file latency mới, và lần Bắt đầu đầu tiên của nó là phiên 1. Cài đặt → Giọng đọc → **Giọng máy tính (offline, nhanh)** (Việt → Anh khi đó đọc bằng Samantha). Bấm **Bắt đầu** ở kênh Việt → Anh. Đưa Chrome lên trước, che kín app trong 5 phút; trong lúc đó nói 10 câu của (a). Bấm **Dừng**. P50 của `processing_ms` của phiên này (bước 12 chỉ cách đọc) nằm trong ±10 % so với các lượt .app ở bước 13 (cùng giọng máy tính, app không bị che). Đặt lại Giọng đọc về giọng của kênh.
8. **Rút mạng:** bấm Bắt đầu ở kênh Việt → Anh (giọng cloud), tắt Wi-Fi: câu tiếp theo được đọc bằng Samantha, Nhật ký ghi giọng dự phòng. Bật Wi-Fi lại: Aria đọc lại như cũ (giống (l)).
9. **Rút tai nghe** khi đang chạy: trong khoảng 2 giây hiện băng đỏ "Thiết bị '…' ngừng hoạt động – cắm lại rồi bấm Bắt đầu", trạng thái về "Đã dừng". Cắm lại, chờ 3 giây, bấm Bắt đầu: app chạy tiếp.
10. Bấm **Cmd+Q** khi đang chạy: app đóng trong vài giây; Activity Monitor không còn tiến trình "Audio Translator".
11. Mở lại app: **không** bị hỏi lại quyền micro. Bấm Bắt đầu, nói một câu, bấm Dừng, Cmd+Q.
12. **Nhật ký:** trong `~/Library/Logs/Audio Translator/` có `app.log` và ba file `latency_*.csv`, mỗi lần mở có bấm Bắt đầu một file: bước 2–6, bước 7–10, bước 11. `app.log` có các dòng `===` (một dòng cho mỗi lần mở) và dòng `models: có …`, không có chữ "Traceback".

    ```sh
    ls -lt ~/Library/Logs/"Audio Translator"/
    grep -c Traceback ~/Library/Logs/"Audio Translator"/app.log
    uv run python -c "import csv, sys; print(sorted({r['pair'] for r in csv.DictReader(open(sys.argv[1]))}))" ~/Library/Logs/"Audio Translator"/latency_<file của bước 2–6>.csv
    uv run python eval/latency_report.py ~/Library/Logs/"Audio Translator"/latency_<file của bước 7–10>.csv --session 1
    ```

    - `grep -c` in `0`.
    - Lệnh thứ ba in đủ sáu cặp: `['en-vi', 'vi-en', 'vi-fr', 'vi-ja', 'vi-ko', 'vi-zh']`.
    - Lệnh cuối in P50 của `processing_ms` cho bước 7 (10 câu khi app bị che).

13. **So độ trễ .app với `uv run`.** Edge trả lời nhanh hơn với câu đã từng đọc và dao động mạnh, nên không so bằng giọng cloud. Cách so cố định:
    - **Cả hai bên dùng giọng máy tính:** Cài đặt → Giọng đọc → "Giọng máy tính (offline, nhanh)"; kênh Việt → Anh đọc bằng Samantha. Lựa chọn này mất khi đóng app, nên đặt lại ở mỗi lượt.
    - **Bốn lượt xen kẽ:** `uv run` → .app → `uv run` → .app. Mỗi lượt 10 câu của (a), kênh Việt → Anh, cùng micro, cùng chỗ ngồi, một phiên (Bắt đầu một lần, Dừng một lần), rồi Cmd+Q.
    - Lượt `uv run` (mỗi lượt một file log riêng; lượt thứ hai dùng tên `pkg_uv2_…`):

    ```sh
    LOG=~/gr2_manual/pkg_uv1_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
    uv run audio-translator --latency-log "$LOG"
    ```

    - Lượt .app: mở app từ Applications. App tự ghi một file `latency_<ngày_giờ>.csv` mới.
    - So bằng `eval/latency_report.py`, gộp hai lượt của mỗi bên:

    ```sh
    uv run python eval/latency_report.py ~/gr2_manual/pkg_uv1_<ngày_giờ>.csv ~/gr2_manual/pkg_uv2_<ngày_giờ>.csv
    uv run python eval/latency_report.py ~/Library/Logs/"Audio Translator"/latency_<lượt .app 1>.csv ~/Library/Logs/"Audio Translator"/latency_<lượt .app 2>.csv
    ```

    - **Đạt** khi P50 của `e2e_ms` **và** P50 của `processing_ms` (= `e2e_ms` − `playout_wait_ms`) của .app đều nằm trong ±10 % so với `uv run`. Ghi cả bốn số vào bảng (t), kèm P50 của từng lượt (chạy `latency_report` cho từng file) để thấy độ dao động.

**Trên một tài khoản macOS mới** (mô phỏng máy mới). Bước 14–16 không thuộc cổng 22/12; chỉ làm khi còn thời gian:

14. Ở tài khoản chính, chép DMG vào `/Users/Shared`. Đăng nhập tài khoản mới, chép DMG về Downloads của tài khoản đó và gắn quarantine như file tải về (hai lệnh dưới). Mở DMG, kéo app vào `~/Applications`, rồi mở: macOS chặn. Làm theo mục 2 của "Đọc trước khi cài" (nút "Vẫn mở") và ghi lại đúng chữ hiện trên macOS.

    ```sh
    cp /Users/Shared/AudioTranslator-0.1.0-arm64.dmg ~/Downloads/
    xattr -w com.apple.quarantine "0081;$(printf %x $(date +%s));Safari;" ~/Downloads/AudioTranslator-0.1.0-arm64.dmg
    ```

15. Tài khoản mới chưa có `~/.cache`. App vẫn mở được. Chọn Việt → Anh, bấm Bắt đầu: hiện dòng đỏ báo `phowhisper-small` chưa convert và đang dùng tạm `small`; app tự tải `small` và Argos vi→en, rồi dịch được. Ghi thời gian tải. Kết quả phải khớp với mục 4 của "Đọc trước khi cài".
16. Xóa tài khoản thử (Cài đặt hệ thống → Người dùng & Nhóm).


## (u) Tai nghe Bluetooth rớt rồi nối lại

Mục đích: mỗi lần bấm Bắt đầu, app đọc lại danh sách thiết bị của macOS (khởi động lại PortAudio). Tai nghe nối lại sau khi rớt vì thế mở được ngay, không phải Cmd+Q. Trước đây, ở (t) bước 9, việc này lỗi `PaErrorCode -9986`. Mở Cài đặt lúc đang dừng cũng đọc lại danh sách Micro và Đầu ra. Làm bằng `uv run` trước. Với .app: build lại, cài lại, rồi làm (t) bước 9–11.

**Chuẩn bị:** tai nghe Bluetooth có micro (AirPods), BlackHole 2ch. Chạy trong app Terminal:

```sh
cd ~/GR2
LOG=~/gr2_manual/latency_reconnect_$(date +%Y%m%d_%H%M).csv; echo "$LOG"
uv run audio-translator --latency-log "$LOG"
```

1. Nối tai nghe. Trong Cài đặt: Micro là tai nghe, Đầu ra là BlackHole 2ch. Chọn kênh Việt → Anh, bấm **Bắt đầu**, nói một câu: có bản dịch. Nhật ký kỹ thuật có dòng `Audio devices refreshed (… ms)`.
2. Ngắt tai nghe khi đang chạy (cất vào hộp, hoặc ngắt kết nối trong menu Bluetooth). Trong khoảng 2 giây hiện băng đỏ "Thiết bị '…' ngừng hoạt động", trạng thái về "Đã dừng".
3. Nối lại, chờ 3 giây, bấm **Bắt đầu** (không đóng app): app chạy. Nói một câu: có bản dịch. Không có dòng `PaErrorCode`.
4. Làm lại bước 2, nhưng bấm Bắt đầu ngay khi vừa nối lại (chưa tới 1 giây). Kết quả là một trong hai:
   - app chạy;
   - hoặc hiện băng đỏ, ví dụ "Chưa thấy thiết bị '…' – kết nối lại, chờ vài giây rồi bấm Bắt đầu" (ghi lại đúng chữ). Chờ vài giây rồi bấm lại: app chạy.

   App không được treo hay sập.
5. Bấm **Dừng**. Ngắt tai nghe, mở Cài đặt: ô Micro vẫn ghi tên tai nghe, có thêm "(không thấy)". Đóng Cài đặt. Nối lại, chờ 3 giây, mở lại Cài đặt: tên tai nghe không còn "(không thấy)".
6. Bấm Cmd+Q. Ngắt tai nghe, rồi mở lại app (hai lệnh `LOG=…` và `uv run …` như trên, để có file log mới). Nối tai nghe, chờ 3 giây, mở Cài đặt: tai nghe có trong danh sách Micro, không phải mở lại app. Chọn nó, bấm Bắt đầu, nói một câu.
7. Đổi qua lại ba kênh khi đang chạy (Việt → Anh, Anh → Việt, Việt → Pháp):
   - nhanh như ở (r);
   - mỗi lần đổi kênh, Nhật ký **không** có thêm dòng `Audio devices refreshed`.
8. Bấm Bắt đầu rồi Dừng bốn lần liền nhau, rồi Cmd+Q: app không treo, và lệnh `pgrep -fl audio-translator` không in gì.
9. Terminal không có chữ `Traceback`. Ghi lại các số ms của những dòng `Audio devices refreshed` (thời gian này cộng vào lúc Bắt đầu, không cộng vào độ trễ của câu).

**.app:**
- Build lại từ nhánh này bằng cùng chứng chỉ "Audio Translator Dev", nên không bị hỏi lại quyền micro.
- Cài lại từ DMG như (t) bước 1.
- Làm (t) bước 9–11. Ở bước 9, cắm lại rồi bấm Bắt đầu thì chạy, không phải Cmd+Q.
- `app.log` không có Traceback.

---

## Bảng kết quả (chép thành `~/gr2_manual/ket_qua.md` và điền)

```markdown
# Kết quả thử thật – <ngày>
Máy: <MacBook ...>, mạng: <wifi ...>, micro: <micro Mac / tai nghe ...>
Nguồn nhiễu ở (c): <...>

## (a) CLI
| # | Câu đã nói | VI app nhận (terminal) | EN nghe được | Đúng nghĩa? (Đ / 1 phần / S) | Ghi chú |
|---|---|---|---|---|---|
| 1 | Xin chào, hôm nay bạn có khỏe không? | | | | |
| … | | | | | |

## (b) Meet
| # | Câu đã nói | EN điện thoại nghe được | Đúng nghĩa? | Nghe có rõ không? | Ghi chú |
|---|---|---|---|---|---|

## (c) Ồn
- 60 giây im lặng: số câu bị phát ra = <n>; nội dung: <...>
| # | Câu đã nói | VI app nhận | EN nghe được | Đúng nghĩa? | Ghi chú |
|---|---|---|---|---|---|

## (d) Đèn báo
| Bước | Kỳ vọng | Đèn thật sự hiện (màu, chữ, lúc nào) | Đúng? |
|---|---|---|---|
| 1. Câu rất dài | vàng ~8 s, đỏ ~12 s, cắt ở 15 s | | |
| 2. Nói liên tục | vàng/đỏ "Đang xử lý…", về xanh khi dừng | | |
| 3. Chờ phát | vàng/đỏ "Đang phát bản dịch…" khi câu ngắn chờ | | |
| 4. Âm không rõ | vàng "nghe không rõ" ~4 s | | |
| 5. Dừng / Bắt đầu | xám, rồi xanh | | |
- Đèn có lúc nào nhấp nháy khó chịu không? <...>
- Chữ trên đèn có đọc kịp khi đang nói không? <...>

## (e) Ô chống kẹt trên giao diện
| Bước | Kỳ vọng | Thực tế | Đúng? |
|---|---|---|---|
| 1. Mở app | ô tắt, tooltip đọc được | | |
| 2–4. Ba phiên tắt → bật → tắt | ô bị khóa khi chạy; không nạp lại model | | |
| 5. `latency_report` | `anti-stall per session: 1=off, 2=c4b, 3=off` | | |
| 6. `--asr-anti-stall c4a` | ô đã chọn; báo cáo ghi `anti_stall=c4a` | | |

## (f) Chế độ thu gọn
| Bước | Kỳ vọng | Thực tế | Đúng? |
|---|---|---|---|
| 2. Vị trí lần đầu | góc trên bên phải, không che thanh điều khiển Meet | | |
| 4. Meet cửa sổ thường | thanh thu gọn vẫn nằm trên Meet | | |
| 5. Meet toàn màn hình | (ghi lại: hiện / bị che) | | |
| 6. Dừng / Mở rộng | dừng được, cửa sổ chính có đủ câu | | |
| 7. Cmd+Q khi thu gọn | app tắt hẳn | | |

## (h) Chữ đầu câu
| Câu | 600 ms: VI app nhận | Chữ đầu đúng? | 300 ms: VI app nhận | Chữ đầu đúng? |
|---|---|---|---|---|
| Âm thầm chắt chiu… | | | | |
| Mặc dù trời mưa… | | | | |
| Không nên chỉ dựa… | | | | |
| Màu son này… | | | | |
| Nó liên quan… | | | | |
| Vì vậy chúng ta… | | | | |

## (i) Anh → Việt
| # | Câu đã nói | EN app nhận | VI nghe được | Đúng nghĩa? | Tên riêng đúng? | Ghi chú |
|---|---|---|---|---|---|---|
| 1 | Hello everyone, my name is Tran Trung Nghia. | | | | | |
| … | | | | | | |
- Câu ngắn (Thank you., Okay., Yes., No., Bye., Sorry?, Really?, Good morning.): bị bỏ = <câu nào, lý do trong `detail`>
- 60 giây im lặng có ồn: số câu bị đọc ra = <n>; nội dung: <...>
- Giọng Linh (mặc định): dễ nghe không: <...>; câu bị mất: <n>; dòng `Speech:` đúng? <có/không>
- Tên riêng (bước 9):

| Cách | Tên đúng / 8 (b) | Dòng `name check` accepted / rejected | Tên sai ở 5 câu bẫy (c) | `asr_verify_ms` câu kích hoạt | Câu `skipped` khi nói liền (e) | Tên khi im lặng (f) | Câu mất hết chữ / 3 (g) |
|---|---|---|---|---|---|---|---|
| verify (mặc định) | | | | | | | |
| off (h) | | – | | – | – | | |
| verify_all (h, nếu thử) | | | | | | | |

## (j) Đổi cặp
| Bước | Kỳ vọng | Thực tế | Đúng? |
|---|---|---|---|
| 2. Đổi khi đang phát | câu đang phát dừng ngay; cột kênh khóa; dòng ngăn "Đổi sang …" | | |
| 2. Lần đổi đầu | "Đang tải model…", đèn xám rồi xanh | | |
| 3. Câu tiếng Anh | điện thoại nghe tiếng Việt | | |
| 4. Đổi qua lại | nhanh, không tải lại model | | |
| 5. Rút thiết bị | báo đỏ, Đã dừng, chạy lại được | | |
| 6. Dòng `Speech:`, dòng phụ của kênh, dòng trong Cài đặt | Aria + Samantha / Linh theo cặp | | |
| 7. `latency_report` / cột `pair` | mỗi phiên đúng cặp | | |

## (k) Đổi giọng đọc
| Bước | Kỳ vọng | Thực tế | Đúng? |
|---|---|---|---|
| 1. "Theo kênh" khi chưa chọn | Việt → Anh: cloud; Anh → Việt: máy tính | | |
| 2. Giọng cloud ở Anh → Việt | `Speech:` HoaiMy + backup Linh; ô khóa khi chạy | | |
| 3. Linh đọc thay | số câu = <n>; mỗi câu khoảng 3,5 s, có câu 6–7 s | | |
| 4. Lựa chọn giữ khi đổi cặp; giọng máy tính ở Việt → Anh | Samantha | | |
| 5. Mở lại app | về "Theo kênh" | | |
| 6. Thiếu giọng (tùy chọn) | băng vàng một lần | | |
- Đổi giọng giữa các câu (HoaiMy ↔ Linh) có khó chịu không: <...>

## (l) Rút mạng giữa chừng
| Bước | Kỳ vọng | Thực tế | Đúng? |
|---|---|---|---|
| 2. Việt → Anh, mất mạng | Samantha đọc mọi câu; đèn không vàng vì giọng đọc | | |
| 2. Thời gian tới lúc nghe Samantha | <giây, từng câu> | | |
| 3. Anh → Việt, mất mạng | Linh đọc như thường | | |
| 4. Có mạng lại | Aria đọc lại | | |

## (n)–(q) Việt → Pháp, Trung, Nhật, Hàn
| Cặp | Số câu đọc được / 8 | Tên đúng (câu 1–4) | Chữ giữ chỗ lọt ra? | Người biết tiếng: đúng / phần chính / sai | Trung vị `e2e_ms` | Ghi chú |
|---|---|---|---|---|---|---|
| Pháp | | | | | | |
| Trung | | | | | | chữ phồn thể ở câu: |
| Nhật | | | | | | |
| Hàn | | | | | | |

## (r) Đổi qua lại sáu cặp
| Bước | Kỳ vọng | Thực tế | Đúng? |
|---|---|---|---|
| 2. Mỗi lần đổi | câu đang phát dừng; câu sau đúng ngôn ngữ | | |
| 3. Thời gian đổi | lần đầu khoảng 1 s, sau đó tức thì | | |
| 4. Dòng "{cặp}: {bộ dịch}, {giọng}" | đi theo kênh | | |
| 5. Mất mạng | Tingting đọc thay, chờ tối đa khoảng 5,5 s | | |

## (s) Giao diện, bàn phím, nhật ký
| Bước | Kỳ vọng | Thực tế | Đúng? |
|---|---|---|---|
| 2. Sáng / Tối | đổi ngay, chữ đọc rõ ở cả hai | | |
| 3. Theo hệ thống | đổi theo macOS khi app đang mở; Sáng thì giữ sáng | | |
| 4. Đổi khi đang chạy | các ô xử lý khóa, Giao diện vẫn đổi được | | |
| 5. Mở lại app | giữ lựa chọn | | |
| 7. Ngăn Cài đặt | trượt ra; đóng bằng ×, Esc, nút Cài đặt | | |
| 8. Bàn phím | Tab có viền focus đúng thứ tự; Space; Esc | | |
| 9. Nhật ký kỹ thuật | cửa sổ riêng; Chi tiết mở nó | | |
| 10. Cỡ nhỏ nhất | không vỡ bố cục | | |
| 11. Toàn màn hình | cột chữ khoảng 960 px, căn trái; nút và ô số liệu thẳng theo cột; thu nhỏ thì co theo | | |
| 12. Ba ô số liệu | đổi kênh không đặt lại (3 câu ở hai kênh: 3); Xóa và Bắt đầu đặt lại; Dừng giữ nguyên | | |
- Theme nào dễ nhìn hơn khi chiếu lên máy chiếu: <...>

## (t) Bản .app
sha256 của DMG: <...>; chữ ký: <chứng chỉ "Audio Translator Dev" / ad-hoc>
| Bước | Kỳ vọng | Thực tế | Đúng? |
|---|---|---|---|
| 1. DMG | app, lối tắt Applications, "Đọc trước khi cài" đọc được | | |
| 2. Mở lần đầu | không có hộp Gatekeeper; thời gian tới cửa sổ: lần 1 / lần 2 | | |
| 3. Tên, icon, theme | "Audio Translator", icon xanh, đúng theme đã lưu | | |
| 4. Thiết bị | giống `--list-devices` | | |
| 5. Quyền micro | hỏi ở lần Bắt đầu đầu tiên; cho phép xong là nghe được | | |
| 6. Sáu kênh | đúng giọng; Linh đúng dấu; không "chưa convert" | | |
| 7. App Nap | P50 `processing_ms` khi bị che: <...> ms; so với bước 13: <...> % | | |
| 8. Rút mạng | Samantha đọc thay; có mạng lại thì Aria | | |
| 9. Rút tai nghe | băng đỏ trong khoảng 2 s; cắm lại chạy tiếp | | |
| 10. Cmd+Q | đóng trong vài giây, không còn tiến trình | | |
| 11. Mở lại | không hỏi lại quyền micro | | |
| 12. Nhật ký | `app.log` không có Traceback; ba file latency; đủ sáu cặp | | |
| 14. Tài khoản mới: Gatekeeper | chữ trên hộp chặn: <...> | | |
| 15. Tài khoản mới: thiếu model | dòng đỏ, tự tải `small` và Argos, dịch được; thời gian tải: <...> | | |

| Bước 13 (giọng máy tính, Việt → Anh, 10 câu mỗi lượt) | P50 `e2e_ms` | P50 `processing_ms` |
|---|---|---|
| `uv run` lượt 1 | | |
| .app lượt 1 | | |
| `uv run` lượt 2 | | |
| .app lượt 2 | | |
| `uv run` gộp hai lượt | | |
| .app gộp hai lượt | | |
| Chênh lệch .app so với `uv run` (đạt khi cả hai trong ±10 %) | | |

## (u) Tai nghe nối lại
| Bước | Kỳ vọng | Thực tế | Đúng? |
|---|---|---|---|
| 1. Bắt đầu | dòng `Audio devices refreshed (… ms)`; có bản dịch | | |
| 2. Ngắt khi đang chạy | băng đỏ trong khoảng 2 s; "Đã dừng" | | |
| 3. Nối lại, Bắt đầu | chạy, có bản dịch, không phải Cmd+Q | | |
| 4. Bắt đầu ngay khi vừa nối | chạy; hoặc băng đỏ (chữ: <...>), bấm lại thì chạy; không treo | | |
| 5. Cài đặt khi ngắt / khi nối lại | "(không thấy)"; nối lại thì hết | | |
| 6. Mở app khi chưa nối | nối xong, mở Cài đặt là thấy tai nghe | | |
| 7. Đổi kênh | nhanh như (r); không có dòng làm mới khi đổi kênh | | |
| 8. Bắt đầu/Dừng bốn lần, Cmd+Q | không treo, không còn tiến trình | | |
| 9. Thời gian làm mới | <...> ms | | |
| .app: (t) bước 9–11 | cắm lại chạy tiếp; Cmd+Q đóng; không hỏi lại quyền micro | | |

## Nhận xét chung
- Câu bị lặp hai lần (vòng lặp âm thanh)? <có/không>
- Cảm nhận độ trễ khi gọi: <...>
- Lỗi hoặc cảnh báo lạ trên màn hình: <...>
```

## Gửi lại

1. `~/gr2_manual/latency_cli_<ngày_giờ>.csv`
2. `~/gr2_manual/latency_meet_<ngày_giờ>.csv`
3. `~/gr2_manual/latency_noisy_<ngày_giờ>.csv`
4. `~/gr2_manual/latency_light_<ngày_giờ>.csv`
5. `~/gr2_manual/latency_cap_<ngày_giờ>.csv` (nếu làm (e))
6. `~/gr2_manual/latency_compact_<ngày_giờ>.csv` (kịch bản (f)); `latency_antistall_gui_<ngày_giờ>.csv` nếu làm phần ô chống kẹt của (e)
7. `~/gr2_manual/latency_preroll600_<ngày_giờ>.csv` và `latency_preroll300_<ngày_giờ>.csv` (kịch bản (h))
8. `~/gr2_manual/latency_en_vi_<ngày_giờ>.csv` (kịch bản (i)) và `latency_switch_<ngày_giờ>.csv` (kịch bản (j))
9. `~/gr2_manual/latency_voice_<ngày_giờ>.csv` (kịch bản (k)) và `latency_offline_<ngày_giờ>.csv` (kịch bản (l))
10. `~/gr2_manual/latency_vi_fr_…`, `latency_vi_zh_…`, `latency_vi_ja_…`, `latency_vi_ko_<ngày_giờ>.csv` (kịch bản (n)–(q)) và `latency_six_<ngày_giờ>.csv` (kịch bản (r))
11. Kịch bản (t): thư mục `~/Library/Logs/Audio Translator/` (gồm `app.log` và các file `latency_*.csv`), `~/gr2_manual/pkg_uv1_<ngày_giờ>.csv`, `~/gr2_manual/pkg_uv2_<ngày_giờ>.csv`, ảnh chụp hộp hỏi quyền micro (và hộp Gatekeeper nếu làm bước 14)
12. `~/gr2_manual/latency_reconnect_<ngày_giờ>.csv` (kịch bản (u), mỗi lần mở một file)
13. `~/gr2_manual/ket_qua.md` (bảng đã điền)

`ls -lt ~/gr2_manual/` liệt kê các file, mới nhất ở trên.

Các file CSV chứa nguyên văn chữ bạn nói, nên **không commit chúng vào repo**. Gửi cho tôi đường dẫn là được; tôi sẽ đọc, phân tích và đưa các số đã tổng hợp vào `results/` và README.
