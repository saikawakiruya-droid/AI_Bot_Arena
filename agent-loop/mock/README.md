# AIエージェントのモック

- 階層: 孫(ルート `AI_Bot_Arena` の配下)
- フォルダ: `agent-loop/mock/`
- spec名: `agent-loop-mock`(`.kiro/specs/agent-loop-mock/`)
- 親: `agent-loop/`
- 依存: `arena-interface`
- 着手順(Wave): 2
- テスト置き場: `tests/agent-loop_mock/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
LLMを呼ばず、固定/ルールベースで行動を返すダミーのエージェント(HTTP API含む)。エンジン側のタイムアウト・エラー処理のテストに使う

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
