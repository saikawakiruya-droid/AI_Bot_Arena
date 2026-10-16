"""runner のテスト共通部品。

- 読み込みパスの設定: runner・契約・両エンジンのモック・クラクラ型の本物(game-clash)のフォルダを sys.path に足す。
  各テストは最初に `import helpers` する。
- temp_dir(test): テストの終わりに消える一時保存先(SQLite・リプレイの保存先の代わり)。
"""
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUNNER_DIR = ROOT / "runner"
NODE_DIRS = ("arena-interface", "game-battlecats/mock", "game-clash/mock", "game-clash")

for _p in (RUNNER_DIR, *(ROOT / d for d in NODE_DIRS)):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def temp_dir(test):
    """テストの終わりに自動で消える一時フォルダの Path を返す。"""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    return pathlib.Path(tmp.name)
