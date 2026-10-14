# テスト置き場

プロジェクトから独立して分離できる構成にするため、テストはノードごとに `tests/<ノード名>/` に置く(`/` は `_` に置換。例: `tests/game-battlecats_mock/`)。
各サブフォルダにも `README.md` を置く。

| フォルダ | 対象ノード | 実行方法(リポジトリのルートで) |
|---|---|---|
| [play-console/](play-console/README.md) | `play-console/`(フォルダ名はノード名のまま) | `python -m unittest discover -s tests/play-console -p "test_*.py"` |
