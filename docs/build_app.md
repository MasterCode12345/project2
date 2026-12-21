# Build Audio Translator.app và file .dmg

Tài liệu cho người build app từ mã nguồn. Người chỉ cài app từ file .dmg đọc tệp "Đọc trước khi cài.txt" có sẵn
trong .dmg (nguồn: [macos_app/doc_truoc_khi_cai.txt](../macos_app/doc_truoc_khi_cai.txt)). Lý do của từng lựa chọn
nằm trong plan đóng gói (`_bmad-output/initiative-audio-translator/plan-packaging.md`).

Như README, mỗi dòng lệnh dán riêng được vào zsh; trong khối lệnh không có chú thích `#`.

## Cần có

- Mac chip Apple, macOS 14 trở lên; `uv` và mã nguồn đã `uv sync` như README mục 4.
- Khoảng 2 GB ổ trống cho `build/` và `dist/`.
- Không bắt buộc: model trong `~/.cache` (README mục 4, bước 4). App không chứa model; thiếu model thì smoke test
  báo BỎ QUA ở mục model, build vẫn xong.

## Một lệnh build

Chạy trong thư mục repo:

```sh
uv run --group package python macos_app/build.py
```

- Lần đầu, `uv` cài PyInstaller (nhóm `package`). `uv sync` thường không cài nhóm này.
- Lệnh chạy 8 bước và in từng bước:
  1. kiểm máy;
  2. vẽ icon;
  3. chạy PyInstaller;
  4. ký và kiểm chữ ký;
  5. kiểm nội dung app;
  6. smoke test bằng `--self-test` của app;
  7. tạo DMG và kiểm DMG;
  8. in kích thước và sha256.
- Có lỗi ở bước nào thì dừng ở bước đó, in "LỖI: …" và trả mã 1.
- Đo ngày 18/12/2026 trên máy build: khoảng 30 s; app 224 MB, DMG 87 MB.

Kết quả:
- `dist/Audio Translator.app`
- `dist/AudioTranslator-<phiên bản>-arm64.dmg`, gồm app, lối tắt tới Applications và "Đọc trước khi cài.txt".

Tùy chọn:
- `--no-dmg`: không tạo DMG.
- `--no-smoke`: không chạy smoke test.
- `--sign <tên>`: ký bằng chứng chỉ khác; `--sign -` ký lại ad-hoc.

`build/` và `dist/` nằm trong `.gitignore`.

## Smoke test riêng

Bản đã build:

```sh
"dist/Audio Translator.app/Contents/MacOS/Audio Translator" --self-test
```

Cùng bộ kiểm, chạy ngoài app để so:

```sh
uv run python macos_app/launcher.py --self-test
```

- Mỗi mục in một dòng OK, BỎ QUA hoặc LỖI; có LỖI thì mã thoát là 1.
- Không mở micro, không ra mạng.
- `--self-test=net` kiểm thêm giọng Edge (cần mạng).

## Chữ ký và quyền micro

- **Chưa có chứng chỉ:** `build.py` giữ chữ ký ad-hoc của PyInstaller. macOS nhớ quyền micro theo mã băm của
  từng bản build, nên **mỗi lần build lại, app bị hỏi lại quyền micro**.
- **Có chứng chỉ "Audio Translator Dev"** trong keychain đăng nhập: `build.py` tự ký bằng nó. Quyền micro gắn với
  bundle id và chứng chỉ, nên **được giữ qua các lần build**.
- Cả hai cách đều không bật hardened runtime (nếu bật, micro bị chặn khi không có entitlement). Cả hai đều không
  thay được Developer ID của Apple: trên máy khác, lần mở đầu vẫn phải qua bước "Vẫn mở" (xem "Đọc trước khi cài").

## Chứng chỉ tự tạo (làm một lần, khoảng 5 phút)

> Trạng thái của hướng dẫn: bước 1 đã chạy thử trên máy build. Bước 2–7 chưa chạy thử, vì lúc viết máy chưa có
> chứng chỉ trong keychain. Sau khi ký, `build.py` tự kiểm chữ ký; nếu có gì sai, build dừng ở bước 4 và báo rõ
> lý do.

Mở Terminal trên chính máy build (không qua SSH: bước 5 cần một hộp thoại trên màn hình).

**Bước 1. Tạo chứng chỉ và khóa** trong một thư mục tạm:

```sh
mkdir -p ~/at-cert && cd ~/at-cert
```

```sh
cat > cert.cnf <<'EOF'
[req]
distinguished_name = dn
x509_extensions = ext
prompt = no
[dn]
CN = Audio Translator Dev
[ext]
basicConstraints = critical, CA:false
keyUsage = critical, digitalSignature
extendedKeyUsage = critical, codeSigning
EOF
```

```sh
/usr/bin/openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -config cert.cnf -keyout key.pem -out cert.pem
```

```sh
/usr/bin/openssl pkcs12 -export -inkey key.pem -in cert.pem -name "Audio Translator Dev" -passout pass:at-tam -out cert.p12
```

