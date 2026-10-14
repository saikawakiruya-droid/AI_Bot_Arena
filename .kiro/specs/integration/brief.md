# Brief: integration

(階層: 子 / フォルダ: `integration/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
モックを本物に差し替えて結合し、可視化・リーグ戦・全体評価を行う(Phase 4相当)。すべての本実装の後

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- game-battlecats
- ai-agent-improvement-loop
- minecraft-world
- game-clash
- runner
