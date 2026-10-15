# にゃんこ型エンジン

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `game-battlecats/`
- spec名: `game-battlecats`(`.kiro/specs/game-battlecats/`)
- 子(孫): `game-battlecats/mock/`
- 依存: `arena-interface`(製品コードは契約だけに依存する。`game-battlecats-mock`・`agent-loop-mock` はテストでの比較・相手にだけ使う)
- 着手順(Wave): 3
- テスト置き場: `tests/game-battlecats/`(プロジェクトから独立。READMEを置く)
- 状態: 本物のエンジン(`battlecats_engine/`)・ボット(`battlecats_bots/`)・ルール文の変換コマンド(`rules_to_json.py`)を実装済み。play-console・live-arena でモックと切り替えて使える。v0.1 は `v0_1_import/` に基準として保持(変更なし)

## 役割
1レーン自動戦闘エンジン、スクリプト型/ルール型ボット、ログ出力(ロードマップPhase 1)。v0.1プロトタイプのZIPを入手して検証してから拡張する

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す

## v0.1 の取り込み
- `v0_1_import/AI_Bot_Arena_v0_1/`: ダウンロードしたZIPの展開物。変更しない(基準として保持)
- 検証結果と課題: `docs/research/2026-10-15_v0_1_verification.md`
- 本実装は、課題(乱数、ログ、観測形式、決着)を `arena-interface` に反映してから `game-battlecats/` 直下に作る

## 構成

| パス | 内容 |
|---|---|
| `battlecats_engine/` | 本物のエンジン。公開名と使い方はモック(`battlecats_mock`)と同じ: `Match`・`run_match`・`MatchResult`・`Scenario`・`SCENARIOS`・`catalog`・`Arena` |
| `battlecats_engine/rules.py` | ルールの値の唯一の出どころ(ユニット性能・経済・レーン・乱数の幅・シナリオ)と `catalog()`。バランスの調整はここの値だけで行う |
| `battlecats_bots/` | ボット: `ScriptBot`(スクリプト型)・`RuleBot`(ルール型)・既定のボット `PRESETS` / `make_preset`、ルール文の変換 `parse_rules_ja` / `render_rules_ja`、実行可否の判定 `can_execute` |
| `rules_to_json.py` | 日本語のルール文 → 契約のルールJSON の変換コマンド |
| `mock/` | モックエンジン(孫ノード。[README](mock/README.md)) |
| `v0_1_import/` | v0.1 プロトタイプ(変更しない) |

## 本物のエンジンとモックの違い

どちらも `arena-interface` の契約(観測・行動・イベント・状態ログ・サマリー・リプレイ)に従い、`Match` / `run_match` の使い方(判断点・行動結果・フック・投了と打ち切り・由来 `cause`)も同じ。モックからの差し替えは import 先を変えるだけでよい。

| | モック(`battlecats_mock`) | 本物(`battlecats_engine`) |
|---|---|---|
| 戦闘 | 簡易(ユニット同士は戦わず、基地への攻撃だけ) | 1レーンの移動・射程・最も近い敵への攻撃・同時解決・撃破・基地攻撃。ダメージに乱数の揺らぎ(乱数はシードから作る1本だけで、同じシード・同じボットなら結果が完全に一致) |
| イベント | 召喚・基地への攻撃など | 加えてユニット同士の攻撃(`hit`、攻撃者と対象のID)・撃破(`death`) |
| サマリーの `damage_dealt` | 基地への与ダメージだけ | **基地+ユニットへの実ダメージの合計**(意味がモックと異なる) |
| サマリーの追加指標 | なし | あり(下記) |
| 召喚のクールタイム | なし | 種類ごと(観測の `spawn_cooldowns` に残りtick。クールタイム中の召喚は理由つきで拒否) |

### サマリーの追加指標
サマリーの最上位に入る、契約の省略可能な項目(`SCHEMA_VERSION` 0.2 以降で検証)。陣営 0・1 の2要素の並び(`end_reason` だけ文字列)。

- `base_damage_dealt` / `unit_damage_dealt`: 基地・ユニットへの実ダメージ(実際に減ったHP)
- `money_earned`(収入で増えた額、開始資金を含まない)/ `money_spent`(召喚と収入アップの費用)
- `resource_efficiency`: (基地+ユニットへの与ダメージ)/ 使った資金(使った資金が0なら0.0、小数第4位で丸め)
- `units_spawned` / `units_lost` / `kills`、`invalid_reasons`(理由 → 件数)、`unit_stats`(3種ごとの召喚・失った・撃破・与ダメージ・被ダメージ)
- `end_reason`: `base_destroyed` / `max_ticks` / `stopped`(投了)/ `aborted`(外部からの打ち切り)

## ルール(調整後の値)

値はすべて `battlecats_engine/rules.py` にあり、`catalog(scenario)` で公開する(ボット・画面はこの値を使う)。

