# tests/arena-interface

共通の契約 `arena-interface`(観測・行動・イベント・状態・サマリー・リプレイ・ルールボット定義・HTTP `/decide`・省略可能な追加項目・版と互換性の方針)のテスト。プロジェクトから独立して分離できるよう、テストはこのフォルダに置く。

## 方針

- 対象は `arena-interface/` の契約(`arena_interface` パッケージ・サンプル・契約文書)だけ
- 他ノード(ゲームエンジン・エージェント・表示・play-console・live-arena など)のパッケージを import しない
- 標準ライブラリ(`unittest`・`json`・`http.server` など)だけを使い、外部ネットワークに接続しない
- 既存の `test_validate.py`・`test_extensions.py` は変更しない(補強前の挙動の基準)

## 実行方法

リポジトリのルートで:

```
python -m unittest discover -s tests/arena-interface -p "test_*.py"
```

1ファイルずつ実行するときは `-p` にファイル名を指定する(例: `-p "test_validate.py"`)。

## 基準

補強前(spec `arena-interface` の着手時点)の全件: **23 件成功**(`test_validate.py`・`test_extensions.py`)。補強後もこの 23 件は変更せず、成功し続けることを確かめる。

補強後(タスク 6.1 の時点)の全件: **78 件成功**。他ノードのテスト一式(`game-battlecats_mock`・`game-clash_mock`・`agent-loop_mock`・`minecraft-world_mock`・`play-console`・`live-arena`)も成功し、`python tests/tools/make_samples.py` で作り直した観測・リプレイのサンプルに差分が無いことを確かめた。

## 各テストファイルの役割

| ファイル | 確かめること |
|---|---|
| `test_validate.py` | 観測・行動・イベント・状態・サマリー・ルールボット・リプレイの基本の検証と、同梱サンプルの適合(既存) |
| `test_extensions.py` | 省略可能な追加項目(イベントの `cause`・観測の `operator_notes`)と、追加項目の無いデータの結果が変わらないこと(既存) |
| `test_version.py` | 版の解析と互換判定(現行 `"0.3"` と `"0.2"`・`"0.1"`・`"0.0"` は適合、形式違い・MAJOR 違い・新しすぎる MINOR は受け取った値と対応範囲つきで不適合)と、header・summary・ルールボット定義への適用 |
| `test_state_summary.py` | 状態ログの型(tick が0以上の整数、にゃんこ型のユニットは数値の `position`、クラクラ型のユニットは整数の `x`・`y`)とサマリーの指標の型。同梱リプレイの状態行・サマリーが適合のまま |
| `test_replay_order.py` | リプレイの行の順序と重複(本体の tick の逆行、header の2重、途中・2重の summary を行番号つきで拒否)。同 tick の state→event、`build_replay` の出力、同梱リプレイは適合 |
| `test_compat.py` | 互換性の規則: 全形式(入れ子を含む)に未知の項目を足しても検証結果が変わらないこと、既知の追加項目(`aborted`・`match_end` の `base_hp`/`destruction_pct`・header の `scenario`/`map`・ルールの `source`/定義の `name`・`cause`・`operator_notes`)を含むデータの適合 |
| `test_samples.py` | 追加サンプル(`actions_<game>.json`・`rule_bot_clash.json`)の適合。行動サンプルがそのゲームの全行動を含み、クラクラ型のルールボットが `build`・`train`・`deploy`・`wait` と元の文 `source` を持つ |
| `test_http_client.py` | HTTP `/decide` の約束: loopback・ポート0のテスト用サーバーへ観測が JSON で `POST /decide` に届き行動が返る、loopback 以外は接続前に拒否(明示の許可で作成可)、4xx・5xx は状態コードつきのエラー、上限サイズ 65536 バイト、既定タイムアウト 2 秒。外部ネットワークに接続しない |
| `test_battlecats_extensions.py` | 本物のにゃんこ型エンジン用の追加(版 0.2): 無効理由 `spawn_cooldown`・終わり方 `END_REASONS`、観測の `spawn_cooldowns`(種類ごとの0以上の整数)、サマリーの追加指標(`validate_summary_metrics`。0.2 以降のサマリーだけ確かめ、0.1 以前は無視)の正常・異常、追加項目の無いデータ・同梱サンプルの結果が変わらないこと |
| `test_contract_doc.py` | 契約文書 `arena-interface/CONTRACT.md` と検証の定義の食い違い(定数カタログの全値・イベントの種類と必須項目・現行の版・上限サイズ・既知の追加項目名が `...` の識別子として載っていること) |
| `test_public_api.py` | 既存の公開名(検証関数・定数・リプレイの組み立てと読み書き・HTTPクライアントとそのエラー・上限サイズ・現行の版 `0.1`)が補強前と同じ名前・引数で import できること |
| `test_clash_classic_extensions.py` | 従来のクラクラ型の本物のエンジン用の追加(版 0.3): 建物 `barracks`・無効理由 `no_barracks` / `building_limit`(末尾)、0.0〜0.3 の受け入れ、観測の `trained_units`・`training`・`map.obstacles` とサマリーの `buildings_destroyed` の正常・異常、追加項目の無いデータ・同梱サンプル・旧版のデータの結果が変わらないこと |
