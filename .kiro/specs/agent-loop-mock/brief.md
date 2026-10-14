# Brief: agent-loop-mock

(階層: 孫 / フォルダ: `agent-loop/mock/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
LLMを呼ばず、固定/ルールベースで行動を返すダミーのエージェント(HTTP API含む)。エンジン側のタイムアウト・エラー処理のテストに使う

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- arena-interface
