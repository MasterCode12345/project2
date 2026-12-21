# Checklist buổi demo

Dùng cho buổi demo trước giảng viên: chuẩn bị, kịch bản khoảng 7 phút, và cách xử lý khi có sự cố. Mọi lệnh chạy trong thư mục repo (`~/GR2`) và dán thẳng được vào zsh, vì không có chú thích `#` trong khối lệnh. Cài đặt từ đầu: mục 4 của [README.md](../README.md).

App mở được theo hai cách (mục A15): **bản .app** (`Audio Translator` trong Applications, mở bằng bấm đúp), hoặc **`uv run`** trong Terminal. **Demo mở bằng .app; `uv run` để dự phòng tại chỗ** (mục C8). Quyết định ngày 21/12, sau kịch bản (t) trong [docs/manual_test.md](manual_test.md):
- (t) bước 1–13 đạt, trừ phần nối lại tai nghe ở bước 9.
- Lỗi đó nằm trong `src/`, chung cho cả `uv run`; đã sửa ở `fix/device-reconnect`.
- Thử lại đạt: (u) bằng `uv run`, và (t) bước 9–11 bằng .app mới.

Cách bố trí: Mac chạy app và Google Meet. Một **điện thoại** vào cùng cuộc họp, tắt micro, bật loa, để mọi người nghe được bản dịch như người ở đầu bên kia.

App có 6 cặp ngôn ngữ. Kịch bản dùng 4 cặp in đậm:

| Cặp | Dịch | Giọng đọc | Giọng đọc cần mạng? |
|---|---|---|---|
| **Việt → Anh** | Argos | Aria (cloud) | có; lỗi thì Samantha của macOS đọc thay |
| **Anh → Việt** | Argos | Linh (macOS) | không |
| **Việt → Pháp** | NLLB-600M | Thomas (macOS) | không |
| **Việt → Trung** | M2M100 | Xiaoxiao (cloud) | có; lỗi thì Tingting đọc thay |
| Việt → Nhật / Hàn | M2M100 | Nanami / SunHi (cloud) | có; lỗi thì Kyoko / Yuna đọc thay |

Kịch bản làm đủ các việc trong slide định hướng:

| Yêu cầu của slide | Bước |
|---|---|
| Chọn micro và cặp ngôn ngữ | 1 |
| Nói các câu đã chuẩn bị | 2 |
| Người bên kia nghe qua chat | 2, 3, 4 (điện thoại trong Meet) |
| Thử đổi ngôn ngữ | 3 |
| Dừng phiên | 5 |
| Rút thiết bị | 7 |
| *Thêm:* chế độ thu gọn, đèn báo | 4 |
| *Thêm:* mất mạng giữa chừng | 6 |

## A. Trước buổi demo

### Hôm trước

1. Cập nhật `main` và thư viện:
   ```sh
   cd ~/GR2
   git switch main
   git pull
   uv sync
   ```
2. Chạy test. Kết quả phải không có `failed`; con số cỡ 968 passed (966 passed, 2 skipped nếu chưa có model PhoWhisper hoặc dữ liệu VIVOS).
   ```sh
   uv run --group eval pytest -q
   ```
3. Kiểm tra model nhận dạng và các cặp. `phowhisper-small` và `small.en` phải ghi `downloaded`; cả 6 cặp phải ghi `ready`.
   ```sh
   uv run audio-translator --cli --list-models
   uv run audio-translator --cli --list-pairs
   ```
4. Kiểm tra các model đã convert. Phải thấy `phowhisper-small-ct2`, `vibert-capu-ct2`, `nllb-600m-ct2` và `m2m100-418m-ct2`. Thiếu cái nào thì xem mục C5.
   ```sh
   ls ~/.cache/audio-translator/models
   ```
5. Kiểm tra giọng của macOS. Phải có đủ Linh, Samantha, Thomas, Tingting, Kyoko và Yuna (một giọng có thể in hai lần).
   ```sh
   say -v '?' | grep -E '^(Linh|Samantha|Thomas|Tingting|Kyoko|Yuna) '
   ```
   Thiếu thì cài trong Cài đặt hệ thống → Trợ năng (Accessibility) → Spoken Content → System Voice → Manage Voices.
