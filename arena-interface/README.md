# 共通インターフェース

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `arena-interface/`
- spec名: `arena-interface`(`.kiro/specs/arena-interface/`)
- 依存: なし
- 着手順(Wave): 1
- テスト置き場: `tests/arena-interface/`(プロジェクトから独立。READMEを置く)
- 状態: v0.1 の契約を正式化済み(契約文書 `CONTRACT.md`・版と互換性の方針・検証の補強・サンプル・テスト)。v0.2 で本物のにゃんこ型エンジン用の追加(無効理由 `spawn_cooldown`・終わり方 `END_REASONS`・観測の `spawn_cooldowns`・サマリーの追加指標)。v0.3 で従来のクラクラ型の本物のエンジン用の追加(建物 `barracks`・無効理由 `no_barracks` / `building_limit`・観測の `trained_units` / `training` / `map.obstacles`・サマリーの `buildings_destroyed`)

## 役割
観測・行動・イベントログ・状態ログ・リプレイ・ボット定義(ルールJSON)の形式を定める。全ノードが依存する契約。実装コードではなく、スキーマ・サンプルJSON・バージョン方針を置く

## 契約文書
形式の定義・定数の一覧・版と互換性の方針(変更の種類ごとの版の扱い、`schema_version` の受け入れ規則、未知の項目の無視)・HTTP `/decide`・省略可能な追加項目の一覧は、[`CONTRACT.md`](CONTRACT.md) にまとめている。データを作る・読むときはまずこちらを見る。

- パッケージ `arena_interface`: `validate`(形の検証)、`version`(版の解析と互換判定)、`replay`(リプレイの組み立てと JSONL の読み書き)、`http_client`(`POST /decide` の参照クライアント)
- サンプル `samples/`: 観測・行動・リプレイ・ルールボット定義の例(両ゲーム。すべて検証に適合)。観測とリプレイは `python tests/tools/make_samples.py` でモックから作り直せる
- テスト: `python -m unittest discover -s tests/arena-interface -p "test_*.py"`(詳細は `tests/arena-interface/README.md`)

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す

## 省略可能な追加項目(後方互換)
既存の項目を変えずに足す項目(省略可能・後方互換)。無いデータの検証結果は変わらず、項目の追加だけでは `SCHEMA_VERSION` を変えない(列挙値の追加は MINOR を上げる。`0.2` は理由 `spawn_cooldown` と `END_REASONS` の追加、`0.3` は建物 `barracks` と理由 `no_barracks`・`building_limit` の追加による)。あるときだけ `arena_interface.validate` が形を確かめる。
- イベントの `cause`(由来): `{"action_seq": int >= 0 | null, "unit_id"?: int, "building_id"?: int}`。`action_seq` は同じ試合の行動の添字(0始まり)、`null` は「行動に由来しない」。`validate_event` が `validate_cause` で検証する(リプレイのイベント行も同様)
- 観測の `operator_notes`(指示メモ): `[{"tick": int >= 0, "text": str(1〜1000 文字)}]`。`validate_observation` が `validate_operator_notes` で検証する
- 観測の `spawn_cooldowns`: `{ユニットの種類: 残りtick(int >= 0)}`。`validate_spawn_cooldowns` で検証する
- サマリーの追加指標(`base_damage_dealt` などの陣営ごとの整数2要素、`resource_efficiency`、`invalid_reasons`、`unit_stats`、`end_reason`): `0.2` 以降のサマリーで `validate_summary_metrics` が検証する(`0.1` 以前のサマリーでは無視)。`0.3` で足した `buildings_destroyed`(陣営ごとの壊した建物の数)も同じ扱い
- 観測の `trained_units`(`{ユニットの種類: int >= 0}`)・`training`(`[{"unit": 種類, "remaining": int >= 0}]`)・`map.obstacles`(`[[x, y], ...]`): クラクラ型の本物のエンジン用(`0.3`)。`validate_trained_units`・`validate_training`・`validate_obstacles` で検証する
- 全項目の一覧(意味と型、検証の対象かどうか)は `CONTRACT.md` の「12. 省略可能な追加項目」を参照
