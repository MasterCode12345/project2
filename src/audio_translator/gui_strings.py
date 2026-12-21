"""Every string the GUI shows, in one place (Vietnamese), so a UI language can be added later.

The orchestrator's events stay in English (they also feed the CLI and logs); the GUI maps
them to Vietnamese here and keeps the original text for the technical log and tooltips.
"""

from __future__ import annotations

import re

from .models import IDLE, RUNNING, STARTING, STOPPED, STOPPING

VI = {
    "window_title": "Phiên dịch giọng nói",
    "compact_title": "Phiên dịch – thu gọn",
    "pair_tip": "Cặp ngôn ngữ: nói {source}, phát ra {target}. Đổi khi đang chạy thì phiên đang chạy dừng "
                "rồi chạy lại ngay với cặp mới (câu đang phát bị ngắt).",
    "pair_switching": "Đang chuyển sang {pair}…",
    "start": "Bắt đầu",  # the button also has a play / stop icon
    "stop": "Dừng",
    "compact": "Thu gọn",
    "expand": "Mở rộng",
    "details": "Chi tiết",
    "close_banner_tip": "Ẩn thông báo",
    "close_settings": "Đóng cài đặt",
    # light
    "light_off": "Chưa chạy",
    "light_others": "Cũng: {}",
    # the light in words, for screen readers (the colour is never the only sign)
    "light_names": {"green": "Đèn xanh", "yellow": "Đèn vàng", "red": "Đèn đỏ", "off": "Đèn tắt"},
    # language channels (left column)
    "channels_title": "Kênh ngôn ngữ",
    "channel_name": "{pair}, {voice}",
    "voice_short": {"edge": "Giọng cloud", "macos": "Giọng máy tính"},
    "device_mic": "Micro",
    "device_out": "Đầu ra",
    # running text of translations
    "copy_all": "Sao chép tất cả",
    "clear": "Xóa",
    "no_latency": "–",
    "divider": "Đổi sang {pair}",
    "stat_last": "Câu gần nhất",
    "stat_median": "Trung vị",
    "stat_median_tip": "Tính từ lúc bấm Bắt đầu, gồm mọi kênh",
    "stat_count": "Số câu đã dịch",
    "compact_no_sentence": "Chưa có câu nào",
    # settings
    "settings": "Cài đặt",
    "settings_locked": "Đang chạy: thay đổi áp dụng từ lần Bắt đầu sau.",
    "mic": "Micro",
    "output": "Đầu ra (micro ảo)",
    "output_help": "Trong Zoom hoặc Meet, chọn micro là BlackHole 2ch.",
    "model": "Model nhận dạng",
    "translator": "Bộ dịch",
    "noise": "Lọc nhiễu",
    "voice": "Giọng đọc",
    # first item of the translator and voice dropdowns: each channel's own (Settings value None)
    "by_channel": "Theo kênh",
    # under the two: what the selected channel uses ("Việt → Pháp: NLLB-600M, giọng máy tính")
    "channel_uses": "{pair}: {translator}, {voice}",
    "theme": "Giao diện",
    "theme_names": {"system": "Theo hệ thống", "light": "Sáng", "dark": "Tối"},
    "voice_tip": ("Giọng đọc bản dịch. Theo kênh: mặc định của từng cặp:\n{defaults}\n"
                  "Chọn một giọng thì giọng đó áp dụng cho mọi cặp. Có hiệu lực từ lần Bắt đầu tiếp theo."),
    "voice_tip_macos": "giọng máy tính {voice}",
    "voice_tip_edge": "giọng cloud {voice}, lỗi thì giọng máy tính {backup} đọc thay",
    "voice_tip_edge_alone": "giọng cloud {voice}",
    "translator_tip": ("Theo kênh: mặc định của từng cặp:\n{defaults}\n"
                       "Chọn một bộ dịch thì bộ đó áp dụng cho mọi cặp. Có hiệu lực từ lần Bắt đầu tiếp theo.\n"
                       "NLLB và M2M100 chưa convert trên máy này thì cặp đó dịch bằng Argos."),
    "anti_stall": "Chống kẹt nhận dạng (thử nghiệm)",
    "anti_stall_tip": ("Giảm thời gian kẹt nhận dạng lâu nhất (khoảng 36 s xuống khoảng 7,5–8,3 s trong bench), "
                       "nhưng trong nhiễu rất nặng có thể mất vài câu. Có hiệu lực từ lần Bắt đầu tiếp theo."),
    "default_input": "(Mặc định của hệ thống)",
    "no_output": "(chọn thiết bị đầu ra)",
    "device_missing": "{name} (không thấy)",  # a chosen device that is not in the refreshed list
    "fixed_model": "(cố định)",
    # technical log
    "tech_log": "Nhật ký kỹ thuật",
    # banners
    "no_blackhole": "Không tìm thấy BlackHole – cài bằng: brew install blackhole-2ch",
    "choose_output": "Chưa chọn đầu ra – mở Cài đặt và chọn BlackHole 2ch",
    "model_fallback": ("Model '{model}' chưa được convert, đang dùng tạm '{fallback}'. "
                       "Convert một lần bằng: {command}"),
    "model_language": "Model '{model}' không nhận dạng được {language}, phiên này dùng '{fallback}'",
    "mt_argos": "{translator} chưa được convert trên máy này: đang dịch bằng Argos (offline). "
                "Lệnh convert nằm trong Nhật ký kỹ thuật",
    "mt_google": "Đang dịch bằng Google (cần mạng) vì {translator} chưa sẵn sàng",
    "glossary_problem": "File thuật ngữ có dòng lỗi, đã bỏ qua: {where}",
    "voice_missing": "Máy này không có giọng {voice} của macOS: đang đọc bằng giọng cloud {instead} (cần mạng)",
    "backup_missing": "Máy này không có giọng {voice} của macOS: giọng cloud chạy không có giọng dự phòng",
    # status line (model work shown while stopped, and start-up progress)
    "model_loading": "Đang tải model '{model}'…",
    "model_downloading": "Đang tải về model '{model}' ({size})…",
    "model_selected": "Đã chọn model '{model}'",
    "asr_loading": "Đang tải model nhận dạng…",
    "mt_downloading": "Đang tải model dịch (~{size} MB)…",
}

