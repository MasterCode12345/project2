---
title: 'Giao diện "bàn điều khiển cabin phiên dịch": theme sáng/tối, cột Kênh ngôn ngữ, ngăn Cài đặt, thanh thu gọn'
type: 'feature (chỉ phần trình bày)'
created: '2026-12-17'
status: 'đã duyệt 2026-12-17 (Q1 = A; D1–D10, D6 chỉnh); đã làm 2026-12-17 trên feat/ui-console, chờ duyệt, chưa merge'
baseline_revision: '1ad9e6d'
branch: 'feat/ui-console'
route: 'full'
risk: 'trung bình (viết lại gui_widgets.py và bố cục gui.py, sửa khoảng 20 test cũ; main không đổi)'
context: ['plan-gui-redesign.md', 'plan-speaker-indicator.md', 'plan-lang-pairs.md', 'plan-pair-en-vi.md',
          'plan-pairs-vi-x.md']
---

## Mục đích và giới hạn

Làm lại giao diện PySide6 theo bản thiết kế đã duyệt (4 ảnh: Hiện tại, Bản mới theme sáng, Bản mới theme tối
đang mở Cài đặt, Cửa sổ thu gọn).

- **Chỉ đổi phần trình bày.** Không sửa `orchestrator.py`, `models.py`, `config.py`, `cli.py`, `latency_log.py`,
  `health.py`, `languages.py` và các khối pipeline (asr, translate, tts, playout…).
- Trong `gui.py`, phần xử lý sự kiện giữ nguyên: `on_event`, đổi cặp khi đang chạy (`switch_pair` trên luồng phụ,
  khóa tới khi xong), ghi `orch.settings` ngay trước `start()`, tắt app (`shutdown` một lần). Chỉ đổi widget
  hiển thị chúng.
- Mốc: trên `1ad9e6d` có **852 test pass** (offscreen, 56 s).
- `main` không đổi. Nhánh `feat/ui-console` được push, **không merge** khi chưa duyệt.

## 1. Phát hiện khi khảo sát (ảnh hưởng tới plan)

1. **"Đang dịch…" không có dữ liệu để hiện.** Orchestrator chỉ phát `RESULT` sau khi đã phát xong tiếng
   (`PLAYED`). Không có sự kiện nào báo "đã nhận dạng xong, đang dịch" kèm câu gốc. `HEALTH` có số đoạn đang
   chờ, nhưng khi đèn xanh nó chỉ phát lúc đèn đổi, nên không dùng được. Muốn có dòng này thì phải thêm một sự
   kiện vào orchestrator, tức là trái với giới hạn ở trên. **Đã quyết (Q1 = A): nhánh này không làm dòng
   "Đang dịch…"; phương án B ghi ở §16 "Hướng sau".**
2. **Be Vietnam Pro không có chữ số đều chiều rộng.** File font không có tính năng OpenType `tnum`. Đo bằng Qt:
   chữ "1" rộng 6,16 còn "0" rộng 10,81, có bật `tnum` cũng không đổi. Đề xuất: độ trễ và các số thống kê dùng
   **font hệ thống của macOS (SF Pro) có bật `tnum`**. Đã đo: "1111" và "0000" rộng bằng nhau, cả offscreen lẫn
   cocoa. Phần chữ còn lại vẫn dùng Be Vietnam Pro.
3. **Chữ Nhật bị vẽ bằng font Trung.** Để Qt tự chọn thì câu "会議は午後三時に始まります。" lấy PingFang SC (font
   Trung) cho chữ Hán và chỉ lấy font Nhật cho kana. Một số chữ Hán vì thế sai nét so với chữ Nhật. Đề xuất:
   vẫn dùng font hệ thống, nhưng chỉ định font dự phòng theo ngôn ngữ của dòng chữ: `ja` → Hiragino Sans,
   `zh` → PingFang SC, `ko` → Apple SD Gothic Neo. Dùng `QFont.setFamilies(["Be Vietnam Pro", …])`;
   sự kiện `RESULT` đã có `target_lang` và `source_lang`. Câu tiếng Trung và tiếng Hàn đã hiển thị đúng
   (không thiếu chữ nào).
4. **Màu kênh của theme tối không dùng làm màu chữ được.** Chữ #3A67B5 trên mặt bàn tối #232D39 chỉ đạt
   2,51:1. Bổ sung hai token suy ra cho theme tối: `accent_text` (cho dòng "Đổi sang …") và `focus` (viền
   focus), màu xanh sáng hơn, đạt ≥ 4,5:1. Màu kênh #3A67B5 vẫn là nền của kênh đang chọn và nút chính; chữ
   trắng trên nền đó đạt 5,54:1.
5. **Bảng màu đã cho, tính trước** (chữ trên nền, chuẩn WCAG):

   | Cặp | Sáng | Tối |
   |---|---|---|
   | chữ chính trên cabin / mặt bàn / ngăn Cài đặt | 13,32 / 15,11 / 15,11 | 13,37 / 11,63 / 10,38 |
   | chữ phụ trên cabin / mặt bàn / ngăn Cài đặt | 5,02 / 5,70 / 5,70 | 6,47 / 5,63 / 5,02 |
   | chữ trắng trên màu kênh | 6,46 | 5,54 |
   | chữ trắng trên đỏ #C8372D (băng lỗi) | 5,20 | 5,20 |

   Mọi cặp chữ đều đạt ≥ 4,5. Ba màu đèn **khi đứng làm hình** (không phải chữ) có cặp dưới 3:1: vàng trên
   nền sáng 2,45, đỏ trên mặt bàn tối 2,68. Các màu này do bản thiết kế quy định và đèn luôn đi kèm câu chữ,
   nên tôi chỉ ghi vào bảng báo cáo, không đổi màu.
6. **Offscreen vẽ chữ to hơn Mac 1,33 lần.** Offscreen dùng 96 dpi, còn macOS dùng 72 dpi. Script chụp ảnh
   đặt `QT_FONT_DPI=72` và `QT_SCALE_FACTOR=2`, nên ảnh có cùng tỉ lệ với máy thật và nét như màn Retina. Test
   vẫn chạy ở 96 dpi, tức là chặt hơn: bố cục vừa ở offscreen thì cũng vừa trên Mac.
7. **macOS mặc định chỉ cho Tab đi qua ô nhập chữ**, không qua nút (trừ khi bật "Điều hướng bàn phím" trong
   hệ thống). Để Tab đi qua các kênh và các nút, app đặt `QStyleHints.setTabFocusBehavior(Qt.TabFocusAllControls)`.
8. **PySide6 6.11.2 (uv.lock) có đủ API**, đã thử trong `.venv`: `QStyleHints.colorScheme`,
   `colorSchemeChanged` (từ 6.5), `setColorScheme` và `unsetColorScheme` (từ 6.8), `QFont.setFeature` (từ 6.6),
   `setTabFocusBehavior`, `QSettings`, `QVariantAnimation`.
9. **Khoảng 20 test cũ chạm vào widget sẽ đổi**: `pair_combo`, chữ "▶ Bắt đầu", dòng thống kê có "·",
   `CollapsibleSection`, đèn có icon và chữ "ĐỎ:". Danh sách đầy đủ ở §10.1.

## 2. File sửa và thêm

