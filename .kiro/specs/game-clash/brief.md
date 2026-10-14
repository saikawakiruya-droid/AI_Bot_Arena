# Brief: game-clash

(階層: 子 / フォルダ: `game-clash/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
2次元マップ、建築、資源、防衛タワー、経路探索、拠点攻撃(Phase 5)。にゃんこ型の戦闘エンジンを再利用するため game-battlecats に依存する

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- arena-interface
- game-battlecats
- game-clash-mock
