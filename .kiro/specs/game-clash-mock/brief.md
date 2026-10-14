# Brief: game-clash-mock

(階層: 孫 / フォルダ: `game-clash/mock/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
2次元グリッド・建築・防衛タワーを固定シナリオで返すダミーエンジン。インターフェースの2次元拡張(座標・建物)を早期に検証する

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- arena-interface
