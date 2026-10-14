# Brief: ai-agent-improvement-loop

(階層: 子 / フォルダ: `agent-loop/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
実AI接続、試合中の判断、試合後のログ分析、ボット修正、再対戦評価(Phase 2〜3)。既存spec名は ai-agent-improvement-loop

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- arena-interface
- game-battlecats-mock
- agent-loop-mock
- runner
