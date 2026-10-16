# AI Bot Arena 契約(arena-interface)

全ノード(ゲームエンジン、エージェント、表示、対戦実行基盤、人間用コンソール、観戦サーバー)が共有するデータ形式の定義。各ノードは、この文書の形式だけを介してやり取りし、他ノードの内部に依存しない。

- 現行の版: `schema_version` = `0.3`(`arena_interface.SCHEMA_VERSION`)。`0.0`・`0.1`・`0.2` のデータも受け入れる
- 版の履歴: `0.1` 正式化 / `0.2` 無効理由 `spawn_cooldown` と終わり方 `END_REASONS` の列挙値を追加(あわせて省略可能な `spawn_cooldowns`・サマリーの追加指標を追加。→ 12.) / `0.3` 建物 `barracks`(兵舎)と無効理由 `no_barracks`・`building_limit` の列挙値を追加(あわせて省略可能な `trained_units`・`training`・`obstacles`・`buildings_destroyed` を追加。→ 12.)
- 検証: `arena_interface.validate`(形のみを確かめ、エラー文字列のリストを返す。空なら適合。`assert_valid` で例外にできる)
- 版の判定: `arena_interface.version`(`parse_version`・`is_compatible`・`check_schema_version`)
- リプレイの組み立て・読み書き: `arena_interface.replay`(`build_replay`・`read_jsonl`・`write_jsonl`)
- HTTP の参照クライアント: `arena_interface.http_client`(`HttpBot`・`AgentHttpError`・`MAX_BODY`)
- 実例: `samples/`(すべて検証に適合する)
- 文書と検証の定義(定数カタログ・版・追加項目)の食い違いは `tests/arena-interface/test_contract_doc.py` が検出する。値を追加・変更したら、この文書も同時に直す

## 1. 版と互換性の方針

### 版の形式
版は `MAJOR.MINOR`(0以上の整数2つを `.` でつないだ文字列)。前後の空白・符号・先頭の余分な 0(`00.1`・`0.01`。`0` そのものは可)・3つ目の数(`0.1.0`)・数値型(`0.1` を数として書く)・`1` のような1つだけの数は形式違いとする。

### 変更の種類と版の扱い

| 変更の種類 | 版 | 例 |
|---|---|---|
| 省略可能な追加項目の追加 | 変えない | `cause`、`operator_notes` |
| 列挙値の追加(行動・ユニット・建物・イベントの種類・無効理由・ゲーム・ルール変数) | MINOR を上げる | スキル発動の行動 |
| 契約が元々定めていた形を確かめる検証の補強(既存のデータが適合のままの場合) | 変えない | サマリーの型の確認 |
| 既存の項目の削除・改名・型や意味の変更、省略可能な項目の必須化、列挙値の削除、適合と定めたデータの拒否 | MAJOR を上げる(破壊的な変更。MAJOR を上げる場合に限って許す) | — |

### 受け入れ規則
- `header`・`summary`・ルールボット定義の `schema_version` は、MAJOR が現行と同じで、MINOR が現行以下なら受け入れる(現行 `0.3` では `0.0`・`0.1`・`0.2`・`0.3`)
- 形式違い・MAJOR 違い・MINOR が現行より新しい場合は不適合。理由に受け取った値と対応する範囲を含める(例: `summary: schema_version '0.4' is not supported (supported: 0.0-0.3)`)
- 読み手は、知らない項目を無視する。検証も契約に定義の無い項目を拒否しない

## 2. 共通の約束
- JSON(UTF-8)。整数の項目に bool(`true`・`false`)は使えない(bool を整数として扱わない)。「数値」は整数または小数(bool を除く)
- 陣営は `player`(または `owner`)= `0` か `1`。陣営ごとの値は `[陣営0, 陣営1]` の2要素の配列
- 時刻は `tick`(0以上の整数)
- ゲーム(`game`): `battlecats`(にゃんこ型・1レーン)、`clash`(クラクラ型・2次元マップ)
- 検証は形だけを見る。資金・上限・配置などゲーム状態に依存する有効/無効の判定はエンジンの責務(→ 11. 契約外)

## 3. 定数カタログ