6. Kiểm tra thiết bị: phải có **BlackHole 2ch** ở cả Input lẫn Output. Nếu không, khởi động lại máy; vẫn không có thì cài lại bằng `brew install blackhole-2ch`.
   ```sh
   uv run audio-translator --cli --list-devices
   ```
7. Kiểm tra giọng cloud. Lệnh phải in hai dòng `TTS OK`.
   ```sh
   uv run python -c "from audio_translator.tts import EdgeTTS; [print('TTS OK:', v, round(len(a) / r, 1), 's') for v, t in (('en-US-AriaNeural', 'Hello, this is a test.'), ('zh-CN-XiaoxiaoNeural', '你好。')) for a, r in [EdgeTTS(v).synthesize(t)]]"
   ```
8. Chuẩn bị mạng dự phòng: bật sẵn điểm phát Wi-Fi trên điện thoại, và đã thử kết nối Mac vào đó một lần.
9. **Tập đủ kịch bản ít nhất một lần, bằng chính giọng mình, đúng tai nghe, mở bằng .app.** Bước 7 (rút micro) đã thử thật ngày 21/12 với tai nghe Bluetooth, bằng cả .app và `uv run`: nối lại, chờ 3 giây, bấm Bắt đầu là chạy. Bước 6 (mất mạng) đã có trong log app thật ngày 06/12, 11/12 và 21/12.
10. **Quay màn hình lượt tập** (QuickTime hoặc Cmd+Shift+5) và giữ file này làm phương án cuối cùng (mục C8).

### Ngay trước buổi demo

11. **Tai nghe có micro:** cắm và nghe thử. Dùng tai nghe để micro không thu lại tiếng người bên kia, nếu không một câu có thể bị dịch hai lần.
    - **AirPods (Bluetooth):** tắt Bluetooth trên iPhone trong suốt buổi demo. Nếu không, AirPods có thể tự chuyển sang iPhone; khi đó app báo "Chưa thấy thiết bị '…'", và ô Micro ghi "(không thấy)".
    - **Nối AirPods vào Mac trước khi mở Cài đặt** (menu Bluetooth của Mac phải ghi đã kết nối). Nếu đã mở Cài đặt từ trước thì đóng rồi mở lại, để danh sách được đọc lại.
    - Điện thoại vẫn vào Meet được khi tắt Bluetooth, vì Meet dùng Wi-Fi hay 4G. Điểm phát dự phòng (mục A8) cũng vẫn dùng được, nhưng Mac phải vào nó như một mạng Wi-Fi thường, bằng mật khẩu. Không dùng được kiểu nối nhanh qua iCloud, vì kiểu đó cần Bluetooth.
12. **macOS:** Cài đặt hệ thống → Âm thanh → Đầu vào phải là micro thật, **không phải BlackHole**.
13. **Đóng ứng dụng nặng**: Docker, Xcode, IDE lớn, trình duyệt nhiều tab; chỉ giữ Chrome với Meet. Cắm sạc và tắt Chế độ nguồn điện thấp: nhận dạng chạy trên CPU, máy hạ xung là chậm ngay.
14. Bật **Không làm phiền** để thông báo không hiện lên giữa buổi.
15. **Cắm tai nghe rồi mới mở app.** Nếu cắm sau khi đã mở app thì mở Cài đặt: lúc app đang dừng, mỗi lần mở Cài đặt là danh sách thiết bị được đọc lại. Chỉ mở một bản: .app hoặc `uv run`, không mở cả hai.
    - **Cách A, bản .app** (cách chính): bấm đúp `Audio Translator` trong Applications (hoặc trên Dock).
      - **Bản build cuối:** từ `main` `718c828`, build ngày 21/12, DMG sha256 `66e992f43b19021900317b240d3732cebe0fe231265d8ffd01b03cc4dc5efc20`. Bản này đã cài và đã được cấp quyền micro trên máy demo. Bản sao của DMG ở `~/gr2_manual/backup_718c828/`. **Không build lại.**
      - Bản này ký bằng chứng chỉ "Audio Translator Dev", nên cài lại cùng DMG cũng không bị hỏi lại quyền micro (đã thử ngày 21/12).
      - Không cần đặt tên log: mỗi lần mở, app tự ghi `~/Library/Logs/Audio Translator/latency_<ngày_giờ>.csv`. Nhật ký của app nằm trong `app.log` cùng thư mục.
    - **Cách B, `uv run`** (dự phòng của cách A), với tên log có ngày giờ để không ghi đè log cũ:
      ```sh
      mkdir -p ~/gr2_manual
      LOG=~/gr2_manual/demo_$(date +%Y%m%d_%H%M).csv
      echo "$LOG"
      uv run audio-translator --latency-log "$LOG"
      ```
