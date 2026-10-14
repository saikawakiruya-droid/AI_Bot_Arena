# Brief: minecraft-mock

(階層: 孫 / フォルダ: `minecraft-world/mock/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
Minecraft未導入のため、リプレイ/イベントログを再生するビューア(Pygame等)で表示側のプロトコルを検証する

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- arena-interface