| ユニット | 費用 | HP | 攻撃力 | 射程 | 攻撃間隔 | 速さ | 召喚クールタイム |
|---|---|---|---|---|---|---|---|
| 剣士 `swordsman` | 50 | 100 | 12 | 1 | 2 | 2 | 10 |
| 盾兵 `shield` | 100 | 300 | 12 | 1 | 3 | 1 | 20 |
| 弓兵 `archer` | 150 | 70 | 18 | 7 | 3 | 1 | 25 |

- 経済: 開始時の収入 10、5tick ごとに収入を加算、資金の上限 1000。収入アップは費用 200 で +5(上限 30)。陣営ごとのユニット数の上限 30
- レーン: 長さ 40(先手の基地が 0、後手が 40)。召喚位置は自陣の基地から 3 + ずれ 0〜2
- ダメージ: 攻撃力 ± 攻撃力の2割(一様な整数、最小1)
- 勝敗: 基地HPが0以下で相手の勝ち(同じtickに両方なら引き分け)。最大tickでは基地HPの多い方の勝ち(同じなら引き分け)
- シナリオ: `basic`(シード1・最大600tick・基地HP1000)、`short`(シード2・最大20tick)、`decisive`(シード3・最大600tick・基地HP300)。判断は5tickごと、状態ログは10tickごと、開始資金 150

調整の経緯(レーン 100 → 40、剣士の攻撃力 15 → 12、盾兵の攻撃力 8 → 12)は `.kiro/specs/game-battlecats/tasks.md` の Implementation Notes を参照。

## 使い方

リポジトリのルートで、`arena-interface` と `game-battlecats` を `sys.path` に入れて使う。

```python
import sys
sys.path[:0] = ["arena-interface", "game-battlecats"]
import battlecats_engine
from battlecats_bots import make_preset

cat = battlecats_engine.catalog("basic")
bots = [make_preset("counter", cat), make_preset("eco", cat)]
result = battlecats_engine.run_match(bots, "basic")
print(result.summary["winner"], result.summary["end_reason"])
```

## ボット

- `ScriptBot(decide, name=...)`: 観測 → 行動の関数を包むスクリプト型
- `RuleBot(doc, catalog=None)` / `RuleBot.from_text(text, catalog=None)`: 契約のルールJSON(またはルール文)を上から評価し、条件をすべて満たした最初のルールの行動をとる。`catalog` を渡すと、資金不足・クールタイム中などで実行できないルールは飛ばす
- 既定のボット(`make_preset(name, catalog)`、`PRESETS`)。どれも実行できない行動は出さない(出せなければ待機)

| 名前 | 型 | 戦略 |
|---|---|---|
| `rush` | スクリプト | 剣士を出し続ける |
| `tank` | スクリプト | 盾兵と弓兵を1:1で出す |
| `eco` | スクリプト | 収入を上限まで上げてから盾兵・弓兵。敵が近づけば剣士で守る |
| `counter` | スクリプト | 敵に最も多い種類に強い種類を出す(敵がいなければ収入アップか剣士) |
| `rule_sample` | ルール | `battlecats_bots/samples/rule_sample_ja.txt` のルール文から作る |

## ルール文の変換コマンド

日本語のルール文(1行 = 1ルール、「<条件>なら<行動>」、条件は「常に」か「<変数>が<数><比較語>」を「かつ」でつなぐ)を、契約のルールJSONに変換する。

```
python game-battlecats/rules_to_json.py game-battlecats/battlecats_bots/samples/rule_sample_ja.txt -o rule.json
```

- 入力は UTF-8(BOM 可)。`-o` が無ければ標準出力
- 終了コード: 0 = 成功、1 = 変換できない(日本語の問題一覧を標準エラーに出し、出力ファイルは作らない)、2 = ファイルを読めない・書けない
- 使える語(変数・比較語・行動)は `battlecats_bots/rule_ja.py` の語彙表が唯一の出どころ

## エンジンの選択(play-console・live-arena)

既定はどちらもモック。指定しなければこれまでどおりの結果になる。本物のエンジンでは、相手の方針にモックと同じもの(`threshold` / `random` / `spawn` / `wait`)に加えて既定のボット(`rush` / `tank` / `eco` / `counter` / `rule_sample`)を選べ、既定の相手は `counter`。

- play-console: `python play-console/play.py battlecats --engine real`(詳しくは [play-console の README](../play-console/README.md))
- live-arena: 開始画面の「エンジン」で「本物」を選ぶ。API では試合の設定(`POST /api/match`)に `"engine": "real"`(詳しくは [live-arena の README](../live-arena/README.md))
- 本物のゲーム定義(方針の一覧・既定の相手)は `play_console.games.get_game("battlecats", "real")` の1か所にあり、live-arena はそれを使う
- クラクラ型には本物のエンジンが無い(`real` を指定すると選べる値つきの日本語のエラー)

## テスト

`tests/game-battlecats/`([README](../tests/game-battlecats/README.md))。

```
python -m unittest discover -s tests/game-battlecats -p "test_*.py"
```
