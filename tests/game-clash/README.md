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
| `test_script_bot.py` | スクリプト型ボットの窓口(関数 → ボット・名前・例外をそのまま伝える)と、実行可否の判定 `can_execute`(待機・建設・強化・訓練・出撃・形式の誤り・値が無い項目は止めない) |
| `test_rule_ja.py` | 日本語ルール文 ⇔ 契約のルールJSON(語彙表の全変数・比較・行動と別名、兵舎の建設、座標の括弧と区切りの半角・全角、「かつ」「常に」「体」「円」、全角数字、空行と「#」、拒否の行番号・問題の語・使える語、往復、強化の逆変換の拒否) |

後のタスクで足すファイル(`test_grid.py`・`test_pathfinding.py`・`test_economy.py` など)は、足したときにこの表へ追記する。
