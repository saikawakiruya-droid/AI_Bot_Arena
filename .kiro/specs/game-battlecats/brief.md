# Brief: game-battlecats

(階層: 子 / フォルダ: `game-battlecats/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
1レーン自動戦闘エンジン、スクリプト型/ルール型ボット、ログ出力(ロードマップPhase 1)。v0.1プロトタイプのZIPを入手して検証してから拡張する

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- arena-interface
- game-battlecats-mock
- agent-loop-mock