| 種類 | `battlecats` | `clash` |
|---|---|---|
| ユニット(`UNITS`) | `swordsman`・`shield`・`archer` | `soldier`・`archer` |
| 行動(`ACTIONS`) | `spawn`・`upgrade_income`・`wait` | `build`・`upgrade`・`train`・`deploy`・`wait` |
| 建物(`BUILDINGS`) | — | `town_hall`・`tower`・`mine`・`wall`・`barracks`(兵舎。`0.3` で追加) |
| 建設可能な建物(`BUILDABLE`) | — | `tower`・`mine`・`wall`・`barracks`(`0.3` で追加) |

- 無効理由(`INVALID_REASONS`): `unknown_action`・`unknown_unit`・`unknown_building`・`bad_params`・`insufficient_money`・`unit_limit`・`income_cap`・`out_of_bounds`・`occupied`・`max_level`・`no_trained_unit`・`not_found`・`spawn_cooldown`(召喚クールタイム中。`0.2` で追加)・`no_barracks`(兵舎が無いのに訓練した。`0.3` で追加)・`building_limit`(その種類の建物数が上限。`0.3` で追加)
- 終わり方(`END_REASONS`。サマリーの `end_reason`、`0.2` で追加): `base_destroyed`(基地HPが0)・`max_ticks`(最大tick)・`stopped`(投了)・`aborted`(外部からの打ち切り)
- ルール変数(`RULE_VARS`): `money`・`income`・`tick`・`my_base_hp`・`enemy_base_hp`・`my_unit_count`・`enemy_count`
- 比較演算子(`RULE_OPS`): `>=`・`>`・`<=`・`<`・`==`・`!=`

## 4. 観測(エンジン → エージェント)
検証: `validate_observation(obs, game)`。例: `samples/observation_battlecats.json`、`samples/observation_clash.json`

| 項目 | 型 | 説明 |
|---|---|---|
| `game` | 文字列(省略可) | あれば検証対象のゲームと一致すること |
| `tick` | 整数 >= 0 | 現在の時刻 |
| `player` | `0` か `1` | 自分の陣営 |
| `money`・`income` | 整数 | 資金と tick ごとの収入 |
| `my_base_hp`・`enemy_base_hp` | 整数 | 基地のHP |
| `my_units`・`enemy_units` | 配列 | ユニット(下記) |
| `available_actions` | 配列 | そのゲームの行動の部分集合 |

- ユニット: 整数の `id`・`hp`、そのゲームの `type`。`battlecats` は数値の `position`(レーン上の位置)、`clash` は整数の `x`・`y`
- `clash` だけの必須項目: `map`(整数の `width`・`height`)、`my_buildings`・`enemy_buildings`(各建物に `type`(`BUILDINGS`)と整数の `id`・`x`・`y`・`hp`・`level`)、`trained`(訓練済みで未出撃の兵の数)

## 5. 行動(エージェント → エンジン)
検証: `validate_action(action, game)`。例: `samples/actions_battlecats.json`、`samples/actions_clash.json`

| ゲーム | 行動 | 引数 |
|---|---|---|
| `battlecats` | `spawn` | `unit`(`UNITS`) |
| `battlecats` | `upgrade_income` | なし |
| `battlecats`・`clash` | `wait` | なし |
| `clash` | `build` | `building`(`BUILDABLE`)、整数の `x`・`y` |
| `clash` | `upgrade` | 整数の `building_id` |
| `clash` | `train` | `unit`(`UNITS`) |
| `clash` | `deploy` | `unit`(`UNITS`)、整数の `x`・`y` |

```json
{"action": "build", "building": "tower", "x": 3, "y": 6}
```

- 未定義の行動、引数の欠け・型違いは不適合(理由に許される値を含む)
- 形が正しくても、資金不足などで実行できない行動はエンジンが `invalid_action` イベントとして記録する

## 6. イベント(試合中の出来事)
検証: `validate_event(ev, game)`。すべてのイベントに整数の `tick` と種類 `event` が必要。定義に無い種類は不適合。