# Language names in the pair dropdown and messages (app code -> Vietnamese name).
LANG_NAMES = {"vi": "Tiếng Việt", "en": "Tiếng Anh", "fr": "Tiếng Pháp", "zh": "Tiếng Trung (giản thể)",
              "ja": "Tiếng Nhật", "ko": "Tiếng Hàn"}


def lang_name(code: str) -> str:
    return LANG_NAMES.get(code, code)


def pair_label(source: str, target: str) -> str:
    """``Tiếng Việt → Tiếng Anh``."""
    return f"{lang_name(source)} → {lang_name(target)}"


LANG_SHORT = {"vi": "Việt", "en": "Anh", "fr": "Pháp", "zh": "Trung", "ja": "Nhật", "ko": "Hàn"}


def pair_short(source: str, target: str) -> str:
    """``Anh → Việt``: the divider of the translation pane after a pair switch."""
    return f"{LANG_SHORT.get(source, source)} → {LANG_SHORT.get(target, target)}"


def voice_tip(profiles) -> str:
    """Tooltip of the speech dropdown: the default voice of each offered pair (``PairProfile`` list)."""
    parts = []
    for p in profiles:
        edge = p.tts_voice.split("-")[-1].removesuffix("Neural")  # en-US-AriaNeural -> Aria
        if p.tts_engine == "macos":
            text = VI["voice_tip_macos"].format(voice=p.macos_voice)
        elif p.tts_fallback == "macos":
            text = VI["voice_tip_edge"].format(voice=edge, backup=p.macos_voice)
        else:
            text = VI["voice_tip_edge_alone"].format(voice=edge)
        parts.append(f"• {pair_short(p.source, p.target)}: {text}")
    return VI["voice_tip"].format(defaults="\n".join(parts))


def translator_tip(profiles) -> str:
    """Tooltip of the translator dropdown: the default translator of each offered pair."""
    lines = [f"• {pair_short(p.source, p.target)}: {TRANSLATOR_SHORT.get(p.translator, p.translator)}" for p in profiles]
    return VI["translator_tip"].format(defaults="\n".join(lines))


STATE_TEXT = {
    IDLE: "Đã dừng",
    STOPPED: "Đã dừng",
    STARTING: "Đang khởi động…",
    RUNNING: "Đang chạy",
    STOPPING: "Đang dừng…",
}

