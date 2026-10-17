# テスト置き場

プロジェクトから独立して分離できる構成にするため、テストはノードごとに `tests/<ノード名>/` に置く(`/` は `_` に置換。例: `tests/game-battlecats_mock/`)。
各サブフォルダにも `README.md` を置く。

| フォルダ | 対象ノード | 実行方法(リポジトリのルートで) |
|---|---|---|
| `arena-interface/` | `arena-interface/`(契約。0.3 のクラクラ型の追加は `test_clash_classic_extensions.py`) | `python -m unittest discover -s tests/arena-interface -p "test_*.py"` |
| [game-battlecats/](game-battlecats/README.md) | `game-battlecats/`(にゃんこ型の本物のエンジンとボット) | `python -m unittest discover -s tests/game-battlecats -p "test_*.py"` |
| `game-battlecats_mock/` | `game-battlecats/mock/`(にゃんこ型モック) | `python -m unittest discover -s tests/game-battlecats_mock -p "test_*.py"` |
| [game-clash/](game-clash/README.md) | `game-clash/`(クラクラ型の本物のエンジン `clash_engine`・ボット `clash_bots`・ルール文の変換コマンド) | `python -m unittest discover -s tests/game-clash -p "test_*.py"` |
| `game-clash_mock/` | `game-clash/mock/`(クラクラ型モック) | `python -m unittest discover -s tests/game-clash_mock -p "test_*.py"` |
| `agent-loop_mock/` | `agent-loop/mock/`(ダミーエージェント) | `python -m unittest discover -s tests/agent-loop_mock -p "test_*.py"` |
| `minecraft-world_mock/` | `minecraft-world/mock/`(表示モック) | `python -m unittest discover -s tests/minecraft-world_mock -p "test_*.py"` |
| [play-console/](play-console/README.md) | `play-console/`(フォルダ名はノード名のまま) | `python -m unittest discover -s tests/play-console -p "test_*.py"` |
| [live-arena/](live-arena/README.md) | `live-arena/`(リアルタイム観戦・介入) | `python -m unittest discover -s tests/live-arena -p "test_*.py"` |
| [local-llm-agent/](local-llm-agent/README.md) | `agent-loop/llm/`(ローカル LLM(Ollama)の LLM ボット・ベンチマーク)と live-arena の種類 `ollama` | `python -m unittest discover -s tests/local-llm-agent -p "test_*.py"`(実サーバーのテスト `test_live_ollama.py` は Ollama やモデルが無ければ自動でスキップ) |
| [runner/](runner/README.md) | `runner/`(対戦実行基盤) | `python -m unittest discover -s tests/runner -p "test_*.py"`(Docker が必要なテストは Docker が無ければ自動でスキップ) |

`tools/` はテストではなく、`arena-interface/samples/` のサンプルをモックから作り直すスクリプト(`make_samples.py`)の置き場。
