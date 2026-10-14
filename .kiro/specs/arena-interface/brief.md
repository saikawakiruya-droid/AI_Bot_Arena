# Brief: arena-interface

(階層: 子 / フォルダ: `arena-interface/`。/kiro-discovery 前の下書き)

## Problem
AI Bot Arena 全体を、独立して開発・検証できる単位に分けるため、本ノードの責務を切り出す必要がある。

## Approach / Scope
観測・行動・イベントログ・状態ログ・リプレイ・ボット定義(ルールJSON)の形式を定める。全ノードが依存する契約。実装コードではなく、スキーマ・サンプルJSON・バージョン方針を置く

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 他ノードの内部に依存しない
- 戦闘計算はPythonエンジン側のみ(MinecraftはViewer)

## Dependencies
- なし
