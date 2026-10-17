# AIエージェント接続・自動改善ループ

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `agent-loop/`
- spec名: `ai-agent-improvement-loop`(`.kiro/specs/ai-agent-improvement-loop/`)
- 子(孫): `agent-loop/mock/`、[`agent-loop/llm/`](llm/README.md)(ローカル LLM(Ollama)の LLM ボットとベンチマーク。spec `local-llm-agent`、テスト `tests/local-llm-agent/`)
- 依存: `arena-interface`, `game-battlecats-mock`, `agent-loop-mock`, `runner`(AI生成コードの実行前にサンドボックスが必要)
- 着手順(Wave): 4
- テスト置き場: `tests/agent-loop/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
実AI接続、試合中の判断、試合後のログ分析、ボット修正、再対戦評価(Phase 2〜3)。既存spec名は ai-agent-improvement-loop

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
