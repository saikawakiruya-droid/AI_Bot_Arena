# tests/game-battlecats

にゃんこ型の本物のエンジン(`game-battlecats/battlecats_engine/`)とボット(`game-battlecats/battlecats_bots/`)のテスト。プロジェクトから独立して置く。

## 実行方法(リポジトリのルートで)

```
python -m unittest discover -s tests/game-battlecats -p "test_*.py"
```

1ファイルだけなら `-p "test_rules.py"` のようにファイル名を指定する。

## 補助(`helpers.py`)

- import すると `arena-interface`・`game-battlecats`・`game-battlecats/mock`・`agent-loop/mock` を `sys.path` に足す(契約・本物・モック・ダミーエージェントを読み込める)
- `drive(match, bots)`: 判断点ごとに両陣営を観測 → 陣営0,1 の順に適用 → 1tick 進める、を試合の終わりまで手で回す
- `fingerprint(result)`: イベント・状態・サマリー・行動の SHA-256(決定性の比較用)
- `RecordingBot(policy=None)`: `decide` に渡された観測を `calls` に記録するボット(既定は待機)
- `run_arena(arena, policies)`: `Arena` を直接回す(判断点で両陣営の方針を適用 → `step`、最後に `close` してサマリーを返す)

製品コードはモックを import しない。テストは比較・相手のために import してよい。

## 各テストファイルの対象

| ファイル | 対象 |
|---|---|
| `test_rules.py` | ルールの値(ユニット性能・経済・レーン・乱数の幅・シナリオ)とカタログ |
| `test_combat.py` | 1tick の戦闘(移動・追い越し禁止・射程・最も近い敵・同時解決・撃破・基地攻撃・ダメージの揺らぎと乱数の消費)と、`Arena.step` による戦闘の記録のイベント化(攻撃者・対象のID、由来) |
| `test_metrics.py` | サマリーの追加指標(与ダメージ・資金・資源効率・召喚/失った/撃破の数・理由別の件数・種類ごとの戦績・終わり方)と契約の検証、`Arena` のサマリー(勝敗・引き分け・終わり方・イベントの合計との一致) |
| `test_actions.py` | 行動の判定(召喚の費用・位置・クールタイム、資金不足・ユニット数の上限・収入の上限・形式の誤りの理由、収入の加算と資金の上限、由来) |
| `test_observation_state.py` | 観測(契約の検証・`spawn_cooldowns`・両陣営が同じ時点)と状態の記録(開始・間隔ごと・終了の並び) |
| `test_match.py` | 段階実行の試合・対戦関数(手回しとの一致・判断点・誤用の拒否・フックの呼び順・投了と外部からの打ち切り・冪等な終了・ボットの例外・行動結果・由来・リプレイ) |
| `test_parity.py` | モックとの一致(公開名・シナリオの項目・試合オブジェクトの形・行動結果のキー・フックの呼び順・判断点の tick 列) |
| `test_determinism.py` | 決定性(同じシードで指紋が一致・シード違いでイベントが変わる・応答時間に依らない)と性能(基本シナリオの1試合が1秒以内) |
| `test_script_bot.py` | スクリプト型ボットの窓口と、行動の実行可否の判定(`can_execute`) |
| `test_rule_bot.py` | ルール型ボット(契約のルールJSONの検証・上から評価・実行できないルールを飛ばす・状態を持たない) |
| `test_rule_ja.py` | 日本語ルール文 ↔ 契約のルールJSON の変換(語彙・全角数字・拒否の日本語メッセージ・逆変換) |
| `test_cli.py` | ルール文の変換コマンド `rules_to_json.py`(別プロセス・リポジトリの外から実行、終了コード 0/1/2、出力ファイル) |
| `test_presets.py` | 既定のボットの登録表(5種・無い名前の日本語のエラー・ルール型のサンプルが変換コマンドと同じ JSON)と、複数シード・両配置で資金不足とクールタイム中の無効な行動が0件 |
| `test_balance.py` | バランス(異なる組 × シード 1〜10 × 両配置で引き分け2割以下、全既定ボットに勝ちと負け、同じボット同士 × シード 1〜20 で決着が半数以上・先手の勝ちが3〜7割、待機だけのボットに全勝、rule_sample 対スクリプト型の8割以上が決着、資金不足・クールタイム中の行動が0件)。失敗時は組・シード・配置ごとの勝敗表を出す |

## 関連するテスト(別の置き場)

エンジンの選択(モック / 本物)は、使う側のテストで確かめる: `tests/play-console/test_engine_select.py`(`--engine`)、`tests/live-arena/test_engine_select.py`(試合の設定の `engine`・選択肢の一覧・play-console のゲーム定義の再利用)。