| ゲーム | 種類(`event`) | 必須項目 |
|---|---|---|
| `battlecats` | `spawn` | `player`・`unit`・`id` |
| `battlecats` | `upgrade_income` | `player`・`income` |
| `battlecats` | `hit` | `player`・`target_player`・`unit`・`target`・`damage` |
| `battlecats` | `base_hit` | `player`・`target_player`・`damage`・`hp` |
| `battlecats` | `death` | `player`・`unit` |
| `clash` | `build` | `player`・`building`・`id`・`x`・`y` |
| `clash` | `upgrade` | `player`・`id`・`level` |
| `clash` | `train` | `player`・`unit` |
| `clash` | `deploy` | `player`・`unit`・`id`・`x`・`y` |
| `clash` | `hit` | `player`・`target_player`・`damage`・`target_id` |
| `clash` | `destroyed` | `player`・`building`・`id` |
| `clash` | `death` | `player`・`unit` |
| 共通 | `invalid_action` | `player`・`reason`(`INVALID_REASONS` のいずれか) |
| 共通 | `bot_error` | `player`・`error` |
| 共通 | `match_end` | `winner`・`ticks` |

```json
{"tick": 5, "event": "spawn", "player": 0, "unit": "swordsman", "id": 3}
```

## 7. 状態(一定間隔のスナップショット)
検証: `validate_state(st, game)`

| 項目 | 型 | 説明 |
|---|---|---|
| `tick` | 整数 >= 0 | 時刻 |
| `money` | 整数2要素 | 陣営ごとの資金 |
| `base_hp` | 整数2要素 | 陣営ごとの基地HP |
| `units` | 配列 | 各ユニットに `owner`(`0`/`1`)・整数の `id`・`hp`・`type`(`UNITS`)。`battlecats` は数値の `position`、`clash` は整数の `x`・`y` |
| `buildings` | 配列(`clash` のみ必須) | 各建物に `owner`・`type`(`BUILDINGS`)・整数の `id`・`x`・`y`・`hp`・`level` |

- 状態を出す間隔はエンジンが決める(契約では固定しない)

## 8. サマリー(試合結果と指標)
検証: `validate_summary(sm, game)`

| 項目 | 型 | 説明 |
|---|---|---|
| `schema_version` | 版の文字列 | 1. の受け入れ規則で確かめる |
| `game` | 文字列 | 検証対象のゲーム |
| `winner` | `null`・`0`・`1` | 勝者(`null` は引き分け・未決着) |
| `ticks`・`action_count`・`invalid_actions` | 整数 >= 0 | 試合の長さ・行動数・無効な行動の数 |
| `seed` | 整数(負も可) | 乱数のシード |
| `invalid_action_rate` | 数値(0 以上 1 以下) | 無効率。行動0件なら `0.0` |
| `damage_dealt`・`money` | 数値2要素 | 陣営ごとの与ダメージ・最終資金 |
| `base_hp` | 数値2要素(`battlecats` のみ必須) | 陣営ごとの最終の基地HP |
| `destruction_pct` | 数値2要素(`clash` のみ必須) | 陣営ごとの破壊率 |

- 資源利用効率やユニットごとの戦績などの追加指標は必須にしない。省略可能な追加項目として 12. に定める(`0.2` 以降のサマリーで、キーがあるときだけ `validate_summary_metrics` が形を確かめる。`0.1` 以前のサマリーでは従来どおり未知の項目として無視する)

## 9. リプレイ(1試合 = 1つの JSONL)
検証: `validate_replay(lines)`(行ごとは `validate_replay_line(line, game)`)。組み立て: `build_replay`。例: `samples/replay_battlecats.jsonl`、`samples/replay_clash.jsonl`

- UTF-8、1行1JSON(`write_jsonl` は `\n` 改行・`ensure_ascii=False`)。読み込み(`read_jsonl`)は空行を読み飛ばす
- 各行に `type`: `header`・`state`・`event`・`summary`
- 1行目は `header`(`schema_version`・`game`・`seed`)、最終行は `summary`。どちらも1回だけで、それ以外の位置にあれば行番号つきで不適合
- その間は `state`(7. の項目)と `event`(6. の項目)。`tick` は減らない(前の本体行より小さければ行番号つきで不適合)
- `build_replay` は本体を `tick` 順に並べ、同じ `tick` では `state` を `event` より先に置く
- `header` の `game` を以降の行の検証に使う。理由には `line N:` を付ける

