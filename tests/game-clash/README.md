# tests/game-clash

クラクラ型の本物のエンジン(`game-clash/clash_engine/`)とボット(`game-clash/clash_bots/`)のテスト。プロジェクトから独立して置く。

## 実行方法(リポジトリのルートで)

```
python -m unittest discover -s tests/game-clash -p "test_*.py"
```

1ファイルだけなら `-p "test_rules.py"` のようにファイル名を指定する。

## 補助(`helpers.py`)

- import すると `arena-interface`・`game-clash`・`game-clash/mock`・`agent-loop/mock` を `sys.path` に足す(契約・本物・モック・ダミーエージェントを読み込める)
- `drive(match, bots)`: 判断点ごとに両陣営を観測 → 陣営0,1 の順に適用 → 1tick 進める、を試合の終わりまで手で回す
- `fingerprint(result)`: イベント・状態・サマリー・行動の SHA-256(決定性の比較用)
- `RecordingBot(policy=None)`: `decide` に渡された観測を `calls` に記録するボット(既定は待機)
- `mirror_cell(width, cell)`・`mirror_unit(width, u)`・`mirror_building(width, b)`: 左右反転(x → W−1−x、陣営も入れ替える)
- `unit(...)`・`building(...)`・`board(scenario, units, buildings, map_version, **項目の上書き)`: 小さな盤面の組み立て(HP を省くとルールの最大HP。並びは ID 昇順)

製品コードはモックを import しない。テストは比較・相手のために import してよい。

## 各テストファイルの対象

| ファイル | 対象 |
|---|---|
| `test_rules.py` | ルールの値(ユニット2種・建物5種のレベルごとの値・タウンホールのレベルごとの上限・経済・乱数の幅・経路の係数・シナリオ)とカタログ(定数との一致・モックと同じ項目名・無いシナリオ名の日本語のエラー・戻り値を変えても定数が変わらない)、状態の値の型、補助 |
| `test_grid.py` | マップの範囲(建設・出撃)と左右対称、タウンホールの位置、地形の展開(左右反転)・建設範囲とタウンホールに重ならない・両タウンホールの連結、同点の鍵(陣営から見た座標) |
| `test_pathfinding.py` | A*(空の盤面で最短・地形の回り込み・薄い壁は壊して通り厚い壁は回り込む・射程以内で止まり目標のマスに入らない・ゴールにいれば空・経路なしは None・左右反転した盤面と隣の順で反転した経路・決定性) |
| `test_economy.py` | 経済(収入=基本+鉱山のレベルごとの生産量、資金の上限で止まり上限以上なら変えない、訓練の列が先入れ先出しで並行数=兵舎のレベルの合計だけ進む、兵舎が無いと止まり進み具合を保つ、タウンホールのレベルによるユニット数・建物数の上限) |
| `test_metrics.py` | サマリーの追加指標(建物・ユニットへの与ダメージ、得た・使った資金、資源効率、出撃・損失・撃破・壊した建物の数、理由別の件数、ユニット種類ごとの戦績(防衛塔の分は入れない)、終わり方、契約 0.3 の検証)と破壊率(壁を除く最大HPの合計に対する失ったHP、強化で最大HPが増える、丸める前の値で比べる) |

後のタスクで足すファイル(`test_grid.py`・`test_pathfinding.py`・`test_economy.py` など)は、足したときにこの表へ追記する。