16. Trong app → **Cài đặt**:
    - Micro: chọn **đúng tên micro của tai nghe**, không để "(Mặc định của hệ thống)". Bước 7 rút chính micro này, và app chỉ báo lỗi khi thiết bị *đang dùng* bị rút.
    - Đầu ra (micro ảo): **BlackHole 2ch**.
    - Bộ dịch, Giọng đọc: để **"Theo kênh"**, để mỗi cặp tự dùng mặc định của nó (dòng dưới hai ô ghi kênh đang chọn dùng gì, ví dụ "Việt → Anh: Argos, giọng cloud"). Đã chọn tay thì lựa chọn đó áp dụng cho mọi cặp; đóng app mở lại là về "Theo kênh".
    - Ô **Chống kẹt nhận dạng** đang tắt.
    - **Giao diện:** chọn **Sáng** nếu chiếu lên máy chiếu (theme sáng dễ đọc hơn trên máy chiếu và không phụ thuộc chế độ của macOS lúc demo); trình bày trên màn hình Mac thì để **Theo hệ thống** cũng được. Lựa chọn này được lưu, mở lại app vẫn còn. Đổi được cả khi đang chạy nếu cần.
    - Đóng ngăn Cài đặt (nút ×, hoặc phím Esc).
17. **Khởi động cả 4 cặp, rồi giữ app mở tới lúc demo.** Ở cột **Kênh ngôn ngữ**, bấm kênh **Việt → Anh**, bấm **Bắt đầu**, nói "Xin chào" và chờ có bản dịch. Bấm kênh Việt → Pháp, rồi Việt → Trung, mỗi kênh nói một câu. Bấm kênh **Anh → Việt**, nói "Hello everyone". Cuối cùng bấm lại kênh Việt → Anh và bấm **Dừng**.
    - Lần đổi đầu tiên phải nạp model: khoảng 0,4–0,8 s, riêng Anh → Việt 1,3–5,7 s. Các lần sau không quá 0,44 s.
    - Không được có băng vàng hay băng đỏ nào.
18. **Meet** (Chrome, cửa sổ thường, **không** toàn màn hình): ⋮ → Cài đặt → Âm thanh:
    - Micrô = **BlackHole 2ch**;
    - Loa = tai nghe;
    - tắt lọc tạp âm nếu có.
19. **Điện thoại** vào cùng cuộc họp, tắt micro của điện thoại, bật loa vừa đủ nghe, để xa Mac.
20. **Cho bước 6:** mở **QuickTime Player** → Tệp → New Audio Recording (bản ghi âm thanh mới), bấm mũi tên cạnh nút ghi, chọn **BlackHole 2ch**. Ghi thử 3 giây để macOS hỏi quyền micro ngay bây giờ, rồi để cửa sổ đó mở.

## B. Kịch bản demo (khoảng 7 phút)

Đọc tự nhiên, nghỉ khoảng 2 giây giữa các câu. Điện thoại phát bản dịch khoảng 3–4 giây sau mỗi câu.

Các câu dưới đây đã chạy thử qua đúng pipeline của app ngày 11/12, nhưng bằng **giọng đọc của macOS**, không phải giọng người. Cột "App dịch ra" là kết quả của lần đó; với giọng thật, chữ có thể hơi khác.

| Thời gian | Bước |
|---|---|
| 0:00–0:30 | 1. Giới thiệu, chọn micro và cặp |
| 0:30–1:45 | 2. Việt → Anh qua Meet, có tên riêng |
| 1:45–3:15 | 3. Đổi cặp khi đang chạy: Pháp, Trung, rồi Anh → Việt |
| 3:15–4:30 | 4. Chế độ thu gọn và đèn báo |
| 4:30–4:45 | 5. Dừng phiên |
| 4:45–6:00 | 6. Tắt Wi-Fi (ngoài Meet) |
| 6:00–7:00 | 7. Rút micro, cắm lại, kết thúc |

