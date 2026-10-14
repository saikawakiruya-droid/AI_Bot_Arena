# 結合・評価

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `integration/`
- spec名: `integration`(`.kiro/specs/integration/`)
- 依存: `game-battlecats`, `ai-agent-improvement-loop`, `minecraft-world`, `game-clash`, `runner`
- 着手順(Wave): 5
- テスト置き場: `tests/integration/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
モックを本物に差し替えて結合し、可視化・リーグ戦・全体評価を行う(Phase 4相当)。すべての本実装の後

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
