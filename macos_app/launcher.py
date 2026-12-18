"""Entry point of Audio Translator.app (plan-packaging.md): runs ``audio_translator.__main__.main``.

Not used by ``uv run audio-translator``, which starts ``audio_translator.__main__`` directly.
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from audio_translator.__main__ import main as app_main

    return app_main(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    sys.exit(main())