Nếu thiếu thời gian, bỏ câu cuối của bước 2 và câu tiếng Trung ở bước 3. Không bỏ bước 5 và 7, vì slide yêu cầu.

### 1. Giới thiệu, chọn micro và cặp (0:00–0:30)

- Cửa sổ đầy đủ đang mở. Nói luồng xử lý: micro → nhận dạng → khôi phục dấu câu → dịch → giọng đọc → BlackHole → Meet. Nhận dạng và dịch chạy trên máy, không cần mạng.
- Mở **Cài đặt**, chỉ vào ô Micro (micro tai nghe) và Đầu ra (BlackHole 2ch).
- Chỉ vào cột **Kênh ngôn ngữ** (mỗi kênh ghi giọng nó dùng), bấm kênh **Việt → Anh**, bấm **Bắt đầu**. Đèn xanh: "Đang nghe, nói bình thường".

### 2. Việt → Anh qua Meet, có tên riêng (0:30–1:45)

| Nói | App dịch ra |
|---|---|
| "Cuộc họp sẽ bắt đầu lúc ba giờ chiều nay." | The meeting will begin at three o'clock this afternoon. |
| "Tôi là sinh viên năm ba của **Đại học Bách khoa Hà Nội**." | I was a third-year student of **Hanoi University of Science and Technology**. |
| "Tôi học ở **Trường Công nghệ Thông tin và Truyền thông**." | I studied at **School of Information and Communication Technology**. |
| "Tôi sẽ gửi báo cáo cho bạn vào sáng mai." | I'll send you a report in the morning. |

- Chỉ vào vùng **Bản dịch**: mỗi câu có dòng tiếng Việt (chữ nhỏ), bản dịch (chữ lớn), và độ trễ ở bên phải.
- Giải thích tên riêng: bảng `glossary_vi_en.tsv` giữ đúng tên chính thức. Không có bảng này, Argos dịch "Bách khoa" thành "Encyclopedia".
- Nếu được hỏi vì sao "I **was** a student": Argos hay sai thì, đây là hạn chế đã ghi trong báo cáo.
- **Câu thay thế có tên người:** "Thầy Trần Hải Anh hướng dẫn tôi làm đồ án này." → "Mr. Tran Hai Anh instructed me to make this project." Việt → Anh đọc bằng giọng cloud, nên chữ của bản dịch được gửi tới dịch vụ của Microsoft; không muốn gửi tên người thì bỏ câu này.

### 3. Đổi cặp khi đang chạy (1:45–3:15)

Không bấm Dừng. Bấm thẳng vào kênh ở cột Kênh ngôn ngữ; phiên cũ dừng và phiên mới chạy ngay. Dải chữ chạy có thêm dòng ngăn, ví dụ "Đổi sang Việt → Pháp". **Chờ câu trước đọc xong rồi hãy đổi**, vì đổi cặp sẽ ngắt câu đang phát.

| Đổi sang | Nói | App dịch ra |
|---|---|---|
| **Việt → Pháp** | "Tôi sẽ gửi báo cáo cho bạn vào sáng mai." | Je vous enverrai le rapport demain matin. |
| | "Bạn có thể nói chậm lại một chút được không?" | Pourriez-vous ralentir un peu? |
| **Việt → Trung** | "Xin chào, rất vui được gặp các bạn." | 你好。很高兴见到你们。 |
| **Anh → Việt** | "Hello everyone, nice to meet you." | Xin chào mọi người, rất vui được gặp mọi người. |
| | "I am a student at Hanoi University of Science and Technology." | Tôi là sinh viên tại Đại học Bách khoa Hà Nội. |

- Ba ô số liệu ở đáy đếm tiếp qua các lần đổi kênh: "Số câu đã dịch" là số câu từ lúc bấm Bắt đầu, "Trung vị" gồm mọi kênh.
- Giải thích: mỗi cặp có bộ dịch và giọng đọc riêng, chọn theo số đo. Thomas (Pháp) và Linh (Việt) là giọng có sẵn trên máy, Xiaoxiao (Trung) là giọng cloud.
- Câu dự phòng tiếng Trung: "Cảm ơn mọi người, hẹn gặp lại tuần sau." → 谢谢大家,下周再见。
- Câu dự phòng tiếng Anh: "Could you speak a little more slowly, please?" → Làm ơn nói chậm lại một chút được không?
- Muốn cho xem tiếng Nhật hoặc tiếng Hàn: "Hôm nay chúng ta họp lúc ba giờ chiều." → 今日は午後3時ごろに集まります。 / 오늘 오후 3시에 회의가 진행됩니다.