Gõ đủ `/usr/bin/openssl`, vì đó là bản của macOS. Nếu máy có openssl của Homebrew đứng trước trong PATH, bản đó
mã hóa file `.p12` theo cách mà lệnh `security` ở bước 2 có thể không đọc được. Chứng chỉ có hạn 10 năm.

**Bước 2. Đưa chứng chỉ vào keychain đăng nhập:**

```sh
security import cert.p12 -k ~/Library/Keychains/login.keychain-db -P at-tam -T /usr/bin/codesign
```

- Phải in `1 identity imported.`
- Nếu macOS hỏi mật khẩu keychain: nhập mật khẩu đăng nhập máy.

**Bước 3. Kiểm tra:**

```sh
security find-identity -p codesigning
```

- Phải có dòng `1) <40 ký tự> "Audio Translator Dev" (CSSMERR_TP_NOT_TRUSTED)`.
- Chữ `CSSMERR_TP_NOT_TRUSTED` là bình thường: hệ thống không tin chứng chỉ tự tạo, nhưng `codesign` vẫn ký được
  bằng nó, và quyền micro vẫn được giữ.
- Nếu thấy hai dòng "Audio Translator Dev" (đã tạo hai lần): xóa cả hai theo mục "Gỡ chứng chỉ", rồi làm lại từ
  bước 1.

**Bước 4. Xóa thư mục tạm** (khóa đã nằm trong keychain, không cần file nữa):

```sh
cd ~ && rm -rf ~/at-cert
```

**Bước 5. Build, và bấm "Luôn cho phép" khi macOS hỏi.** Trong thư mục repo:

```sh
uv run --group package python macos_app/build.py
```

Ở bước 4/8, build in `ký bằng "Audio Translator Dev"`. Lần đầu tiên, macOS hiện hộp thoại: **codesign** muốn
dùng khóa "Audio Translator Dev" trong keychain, và cần mật khẩu keychain "login". Chữ chính xác có thể khác một
chút. Cách làm:

1. Nhập **mật khẩu đăng nhập máy** vào ô mật khẩu.
2. Bấm **Luôn cho phép** (Always Allow).

Không bấm hai nút còn lại:
- **Cho phép** (Allow) chỉ cho một lần. Build ký hơn 100 file, nên hộp thoại sẽ hiện lại nhiều lần.
- **Từ chối** (Deny): build dừng với lỗi có chữ `errSecInternalComponent`. Chạy lại lệnh build thì hộp thoại hiện
  lại.

Đã bấm "Luôn cho phép" thì các lần build sau không hỏi nữa.

**Bước 6. Kiểm kết quả.** Ở bước 4/8, build in một dòng dạng:

```
yêu cầu chữ ký: identifier "com.audio-translator.gui" and certificate leaf = H"…"
```

- Phải có `identifier` và `certificate`, không có `cdhash`. Nếu thấy `cdhash`, nghĩa là app chưa được ký bằng
  chứng chỉ, và build đã tự dừng với LỖI.
- Nếu build dừng ở bước 4 với lỗi về `trust` hoặc `chain`, làm thêm một việc: mở Truy cập Chuỗi khóa (Keychain
  Access), tìm "Audio Translator Dev", bấm đúp, mở phần Tin cậy, chọn "Ký mã: Luôn tin cậy", đóng cửa sổ, nhập mật
  khẩu. Sau đó chạy lại build.

**Bước 7. Cấp quyền micro một lần.** Xóa các quyền đã cấp cho các bản ad-hoc cũ:

```sh
tccutil reset Microphone com.audio-translator.gui
```

Sau đó mở app, bấm Bắt đầu, rồi bấm Cho phép. Từ đây, build lại không bị hỏi lại quyền micro nữa.

Quy ước cho demo: bản build cuối xong trước 23/12; cấp quyền micro một lần trên máy demo; sau đó không build lại.

### Gỡ chứng chỉ

```sh
security delete-identity -t -c "Audio Translator Dev" ~/Library/Keychains/login.keychain-db
```

- Lệnh này xóa cả chứng chỉ, khóa và thiết lập tin cậy (nếu có).
- Nếu có hai chứng chỉ cùng tên, lệnh trên báo lỗi vì tên không chỉ ra đúng một chứng chỉ. Khi đó xóa từng cái
  theo mã 40 ký tự mà `security find-identity -p codesigning` in ra:

```sh
security delete-identity -t -Z <40 ký tự> ~/Library/Keychains/login.keychain-db
```

Sau khi gỡ, build quay về ký ad-hoc.

## Nhật ký của app

Khi mở bằng Finder, Dock hay Launchpad, app ghi vào `~/Library/Logs/Audio Translator/`:
- `app.log`: mỗi lần mở thêm một đoạn, bắt đầu bằng dòng `===` có phiên bản, build, commit, macOS và các model
  có hay thiếu. File lớn hơn 5 MB thì được đổi tên thành `app.log.1`.
- `latency_<ngày>_<giờ>.csv`: mỗi lần mở app một file, chỉ được tạo khi đã bấm Bắt đầu. Đọc bằng
  `uv run python eval/latency_report.py <file>`.

Chạy file trong `Contents/MacOS` từ Terminal thì không ghi các file này. Khi đó, mọi dòng in ra Terminal như
`uv run`.
