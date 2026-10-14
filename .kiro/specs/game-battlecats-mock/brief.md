# Brief: game-battlecats-mock

(階層: 孫 / フォルダ: `game-battlecats/mock/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
arena-interface に従う最小のダミーエンジン(固定シナリオ・簡易ルール)。agent-loop と minecraft の開発・テスト用。本物の戦闘計算は持たない

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- arena-interface