### 4. Chế độ thu gọn và đèn báo (3:15–4:30)

- Bấm kênh **Việt → Anh**, rồi bấm **Thu gọn**. Thanh thu gọn hiện ở góc trên bên phải. Bấm vào cửa sổ Meet: thanh vẫn nằm trên Meet.
- Nói một câu ngắn: "Hẹn gặp lại các bạn vào tuần sau." → "See you next week." Câu mới hiện trên thanh thu gọn.
- Nói **liền một hơi** câu dài dưới đây, khoảng 13 giây. Khoảng 8 giây, đèn chuyển **vàng** "Câu dài, hãy ngắt nghỉ"; khoảng 12 giây, đèn chuyển **đỏ** "Dừng lại một chút".

  > "Hôm nay tôi xin giới thiệu đồ án của mình, một ứng dụng nghe người dùng nói tiếng Việt, dịch sang ngôn ngữ khác, rồi đọc bản dịch cho người ở đầu bên kia cuộc gọi nghe, gần như ngay lập tức."

- Giải thích trong lúc chờ bản dịch: đèn chỉ nhắc người nói ngắt nghỉ hoặc nói chậm lại, không đổi cách app xử lý. Nghỉ hơn 0,6 giây giữa câu thì app coi là hết câu, và đèn không lên vàng.

### 5. Dừng phiên (4:30–4:45)

- Khi điện thoại **đang phát** bản dịch của câu dài, bấm nút Dừng (icon vuông) trên thanh thu gọn. Tiếng tắt ngay, đèn xám, trạng thái "Chưa chạy".
- Bấm **Mở rộng** (icon hai mũi tên): các câu cũ vẫn còn trong dải chữ chạy.

### 6. Tắt Wi-Fi giữa chừng, ngoài Meet (4:45–6:00)

1. **Rời cuộc họp Meet.** Meet cũng cần mạng, nên bước này nghe lại qua QuickTime.
2. Cặp Việt → Anh, bấm **Bắt đầu**. Trong QuickTime, bấm nút ghi (nguồn BlackHole 2ch).
3. Nói: "Cảm ơn mọi người đã lắng nghe." → "Thank you for your attention." Aria (giọng cloud) đọc.
4. **Tắt Wi-Fi** của Mac.
5. Nói: "Ứng dụng vẫn dịch và vẫn đọc được câu này." → "Applications still translate and still read this sentence." **Samantha** (giọng của máy) đọc thay. Trong log thật, khi mất mạng hẳn thì Samantha đọc ngay, không chậm hơn bình thường. Nếu mạng chập chờn chứ không mất hẳn, phần giọng đọc có thể mất tới khoảng 6 giây.
6. Bấm **Nhật ký kỹ thuật** ở cột trái (mở thành một cửa sổ riêng), chỉ vào dòng `read with the backup voice Samantha (macOS)`.
7. Bấm **Dừng** trong app, dừng ghi ở QuickTime, rồi phát lại qua loa Mac: nghe rõ hai giọng khác nhau. **Phải Dừng app trước khi phát ra loa**, nếu không micro thu lại tiếng loa.
8. **Bật lại Wi-Fi.**

Giải thích: nhận dạng và dịch luôn chạy trên máy. Khi giọng cloud lỗi, hoặc sau 5,5 giây vẫn chưa có âm thanh, giọng của máy đọc thay, nên câu đó không bị mất.

### 7. Rút micro và kết thúc (6:00–7:00)

1. Cửa sổ đầy đủ đang mở. Bấm **Bắt đầu**, chờ đèn xanh.
2. **Rút tai nghe** (hoặc tắt, nếu là Bluetooth). Trong khoảng 2 giây, app hiện **băng đỏ** "Thiết bị '…' ngừng hoạt động – cắm lại rồi bấm Bắt đầu", và về trạng thái "Đã dừng".
3. Cắm lại, chờ khoảng 3 giây, bấm **Bắt đầu**. Nói: "Hẹn gặp lại các bạn vào tuần sau." App chạy tiếp.
4. Bấm **Dừng**. Kết thúc.