```json
{"type": "header", "schema_version": "0.3", "game": "clash", "seed": 2, "scenario": "short", "map": {"width": 20, "height": 12}}
{"type": "state", "tick": 0, "money": [200, 200], "base_hp": [300, 300], "units": [], "buildings": []}
{"type": "event", "tick": 0, "event": "build", "player": 0, "building": "mine", "id": 3, "x": 2, "y": 1}
{"type": "summary", "schema_version": "0.3", "game": "clash", "winner": null, "ticks": 20, "seed": 2, "destruction_pct": [1, 1], "money": [100, 100], "action_count": 8, "invalid_actions": 0, "invalid_action_rate": 0.0, "damage_dealt": [4, 4]}
```

## 10. ルールボット定義(任意コードを実行しないボット)
検証: `validate_rule_bot(doc)`。例: `samples/rule_bot_battlecats.json`、`samples/rule_bot_clash.json`

- 必須: `schema_version`(1. の受け入れ規則)・`game`・`rules`
- 各ルールに `when` と `do`。上から順に評価し、最初に条件を満たしたルールの行動を使う(参照実装はどれも満たさなければ `wait`)
- `when`: `"always"`、または `{"all": [条件, ...]}`(1つ以上)。条件は `{"var": ルール変数, "op": 比較演算子, "value": 数値}`
- `do`: そのゲームの行動(5.)
- 説明用の項目(検証の対象外): 定義の `name`、ルールの `source`(元の自然言語文)

```json
{"source": "資金が60以上なら兵士を訓練する",
 "when": {"all": [{"var": "money", "op": ">=", "value": 60}]},
 "do": {"action": "train", "unit": "soldier"}}
```

## 11. HTTP(外部エージェント)
| 呼び出し | 要求の本文 | 応答の本文 |
|---|---|---|
| `POST /decide`(URL は利用者が指定) | 観測の JSON(`Content-Type: application/json`) | 行動の JSON |

- 参照クライアント `HttpBot(url, timeout=2.0, allow_remote=False)`
  - 接続先は既定で loopback(`127.0.0.1`・`localhost`)だけ。それ以外の URL は接続を始める前に `ValueError`。`allow_remote=True` で明示的に許可できる
  - 既定のタイムアウトは 2 秒。応答本文は上限 `MAX_BODY` = `65536` バイトまで読む
  - 4xx・5xx は状態コードつきの `AgentHttpError`(`code`)。接続不能・タイムアウトは `urllib`/`OSError` 系の例外、本文が JSON でなければ `ValueError`
- 応答の行動を適用するかどうかは呼び出し側(エンジン・観戦サーバー)が決める。応答の検証には `validate_action` を使える

## 12. 省略可能な追加項目
省略可能・後方互換。無いデータの検証結果は変わらない。あるときだけ形を確かめる項目と、検証の対象外の項目がある。読み手は知らない項目を無視する。

`0.2` で追加した行: `spawn_cooldowns`(観測)と、サマリーの追加指標(`base_damage_dealt` 〜 `end_reason` の5行)。サマリーの追加指標は `0.2` 以降のサマリーでだけ検証し、`0.1` 以前のサマリーでは未知の項目として無視する。`0.3` で追加した行: `trained_units`・`training`・`obstacles`(観測)と `buildings_destroyed`(サマリー。`SUMMARY_PAIR_INTS` の末尾で、他の追加指標と同じく `0.2` 以降のサマリーで検証する)。それ以外の行は版によらず同じ扱い。

