# Technology Stack

## Architecture

親子孫のノードに分け、境界は `arena-interface` の形式(観測・行動・ログのJSON)だけにする。各ノードはモック(孫)で単体検証し、最後に `integration` で結合する。戦闘計算・状態管理・行動検証はPython側のみ。

## Core Technologies

- **Language**: Python 3.10+(開発環境は 3.14 で確認)
- **Runtime**: Windows PC。標準ライブラリ中心で開始し、必要な段階で追加する
- **Data formats**: JSON(観測・行動・ルール)、JSONL(イベント/行動ログ)
- **Interface to agents**: HTTP API(POST /decide)。v0.1 は loopback のみ許可

## Key Libraries (導入は必要になった段階で)

FastAPI(外部エージェントAPI)、SQLite(対戦履歴・ボット版管理)、Pygame(Minecraft前の可視化)、Docker等(AI生成コードの隔離実行)、Fabric Mod / データパック / リソースパック(Minecraft連携)

## Development Standards

### Testing
- テストはプロジェクトから独立させ、ルートの `tests/<ノード名>/` に置く(各フォルダにREADME)
- 標準の `unittest` から始める。完了は実行結果の証拠で判断する
- 評価は両陣営の位置・複数シード・複数の相手で行う

### Code Quality
- ノード間は `arena-interface` のみで結合し、内部実装に依存しない
- AI生成コードは必ず隔離環境(runner のサンドボックス)で実行する
- 認証情報・APIキー・個人情報・ローカルの絶対パスをコミットしない

### Process
- ブランチ: `main` ← `develop` ← `feature/xxx` / `fix/xxx` / `test/xxx`。develop へのマージは人間の許可を得る
- 1コミット=1つの明確な変更。会話は `docs/conversation_log/`、意思決定は `docs/decisions.md` に残す

## Common Commands

```bash
# v0.1 のテスト:  py -3 -m unittest discover -s tests -v   (ノードのフォルダで)
# v0.1 の対戦:    py -3 main.py --matches 10
# 外部エージェント例: py -3 examples/live_agent_server.py → main.py --agent-url http://127.0.0.1:8765/decide
```

## Key Technical Decisions

- 先にMinecraft非依存のPythonエンジンを作る(Minecraftは未導入)
- モックを先に作り、結合前に各ノードを独立して検証する(`docs/decisions.md` D-004, D-006)
- v0.1 の実測で、乱数シードが戦闘に影響していない(`self.rng` が未使用)、サンプル対戦が毎回引き分けになる、などを確認済み。エンジンの拡張時に見直す(`docs/research/2026-10-15_v0_1_verification.md`)

---
_Document standards and patterns, not every dependency_
_updated_at: 2026-10-15_
