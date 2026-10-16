# クラクラ型(タワーストラテジー)エンジン

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `game-clash/`
- spec名: `game-clash-classic`(`.kiro/specs/game-clash-classic/`。従来のクラクラ型の本物のエンジンとボット)。`.kiro/specs/game-clash/` は別のゲーム(stronghold)の spec で、このフォルダの本物のエンジンとは別
- 子(孫): `game-clash/mock/`
- 依存: `arena-interface`(契約 0.3。製品コードは契約だけに依存する。`game-clash-mock`・`agent-loop-mock` はテストでの比較・相手にだけ使う)。標準ライブラリだけで動く
- 着手順(Wave): 4
- テスト置き場: `tests/game-clash/`(プロジェクトから独立。READMEを置く)
- 状態: 本物のエンジン(`clash_engine/`)・ボット(`clash_bots/`)・ルール文の変換コマンド(`rules_to_json.py`)を実装済み。play-console・live-arena でモックと切り替えて使え、runner の組み込みボット `classic_*` で対戦できる

## 役割
2次元グリッドのマップ、建設と強化(兵舎を含む)、資源、兵舎での訓練と出撃、ユニットの索敵と経路探索(壁を壊すか回り込む)、防衛塔の自動攻撃、拠点攻撃(ロードマップ Phase 5)。スクリプト型/ルール型ボットと既定のボットを同じノードで提供する

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す

## 構成

| パス | 内容 |
|---|---|
| `clash_engine/` | 本物のエンジン。公開名 `Match`・`MatchResult`・`run_match`・`Scenario`・`SCENARIOS`・`catalog`・`Arena`(使い方はモックと同じ) |
| `clash_engine/rules.py` | ルールの値の唯一の出どころとカタログ `catalog()` |
| `clash_engine/grid.py` | 範囲(建設・出撃)、地形の展開(左右反転)、同点の鍵 |
| `clash_engine/pathfinding.py` | A*(4方向・マスごとの通過の長さ・射程つきのゴール) |
| `clash_engine/economy.py` | 収入・資金の上限・訓練の列・タウンホールのレベルによる上限 |
| `clash_engine/combat.py` | 1tick の戦闘(目標の選択・同時解決・撃破と破壊・移動) |
| `clash_engine/metrics.py` | サマリーの追加指標と破壊率 |
| `clash_engine/arena.py`・`match.py` | 試合の状態・観測・行動の判定・状態ログ・勝敗、試合ループ(モックと同じ規則) |
| `clash_bots/` | スクリプト型ボットの窓口 `ScriptBot`、実行可否の判定 `can_execute`、ルール型ボット `RuleBot`、ルール文の変換 `parse_rules_ja`・`render_rules_ja`、既定のボット `PRESETS`・`make_preset` |
| `clash_bots/samples/rule_sample_ja.txt` | 既定のルール型ボット `rule_sample` のルール文 |
| `rules_to_json.py` | ルール文 → 契約のルールJSON の変換コマンド |
| `mock/` | クラクラ型のモック(孫)。契約 0.3 の追従で、兵舎の建設を `unknown_building` の無効な行動として記録する(それ以外の振る舞いは不変) |

## 本物のエンジンとモックの違い

公開名・試合ループの規則(判断点・適用順・フックの呼び順・打ち切り・終了処理)・シナリオ名はモックと同じ。中身のルールが違う。

