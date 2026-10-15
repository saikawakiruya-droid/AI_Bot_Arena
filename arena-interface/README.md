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

## 省略可能な追加項目(後方互換)
既存の項目を変えずに足す項目。無いデータの検証結果は変わらず、`SCHEMA_VERSION` も変えない。あるときだけ `arena_interface.validate` が形を確かめる。
- イベントの `cause`(由来): `{"action_seq": int >= 0 | null, "unit_id"?: int, "building_id"?: int}`。`action_seq` は同じ試合の行動の添字(0始まり)、`null` は「行動に由来しない」。`validate_event` が `validate_cause` で検証する(リプレイのイベント行も同様)
- 観測の `operator_notes`(指示メモ): `[{"tick": int >= 0, "text": str(1〜1000 文字)}]`。`validate_observation` が `validate_operator_notes` で検証する