# 対戦実行基盤(runner)

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `runner/`
- spec名: `runner`(`.kiro/specs/runner/`)
- 依存: `arena-interface`, `game-battlecats-mock`
- 着手順(Wave): 3
- テスト置き場: `tests/runner/`(プロジェクトから独立。READMEを置く)
- 状態: 実装中(パッケージ `runner/arena_runner/`、入口 `python runner/run.py`、保存先 `runner/data/` は git 管理外)

## 役割
対戦実行基盤。(1) sandbox: AI生成のスクリプト型ボットを隔離環境で安全に実行 (2) tournament: 複数ボットを複数の相手・マップ・乱数シードで総当たり/トーナメント対戦 (3) evaluator: 勝率などを集計し、修正前後のボットを比較して採用/却下を判定。ゲームエンジンとは arena-interface の形式だけでやり取りする

## 想定する中身(引き継ぎ資料の構成案より)
- `sandbox.py`: 隔離実行(Docker等)。AI生成コードは必ずここを通す
- `tournament.py`: 対戦の組み合わせ・シード管理・並列実行
- `evaluator.py`: 勝率・資源利用効率・無効行動率の集計、採用判定

## 位置づけ
- game-battlecats / game-clash / agent-loop が共有する部品。エンジンや agent-loop の内部には依存しない
- agent-loop は、AI生成コードを実行する前に runner のサンドボックスを使う(依存)
- モック(孫)は置かない。開発は `game-battlecats-mock` を相手に行う

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
