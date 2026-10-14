# にゃんこ型エンジン

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `game-battlecats/`
- spec名: `game-battlecats`(`.kiro/specs/game-battlecats/`)
- 子(孫): `game-battlecats/mock/`
- 依存: `arena-interface`, `game-battlecats-mock`, `agent-loop-mock`
- 着手順(Wave): 3
- テスト置き場: `tests/game-battlecats/`(プロジェクトから独立。READMEを置く)
- 状態: v0.1 を `v0_1_import/` に取り込み・検証済み(変更なし)。本実装は未着手

## 役割
1レーン自動戦闘エンジン、スクリプト型/ルール型ボット、ログ出力(ロードマップPhase 1)。v0.1プロトタイプのZIPを入手して検証してから拡張する

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す

## v0.1 の取り込み
- `v0_1_import/AI_Bot_Arena_v0_1/`: ダウンロードしたZIPの展開物。変更しない(基準として保持)
- 検証結果と課題: `docs/research/2026-10-15_v0_1_verification.md`
- 本実装は、課題(乱数、ログ、観測形式、決着)を `arena-interface` に反映してから `game-battlecats/` 直下に作る
