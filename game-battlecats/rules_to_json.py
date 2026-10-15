"""ルール文 → 契約のルールJSON の変換コマンド(薄い入口)。

    python game-battlecats/rules_to_json.py <入力.txt> [-o <出力.json>]

どこから実行しても契約(arena-interface)とボットのパッケージを読み込めるよう sys.path を整え、
battlecats_bots.cli.main を呼ぶ。
"""
import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve().parent
for _p in (_HERE.parent / "arena-interface", _HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from battlecats_bots.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