| 項目 | モック | 本物 |
|---|---|---|
| 建物 | タウンホール・防衛塔・鉱山・壁 | + 兵舎(`barracks`、契約 0.3)。建物ごとにレベル 1〜3 の値(強化費用も建物ごと) |
| 訓練 | 即時に訓練済みへ | 兵舎が必要。訓練時間があり、並行数 = 兵舎のレベルの合計(先入れ先出しの列) |
| 上限 | 資金の上限のみ | タウンホールのレベルで資金の上限・ユニット数・建物数の上限が上がる |
| 移動 | 最も近い建物へ直進 | A* の経路探索。地形は通れず、敵の建物(壁)は「壊して通る」か「回り込む」かを通過の長さで判断する |
| 戦闘 | ユニット → 建物、塔 → ユニット | + ユニット同士の戦闘。tick の開始時の状態からの同時解決、ダメージに揺らぎ(シードで固定) |
| 地形 | なし | シナリオごとの地形(観測の `map.obstacles`)。先手側の定義を左右反転して後手側に足す |
| 破壊率 `destruction_pct` | 整数、壁を含む | 小数第1位、**壁を除く**建物の最大HPの合計に対する失ったHP(強化で最大HPが増える) |
| 時間切れの勝敗 | — | 相手を多く壊した方(破壊率は丸める前の値で比べる)、同じなら引き分け |
| サマリー | 契約の必須項目 | + 追加指標(下記) |

## ルール(調整後の値)

値はすべて `clash_engine/rules.py` にあり、`catalog()` で公開する。バランスの調整(タスク 4.2)はルールの値を初期値のまま、既定ボットの閾値だけで行った。

### マップと地形
- タウンホール: 先手 (1, ⌊H/2⌋)、後手 (W−2, ⌊H/2⌋)。幅は偶数
- 建設範囲: 自陣側の端から幅 ⌊W×2/5⌋。出撃範囲: 自陣側の半分
- 距離・射程はマンハッタン距離、移動は4方向

| シナリオ | seed | 幅 × 高さ | 最大tick | 判断の間隔 | 状態記録の間隔 | 開始資金 | 地形(先手側。後手側は左右反転) |
|---|---|---|---|---|---|---|---|
| `basic` | 1 | 20 × 12 | 600 | 5 | 10 | 300 | (8,2) (8,3) (8,8) (8,9) |
| `short` | 2 | 20 × 12 | 20 | 5 | 10 | 300 | なし |
| `wide` | 3 | 30 × 16 | 800 | 5 | 10 | 300 | (12,3) (12,4) (12,11) (12,12) (14,7) |

### ユニット

| 種類 | 訓練費用 | 訓練時間 | HP | 攻撃 | 射程 | 攻撃間隔 | 移動(tick/マス) | 優先する目標 |
|---|---|---|---|---|---|---|---|---|
| soldier(兵士) | 30 | 4 | 90 | 10 | 1 | 2 | 2 | 防衛塔(無ければ最も近い建物) |
| archer(弓兵) | 50 | 6 | 45 | 9 | 3 | 2 | 2 | 最も近い建物 |

### 建物(レベル 1 / 2 / 3)

| 種類 | 建設費用 | 強化費用(→2, →3) | HP | 性能 |
|---|---|---|---|---|
| town_hall | 建てない | 250, 500 | 600 / 800 / 1000 | 下のタウンホールの表 |
| tower(防衛塔) | 100 | 80, 160 | 220 / 280 / 340 | 攻撃 12 / 15 / 18、射程 4、攻撃間隔 2 |
| mine(鉱山) | 80 | 60, 120 | 120 / 150 / 180 | 収入 +4 / +6 / +8 |
| wall(壁) | 15 | 15, 30 | 150 / 250 / 400 | なし |
| barracks(兵舎) | 120 | 100, 200 | 200 / 250 / 300 | 訓練の並行数 1 / 2 / 3 |

強化すると HP は「新しい最大HP −(古い最大HP − 現在のHP)」(失った分は戻らない)。

| タウンホールのレベル | 1 | 2 | 3 |
|---|---|---|---|
| 資金の上限(収入で到達できる) | 800 | 1200 | 1600 |
| ユニット数の上限(出撃中+訓練済み+訓練中) | 10 | 16 | 22 |
| 建物数の上限 防衛塔 / 鉱山 / 壁 / 兵舎 | 2 / 2 / 12 / 1 | 3 / 3 / 20 / 2 | 4 / 4 / 28 / 2 |

