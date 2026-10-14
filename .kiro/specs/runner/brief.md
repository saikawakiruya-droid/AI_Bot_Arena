# Brief: runner

(階層: 子 / フォルダ: `runner/`。/kiro-discovery 前の下書き)

## Problem
AI生成コードの安全な実行、複数条件での対戦、改善前後の評価を、各ゲームエンジンや agent-loop が個別に持つと重複し、依存が複雑になる。

## Approach / Scope
対戦実行基盤。(1) sandbox: AI生成のスクリプト型ボットを隔離環境で安全に実行 (2) tournament: 複数ボットを複数の相手・マップ・乱数シードで総当たり/トーナメント対戦 (3) evaluator: 勝率などを集計し、修正前後のボットを比較して採用/却下を判定。ゲームエンジンとは arena-interface の形式だけでやり取りする

## Boundary Constraints
- `arena-interface` の形式のみを境界とする
- 評価は複数の相手・マップ・乱数シードを使い、評価用の未使用条件を確保する(過学習の防止)
- 実行回数・時間・費用に上限を設ける

## Dependencies
- arena-interface
- game-battlecats-mock