# Translator dropdown: (Settings.translator value, label). Google needs the network.
TRANSLATORS = [
    ("offline", "Offline (Argos)"),
    ("nllb-600m", "NLLB-600M (offline, cần convert một lần)"),
    ("m2m100-418m", "M2M100-418M (offline, cần convert một lần)"),
    ("google", "Google (cần mạng)"),
]
# Short names for messages ("… vì Argos chưa sẵn sàng").
TRANSLATOR_SHORT = {"offline": "Argos", "nllb-600m": "NLLB-600M", "m2m100-418m": "M2M100-418M", "google": "Google"}
# Speech dropdown: (Settings.tts_engine value, label); the pair's default until the user picks one.
VOICES = [("macos", "Giọng máy tính (offline, nhanh)"), ("edge", "Giọng cloud (tự nhiên hơn, cần mạng)")]
# Noise suppression dropdown: (Settings.ns_mode value, label).
NOISE = [("off", "Tắt"), ("logmmse", "logMMSE (thử nghiệm)")]

MODEL_STATUS = {"downloaded": "đã tải", "loading": "đang tải…", "loaded": "trong RAM", "failed": "lỗi"}
MODEL_NOT_CONVERTED = "chưa convert (xem --list-models)"
MODEL_NOT_DOWNLOADED = "chưa tải (~{size})"

# Orchestrator ERROR text -> Vietnamese headline + short hint (first match wins). "{name}" is the
# first quoted name of the original message (a device or model name), when there is one.
ERROR_PATTERNS = [
    (r"cannot recognise", "Model '{name}' không nhận dạng được ngôn ngữ nguồn của cặp đang chọn – chọn model khác"),
    (r"Glossary file not found", "Không tìm thấy file thuật ngữ '{name}' – kiểm tra đường dẫn --glossary"),
    (r"Cannot refresh the audio devices",
     "Không đọc lại được danh sách thiết bị âm thanh – chờ vài giây rồi bấm Bắt đầu lại"),
    # The list is read again at every Start: a headset that is not there yet (just paired) is not an error
    # of the choice. BlackHole (an output) keeps the message below.
    (r"Input device '[^']+' not found", "Chưa thấy thiết bị '{name}' – kết nối lại, chờ vài giây rồi bấm Bắt đầu"),
    (r"not found", "Không tìm thấy thiết bị '{name}' – kiểm tra đã cắm/cài và chọn lại trong Cài đặt"),
    (r"stopped (responding|unexpectedly)|removed",
     "Thiết bị '{name}' ngừng hoạt động – cắm lại rồi bấm Bắt đầu"),
    (r"Cannot open (input|output) device", "Không mở được thiết bị '{name}' – chọn lại trong Cài đặt"),
    (r"Could not load model", "Không tải được model '{name}' – vẫn dùng model đang chọn"),
    (r"Could not start", "Không khởi động được – kiểm tra BlackHole đã cài và chọn lại Đầu ra trong Cài đặt"),
]
ERROR_FALLBACK = "Đã xảy ra lỗi – bấm Chi tiết để xem"


def error_headline(message: str) -> str:
    """Vietnamese banner text for an orchestrator error; never the English original."""
    m = re.search(r"'([^']+)'", message)
    name = m.group(1) if m else ""
    for pattern, text in ERROR_PATTERNS:
        if re.search(pattern, message, re.IGNORECASE):
            if "{name}" in text and not name:
                text = text.replace(" '{name}'", "")
            return text.format(name=name)
    return ERROR_FALLBACK


def is_google_fallback(message: str) -> bool:
    """The orchestrator's WARNING that MT switched to Google (whole session or one segment)."""
    return "using Google Translate" in message


def status_text(state: str | None, message: str) -> str:
    """Status line for a STATUS event: start-up progress, else the state word."""
    if state == STARTING and message.startswith("Loading ASR model"):
        return VI["asr_loading"]
    if state == STARTING and message.startswith("Downloading translation model"):
        m = re.search(r"\(~(\d+) MB\)", message)
        return VI["mt_downloading"].format(size=m.group(1) if m else "?")
    return STATE_TEXT.get(state or "", STATE_TEXT[STOPPED])


def model_event_text(model: str, detail: str) -> str | None:
    """Status line for a MODEL event shown while stopped (None: nothing to show)."""
    if detail == "selected":
        return VI["model_selected"].format(model=model)
    m = re.match(r"downloading \(([^)]*)\)", detail)
    if m:
        return VI["model_downloading"].format(model=model, size=m.group(1))
    if detail.startswith("loading"):
        return VI["model_loading"].format(model=model)
    return None


def fmt_seconds(x: float | None) -> str:
    """``3,0 s`` (Vietnamese decimal comma); ``–`` when unknown."""
    return VI["no_latency"] if x is None else f"{x:.1f}".replace(".", ",") + " s"
