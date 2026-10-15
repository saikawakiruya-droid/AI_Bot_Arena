"""起動スクリプト: python live-arena/live.py [options]"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from live_arena import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