Giải thích: app không im lặng khi mất thiết bị, và cũng không tự chuyển sang micro khác mà người dùng không biết.

### Dự phòng: ô chống kẹt (chỉ khi còn thời gian hoặc được hỏi)

- Mở **Cài đặt**, rê chuột lên ô **Chống kẹt nhận dạng (thử nghiệm)** để hiện chú thích.
- Trong bench, lần kẹt lâu nhất giảm từ khoảng 36 s xuống khoảng 7,5–8,3 s, nhưng trong nhiễu rất nặng có thể mất vài câu, nên mặc định tắt.

### Các câu nên tránh

Đã chạy thử và ra sai, nên không dùng trong demo:

| Tránh | Vì sao |
|---|---|
| "Ngày mai trời nắng hay mưa?" | nghe "hay" thành "hai", dịch thành hai cơn mưa |
| "Bạn có nghe rõ tôi nói không?" | nghe "rõ" thành "gió" |
| Câu có chữ "micro" | nhận dạng thành "microsd" |
| "… giọng có sẵn trên máy" | nghe "máy" thành "mái" |
| "Bây giờ máy tính không còn kết nối mạng." | nghe "máy tính" thành "mái tiếng", dịch thành "The roof…" |
| "Bách khoa toàn thư rất hữu ích." | không bị đổi thành tên trường, nhưng nhận dạng và dịch đều sai |
| "Xin chào, rất vui được gặp các bạn." sang tiếng Pháp hoặc tiếng Hàn | dịch sai; sang tiếng Trung thì đúng |
| Năm, số điện thoại, số dài | số đọc thành lời hay bị dịch sai, nhất là sang Pháp, Trung, Nhật, Hàn |
| "My supervisor is Tran Hai Anh." | với giọng thật, bộ lọc có lúc bỏ cả câu |

### Sau buổi demo

Mở bằng `uv run` (cách B):

```sh
uv run python eval/latency_report.py "$LOG"
```

Chạy trong cùng cửa sổ terminal để biến `$LOG` còn giá trị, hoặc gõ thẳng đường dẫn file.

Mở bằng .app (cách A): file log mới nhất trong `~/Library/Logs/Audio Translator/`:

```sh
uv run python eval/latency_report.py "$(ls -t ~/Library/Logs/Audio\ Translator/latency_*.csv | head -1)"
```

Báo cáo in độ trễ từng khâu; `e2e_ms` là từ lúc nói xong tới lúc có tiếng của bản dịch. Mỗi lần Bắt đầu hoặc đổi cặp là một phiên, cột `pair` của file CSV ghi cặp của phiên đó.

File log trong `~/gr2_manual/` và `~/Library/Logs/Audio Translator/`, cùng file ghi âm của QuickTime, chứa lời nói, nên **không đưa vào repo**.

## C. Xử lý khi có sự cố

Tìm nhanh theo dấu hiệu:

| Dấu hiệu | Mục |
|---|---|
| Điện thoại không nghe tiếng bản dịch | C1 |
| Đèn vàng hoặc đỏ lâu, bản dịch tới chậm | C2 |
| Mất mạng ngoài ý muốn | C3 |
| Băng đỏ về thiết bị, cắm lại mà không chạy | C4 |
| Băng vàng về model hoặc giọng đọc | C5 |
| Đổi cặp bị chậm, hoặc chọn nhầm cặp | C6 |
| Một câu bị dịch hai lần, cửa sổ thu gọn bị che, lỗi khác | C7 |
| Không sửa được trong khoảng 1 phút | C8 |

### C1. Không có tiếng ra