| 項目 | 場所 | 型 | 意味 | 検証 |
|---|---|---|---|---|
| `cause` | イベント | `{"action_seq": 整数 >= 0 または null, "unit_id"?: 整数, "building_id"?: 整数}` | 由来。`action_seq` は同じ試合の行動の添字(0始まり)、`null` は行動に由来しない。`unit_id`・`building_id` は関係するユニット・建物 | `validate_cause` |
| `spawn_cooldowns` | 観測(`battlecats`) | `{ユニットの種類(UNITS): 整数 >= 0}` | 自陣の種類ごとの召喚クールタイムの残りtick(0 なら召喚できる) | `validate_spawn_cooldowns` |
| `base_damage_dealt`・`unit_damage_dealt`・`money_earned`・`money_spent`・`units_spawned`・`units_lost`・`kills` | サマリー | 整数 >= 0 の2要素(`SUMMARY_PAIR_INTS`) | 陣営ごとの基地・ユニットへの与ダメージ、得た・使った資金、召喚・損失・撃破の数 | `validate_summary_metrics`(`0.2` 以降) |
| `buildings_destroyed` | サマリー(`clash`) | 整数 >= 0 の2要素(`SUMMARY_PAIR_INTS`) | 陣営ごとの壊した建物の数(`0.3` で追加) | `validate_summary_metrics`(`0.2` 以降) |
| `trained_units` | 観測(`clash`) | `{ユニットの種類(UNITS): 整数 >= 0}` | 種類ごとの訓練済みで未出撃の数(`0.3` で追加。`trained` はその合計として残る) | `validate_trained_units` |
| `training` | 観測(`clash`) | `[{"unit": ユニットの種類(UNITS), "remaining": 整数 >= 0}]` | 訓練中の列(残りtick。`0.3` で追加) | `validate_training` |
| `obstacles` | 観測の `map`(`clash`) | `[[整数 x, 整数 y], ...]` | 地形のマス(建てられず、ユニットも通れない。`0.3` で追加) | `validate_obstacles` |
| `resource_efficiency` | サマリー | 数値 >= 0 の2要素 | 陣営ごとの資源効率(与ダメージ / 使った資金) | `validate_summary_metrics`(`0.2` 以降) |
| `invalid_reasons` | サマリー | `[辞書, 辞書]`(キーは `INVALID_REASONS`、値は整数 >= 0) | 陣営ごとの無効理由別の件数 | `validate_summary_metrics`(`0.2` 以降) |
| `unit_stats` | サマリー | `[辞書, 辞書]`(キーは `UNITS`、値は `UNIT_STAT_KEYS` = `spawned`・`lost`・`kills`・`damage_dealt`・`damage_taken` の整数 >= 0) | 陣営ごと・ユニット種類ごとの戦績 | `validate_summary_metrics`(`0.2` 以降) |
| `end_reason` | サマリー・`match_end` イベント | `END_REASONS` のいずれか | 終わり方 | サマリーは `validate_summary_metrics`(`0.2` 以降)、イベントは対象外 |
| `operator_notes` | 観測 | `[{"tick": 整数 >= 0, "text": 文字列(1〜1000文字)}]` | 人間の操作者からの指示メモ | `validate_operator_notes` |
| `aborted` | `match_end` イベント | bool | 試合が中断で終わった | 対象外 |
| `stopped_by` | `match_end` イベント | `0`/`1` | 中断(投了)を求めた陣営 | 対象外 |
| `base_hp` | `match_end` イベント(`battlecats`) | 整数2要素 | 終了時の基地HP | 対象外 |
| `destruction_pct` | `match_end` イベント(`clash`) | 数値2要素 | 終了時の破壊率 | 対象外 |
| `scenario` | リプレイの `header` | 文字列 | エンジンのシナリオ名 | 対象外 |
| `map` | リプレイの `header`(`clash`) | `{"width": 整数, "height": 整数}` | マップの大きさ | 対象外 |
| `name` | ルールボット定義 | 文字列 | 定義の名前 | 対象外 |
| `source` | ルールボットの各ルール | 文字列 | 元の自然言語文 | 対象外 |

## 13. 契約外(エンジンなどの責務)
- 行動の有効/無効の判定と無効理由の選択、戦闘計算、乱数の扱い、勝敗の決め方
- 状態を出す間隔、`match_end` を出す条件
- HTTP サーバー側の実装(エージェント)と、応答の適用・遅延の扱い(エンジン・観戦サーバー)
- 観戦サーバー独自のログ形式(`log_version`)
- サマリーの追加指標(12.)の計算方法(資源効率の丸めなど)
