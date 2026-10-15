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
| `test_combat.py` | 1tick の戦闘(移動・追い越し禁止・射程・最も近い敵・同時解決・撃破・基地攻撃・ダメージの揺らぎと乱数の消費) |
| `test_metrics.py` | サマリーの追加指標(与ダメージ・資金・資源効率・召喚/失った/撃破の数・理由別の件数・種類ごとの戦績・終わり方)と契約の検証 |

以降のタスクで足すファイル(設計の File Structure Plan): `test_actions.py`・`test_observation_state.py`・`test_metrics.py`・`test_match.py`・`test_parity.py`・`test_determinism.py`・`test_script_bot.py`・`test_rule_bot.py`・`test_rule_ja.py`・`test_cli.py`・`test_presets.py`・`test_balance.py`。