1. **App có hiện bản dịch không?**
   - **Có chữ nhưng không có tiếng:**
     - Kiểm tra Đầu ra của app là **BlackHole 2ch**.
     - Kiểm tra trong Meet: Micrô là **BlackHole 2ch**, và micro trong Meet không bị tắt.
     - Đèn vàng "Không tạo được giọng đọc": cả giọng cloud và giọng của máy đều lỗi ở câu đó. Nói lại câu; nếu lặp lại thì bấm **Dừng** → Cài đặt → Giọng đọc → **Giọng máy tính (offline, nhanh)** → **Bắt đầu**.
   - **Không có cả dòng chữ của người nói:** app không nghe thấy gì.
     - Kiểm tra Micro trong Cài đặt là micro thật, không phải BlackHole.
     - Kiểm tra macOS đã cấp quyền micro: **Cài đặt hệ thống → Quyền riêng tư & Bảo mật → Micrô**, bật cho **Audio Translator** (cách A) hoặc cho Terminal hay ứng dụng chạy lệnh (cách B). Bật xong thì tắt app rồi mở lại.
   - Đèn vàng "Câu vừa rồi nghe không rõ, hãy nói lại": nói lại câu đó, to và gần micro hơn.
2. Nghe thấy tiếng nhưng bị cắt vụn hoặc mất câu: tắt lọc tạp âm trong Meet (⋮ → Cài đặt → Âm thanh).

### C2. Nhận dạng chậm hoặc kẹt

Dấu hiệu: đèn **vàng/đỏ** "Đang xử lý, nói chậm lại" hoặc "Dừng nói, chờ hệ thống bắt kịp", và bản dịch tới chậm hơn 5 giây.

1. Ngừng nói vài giây cho hệ thống bắt kịp, rồi nói chậm hơn, ngắt nghỉ giữa các câu.
2. Đóng ứng dụng nặng và cắm sạc (mục A13).
3. Bật chống kẹt: **Dừng** → Cài đặt → đánh dấu **Chống kẹt nhận dạng (thử nghiệm)** → **Bắt đầu**.
4. Nếu app không phản hồi: bấm **Dừng**. Không được thì Cmd+Q rồi mở lại app như ở mục A15, với tên log mới.

Đèn vàng "Đang phát bản dịch, chờ một chút" không phải là lỗi: bản dịch trước còn đang đọc. Chờ đọc xong rồi nói tiếp.

### C3. Mất mạng

Nhận dạng và dịch không cần mạng. Giọng đọc khi mất mạng:
- **Việt → Anh, Trung, Nhật, Hàn:** giọng của macOS đọc thay. Mất mạng hẳn thì đọc ngay; mạng chập chờn thì phần giọng đọc của một câu có thể mất tới khoảng 6 giây.
- **Anh → Việt, Việt → Pháp:** không bị ảnh hưởng.

**Meet thì cần mạng**, nên người bên kia không nghe được gì cho tới khi có mạng lại. Cách xử lý:
1. Chuyển Mac sang điểm phát của điện thoại (mục A8), rồi vào lại cuộc họp. App không cần khởi động lại.
2. Mạng yếu làm giọng cloud chậm: **Dừng** → Cài đặt → Giọng đọc → **Giọng máy tính (offline, nhanh)** → **Bắt đầu**.
3. Không có mạng nào: demo ngoài Meet, nghe lại qua QuickTime như bước 6.

Băng vàng "Đang dịch bằng Google (cần mạng)…" nghĩa là model dịch offline chưa sẵn sàng; thường là vì cặp đó chưa từng được chạy khi có mạng. Có mạng lại thì Dừng → Bắt đầu, app sẽ tải model dịch.

### C4. Thiết bị

- **Cắm lại rồi bấm Bắt đầu mà hiện "Chưa thấy thiết bị '…' – kết nối lại, chờ vài giây rồi bấm Bắt đầu":** tai nghe Bluetooth chưa nối xong (thường cần 1–3 giây). Chờ vài giây rồi bấm Bắt đầu lại.
- **Vẫn báo lỗi thiết bị sau vài lần như vậy** ("Không mở được thiết bị '…'" hoặc "Không đọc lại được danh sách thiết bị âm thanh"): Cmd+Q, mở lại app như ở mục A15, chọn lại micro rồi bấm Bắt đầu.
- **Ô Micro trong Cài đặt ghi "… (không thấy)":** thiết bị đã chọn hiện không có trong macOS. Nối lại, đóng Cài đặt rồi mở lại: chữ "(không thấy)" mất là được.
- **Tai nghe hỏng hẳn:** Cài đặt → Micro → chọn micro của MacBook. Khi đó hạ nhỏ loa của điện thoại và để xa Mac, và không phát tiếng Meet ra loa Mac.
- **Rút tai nghe mà app không báo gì:** micro đang chọn không phải micro của tai nghe, hoặc là "(Mặc định của hệ thống)". Xem mục A16.
- **Băng đỏ "Không tìm thấy BlackHole…":** kiểm tra bằng lệnh dưới. Không có BlackHole thì khởi động lại máy, vẫn không có thì `brew install blackhole-2ch`.
  ```sh
  uv run audio-translator --cli --list-devices
  ```

