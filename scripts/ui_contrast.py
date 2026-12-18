"""Print the WCAG contrast of every text/background pair of the GUI, for both themes (plan-ui-console.md §8).

    uv run python scripts/ui_contrast.py

Required: text at least 4.5:1, focus rings at least 3:1 (``gui_theme.text_pairs``; tests/test_ui_console.py
fails below that). Reported only: disabled text (WCAG exempts it) and the four light colours as shapes, whose
meaning is always also given in words. Exit code 1 if a required pair fails.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from audio_translator.gui_theme import THEMES, contrast, info_pairs, text_pairs  # noqa: E402

NAMES = {"light": "Theme sáng", "dark": "Theme tối"}


def fmt(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def main() -> int:
    failed = 0
    for name, tokens in THEMES.items():
        print(f"\n### {NAMES[name]}\n")
        print("| Cặp | Chữ / viền | Nền | Tỉ lệ | Tối thiểu | Đạt |")
        print("|---|---|---|---|---|---|")
        for what, fg, bg, need in text_pairs(tokens):
            ratio = contrast(fg, bg)
            ok = ratio >= need
            failed += not ok
            print(f"| {what} | {fg} | {bg} | {fmt(ratio)} | {fmt(need)} | {'có' if ok else 'KHÔNG'} |")
        print(f"\nChỉ để biết (không bắt buộc), {NAMES[name].lower()}:\n")
        print("| Cặp | Màu | Nền | Tỉ lệ |")
        print("|---|---|---|---|")
        for what, fg, bg in info_pairs(tokens):
            print(f"| {what} | {fg} | {bg} | {fmt(contrast(fg, bg))} |")
    print(f"\n{'Mọi cặp bắt buộc đều đạt.' if not failed else f'{failed} cặp bắt buộc KHÔNG đạt.'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