| File | Thay đổi |
|---|---|
| `src/audio_translator/gui_theme.py` (mới) | Token màu của 2 theme, cỡ chữ, khoảng cách, góc bo, thời lượng chuyển động. Sinh QSS và `QPalette`. Nạp font. `font(role, lang)`. Icon vẽ bằng `QPainter`. `ThemeController` (Theo hệ thống / Sáng / Tối, `QSettings`, `colorSchemeChanged`). Hàm tương phản WCAG và danh sách cặp chữ/nền. |
| `src/audio_translator/assets/fonts/` (mới) | `BeVietnamPro-Regular.ttf`, `-Medium.ttf`, `-SemiBold.ttf` (khoảng 405 KB) và `OFL.txt`, lấy từ google/fonts `ofl/bevietnampro`. Không cần bản Bold: không vai trò chữ nào dùng tới. |
| `src/audio_translator/gui_widgets.py` | Viết lại: `SignalStrip`, `StatusLight`, `ChannelButton` và `ChannelList`, `TranscriptView` (dòng câu mới, dòng ngăn, `StatsBar`), `Banner` (màu theo theme), `SettingsDrawer`, `SegmentedControl`, `LogWindow`, `CompactWindow` (dạng thanh). Bỏ `CollapsibleSection` và `LightWidget`. Không còn `setStyleSheet`. |
| `src/audio_translator/gui.py` | Dựng lại bố cục của `MainWindow` từ các widget trên. Thay `pair_combo` bằng `channels` (cùng đường đổi cặp). Thêm mục "Theo kênh" vào Bộ dịch và Giọng đọc. `show_details` mở cửa sổ nhật ký. Thiếu đầu ra thì mở ngăn Cài đặt. `main()` đặt style Fusion và hành vi Tab. `parse_args` không đổi. |
| `src/audio_translator/gui_strings.py` | Thêm các chuỗi mới (§9). Bỏ "XANH / VÀNG / ĐỎ" và dòng thống kê nối bằng "·". "▶ Bắt đầu" thành "Bắt đầu", "■ Dừng" thành "Dừng" (icon tách riêng). |
| `tests/test_ui_console.py` (mới) | Test mới (§10.2). |
| `tests/conftest.py` | Fixture tự động: `QSettings` của test ghi vào thư mục tạm, không đụng cài đặt thật của máy. |
| Các test cũ trong §10.1 | Sửa cho đúng ý nghĩa ban đầu, không xóa test nào. |
| `scripts/ui_screenshots.py` (mới) | Chụp offscreen (`QWidget.grab`) ra `docs/ui/`. |
| `scripts/ui_contrast.py` (mới) | In bảng tương phản của cả 2 theme (dùng `gui_theme`). |
| `docs/ui/*.png` (mới) | 20 ảnh (§11), thêm `wide-light.png` (§17, ghi chú 12). |
| `README.md`, `README.en.md`, `docs/manual_test.md`, `docs/demo_checklist.md` | §12. |
| plan này | Ghi trạng thái và kết quả khi xong. |

Không thêm thư viện Python nào. Không dùng QtSvg hay ảnh ngoài: mọi icon đều vẽ bằng `QPainter`.

## 3. Bộ thiết kế: `gui_theme.py`

### 3.1 Token màu

| Token | Sáng | Tối | Dùng cho |
|---|---|---|---|
| `cabin` | #EEF1F3 | #1A222C | nền cửa sổ, cột kênh |
| `desk` | #FFFFFF | #232D39 | mặt bàn: hàng trạng thái, dải chữ chạy, ô số liệu; thanh thu gọn |
| `panel` | #FFFFFF | #2A3542 | ngăn Cài đặt |
| `text` / `text_sub` | #1D2733 / #5B6876 | #E6EBF0 / #9AA6B2 | chữ chính / chữ phụ |
| `line` / `border` | #D7DDE3 / #C9D1D8 | #33404E / #3A4757 | đường kẻ / viền nút, viền ô chọn |
| `accent` / `on_accent` | #2F5DA8 / #FFFFFF | #3A67B5 / #FFFFFF | kênh đang chọn, nút chính, đoạn đang chọn của "Giao diện" |
| đèn | xanh #1E8E5A, vàng #D99A00, đỏ #C8372D, xám #9AA5B1 | giống theme sáng | **chỉ** dải đèn, đèn tròn, chấm và dải của thanh thu gọn, cùng hai băng báo |

Token suy ra (không có trong bản thiết kế, cần cho tương phản và trạng thái tương tác). Giá trị cuối cùng do
script tương phản chốt, và test bắt buộc chúng đạt ngưỡng:

| Token | Sáng | Tối | Lý do |
|---|---|---|---|
| `accent_text` | = `accent` | xanh sáng (khoảng #8DB0EA) | chữ màu kênh trên nền tối đạt ≥ 4,5 (§1.4) |
| `focus` | = `accent` | = `accent_text` | viền focus 2 px, ≥ 3:1 so với nền |
| `hover` | pha `text` 6 % lên `cabin` | tương tự | nền kênh khi rê chuột |
| `field` | #FFFFFF | gần `cabin` | nền ô chọn trong ngăn Cài đặt (ảnh theme tối: ô tối hơn ngăn) |
| `error_bg` / `error_fg` | #C8372D / #FFFFFF | #C8372D / #FFFFFF | băng lỗi đỏ |
| `warn_bg` / `warn_fg` | vàng rất nhạt / `text` | vàng tối / vàng sáng | băng cảnh báo và dòng "Đang chạy: …". Theme sáng **không** dùng chữ vàng. |

### 3.2 Chữ

| Vai trò | Cỡ, độ đậm | Font |
|---|---|---|
| bản dịch | 20 pt, thường | Be Vietnam Pro, dự phòng theo ngôn ngữ đích (§1.3) |
| câu trạng thái | 18 pt, Medium | Be Vietnam Pro |
| tên kênh | 15 pt, SemiBold | Be Vietnam Pro |
| câu gốc | 13 pt, thường, `text_sub` | Be Vietnam Pro, dự phòng theo ngôn ngữ nguồn |
| ô chọn, nút | 13 pt | Be Vietnam Pro |
| nhãn, dòng phụ, loại giọng của kênh | 12 pt | Be Vietnam Pro |
| độ trễ | 12 pt, `tnum` | font hệ thống (SF Pro), §1.2 |
| số liệu thống kê | 15 pt, SemiBold, `tnum` | font hệ thống. Bản thiết kế không ghi cỡ; tôi đề xuất bằng cỡ tên kênh. |
| tiêu đề ngăn "Cài đặt" | 15 pt, SemiBold | Be Vietnam Pro |

- Font được nạp một lần cho mỗi tiến trình bằng `QFontDatabase.addApplicationFont`. Nạp không được (thiếu file
  hay file hỏng) thì dùng font hệ thống, không báo lỗi lên giao diện, chỉ ghi một dòng vào nhật ký kỹ thuật.
- Cỡ chữ đặt bằng `setFont(gui_theme.font(vai trò))`, không đặt trong QSS. Lý do: QSS không có `font-feature`,
  mà độ trễ cần `tnum`. Mọi giá trị vẫn nằm trong `gui_theme.py`.
- Không viết hoa toàn bộ nhãn nào. Không nối thông tin bằng dấu "·".

### 3.3 Khoảng cách, góc bo, QSS

- Khoảng cách chỉ dùng 4, 8, 12, 16, 24 px (hằng `SPACE`).
- Góc bo: khung 12 px (thanh thu gọn, nhóm "Giao diện"); nút và ô chọn 6 px (kể cả nút kênh); dải chữ chạy,
  băng báo và ngăn Cài đặt 0 (chúng chạy sát mép).
- `qss(tokens)` sinh **một** stylesheet đặt cho cả `QApplication`, nên phủ được cả cửa sổ thu gọn, cửa sổ nhật
  ký và danh sách xổ xuống của ô chọn. Selector theo `objectName` (`#sidebar`, `#desk`, `#primary`…) và thuộc
  tính động (`role="sub"`, `kind="error"`…).
- Style nền là **Fusion**: QSS ra kết quả như nhau trên máy thật và offscreen, nên ảnh chụp đúng với app.
  `QPalette` cũng được đặt theo token, cho những phần QSS không phủ (mũi tên ô chọn, ô đánh dấu, tooltip).
- Icon (bắt đầu, dừng, mở rộng, đóng, bánh răng, danh sách) vẽ bằng `QPainter` theo màu của theme và theo
  `devicePixelRatio`.

### 3.4 `ThemeController` (mục "Giao diện")

- Có 3 lựa chọn: `system` (mặc định), `light`, `dark`. Lưu bằng `QSettings("audio-translator", "gui")`, khóa
  `ui/theme`. Trên macOS là file `~/Library/Preferences/com.audio-translator.gui.plist`. Các cài đặt khác vẫn
  không lưu, như hiện nay.
- Theme đang dùng: chọn Tối, hoặc chọn Theo hệ thống khi `styleHints().colorScheme()` là `Dark`, thì ra theme
  tối; mọi trường hợp khác (kể cả `Unknown`) ra theme sáng.
- Theo hệ thống: nối `styleHints().colorSchemeChanged` để đổi theme ngay khi macOS đổi chế độ lúc app đang mở.
  Chọn Sáng hoặc Tối thì gọi `setColorScheme(...)`, để thanh tiêu đề của macOS đổi theo. Quay về Theo hệ thống
  thì gọi `unsetColorScheme()`. Tín hiệu do chính app gây ra không làm sai lựa chọn: khi đang ép Sáng hay Tối,
  bộ xử lý bỏ qua tín hiệu.
- Áp dụng theme: đặt stylesheet và palette cho app, cập nhật token đang dùng, rồi phát tín hiệu `changed` để
  các widget tự vẽ (dải đèn, đèn tròn, nút kênh, chấm) vẽ lại. Lựa chọn này không phụ thuộc trạng thái chạy.

## 4. Cửa sổ đầy đủ

```
┌ Phiên dịch giọng nói ─────────────────────────────────── thanh tiêu đề macOS (theo theme)
████████████████████████████████████████████████████████ dải đèn 6 px, cả chiều ngang
 băng đỏ / băng vàng (chỉ khi có)                          ngay dưới dải đèn, cả chiều ngang
┌ cột kênh 232 px ────┬ mặt bàn ─────────────────────────────────────────────┐
│ Kênh ngôn ngữ       │ (●) Đang nghe, nói bình thường     [▶ Bắt đầu] [Thu gọn] │
│ ┌─────────────────┐ │     Cũng: … (khi chạy) / Đã dừng… (khi không chạy)        │
│ │Việt → Anh       │ │ ───────────────────────────────────────────────────────── │
│ │Giọng cloud      │ │                              [Sao chép tất cả] [Xóa]     │
│ └─────────────────┘ │ The meeting will begin at three o'clock…          2,8 s  │
│  Anh → Việt         │ Cuộc họp sẽ bắt đầu lúc ba giờ chiều nay.                 │
│  Giọng máy tính     │ ───────────────────────────────────────────────────────── │
│  …                  │ ─────────────── Đổi sang Việt → Pháp ───────────────      │
│                     │ …                                                        │
│ Micro   AirPods Pro │ ───────────────────────────────────────────────────────── │
│ Đầu ra  BlackHole…  │ Câu gần nhất     Trung vị           Số câu đã dịch        │
│ [⚙ Cài đặt        ] │ 3,0 s            2,9 s              4                    │
│ [≡ Nhật ký kỹ thuật]│                                                          │
└─────────────────────┴──────────────────────────────────────────────────────────┘
```

| Phần thiết kế | Cách làm bằng Qt |
|---|---|
| Dải đèn 6 px | `SignalStrip(QWidget)` cao cố định 6 px, tô một màu trong `paintEvent`. Màu đổi bằng `QVariantAnimation` 150 ms nội suy `QColor`, chỉ chạy khi mức đèn đổi. |
| Băng đỏ, băng vàng | `Banner(QFrame)` có thuộc tính `kind="error"` hoặc `"warn"`, QSS lấy màu theo theme. Hành vi giữ nguyên: ẩn khi trống, có nút "Chi tiết" (băng đỏ) và nút ×; tooltip là câu gốc tiếng Anh; xóa khi bấm Bắt đầu. |
| Cột trái 232 px | `QFrame#sidebar` rộng cố định 232 px, nền `cabin`. Gồm: nhãn "Kênh ngôn ngữ" (12 pt, chữ phụ), `ChannelList`, khoảng trống co giãn, khối thiết bị, hai nút. |
| Nút kênh | `ChannelButton(QAbstractButton)` tự vẽ: dòng 1 là tên cặp ("Việt → Anh", 15 pt SemiBold), dòng 2 là "Giọng cloud" hoặc "Giọng máy tính" (12 pt). Đang chọn: nền `accent`, chữ `on_accent`. Rê chuột: nền `hover`. Focus bằng bàn phím: viền `focus` 2 px. Các nút nằm trong `QButtonGroup` loại trừ lẫn nhau. Dùng `QAbstractButton` nên nút có vai trò "nút" với VoiceOver và nhận Space. `accessibleName`: "Việt → Anh, giọng cloud"; tooltip giữ câu giải thích `pair_tip` hiện có. |
| Danh sách kênh | `ChannelList` dựng từ `ready_pairs()`, nên chỉ có các cặp sẵn sàng. Phát `pair_clicked(pair)`. Có `set_current(pair)` (đổi lựa chọn bằng mã, không phát tín hiệu) và `set_voices(...)`. |
| Đổi cặp | `MainWindow.on_channel_clicked(pair)` chính là thân hàm `on_pair_activated` hiện nay, chỉ đổi nguồn của cặp. Đang chạy: gọi `switch_pair` trên luồng `at-gui-switch`, khóa cả cột và nút chính tới khi phiên mới chạy hoặc bị từ chối. Đang dừng: ghi cặp vào `orch.settings`, nạp lại danh sách model. Đang khởi động hoặc đang dừng: cột bị khóa. Bấm liên tục: lần bấm thứ hai rơi vào cột đang khóa nên không có tác dụng, như ô chọn cặp hiện nay. Bị từ chối: chọn lại cặp đang chạy. |
| Loại giọng của kênh | Lựa chọn của người dùng trong ô Giọng đọc (hoặc `--tts-engine`), nếu không có thì giọng mặc định của cặp (`pair_profile(...).tts_engine`). Cập nhật khi khởi tạo và khi chọn trong ô Giọng đọc. |
| Khối thiết bị | Lưới 2 × 2: "Micro" / "Đầu ra" (12 pt, chữ phụ) và tên thiết bị (12 pt, chữ chính), cắt bằng "…", tên đầy đủ ở tooltip. Lấy từ ô Micro và ô Đầu ra; cập nhật khi chúng đổi. |
| Nút "Cài đặt", "Nhật ký kỹ thuật" | `QPushButton` có icon bánh răng / danh sách. "Cài đặt" là nút bật/tắt, mở hoặc đóng ngăn, và đổi sang kiểu "đang bật" khi ngăn mở (D6, §13). |
| Đèn tròn 44 px | `StatusLight(QWidget)` tự vẽ: vòng mờ 56 px cùng màu (độ mờ khoảng 20 %) và đĩa 44 px. Đổi màu mờ dần 150 ms. `accessibleName` là "Đèn xanh", "Đèn vàng", "Đèn đỏ" hoặc "Đèn tắt". Không có icon trong đĩa, theo ảnh (D5). |
| Câu trạng thái, lý do phụ | `light_text` (18 pt Medium): khi chạy là lý do chính của đèn, đúng chữ hiện có ("Dừng lại một chút (câu 12,4 s)"), không còn tiền tố "ĐỎ:"; khi không chạy là "Chưa chạy". Dòng phụ (12 pt, chữ phụ): khi đèn sáng là "Cũng: …" (các lý do khác, chữ hiện có), nếu không có thì để trống; khi đèn tắt hoặc đang đổi cặp là `status_label` (Đã dừng, Đang khởi động…, Đang tải model…, Đang chuyển sang…). Tooltip vẫn liệt kê mọi lý do. |
| Nút chính | `QPushButton#primary`: nền `accent`, chữ trắng, icon tam giác hoặc vuông, chữ "Bắt đầu" hoặc "Dừng". Quy tắc bật/tắt giữ nguyên. |
| Nút "Thu gọn" | `QPushButton` kiểu phụ (viền `border`). |
| Dải chữ chạy | `TranscriptView`: `QListWidget` không khung, không chọn dòng, cuộn theo pixel. Mỗi câu là một `SentenceRow`: bản dịch (20 pt) ở trên, câu gốc (13 pt, chữ phụ) ở dưới, độ trễ (12 pt `tnum`) căn phải ở dòng đầu. Đường kẻ mảnh 1 px màu `line` ở đáy mỗi dòng. Không thẻ, không bóng đổ. Giữ chiều cao theo chiều rộng và tính lại khi đổi cỡ, giữ tự cuộn (trừ khi người dùng đang cuộn lên đọc), giữ tối đa 200 dòng. |
| Dòng ngăn khi đổi cặp | `DividerRow`: đường kẻ, chữ "Đổi sang Việt → Pháp" (12 pt, `accent_text`), đường kẻ. Chữ khi sao chép giữ dạng cũ "— Việt → Pháp —" (D9). |
| "Đang dịch…" | Không làm trong nhánh này (Q1 = A, §16). |
| Sao chép tất cả, Xóa | Hai nút phẳng nhỏ (12 pt) ở góc trên bên phải của dải chữ, trên một hàng mảnh. Hành vi giữ nguyên. |
| 3 ô số liệu | `StatsBar` ở chân mặt bàn, có đường kẻ phía trên. Ba cột, mỗi cột là nhãn 12 pt chữ phụ ("Câu gần nhất", "Trung vị", "Số câu đã dịch") và giá trị 15 pt `tnum`. Cách tính: cả lượt chạy từ lúc bấm Bắt đầu, gồm mọi kênh; đặt lại khi Bắt đầu hoặc Xóa (đổi theo ghi chú 14; trước đó: theo phiên, đổi kênh cũng đặt lại). |

Cỡ cửa sổ: mặc định 960 × 640. **Đề xuất tối thiểu 760 × 560** (`setMinimumSize`). Tính nhẩm: mặt bàn cần
khoảng 512 px cho hàng trạng thái (đèn 56, cột chữ tối thiểu 160, nút chính khoảng 120, nút Thu gọn khoảng 96,
khoảng cách và lề). Cột kênh cần khoảng 520 px chiều cao cho 6 kênh, khối thiết bị và hai nút. Câu trạng thái
dài thì xuống dòng, không đè lên nút. Ở cỡ này ngăn Cài đặt (344 px) che khoảng 65 % mặt bàn. Test kiểm ở đúng
cỡ tối thiểu (§10.2). Nếu chưa vừa thì nâng cỡ tối thiểu, và ghi lại con số cuối cùng.

## 5. Ngăn Cài đặt

- `SettingsDrawer(QFrame)` là con của vùng chứa mặt bàn, nằm đè lên mặt bàn từ mép phải: rộng 344 px, cao bằng
  mặt bàn (dưới dải đèn và các băng), nền `panel`, viền trái 1 px `line`. Mở thì trượt vào, đóng thì trượt ra
  rồi ẩn, bằng `QPropertyAnimation` trên `pos`, 180 ms, `OutCubic`. Cỡ cửa sổ đổi thì đặt lại vị trí ngay.
- Đầu ngăn: tiêu đề "Cài đặt" và nút × chỉ có icon (`accessibleName` "Đóng cài đặt"). Đóng được bằng nút ×,
  bằng phím **Esc** (`QShortcut` trong cửa sổ, chỉ bật khi ngăn mở; Esc vẫn đóng danh sách xổ xuống trước nếu
  nó đang mở), và bằng nút "Cài đặt" ở cột trái.
- Nội dung nằm trong `QScrollArea`, để cửa sổ thấp vẫn cuộn được. Nhãn đặt trên ô:
  1. dòng khóa "Đang chạy: thay đổi áp dụng từ lần Bắt đầu sau." (nền `warn_bg`), chỉ hiện khi không dừng;
  2. Micro;
  3. Đầu ra (micro ảo), kèm dòng hướng dẫn "Trong Zoom hoặc Meet, chọn micro là BlackHole 2ch.";
  4. Model nhận dạng (giữ nguyên danh sách và cách chọn);
  5. Bộ dịch và Giọng đọc trên một hàng, cả hai có mục đầu là **"Theo kênh"** (mặc định). Dưới hàng này có một
     dòng phụ cho biết kênh đang chọn dùng gì, ví dụ "Việt → Pháp: NLLB-600M, giọng máy tính" (D8);
  6. Lọc nhiễu;
  7. **Giao diện** (mới): `SegmentedControl` gồm 3 nút "Theo hệ thống", "Sáng", "Tối" trong `QButtonGroup`
     loại trừ lẫn nhau, đoạn đang chọn có nền `accent`;
  8. ô Chống kẹt nhận dạng (thử nghiệm), giữ tooltip.
- **"Theo kênh"** có dữ liệu `""`, tương ứng với `None` trong `Settings` (tức là theo cặp), đúng như hiện nay
  khi người dùng chưa chọn gì. Chọn một giá trị cụ thể thì giá trị đó áp dụng cho mọi cặp, như hiện nay. Mới:
  chọn lại "Theo kênh" thì quay về mặc định của từng cặp. Tooltip liệt kê mặc định của từng cặp, giữ như cũ.
- Băng vàng "Đang dịch bằng Google vì … chưa sẵn sàng" lấy tên bộ dịch **đang thực dùng** (lựa chọn của người
  dùng, nếu không có thì bộ dịch của cặp), không lấy chữ của ô chọn. Nếu không sửa thì băng sẽ hiện "vì Theo
  kênh chưa sẵn sàng".
- Khi đang chạy, các mục Micro, Đầu ra, Model, Bộ dịch, Giọng đọc, Lọc nhiễu và Chống kẹt bị khóa, đúng như
  `_apply_state` hiện nay. **"Giao diện" không bao giờ bị khóa** và áp dụng ngay.
- Bấm Bắt đầu khi chưa chọn đầu ra: băng đỏ "Chưa chọn đầu ra…" và mở ngăn Cài đặt (trước đây là mở mục Cài đặt).

## 6. Nhật ký kỹ thuật

- `LogWindow`: cửa sổ riêng (`Qt.Window`, không luôn nổi trên cùng), tiêu đề "Nhật ký kỹ thuật", khoảng 720 × 420.
  Bên trong là `QPlainTextEdit` chỉ đọc, giữ tối đa 2000 dòng. Thuộc tính `w.log` vẫn trỏ tới ô này, nên mọi
  dòng ghi vào nhật ký giữ nguyên.
- Mở bằng nút "Nhật ký kỹ thuật" ở cột trái và bằng nút "Chi tiết" của băng đỏ: hiện, đưa lên trên, cuộn xuống
  cuối. Nếu đang ở chế độ thu gọn thì mở rộng trước, như hiện nay. Đóng cửa sổ chỉ là ẩn nó.
- Cửa sổ là con của `MainWindow` (bị xóa cùng nó) và được ẩn trong `shutdown()`, để Cmd+Q và đóng cửa sổ chính
  vẫn tắt app.

## 7. Thanh thu gọn

```
████████████████████████████████████████████████  dải màu đèn 4 px (mép trên, theo góc bo 12 px)
 ●  Đang nghe   Je vous enverrai le rapport dem…  [■] [⤢]
```

- Vẫn là `CompactWindow`: `Qt.Window | WindowStaysOnTopHint`, không phải `Qt.Tool`, cùng lý do như trước. Giữ
  nguyên mọi hành vi: lần đầu mở ở góc trên bên phải (cách mép trên 80 px, mép phải 16 px), nhớ vị trí, đóng
  thì mở rộng lại, Bắt đầu được từ thanh này.
- Kích thước khoảng 420 × 52, vẫn trong giới hạn của test cũ (≤ 420 × 200). Nền `desk`, khung bo 12 px, viền
  `border`.
- Thành phần:
  - `SignalStrip` cao 4 px;
  - chấm đèn 12 px (tự vẽ, cùng hiệu ứng mờ dần);
  - trạng thái ngắn (12 pt SemiBold, rộng tối đa khoảng 110 px, cắt bằng "…"), là lý do chính bỏ phần trong
    ngoặc, ví dụ "Dừng lại một chút" (D7); đèn tắt thì là "Chưa chạy";
  - câu dịch gần nhất (12 pt, chiếm phần còn lại, cắt bằng "…", đầy đủ ở tooltip, font dự phòng theo ngôn ngữ);
  - nút Bắt đầu/Dừng chỉ có icon (nền `accent`; `accessibleName` và tooltip là "Bắt đầu" hoặc "Dừng");
  - nút Mở rộng chỉ có icon (`accessibleName` "Mở rộng").
- Vẫn một đường cập nhật cho cả hai cửa sổ (`set_light`, `RESULT`), nên đèn và câu luôn khớp nhau.

## 8. Chuyển động, khả năng truy cập

- **Chuyển động:** chỉ có hai loại. Màu đèn mờ dần 150 ms (dải đèn, đèn tròn, chấm và dải của thanh thu gọn),
  ngăn Cài đặt trượt 180 ms. Cả hai chỉ chạy khi trạng thái hoặc người dùng thay đổi; không vòng lặp, không
  nhấp nháy. Sự kiện `HEALTH` chỉ làm mới con số (cùng mức đèn) thì không tạo hiệu ứng. Không dùng
  `QGraphicsEffect`.
- **Tương phản:** `gui_theme.text_pairs(theme)` liệt kê mọi cặp chữ/nền thực sự có trong QSS và trong các widget
  tự vẽ. Test bắt buộc mọi cặp ≥ 4,5:1, và viền focus ≥ 3:1. `scripts/ui_contrast.py` in bảng kết quả. Chữ của
  nút đang bị khóa được liệt kê riêng: WCAG không bắt buộc, nhưng vẫn báo con số.
- **Bàn phím:** nút kênh và các nút trong app dùng `Qt.TabFocus` (Tab vào được; bấm chuột thì không hiện viền
  focus). Viền focus 2 px màu `focus`. Thứ tự Tab: 6 kênh, Cài đặt, Nhật ký kỹ thuật, nút chính, Thu gọn, Sao
  chép tất cả, Xóa; khi ngăn Cài đặt mở thì Tab đi tiếp qua các ô trong ngăn. Space bấm nút; Esc đóng ngăn.
- **Nút chỉ có icon** đều có `accessibleName` tiếng Việt: Bắt đầu, Dừng, Mở rộng, Đóng cài đặt, Ẩn thông báo.

## 9. Chữ trên giao diện (`gui_strings.py`)

Chuỗi mới hoặc đổi chữ, đều tiếng Việt, chỉ viết hoa chữ đầu câu (`start`, `stop`, `settings_locked`,
`output_help` là chuỗi cũ đổi chữ; `output_help` theo đúng chữ trong ảnh theme tối):

| Khóa | Chữ |
|---|---|
| `channels_title` | Kênh ngôn ngữ |
| `voice_short` | Giọng cloud, Giọng máy tính |
| `channel_name` (accessibleName) | {cặp}, {giọng viết thường} |
| `by_channel` | Theo kênh |
| `channel_uses` | {cặp}: {bộ dịch}, {giọng viết thường} |
| `start` / `stop` | Bắt đầu / Dừng (trước là "▶ Bắt đầu" / "■ Dừng") |
| `close` | Đóng (accessibleName của nút × trên ngăn là "Đóng cài đặt") |
| `settings_locked` | Đang chạy: thay đổi áp dụng từ lần Bắt đầu sau. |
| `output_help` | Trong Zoom hoặc Meet, chọn micro là BlackHole 2ch. |
| `theme` | Giao diện |
| `theme_system` / `theme_light` / `theme_dark` | Theo hệ thống / Sáng / Tối |
| `stat_last` / `stat_median` / `stat_count` | Câu gần nhất / Trung vị / Số câu đã dịch (ghi chú 14); `stat_median_tip`: Tính từ lúc bấm Bắt đầu, gồm mọi kênh |
| `divider` | Đổi sang {cặp} |
| `light_name_*` | Đèn xanh / Đèn vàng / Đèn đỏ / Đèn tắt |
| `device_mic` / `device_out` | Micro / Đầu ra |

Bỏ khỏi giao diện: "XANH", "VÀNG", "ĐỎ" (trước là tiền tố của câu đèn; CLI có bảng chữ riêng `cli.LIGHT_WORDS`,
không đổi); dòng thống kê nối bằng "·"; tiêu đề "Bản dịch" (bản thiết kế không có). Các chuỗi khác giữ nguyên.

## 10. Test

Chạy bằng `QT_QPA_PLATFORM=offscreen uv run --group eval pytest -q`. Toàn bộ phải pass.

### 10.1 Test cũ sẽ sửa (giữ ý nghĩa, không xóa test nào)

| File | Test | Sửa gì |
|---|---|---|
| `test_gui_redesign.py` | `test_light_and_newest_sentence_stay_in_sync` | icon "✋" và chữ "ĐỎ: …" thành: màu đỏ + câu đèn + `accessibleName` "Đèn đỏ"; `compact.light` thành chấm và trạng thái ngắn của thanh. Ý giữ nguyên: hai cửa sổ cùng mức đèn và cùng câu; sự kiện của phiên cũ bị bỏ qua. |
| | `test_compact_button_stops_and_starts_with_the_current_settings` | `button.text()` "▶ Bắt đầu" thành `accessibleName` và tooltip "Bắt đầu" / "Dừng" (nút chỉ có icon). |
| | `test_sentence_blocks_and_statistics` | dòng thống kê thành 3 ô; kiểm `styleSheet()` "#8a8a8a" / "14pt" thành: cỡ font 13 / 20 pt và màu chữ phụ. |
| | `test_pane_keeps_200_sentences_and_copy_and_clear` | `stats.text().endswith("Số câu: 0")` thành ô "Số câu đã dịch" = "0". |
| | `test_technical_log_hidden_by_default_and_receives_technical_lines` | `tech_section` / `settings_section` thành cửa sổ nhật ký (ẩn) và ngăn Cài đặt (đóng); "Chi tiết" mở cửa sổ nhật ký. |
| | `test_dropdowns_start_from_the_orchestrator_settings` | khi không có cờ, Bộ dịch hiện "Theo kênh" và bộ dịch thực dùng là "offline". |
| | `test_no_english_left_on_the_ui` | mở ngăn Cài đặt thay vì mục cũ; quét thêm cửa sổ nhật ký và `accessibleName`. |
| `test_frontends.py` | `test_gui_preselects_blackhole_and_starts` | `pair_combo.currentText()` thành kênh đang chọn "Việt → Anh"; chữ nút "Bắt đầu" / "Dừng". |
| | `test_gui_shows_device_error_and_returns_to_stopped`, `test_gui_without_blackhole_never_defaults_to_speakers` | chữ nút "Bắt đầu". |
| `test_health.py` | `test_gui_light_shows_colour_icon_and_words` | icon và `styleSheet()` thành màu của đèn tròn + câu đèn (không còn "ĐỎ:") + `accessibleName`. Ý giữ nguyên: không bao giờ chỉ có màu. |
| `test_lang_pairs.py` | `test_pair_dropdown_lists_only_ready_pairs` | tên các kênh ("Việt → Anh"…) thay cho mục của ô chọn; tooltip của kênh. |
| | `test_pair_dropdown_writes_the_pair_and_is_locked_while_starting_or_stopping` | bấm kênh; khóa thì kiểm `channels.isEnabled()`. |
| `test_pair_en_vi.py` | `test_gui_lists_both_pairs_and_the_models_of_the_source`, `test_gui_switches_the_pair_while_running`, `test_gui_refused_switch_returns_to_the_running_pair`, `test_gui_failed_restart_unlocks_the_dropdown` | `pair_combo.setCurrentIndex` + `on_pair_activated` thành bấm thật vào kênh; chữ sao chép giữ nguyên. |
| | `test_gui_voice_follows_the_pair_until_picked_and_is_locked_while_running` | ô Giọng đọc có 3 mục ("Theo kênh" đứng đầu); giọng thực dùng và dòng phụ của kênh đi theo cặp. |
| | `test_gui_voice_pick_holds_for_every_pair` | chọn theo `findData("edge")` thay cho chỉ số 1. |
| `test_pairs_vi_x.py` | `test_gui_lists_ready_pairs_and_follows_each_pairs_defaults` | bấm kênh; bộ dịch và giọng **thực dùng** đi theo cặp; ô chọn hiện "Theo kênh". |
| `conftest.py` | (fixture mới) | `QSettings` ghi vào thư mục tạm. |

Tên các test cũ giữ nguyên (kể cả chữ "dropdown"), để dễ so diff.

### 10.2 Test mới (`tests/test_ui_console.py`, offscreen)

- **Bộ thiết kế:** token đúng từng mã màu đã cho; 4 màu đèn giống nhau ở 2 theme; trong QSS, mã màu đèn chỉ xuất
  hiện ở selector của băng báo và dòng khóa; theme sáng không có chữ màu vàng; `gui.py` và `gui_widgets.py` không
  còn `setStyleSheet`; không dùng `QGraphicsEffect`.
- **Tương phản:** mọi cặp chữ/nền ≥ 4,5:1 và viền focus ≥ 3:1, ở cả 2 theme.
- **Font:** nạp được họ "Be Vietnam Pro" từ `assets/fonts`; thiếu file thì dùng font hệ thống, không lỗi. Chữ số
  của độ trễ rộng bằng nhau (`tnum`). Câu tiếng Nhật, Trung, Hàn không thiếu chữ nào (kiểm qua
  `QTextLayout.glyphRuns`), và câu tiếng Nhật dùng font Nhật (chỉ chạy trên macOS).
- **Kênh:** số kênh và tên đúng theo `ready_pairs()`; loại giọng của từng kênh đúng mặc định (Việt → Anh: cloud;
  Anh → Việt và Việt → Pháp: máy tính; Trung, Nhật, Hàn: cloud); chọn "Giọng cloud" thì mọi kênh ghi giọng cloud,
  chọn lại "Theo kênh" thì về mặc định. Bấm kênh khi đang dừng thì ghi cặp. Bấm kênh khi đang chạy thì gọi
  `switch_pair` một lần, khóa cột, có dòng "Đổi sang …". Bấm hai lần liên tiếp chỉ gọi một lần. Bị từ chối thì
  quay về cặp cũ.
- **Đèn:** dải đèn, đèn tròn, chấm và dải của thanh thu gọn nhận đúng màu đích ngay, và đạt đúng màu đó sau
  hiệu ứng (xanh, vàng, đỏ; dừng thì xám). Khi không có gì thay đổi thì không còn hiệu ứng nào chạy.
- **Ngăn Cài đặt:** mở bằng nút ở cột trái; rộng 344 px, nằm đè trong mặt bàn; đóng bằng nút ×, bằng Esc, và
  bằng nút ở cột trái.
- **Khóa khi chạy:** các mục xử lý bị khóa và hiện đúng dòng "Đang chạy: …"; "Giao diện" vẫn bấm được và đổi
  theme ngay trong lúc chạy.
- **Lưu "Giao diện":** chọn Tối thì `QSettings` có giá trị `dark`; cửa sổ tạo sau đó mở bằng theme tối.
- **Theo hệ thống:** phát `colorSchemeChanged(Dark)` thì đổi sang tối, phát `Light` thì về sáng. Đang ép Sáng
  thì tín hiệu không làm đổi theme.
- **Nhật ký:** là cửa sổ riêng (không phải con nằm trong cửa sổ chính, không luôn nổi), ẩn lúc đầu; mở bằng nút
  ở cột trái và bằng "Chi tiết"; nhận đủ các dòng như trước; `shutdown` ẩn nó.
- **Thanh thu gọn:** luôn nổi; dải 4 px; chấm; trạng thái ngắn; câu cắt bằng "…" và đầy đủ ở tooltip; nút chỉ có
  icon có `accessibleName`; bắt đầu và dừng được.
- **Bàn phím:** thứ tự Tab như §8; mọi nút chỉ có icon đều có `accessibleName` tiếng Việt.
- **Cỡ tối thiểu:** ở `minimumSize()` các nút ở hàng trạng thái không đè lên nhau và không bị cắt; 6 kênh hiện
  đủ; 3 ô số liệu hiện đủ chữ.
- **Không còn chữ tiếng Anh:** quét mọi trạng thái (dừng, chạy, lỗi, ngăn mở, cửa sổ nhật ký, thanh thu gọn),
  gồm cả `accessibleName`.
- **Script ảnh:** chạy `scripts/ui_screenshots.py --out <thư mục tạm>` trong tiến trình con, kiểm có đủ 20 file PNG (21 sau ghi chú 12 ở §17).

Dự kiến khoảng 40 test mới.

## 11. Ảnh để duyệt (`docs/ui/`)

`scripts/ui_screenshots.py` đặt `QT_QPA_PLATFORM=offscreen`, `QT_FONT_DPI=72`, `QT_SCALE_FACTOR=2` trước khi
nạp Qt. Script dùng một orchestrator giả, đưa vào các sự kiện mẫu (câu giống trong ảnh thiết kế, có cả câu tiếng
Pháp và tiếng Trung), rồi `grab()` từng cửa sổ. Thanh tiêu đề của macOS không có trong ảnh, vì `grab` chỉ chụp
phần nội dung.

| File | Nội dung |
|---|---|
| `full-light-off.png`, `full-light-green.png`, `full-light-yellow.png`, `full-light-red.png` | cửa sổ đầy đủ, theme sáng, 4 mức đèn |
| `full-dark-off.png`, `full-dark-green.png`, `full-dark-yellow.png`, `full-dark-red.png` | như trên, theme tối |
| `settings-light.png`, `settings-dark.png` | đang chạy, ngăn Cài đặt mở (có dòng khóa) |
| `error-light.png`, `error-dark.png` | có băng lỗi đỏ |
| `switched-light.png`, `switched-dark.png` | vừa đổi Việt → Anh sang Việt → Pháp (có dòng ngăn) |
| `compact-light-green.png`, `compact-light-yellow.png`, `compact-light-red.png` | thanh thu gọn, 3 mức đèn |
| `compact-dark-green.png`, `compact-dark-yellow.png`, `compact-dark-red.png` | như trên, theme tối |

Ảnh chụp ở 2×, mỗi ảnh khoảng 100–250 KB, tổng khoảng 3–4 MB.

## 12. Tài liệu

- `README.md` và `README.en.md`: viết lại mục "Giao diện dùng trong cuộc gọi" (cột Kênh ngôn ngữ, hàng trạng
  thái, dải chữ chạy, ô số liệu, ngăn Cài đặt, mục "Giao diện", cửa sổ nhật ký, thanh thu gọn, cỡ tối thiểu).
  Đổi "ô chọn cặp" thành "cột Kênh ngôn ngữ". Đổi "▶ Bắt đầu" / "■ Dừng" thành "Bắt đầu" / "Dừng". Thêm ảnh từ
  `docs/ui/`. Ghi chỗ lưu lựa chọn "Giao diện".
- `docs/manual_test.md`: các bước đang ghi "ô Giọng đọc ghi Giọng cloud" và "ô Bộ dịch ghi NLLB-600M" đổi thành:
  đọc dòng phụ của kênh và dòng "{cặp}: {bộ dịch}, {giọng}" trong Cài đặt. Thêm kịch bản thử mục "Giao diện":
  Sáng, Tối, Theo hệ thống; đổi chế độ của macOS khi app đang mở; tắt rồi mở lại app thì lựa chọn còn nguyên;
  đổi được khi đang chạy. Thêm bước dùng bàn phím (Tab, Space, Esc) và cửa sổ Nhật ký kỹ thuật.
- `docs/demo_checklist.md`: chọn cặp ở cột Kênh ngôn ngữ; chữ nút mới; thêm một bước kiểm mục "Giao diện" lúc
  chuẩn bị (để Sáng cho máy chiếu, hoặc Theo hệ thống).

## 13. Quyết định (đã duyệt 2026-12-17)

**Q1: dòng "Đang dịch…". Đã chọn A.** Hiện không có dữ liệu nào để hiện dòng này (§1.1).
- **A (tôi đề xuất):** không làm dòng "Đang dịch…" trong nhánh này. Dải chữ chỉ hiện các câu đã xong. Giữ đúng
  giới hạn "không đổi orchestrator và CLI". Ảnh chụp sẽ không có dòng này.
- **B:** thêm một sự kiện vào orchestrator. Khi một đoạn nhận dạng xong (sau bước khôi phục dấu câu, trước khi
  dịch), phát `Event(INFO, …, data={"transcribed": câu gốc})`. CLI phải bỏ qua sự kiện này, nếu không mỗi câu sẽ
  in thêm một dòng. GUI hiện "Đang dịch…" kèm câu gốc, và thay bằng câu dịch khi `RESULT` của đoạn đó tới, hoặc
  bỏ dòng khi đoạn bị bỏ qua hay hết phiên. Cách này sửa `orchestrator.py` và `cli.py` (vài dòng, thêm test), tức
  là phá giới hạn đã đặt.

**Mặc định D1–D10: đã đồng ý cả 10, D6 có chỉnh:**

- **D1.** Số (độ trễ, thống kê) dùng SF Pro có `tnum`, vì Be Vietnam Pro không có (§1.2).
- **D2.** Chữ Trung, Nhật, Hàn dùng font hệ thống, có chỉ định font dự phòng theo ngôn ngữ (§1.3).
- **D3.** Style nền Fusion và QSS cho toàn app.
- **D4.** Tab đi qua mọi nút trên macOS (`setTabFocusBehavior`), dù hệ thống chưa bật "Điều hướng bàn phím".
- **D5.** Đèn tròn không có icon, theo ảnh. Nghĩa của đèn vẫn có câu chữ đi kèm và có `accessibleName`.
- **D6.** Nút ở cột trái luôn ghi "Cài đặt". Ảnh tối ghi "Cài đặt đang mở", nhưng mục 7 của yêu cầu quy định
  nút phải ghi hành động. **Chỉnh khi duyệt:** khi ngăn đang mở, nút hiển thị ở trạng thái đang bấm (nút bật/tắt
  ở trạng thái bật: nền lõm, viền màu focus) để người dùng biết ngăn đang mở.
- **D7.** Thanh thu gọn: trạng thái ngắn là lý do chính của đèn bỏ phần trong ngoặc; câu đầy đủ ở tooltip. Câu
  phụ của đèn xanh trong ảnh ("Nghỉ một nhịp giữa các câu…") không phải chữ có sẵn của đèn, nên tôi không thêm:
  khi xanh mà không có lý do phụ thì dòng phụ để trống.
- **D8.** Bộ dịch và Giọng đọc hiện "Theo kênh", và có một dòng phụ cho biết kênh đang chọn thực dùng gì.
- **D9.** "Sao chép tất cả" giữ đúng dạng chữ cũ ("câu gốc", "bản dịch", dòng ngăn "— Việt → Pháp —"), để ai đang
  dán vào báo cáo không bị đổi.
- **D10.** Hai băng báo chạy cả chiều ngang ngay dưới dải đèn, không bo góc.

## 14. Commit (trên `feat/ui-console`, push, không merge)

1. **theme:** `gui_theme.py`, font và `OFL.txt`, `scripts/ui_contrast.py`, fixture `QSettings`, test của bộ thiết
   kế. Giao diện cũ chưa đổi; mọi test pass.
2. **bố cục chính:** `gui_widgets.py` và `gui.py` (dải đèn, băng báo, cột kênh, hàng trạng thái, dải chữ chạy, ô
   số liệu, cửa sổ nhật ký), `gui_strings.py`, các test cũ ở §10.1, test mới của phần này.
3. **Cài đặt:** ngăn kéo, "Theo kênh", "Giao diện", khóa khi chạy, lưu lựa chọn, test.
4. **thu gọn:** thanh thu gọn, test.
5. **ảnh:** `scripts/ui_screenshots.py`, `docs/ui/*.png`, test của script.
6. **tài liệu:** README, README.en, `manual_test.md`, `demo_checklist.md`, trạng thái của plan này.

Chạy toàn bộ test trước mỗi commit.

## 15. Rủi ro

| Rủi ro | Cách giảm |
|---|---|
| Viết lại widget làm hỏng hành vi đang dùng cho demo (đổi cặp khi chạy, khóa, băng báo) | Không đụng phần xử lý sự kiện; mọi test cũ về hành vi vẫn chạy, chỉ đổi cách chúng chạm vào widget. Main không đổi tới khi duyệt. |
| Test GUI bị segfault khi Python dọn cửa sổ (đã gặp ở `plan-gui-redesign.md`) | Cửa sổ nhật ký và ngăn Cài đặt là con của `MainWindow`; fixture dọn theo thứ tự và `deleteLater()`. Chạy toàn bộ test nhiều lần. |
| Test dựa trên hiệu ứng chạy theo thời gian nên chập chờn | Test kiểm màu đích ngay lập tức, và chờ màu cuối theo điều kiện (có giới hạn thời gian), không `sleep` cố định. |
| `setColorScheme` không tác dụng ở một số nền tảng (offscreen) | Chỉ dùng để thanh tiêu đề khớp màu; theme của app không phụ thuộc vào nó. Test phát tín hiệu trực tiếp. |
| QSS ở app làm đổi giao diện của các cửa sổ khác trong cùng tiến trình test | Chấp nhận được: app thật chỉ có cửa sổ của mình; test không kiểm kiểu cũ nữa. |
| Đặt lại stylesheet cho cả app khi đổi theme mất vài chục ms | Chỉ xảy ra khi người dùng hoặc macOS đổi chế độ. |
| Fusion trông khác giao diện gốc của macOS (ô chọn, thanh cuộn) | Có chủ đích: bản thiết kế không theo giao diện gốc. Kiểm trên máy thật theo kịch bản mới trong `docs/manual_test.md` (§12). |
| Tên font CJK khác trên máy khác hoặc hệ khác | `setFamilies` chỉ là thứ tự ưu tiên; thiếu font thì Qt tự chọn như cũ. |
| Ảnh 2× làm repo nặng thêm khoảng 3–4 MB | Chấp nhận được, vì ảnh dùng lại cho báo cáo. Có thể chụp 1× nếu muốn nhẹ hơn. |
| Ở cỡ tối thiểu chữ dài (câu đèn, tên thiết bị) làm vỡ hàng | Câu đèn xuống dòng; tên thiết bị cắt bằng "…"; có test ở cỡ tối thiểu (xem ghi chú 1 ở §17 về dpi). |

## 16. Hướng sau

- **Dòng "Đang dịch…" (phương án B của Q1), làm ở nhánh riêng nếu cần.** Khi một đoạn nhận dạng xong (sau bước
  khôi phục dấu câu, trước khi dịch), orchestrator phát `Event(INFO, …, data={"transcribed": câu gốc})` kèm
  `session_id` và `segment_id`. CLI bỏ qua sự kiện này, để mỗi câu không in thêm một dòng. GUI hiện "Đang dịch…"
  màu nhạt kèm câu gốc ở cuối dải chữ chạy; thay bằng câu dịch khi `RESULT` của cùng đoạn tới; bỏ dòng khi đoạn
  bị bỏ qua (cảnh báo của đoạn đó) hoặc khi phiên kết thúc. Cần sửa `orchestrator.py`, `cli.py` và thêm test cho
  cả ba phía.

## 17. Ghi chú khi làm (2026-12-17)

Đã làm đủ 6 commit của §14. Các chỗ khác với plan, hoặc plan chưa nói rõ:

1. **Test chạy ở `QT_FONT_DPI=72`** (`tests/conftest.py`), không phải 96 dpi như §15 dự kiến. Ở 72 dpi, 1 pt bằng
   1 px như trên macOS thật, nên cỡ chữ, cỡ tối thiểu 760 × 560 và ảnh chụp khớp với máy thật. Ở 96 dpi, chữ to
   hơn máy thật khoảng một phần ba và bố cục test không còn giống thứ người dùng thấy.
2. **Font CJK đứng đầu danh sách** khi câu là tiếng Trung, Nhật hoặc Hàn (`setFamilies([PingFang SC, Be Vietnam
   Pro])`, không phải Be Vietnam Pro trước rồi tới font CJK). Qt nhớ font dự phòng của chữ Hán theo họ font đầu
   tiên: để Be Vietnam Pro đầu thì câu nào vẽ trước (Nhật hay Trung) quyết định font cho câu sau, và chữ Hán của
   câu tiếng Nhật có thể vẽ bằng PingFang. Có test vẽ ja → zh → ko → zh → ja.
3. **Con số dùng font hệ thống** (`.AppleSystemUIFont`, tức SF Pro, có `tnum`), đúng D1.
4. **Mũi tên của ô chọn và dấu tích của ô đánh dấu là file PNG nhỏ** do `gui_theme.glyph_file` vẽ ở 2x, ghi vào thư
   mục tạm (`$TMPDIR/audio-translator-ui/`). Lý do: khi QSS đã tô khung ô chọn và ô đánh dấu thì style gốc không vẽ
   mũi tên và dấu tích nữa, mà QSS chỉ nhận ảnh qua đường dẫn file. Viền ô đánh dấu dùng màu chữ phụ (đạt 3:1), có
   trong bảng tương phản.
5. **Thanh thu gọn giữ thanh tiêu đề của macOS** (cửa sổ thường, luôn nổi), không phải khung tự vẽ bo 12 px. Lý do:
   kéo thanh đi chỗ khác và nhớ vị trí (hành vi cũ) cần thanh tiêu đề; khung tự vẽ phải tự làm lại việc kéo. Nội
   dung thanh nền `desk`, dải đèn 4 px ở mép trên nội dung.
6. **Trạng thái ngắn của thanh thu gọn (D7):** bỏ phần trong ngoặc; nếu vẫn rộng hơn 110 px thì lấy cụm trước dấu
   phẩy ("Đang nghe, nói bình thường" → "Đang nghe", như trong ảnh thiết kế); vẫn quá dài thì cắt bằng "…". Câu
   đầy đủ (kèm các lý do khác) ở tooltip. Mọi câu của đèn đều có dạng "cụm, lời khuyên", nên cụm trước dấu phẩy luôn
   đọc được.
7. **Câu đèn khi chưa chạy là "Chưa chạy"**, dòng phụ là trạng thái ("Đã dừng", "Đang tải model…"); khi đèn sáng,
   dòng phụ là "Cũng: …" nếu có lý do khác, không có thì để trống (D7).
8. **Ngăn Cài đặt phát tín hiệu đóng trước khi trượt ra** (không phải sau khi ẩn), để focus đang nằm trong ngăn
   được trả về nút "Cài đặt" khi đóng bằng Esc.
9. **Tooltip của ô Bộ dịch và Giọng đọc** đổi chữ cho khớp "Theo kênh" ("Theo kênh: mặc định của từng cặp: …").
10. **Ảnh** (`docs/ui/`, 20 file, khoảng 2,7 MB): cửa sổ đầy đủ chụp ở 960 × 640 (ảnh 1920 × 1280); trạng thái
    "chưa chạy" là lúc vừa mở app (chưa có câu nào). Script chạy khoảng 2 giây.
11. Số test: 852 trên main → 899 trên nhánh (47 test mới trong `tests/test_ui_console.py`, gồm 39 hàm test và các
    biến thể tham số). **20 test cũ được sửa, không xóa test nào** (tên giữ nguyên), cùng 2 hàm phụ của test
    (`visible_strings` trong `test_gui_redesign.py` quét thêm `accessibleName`; `_voice` trong `test_pair_en_vi.py`
    đọc giọng thực dùng thay cho chữ của ô chọn) và `conftest.py` (chỉ thêm: `QT_FONT_DPI=72`, fixture lưu
    `QSettings` vào thư mục tạm). So với bảng §10.1: thêm `test_gui_voice_pick_holds_for_every_pair` không đổi ý
    (chỉ chọn theo `findData`); các test còn lại đúng như bảng.
12. **Sau lần thử trên máy thật (2026-12-17): cột chữ của dải chữ chạy rộng tối đa 960 px**
    (`gui_theme.TRANSCRIPT_MAX_WIDTH`), căn trái. Áp dụng cho câu dịch, câu gốc, độ trễ (ở mép phải của cột), đường
    kẻ dưới câu và dòng ngăn (nằm giữa cột). Hàng rộng hơn 960 + 2 × 24 px thì phần dư thành lề phải; chiều cao của
    hàng tính theo chiều rộng của cột, nên câu dài xuống dòng ở 960 px. Cửa sổ hẹp hơn thì cột co giãn như trước,
    nên 20 ảnh cũ (960 × 640) không đổi điểm ảnh nào. Thêm ảnh `wide-light.png` (cửa sổ 1600 × 900) và 2 test
    (tổng 901 test).
    "Sao chép tất cả", "Xóa" và ô số liệu vẫn trải theo cả vùng (ngoài phạm vi yêu cầu); xem ghi chú 13.
13. **(2026-12-18) Hàng nút và ô số liệu thẳng theo cột khi cửa sổ rộng.** Chữ "Xóa" kết thúc ở mép phải của cột
    (đúng chỗ chữ độ trễ kết thúc; nút phẳng có lề trong 8 px), ba ô số liệu chia đều trong chiều rộng cột.
    Cửa sổ hẹp hơn thì giữ như cũ (lề phải 16 px của hàng nút, 24 px của ô số liệu). Đường kẻ trên ô số liệu
    vẫn chạy hết vùng, như đường kẻ dưới hàng trạng thái. Chụp lại `wide-light.png`, thêm 2 test; 20 ảnh
    khác không đổi điểm ảnh nào. Tổng 903 test.
14. **(2026-12-18) Ba ô số liệu tính cả lượt chạy từ lúc bấm Bắt đầu, gồm mọi kênh.** Trước đó `gui.py` đặt lại
    số liệu khi nhận sự kiện `pair_switched` (có từ main, commit 270d290), nên sau khi đổi kênh "Số câu đã dịch"
    chỉ đếm câu của kênh mới (ảnh `wide-light.png` cũ: 1 trong khi có 4 câu). Nay chỉ bấm Bắt đầu
    (`TranscriptView.new_run`) và Xóa mới đặt lại; Dừng giữ số liệu trên màn hình. Nhãn "Trung vị phiên" thành
    "Trung vị", nhãn và giá trị có tooltip "Tính từ lúc bấm Bắt đầu, gồm mọi kênh". Thanh thu gọn không hiện số
    liệu nên không đổi. Orchestrator, phiên của nó, latency log và CLI không đổi. "Số câu đã dịch" vẫn chỉ đếm câu
    có độ trễ đo được, như trước. Sửa 1 test cũ (`test_sentence_blocks_and_statistics`: nhãn "Trung vị"), thêm
    4 test (nhãn và tooltip; đổi kênh không đặt lại; Xóa đặt lại; Bắt đầu đặt lại). Chụp lại 15 ảnh cửa sổ đầy
    đủ (chữ "phiên" mất khỏi nhãn; `switched-*` hiện 3 câu, `wide-light` hiện 4); 6 ảnh thanh thu gọn không đổi.
    Tổng 907 test.
