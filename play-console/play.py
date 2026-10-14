"""起動スクリプト: python play-console/play.py <game> [options]"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from play_console import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
