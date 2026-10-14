# にゃんこ型エンジンのモック

- 階層: 孫(ルート `AI_Bot_Arena` の配下)
- フォルダ: `game-battlecats/mock/`
- spec名: `game-battlecats-mock`(`.kiro/specs/game-battlecats-mock/`)
- 親: `game-battlecats/`
- 依存: `arena-interface`
- 着手順(Wave): 2
- テスト置き場: `tests/game-battlecats_mock/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
arena-interface に従う最小のダミーエンジン(固定シナリオ・簡易ルール)。agent-loop と minecraft の開発・テスト用。本物の戦闘計算は持たない

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