### 経済
- 収入: 5 tick ごとに 基本 6 + 鉱山のレベルごとの収入(観測の `income` は1回に加わる額)。資金の上限で止まる(支出は上限と無関係)

### 経路探索と壁
- A* で射程以内のマスまでの通過の長さが最小の経路を求める。地形は通れない。敵の建物のマスの通過の長さは 1 + ⌈最大HP / 25⌉(薄い壁は壊して通り、厚い壁は回り込む)
- 経路の次のマスに敵の建物があればそれを攻撃する。経路は目標が変わったか、マップの版(建設・強化・破壊で上がる)が変わったときだけ作り直す。経路が無いユニットは止まる
- 同点は陣営から見た座標で決める(左右対称。先手・後手の偏りが無い)

### 戦闘
- ユニット: 射程内の敵ユニット → 最も近いもの。いなければ建物の目標(優先する種類、無ければ壁以外の全種類から最も近いもの)を壊れるまで狙う
- 防衛塔: 射程内の最も近い敵ユニット
- 全攻撃者の計画を作ってから一括で適用する(同時解決)。ダメージ = 攻撃 ± ⌊攻撃×0.2⌋ の一様整数(最小1)。乱数はシードで固定した1本だけ
- HP 0 のユニットと建物(タウンホール以外)を取り除く。タウンホールは HP 0 で残る

### 勝敗と終わり方
- タウンホールが壊れた陣営がちょうど1つなら相手の勝ち(`base_destroyed`)。両方なら引き分け
- 最大tick(`max_ticks`)では、壁を除く破壊率で相手を多く壊した方の勝ち、同じなら引き分け
- 投了は `stopped`、外部からの打ち切りは `aborted`

### 無効な行動の理由
建設: 範囲(`out_of_bounds`)→ 使用中(`occupied`)→ 建物数の上限(`building_limit`)→ 資金(`insufficient_money`)。強化: `not_found` → `max_level` → `insufficient_money`。訓練: 兵舎なし(`no_barracks`)→ `unit_limit` → `insufficient_money`。出撃: `no_trained_unit` → `out_of_bounds` → `occupied`。`building_limit`・`no_barracks` は契約 0.3 で足した理由。

### サマリーの追加指標
契約の必須項目に加え、陣営ごとの2要素で `base_damage_dealt`(建物への与ダメージ)・`unit_damage_dealt`・`money_earned`・`money_spent`・`resource_efficiency`(与ダメージ / 使った資金)・`units_spawned`・`units_lost`・`kills`・`buildings_destroyed`(契約 0.3)・`invalid_reasons`・`unit_stats`(防衛塔の分は入れない)と、`end_reason`。`damage_dealt` は建物とユニットへの与ダメージの合計(防衛塔の分を含む)。`destruction_pct` の意味はモックと違う(上の表)。

観測には契約 0.3 の省略可能な項目 `trained_units`(種類ごとの訓練済みの数)・`training`(訓練中の列)・`map.obstacles`(地形)が付く。状態ログは開始時・状態記録の間隔ごと・終了時。

## 使い方

リポジトリのルートで、`arena-interface` と `game-clash` を `sys.path` に入れて使う。

```python
from clash_engine import run_match, catalog
from clash_bots import make_preset

cat = catalog("basic")
result = run_match([make_preset("rush", cat), make_preset("turtle", cat)], "basic")
print(result.summary["winner"], result.summary["destruction_pct"], result.summary["end_reason"])
```

段階実行(`Match`)・フック・由来(`provenance=True`)・リプレイ(`result.replay()`)の使い方はモック(`clash_mock`)と同じ。同じシナリオ・シード・ボットなら同じ記録になる。

## ボット

