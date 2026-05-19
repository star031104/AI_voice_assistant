from __future__ import annotations

import sys


def main() -> None:
    if any(arg in {"--voice", "voice"} for arg in sys.argv[1:]):
        from app.voice_input.service import main as voice_main
        voice_args = [arg for arg in sys.argv[1:] if arg not in {"--voice", "voice"}]
        raise SystemExit(voice_main(voice_args))
    if any(arg in {"--cli", "cli", "-c"} for arg in sys.argv[1:]):
        from app.cli import main as cli_main
        cli_main()
    else:
        from app.popup import launch
        launch()


if __name__ == "__main__":
    main()
