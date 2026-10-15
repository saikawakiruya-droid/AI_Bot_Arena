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

製品コードはモックを import しない。テストは比較・相手のために import してよい。

## 各テストファイルの対象

| ファイル | 対象 |
|---|---|
| `test_rules.py` | ルールの値(ユニット性能・経済・レーン・乱数の幅・シナリオ)とカタログ |

以降のタスクで足すファイル(設計の File Structure Plan): `test_combat.py`・`test_actions.py`・`test_observation_state.py`・`test_metrics.py`・`test_match.py`・`test_parity.py`・`test_determinism.py`・`test_script_bot.py`・`test_rule_bot.py`・`test_rule_ja.py`・`test_cli.py`・`test_presets.py`・`test_balance.py`。