### C5. Thiếu model hoặc giọng đọc

App vẫn chạy được trong mọi trường hợp dưới đây. Đang demo thì cứ tiếp tục, convert sau.

- **"Model 'phowhisper-small' chưa được convert, đang dùng tạm 'small'…":** nhận dạng tiếng Việt kém hơn, và lần đầu phải tải 485 MB. Convert (tải 971 MB, khoảng 1–2 phút), rồi Dừng → Bắt đầu:
  ```sh
  uv run --with transformers --with torch python scripts/convert_phowhisper.py small
  ```
- **"NLLB-600M chưa được convert trên máy này: đang dịch bằng Argos (offline)"** (hoặc M2M100-418M): các cặp Pháp, Trung, Nhật, Hàn dịch qua tiếng Anh bằng Argos, chất lượng kém hơn. Convert một lần, cần mạng:
  ```sh
  uv run --with transformers --with torch --with sentencepiece --with accelerate python scripts/convert_mt_model.py nllb-600m m2m100-418m
  ```
- **Bản dịch Việt → Anh không có chữ hoa và dấu câu:** chưa convert vibert-capu; app không báo lỗi gì. Lệnh tải 462 MB, mất khoảng 1 phút:
  ```sh
  uv run --with "transformers<5" --with torch python scripts/convert_capu_model.py vibert-capu
  ```
- **"Máy này không có giọng … của macOS":** app đọc bằng giọng cloud, cần mạng và không có giọng dự phòng. Cài giọng như ở mục A5. Không làm bước 6 (tắt Wi-Fi) khi thiếu Samantha.
- **Thiếu model dịch Argos và không có mạng:** app chuyển sang Google, mà Google cũng cần mạng. Xem C3.

### C6. Đổi cặp

- **Đổi cặp mất vài giây, trạng thái "Đang tải model nhận dạng…":** cặp đó chưa được chạy lần nào từ khi mở app (mục A17). Chờ đèn xanh rồi hãy nói.
- **Câu đang phát bị ngắt khi đổi cặp:** đúng thiết kế. Nói lại câu nếu cần.
- **Nói tiếng Việt mà ra chữ vô nghĩa:** kiểm tra kênh đang sáng ở cột Kênh ngôn ngữ; có thể đang ở Anh → Việt.
- **Đổi cặp xong mà app dừng, có băng đỏ:** thiết bị bị ngắt đúng lúc đổi. Xem C4, rồi bấm Bắt đầu.

### C7. Lỗi khác

- **Một câu bị dịch hai lần, hoặc nghe tiếng vọng:** đeo tai nghe; trong Meet, Loa phải là tai nghe.
- **Cửa sổ thu gọn không hiện trên Meet:** Meet đang ở chế độ toàn màn hình. Thoát toàn màn hình bằng Ctrl+Cmd+F.
- **Băng đỏ khác:** bấm **Chi tiết** để mở Nhật ký kỹ thuật, chụp màn hình lại để xem sau. Bấm Dừng → Bắt đầu để thử lại.
- **Bản .app hiện hộp "Audio Translator gặp lỗi và đã dừng", hoặc không mở được:** bấm **Đóng** (xem `app.log` sau buổi demo), rồi chuyển sang cách B ở mục C8.

### C8. Phương án cuối cùng

Sau khoảng 1 phút mà chưa sửa được thì không sửa tiếp trước mặt mọi người:
1. Meet hỏng, app còn chạy: demo ngoài Meet, nghe lại qua QuickTime như bước 6.
2. Bản .app hỏng (cách A): Cmd+Q, rồi mở bằng `uv run` (cách B ở mục A15), làm lại mục A16. Mất khoảng 30 giây. Lần đổi cặp đầu tiên sẽ phải nạp model (mục C6).
3. Cả hai cách đều hỏng: mở video đã quay ở mục A10 và giải thích theo kịch bản trên.
