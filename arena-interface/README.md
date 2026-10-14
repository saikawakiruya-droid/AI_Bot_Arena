# 共通インターフェース

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `arena-interface/`
- spec名: `arena-interface`(`.kiro/specs/arena-interface/`)
- 依存: なし
- 着手順(Wave): 1
- テスト置き場: `tests/arena-interface/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
観測・行動・イベントログ・状態ログ・リプレイ・ボット定義(ルールJSON)の形式を定める。全ノードが依存する契約。実装コードではなく、スキーマ・サンプルJSON・バージョン方針を置く

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
