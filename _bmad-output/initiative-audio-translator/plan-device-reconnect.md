---
title: 'Nối lại thiết bị âm thanh mà không phải mở lại app (làm mới PortAudio khi bấm Bắt đầu)'
type: 'sửa lỗi'
created: '2026-12-21'
status: 'xong 2026-12-21: (u) và (t) bước 9–11 đạt; chờ người dùng tạo PR và merge'
baseline_revision: '06a6b45'
branch: 'fix/device-reconnect'
route: 'nhanh'
risk: 'trung bình (dùng hàm nội bộ của sounddevice; Pa_Terminate khi còn luồng mở có thể làm sập app)'
context: ['plan-packaging.md', 'plan-ui-console.md']
---

## Mục đích và giới hạn

- **Lỗi:** ngắt tai nghe khi đang chạy thì app báo đúng ("Thiết bị '…' ngừng hoạt động – cắm lại rồi bấm Bắt
  đầu"). Nhưng nối lại rồi bấm Bắt đầu thì báo `Cannot open input device '…': Error opening InputStream: Internal
  PortAudio error [PaErrorCode -9986]`. Chỉ có cách Cmd+Q rồi mở lại app. Lỗi gặp ở kịch bản (t) bước 9 ngày 21/12
  (`plan-packaging.md` §18, mục 10), với AirPods qua Bluetooth.
- **Lỗi đi kèm:** tai nghe cắm sau khi mở app không có trong danh sách Micro và Đầu ra của Cài đặt.
- **Kết quả mong muốn:**
  - nối lại thiết bị, chờ vài giây, bấm Bắt đầu là chạy;
  - danh sách thiết bị trong Cài đặt thấy thiết bị vừa cắm.
- **Phạm vi:** áp dụng cho cả `uv run` và .app, vì cả hai dùng chung `src/`.
- **Không đổi:** pipeline, độ trễ của một câu, CLI `--list-devices`, cách chọn thiết bị theo tên.
- **Nhánh:** `fix/device-reconnect` tạo từ `main` (`06a6b45`); push, không merge. Không sửa trên `feat/packaging`.

## Nguyên nhân (đã kiểm trong code và log)

- **Không làm mới danh sách PortAudio:**
  - `sounddevice` khởi tạo PortAudio một lần, lúc import.
  - PortAudio trên macOS không tự làm mới danh sách thiết bị.
  - Trong `src/` không có chỗ nào gọi `sd._terminate()` hay `sd._initialize()`.
- **Đường đi khi bấm Bắt đầu:**
  - `Orchestrator._start_session` gọi `resolve_device(name)` (`orchestrator.py:550–551`);
  - `resolve_device` tìm theo tên trong `sd.query_devices()` (`devices.py:37`);
  - rồi `sd.InputStream(device=index)` (`capture.py:21`).
  - Sau khi nối lại AirPods, chỉ số vẫn là [1], nhưng trỏ vào thiết bị CoreAudio đã mất. `app.log` của (t) ghi
    `PaMacCore … err='!obj'` (`kAudioHardwareBadObjectError`) và `err='-10851'` (`kAudioUnitErr_InvalidPropertyValue`).
- **Danh sách trong Cài đặt** chỉ được dựng một lần, khi tạo cửa sổ (`gui.py:148–149`).

## Đề xuất

1. **`devices.py`: thêm `refresh()`.**
   - Gọi `sd._terminate()` rồi `sd._initialize()` trong một khóa của module.
   - `list_devices` và `resolve_device` giữ nguyên, và cũng lấy khóa đó, để không đọc danh sách giữa lúc đang khởi tạo
     lại.
   - Nếu `_initialize()` lỗi: ném `DeviceError` có lời rõ ràng, và để bộ đếm `_initialized` của sounddevice ở trạng
     thái đúng.
2. **Orchestrator: làm mới trước khi tìm thiết bị.**
   - Ở mỗi lần bấm Bắt đầu, `_start_session` gọi `self._refresh_devices()` trước `self._resolve(...)`.
   - `_refresh_devices` mặc định là `devices.refresh`, và tiêm được như `device_resolver` để test.
   - Chỉ làm mới khi không còn luồng nào mở: `_capture` và `_output` hoặc chưa có, hoặc đã `stop()` và `close()`
     xong.
   - Vì Dừng trên giao diện chạy `orch.stop` ở một luồng riêng (`at-gui-stop`), phần đóng luồng và phần làm mới dùng
     chung một khóa.
   - Làm mới lỗi thì phiên không mở, trạng thái về "Đã dừng", và băng đỏ báo lỗi đó.
   - Không thấy thiết bị theo tên sau khi làm mới (AirPods chưa sẵn sàng) thì báo "Chưa thấy thiết bị '…'. Chờ vài
     giây rồi bấm Bắt đầu lại", thay cho lỗi PortAudio.
3. **Giao diện: làm mới danh sách Micro và Đầu ra.**
   - Lúc nào làm mới: khi mở Cài đặt mà app không chạy (gọi `devices.refresh()` rồi dựng lại hai danh sách), và sau
     mỗi lần Bắt đầu thành công (chỉ đọc danh sách mới, không khởi tạo lại).
   - Giữ lựa chọn theo tên.
   - Đầu ra vẫn ưu tiên BlackHole như hiện nay, và không bao giờ tự chọn loa.
4. **Không đổi:**
   - `--cli --list-devices`, vì mỗi lần là một tiến trình mới;
   - `macos_app/`;
   - cách ghi latency log.

## Test (sounddevice giả, không cần thiết bị thật)

- **`tests/test_devices.py` (mới):**
  - một module `sd` giả có `_initialize`, `_terminate` và `query_devices`, trả danh sách khác nhau sau mỗi lần khởi
    tạo lại;
  - `refresh()` gọi đúng thứ tự terminate rồi initialize;
  - `resolve_device` sau khi làm mới trả đúng chỉ số mới;
  - `_initialize` lỗi thì ra `DeviceError`;
  - hai luồng gọi `refresh` và `list_devices` cùng lúc không đọc danh sách dở dang.
- **`tests/test_orchestrator.py`:**
  - mỗi lần Bắt đầu gọi refresher đúng một lần, trước resolver;
  - refresher không bao giờ chạy khi còn luồng mở (luồng giả ghi lại thứ tự `stop`, `close`, `refresh`);
  - refresher lỗi thì phiên ở trạng thái STOPPED, có sự kiện ERROR, không mở luồng nào;
  - mô phỏng lỗi -9986: phiên 1 mất thiết bị, `refresh` đổi danh sách, phiên 2 mở được;
  - đổi kênh khi đang chạy làm theo Q1.
- **`tests/test_gui_redesign.py`:**
  - mở Cài đặt khi đang dừng thì danh sách được dựng lại và giữ lựa chọn;
  - khi đang chạy thì không làm mới;
  - thiết bị đã chọn biến mất thì làm theo Q2.
- **Toàn bộ test:** 907 test của `main` cộng các test mới đều pass; không sửa test cũ, trừ chỗ phải tiêm refresher
  giả.

## Kịch bản thử tay (thêm (u) vào `docs/manual_test.md`)

Chạy hai lần: một lần bằng `uv run audio-translator --latency-log "$LOG"` trong app Terminal, một lần bằng .app (cần
build lại sau khi nhánh này vào `feat/packaging`; xem Q4).
1. Cắm AirPods, bấm Bắt đầu ở Việt → Anh, nói một câu.
2. Ngắt AirPods khi đang chạy: băng đỏ trong khoảng 2 s, "Đã dừng" (như hiện nay).
3. Nối lại, chờ 3 s, bấm Bắt đầu: chạy. Nói một câu: có bản dịch. Đây là phần nối lại của (t) bước 9.
4. Bấm Bắt đầu ngay lúc vừa nối lại, khi chưa tới 1 s: hoặc chạy, hoặc báo "Chưa thấy thiết bị…". Không được có lỗi
   PortAudio, không được treo hay sập.
5. Dừng, ngắt AirPods, mở Cài đặt: AirPods không còn trong danh sách. Nối lại, đóng rồi mở Cài đặt: AirPods có lại.
6. Mở app khi chưa cắm tai nghe, cắm vào, mở Cài đặt: thấy tai nghe mà không phải mở lại app.
7. Đổi qua lại ba kênh khi đang chạy: nhanh như trước (so với (r)).
8. Bốn lần Bắt đầu và Dừng liền nhau, rồi Cmd+Q: không treo, không còn tiến trình.
9. Terminal hoặc `app.log` không có Traceback. Đo thêm: thời gian từ bấm Bắt đầu tới đèn xanh, trước và sau khi sửa.

## Rủi ro

| Rủi ro | Cách giảm |
|---|---|
| `_terminate` và `_initialize` là hàm nội bộ của sounddevice (bản 0.5.6 trong `uv.lock`); có thể đổi khi nâng cấp | gói trong một hàm duy nhất ở `devices.py`; test chạy trên bản đã khóa; ghi chú ở `uv.lock` khi nâng cấp |
| `Pa_Terminate` khi còn luồng mở làm sập app (lỗi C, không bắt được bằng Python) | chỉ làm mới khi không còn luồng nào; dùng chung khóa với phần đóng luồng; test thứ tự `stop`, `close`, `refresh` |
| `Pa_Initialize` trên macOS mất vài chục tới vài trăm ms, nhiều hơn khi có thiết bị Bluetooth | chỉ cộng vào thời gian Bắt đầu, không vào độ trễ của câu; đo ở bước 9 của kịch bản; xem Q1 về đổi kênh |
| Chỉ số thiết bị đổi sau khi làm mới | luôn tìm lại theo tên ở mỗi lần Bắt đầu (đã như vậy); không giữ chỉ số qua các phiên |
| AirPods vừa nối lại chưa xuất hiện trong CoreAudio (1–3 s) | thông báo "Chưa thấy thiết bị…" rõ ràng; người dùng bấm lại |
| Làm mới từ giao diện trùng lúc đang Bắt đầu hay Dừng ở luồng khác | chỉ làm mới khi trạng thái IDLE hay STOPPED; khóa ở `devices.py` |
| .app: chưa thử lại cùng bản build | thử (u) bằng .app trước khi dùng .app cho demo (Q4) |

## Thời gian

| Việc | Ước tính |
|---|---|
| `devices.refresh` và orchestrator, cộng test | 1,5–2 giờ |
| Giao diện làm mới danh sách, cộng test | 1–1,5 giờ |
| Kịch bản (u) và README mục thiết bị | 0,5 giờ |
| Thử tay (u) bằng `uv run` | 0,5 giờ |
| Thử (u) bằng .app (merge vào `feat/packaging`, build, thử) | 0,5–1 giờ |
| **Tổng** | **4–5,5 giờ** |

## Commit (trên `fix/device-reconnect`, push, không merge)

1. Plan này.
2. `devices.refresh`, orchestrator, `tests/test_devices.py`, test orchestrator.
3. Làm mới danh sách trong Cài đặt, test giao diện.
4. Kịch bản (u) trong `docs/manual_test.md`.

## Câu hỏi cần chọn

- **Q1. Đổi kênh khi đang chạy có làm mới PortAudio không?**
  - A (đề xuất): không. Khi đổi kênh, phiên mới mở lại đúng thiết bị đang chạy tốt, nên giữ việc đổi kênh nhanh như
    hiện nay.
  - B: có, cho thống nhất, nhưng đổi kênh chậm thêm thời gian `Pa_Initialize`.
- **Q2. Thiết bị đã chọn không còn trong danh sách mới thì sao?**
  - A (đề xuất): giữ tên đó trong ô, ghi thêm "(không thấy)". Bấm Bắt đầu thì báo "Chưa thấy thiết bị…".
  - B: tự về "(Mặc định của hệ thống)" cho Micro. Đầu ra thì luôn phải chọn tay.
- **Q3. Làm mới danh sách khi nào?**
  - A (đề xuất): khi mở Cài đặt lúc đang dừng, và sau mỗi lần Bắt đầu.
  - B: thêm nút "Làm mới" cạnh ô Micro.
  - C: theo dõi thay đổi thiết bị của CoreAudio. Cách này cần thêm thư viện; để sau.
- **Q4. Làm khi nào?**
  - A: 22/12, trước khi ngừng sửa code từ 23/12. Khi đó phải merge vào `feat/packaging`, build lại, và thử lại (t)
    bước 9–11 cùng (u). Build lại bằng cùng chứng chỉ thì không bị hỏi lại quyền micro.
  - B (đề xuất): sau demo 27/12. Demo dùng cách tạm thời: nếu tai nghe rớt kết nối thì Cmd+Q rồi mở lại app. Ghi cách
    này vào `demo_checklist`.

## Quyết định (đã duyệt 2026-12-21)

- **Q1 = A:** đổi kênh khi đang chạy không làm mới PortAudio.
- **Q2 = A:** thiết bị đã chọn mà không còn trong danh sách thì giữ tên trong ô, ghi thêm "(không thấy)".
- **Q3 = A:** làm mới danh sách khi mở Cài đặt lúc đang dừng, và sau mỗi lần Bắt đầu.
- **Q4 = A:** làm ngay, xong trước 22/12 20:00.
  - Nhánh này nhận `origin/main` (đã có phần đóng gói, merge qua PR) rồi mới code.
  - Trước khi build lại, sao lưu DMG đã thử (`6ed75b4`).
  - Đạt: cập nhật `demo_checklist` (mở bằng .app, `uv run` dự phòng). Người dùng tự tạo PR và merge.
  - Không đạt trước 22/12 20:00: dừng, không merge, demo bằng bản sao lưu `6ed75b4`, và bước 7 của `demo_checklist`
    ghi cách tạm thời (Cmd+Q, mở lại app, chọn micro, Bắt đầu).
- **Cổng 22/12 (người dùng kết luận):** demo bằng .app, `uv run` dự phòng. Điều 2 chỉ hỏng vì lỗi trong `src/`, dùng
  chung với `uv run`; mọi phần riêng của .app đều đạt.

## Kết quả (2026-12-21)

### Đã làm

| Commit | Nội dung |
|---|---|
| `70da02a` | plan này |
| `6a527d0` | merge `origin/main` (đã có phần đóng gói, PR #26), không xung đột |
| `f5000e0` | `devices.refresh`; orchestrator làm mới trước khi tìm thiết bị; `is_open` của `AudioCapture` và `VirtualOutput`; `tests/test_device_reconnect.py` (12 test) |
| `ae7eefc` | Cài đặt đọc lại danh sách, "(không thấy)", băng đỏ "Chưa thấy thiết bị…"; `tests/test_gui_device_lists.py` (8 test) |
| `1108b96` | kịch bản (u) trong `docs/manual_test.md` |
| commit này | kết quả, `demo_checklist`, số test trong README |

### Khác với đề xuất

- **Không có khóa chung giữa phần đóng luồng và phần làm mới.** Không cần, vì hai việc này không thể chạy cùng lúc:
  - `_stop_session` và `_abort_session` đóng hết luồng (`_teardown_streams`) rồi mới đặt STOPPED, trong
    `self._lock`.
  - Bắt đầu chỉ chạy được từ IDLE hay STOPPED. Giao diện cũng chỉ làm mới khi đang dừng.
  - Thêm một lớp an toàn: orchestrator không làm mới nếu `is_open` của luồng cũ còn đúng. Khi đó nó ghi WARNING
    "Audio devices not refreshed…" và vẫn tiếp tục.
- **Tên file test khác plan:** test nằm trong `tests/test_device_reconnect.py` (devices, orchestrator) và
  `tests/test_gui_device_lists.py` (giao diện), không thêm vào `test_devices.py`, `test_orchestrator.py` hay
  `test_gui_redesign.py`.
- **Vì sao tách hai file test:** để chung một file thì toàn bộ test bị segfault ở lần thu gom rác sau một test của
  `test_frontends.py` (`~QBoxLayout`).
  - Lỗi đổi theo số test chạy trước nó: bỏ một test không dùng Qt là hết.
  - Lỗi vẫn còn khi các cửa sổ test dùng lại cách cũ (danh sách cố định).
  - Vậy đây là lỗi của môi trường test Qt, không phải của code mới.
  - Test giao diện được tách sang file chạy sau `test_frontends.py`, cạnh các test cửa sổ khác. Toàn bộ test chạy 3
    lần liền đều đạt.
- **Bước 4 của (u):** plan ghi "không được có lỗi PortAudio" khi bấm Bắt đầu lúc tai nghe vừa nối. (u) cho phép thêm
  một băng đỏ rồi bấm lại. Trên thực tế không có lỗi PortAudio nào (xem bên dưới).
- **README:** chỉ cập nhật số test. Mục thiết bị trong README không có câu nào nói app chỉ đọc danh sách lúc mở,
  nên không phải sửa.

### Test

- Toàn bộ test: 968 passed (948 cũ và 20 mới), chạy 3 lần liền.
- Lần cuối, bằng lệnh của README (`QT_QPA_PLATFORM=offscreen uv run --group eval pytest -q`): 968 passed, 71,9 s.
- `--cli --list-models` in ra giống hệt trước khi sửa.
- `uv run audio-translator`: mở như cũ.
- Một lần `devices.refresh()` thật mất khoảng 4 ms khi không có thiết bị Bluetooth.

### Thử tay (người dùng, máy thật, AirPods qua Bluetooth)

- **(u) bằng `uv run`: đạt cả 9 bước** (log `latency_reconnect_20261221_2245`, `_2303`, `_2310`).
  - Ngắt khi đang chạy: băng đỏ hiện ngay. Nối lại, bấm Bắt đầu một lần là chạy, không phải Cmd+Q.
  - Bấm Bắt đầu trước khi tai nghe kịp nối: băng đỏ "Chưa thấy thiết bị '…'"; bấm lại sau vài giây thì chạy.
  - Bấm ngay lúc tai nghe vừa nối: chạy ngay. Không có `PaErrorCode` lần nào.
  - Cài đặt: tai nghe vừa ngắt hiện "(không thấy)", nối lại thì hết. Mở app khi chưa nối tai nghe: nối xong, mở
    Cài đặt là thấy.
  - Đổi kênh 4 lần khi đang chạy: nhanh như trước, không làm mới PortAudio (Q1).
  - 6 vòng Bắt đầu/Dừng rồi Cmd+Q: không treo, không còn tiến trình. Không có Traceback.
- **Thời gian làm mới khi bấm Bắt đầu:** thường 7–8 ms; lần Bắt đầu đầu tiên sau khi mở app 36–68 ms; một lần
  688 ms, ngay sau Dừng, có thể vì AirPods đang chuyển chế độ Bluetooth. Thời gian này chỉ cộng vào lúc Bắt đầu,
  không cộng vào độ trễ của câu.
- **.app mới:**
  - build 143 từ `1108b96`, ký "Audio Translator Dev", smoke 11 mục, 0 lỗi;
  - DMG sha256 `bc07faff3002fa57ddd524ab8c57af82cac2f2e102be6e8efd45ab2901ed52f0`;
  - bản sao lưu `6ed75b4`: `8c44865d…f61df`.
- **Cài lại .app và làm lại (t) bước 9–11: đạt.**
  - Cài lại: không có Gatekeeper, không bị hỏi lại quyền micro (cùng chứng chỉ).
  - Bước 9: ngắt tai nghe thì có băng đỏ; nối lại, bấm Bắt đầu một lần là chạy (làm mới mất 7 ms). `app.log` chỉ có
    một dòng `err='-50'` lúc ngắt, không có `!obj` hay `-9986`.
  - Bước 10: Cmd+Q khi đang chạy, app đóng dưới 1 s.
  - Bước 11: mở lại không bị hỏi quyền micro.
- **Điểm nhỏ, để sau demo:** cột trái cắt chữ "AirPods của …", nên không thấy phần "(không thấy)". Tooltip vẫn có đủ
  tên. Có thể đặt "(không thấy)" lên trước tên, hoặc đổi màu.

### Kết luận

- Đạt trước hạn 22/12 20:00.
- `demo_checklist`: mở bằng .app, `uv run` dự phòng. Bước 7 của kịch bản giữ nguyên.
- Người dùng tạo PR `fix/device-reconnect` → `main` và merge. Sau đó build .app lần cuối từ `main` và cài lại.