- `ScriptBot(decide, name)`: 関数(観測 → 行動)をボットにする
- `can_execute(action, observation, catalog)`: 行動が実行できるかを観測とカタログだけで判定する(エンジンの判定の写し)
- `RuleBot(doc, catalog)` / `RuleBot.from_text(text, catalog)`: 契約のルールJSON(またはルール文)を上から評価する。座標は**先手(左側)から見たもの**で、後手では x を `W−1−x` に反転する。実行できないルールは飛ばし、どれも選ばれなければ待機
- 既定のボット(`make_preset(name, catalog)`。どれも実行できない行動を出さず、乱数を使わない):

| 名前 | 戦略 |
|---|---|
| `rush` | 兵舎を最前列に建て、兵士を訓練し続け、2体たまったら出撃範囲の最前列から波状に出撃。余れば鉱山1つ |
| `turtle` | 鉱山・防衛塔・壁で守り、タウンホールを強化。弓兵を8体貯めて一斉に出撃(破壊率を取るため) |
| `eco` | 鉱山とタウンホールを強化してから、兵舎2つで兵士と弓兵を混ぜた8体の波で攻める |
| `balanced` | 鉱山・兵舎・防衛塔を1つずつ、兵士と弓兵を 1:1 で訓練し、4体たまったら出撃。自陣に来た敵を迎撃 |
| `rule_sample` | `samples/rule_sample_ja.txt` のルール型ボット |

バランスはテスト(`tests/game-clash/test_balance.py`)で確かめている: どの組も引き分け2割以下、どのボットにも勝ちと負けがあり勝率8割以下、待機には全勝。

## ルール文の変換コマンド

```
python game-clash/rules_to_json.py <入力.txt> [-o <出力.json>]
```

- 1行 = 1ルール(`<条件>なら<行動>`)。空行と `#` の行は無視。条件は `常に` か `<変数>が<数><比較語>` を `かつ` でつなぐ(数の後ろの `体`・`円` は省略可、全角数字可)
- 変数: 資金・収入・tick・自分の基地HP(自分のタウンホールHP)・敵の基地HP・自分のユニット数・敵の数。比較: 以上・より多い・以下・未満・と同じ・と違う
- 行動: `(x,y)に防衛塔/鉱山/壁/兵舎を建設`、`兵士/弓兵を訓練`、`(x,y)に兵士/弓兵を出撃`、`待機`。座標は先手から見たもの(括弧・区切りは半角・全角)。強化は語彙に無い(建物の ID が試合中に決まるため)
- 成功: 整形した JSON(終了コード 0)。定義外の語があれば、行番号・問題の語・使える語の一覧を日本語で標準エラーに出し、出力を作らない(終了コード 1)。読めない・書けないファイルは終了コード 2

## エンジンの選択(play-console・live-arena・runner)

既定はどれもモックで、本物は選ばれたときだけ読み込む。

- play-console: `python play-console/play.py clash --engine real`(相手の既定は `balanced`。`--opponent`・`--autopilot` に既定のボットの名前を使える。ヘルプは本物のルールの説明に、盤面は兵舎 `B`・地形 `#` を描く)
- live-arena: 開始画面で「エンジン」に本物を選ぶ。API は `POST /api/match` の config の `engine: "real"`
- runner: 組み込みボット `classic_rush`・`classic_turtle`・`classic_eco`・`classic_balanced`・`classic_rule`(版1。既定のボットの `rush`・`turtle`・`eco`・`balanced`・`rule_sample`)。エンジンは `runner/config.json` の `{"engines": {"clash": "clash_engine"}}` で割り当てる

## テスト

```
python -m unittest discover -s tests/game-clash -p "test_*.py"
```

各テストファイルの対象は [tests/game-clash/README.md](../tests/game-clash/README.md)。契約 0.3 の追加は `tests/arena-interface/test_clash_classic_extensions.py`、各統合は `tests/play-console`・`tests/live-arena`・`tests/runner` の `test_clash_*.py`。
