# Brief: minecraft-world

(階層: 子 / フォルダ: `minecraft-world/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
ワールド、データパック、Fabric Mod によるPython側状態の表示(Phase 6)。戦闘計算はPython側のみで二重計算しない

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- arena-interface
- minecraft-mock
