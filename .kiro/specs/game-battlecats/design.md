# Design Document: game-battlecats

## Overview
**Purpose**: にゃんこ型(1次元レーンの自動戦闘)の本物のエンジンを提供する。ユニット同士の戦闘を乱数シードで再現可能に計算し、契約(arena-interface)に適合する観測・イベント・状態ログ・詳しいサマリー・リプレイを出す。スクリプト型ボットの窓口と、ルール型ボット(構造化JSONの実行、日本語ルール文からの変換)を同じパッケージ群で提供する。

**Users**: 開発者と、ボットを作る・改善するAIエージェントが、play-console・live-arena・(将来の)runner と ai-agent-improvement-loop から使う。

**Impact**: 新しいパッケージ `game-battlecats/battlecats_engine`(エンジン)と `game-battlecats/battlecats_bots`(ボット)を追加する。契約に省略可能な追加(理由 `spawn_cooldown`、観測の `spawn_cooldowns`、サマリーの追加指標)を足す。play-console と live-arena の登録表にエンジン名(`mock` / `real`、既定 `mock`)を足す。モック・v0.1 の取り込み物は変更しない。

### Goals
- モックと同じ公開窓口で、ユニット同士が戦う決定的なエンジン(同じシード → 同じ記録)
- 召喚クールタイム、契約どおりの観測、一定間隔の状態ログ、改善に使えるサマリー指標
- 既定のボットで勝ち負けが付き、どの戦略も万能でないバランス(テストで確認)
- 日本語ルール文 → 契約のJSON(定義外の語は拒否)、JSONを実行するルール型ボット
- play-console と live-arena で本物とモックを選べる

### Non-Goals
- スキル発動など契約に無い行動の追加(将来の契約変更で扱う)
- AI生成コードの読み込み・隔離実行・タイムアウトの強制、トーナメント・評価(runner)
- 外部エージェントとのHTTP通信、試合後の自動分析(既存の窓口・agent-loop・ai-agent-improvement-loop)
- クラクラ型の本物のエンジン、Minecraft での表示

## Boundary Commitments

### This Spec Owns
- にゃんこ型の戦闘規則(移動・攻撃先の選択・同時解決・撃破・基地への攻撃・勝敗・終わり方)とその計算
- 行動の有効/無効の判定(召喚クールタイムを含む)と、乱数(シード)の使い方
- ルールの値(ユニット性能・費用・上限・間隔・シナリオ)の唯一の出どころと、その公開(カタログ)
- 本物のエンジンの段階実行の試合 `Match` と対戦関数 `run_match`(モックと同じ形)
- サマリーの追加指標の定義と計算、状態ログの内容
- スクリプト型ボットの窓口、既定のボット、ルール型ボット(JSONの実行)、日本語ルール文の変換とそのコマンド
- 契約への省略可能な追加(`spawn_cooldown`、`spawn_cooldowns`、サマリーの追加指標)の形と検証
- play-console・live-arena の登録表におけるエンジン名の選択(統合タスクとして)

### Out of Boundary
- 契約の既存の形・スキーマの版・行動の語彙の変更
- モック(`battlecats_mock`)と v0.1 取り込み物の変更
- ボットのコードの読み込み元・隔離・タイムアウト(runner)、HTTP エージェントの通信(契約の `http_client`・agent-loop)
- play-console・live-arena の進行・表示の仕組みそのもの(エンジンの選択と、新しい理由・ルール文の文言の追従だけを行う)
- 試合ログの保存先・保存形式(利用者が `MatchResult.replay()` と契約の `write_jsonl` で行う)

### Allowed Dependencies
- `arena_interface`(`SCHEMA_VERSION`、`validate`、`replay.build_replay`)— エンジンとボットの両方から
- Python 標準ライブラリのみ(`random`、`dataclasses`、`typing`、`argparse`、`json`)
- `battlecats_bots` → `battlecats_engine` は使わない(ボットは観測とカタログの辞書だけを見る)。`battlecats_engine` → `battlecats_bots` も使わない
- テストはモック(`battlecats_mock`)と `agent_mock` を比較・相手のために import してよい。製品コードはモックを import しない
- play-console・live-arena は `battlecats_engine` と `battlecats_bots` の公開名だけを import する

### Revalidation Triggers
- 公開窓口(`Match` のメソッド・`run_match` のフック・`MatchResult`・`Scenario` の項目・`catalog` の項目名)の変更 → play-console・live-arena・runner
- サマリーの追加指標・イベントの追加項目・状態ログの項目の変更 → ai-agent-improvement-loop・live-arena の表示・契約の検証
- 契約の理由の語彙・観測の追加項目の変更 → play-console の文言、HTTP エージェント
- ルールの値(バランス)の変更 → バランステスト、既定のボット、play-console のヘルプ文
- ルール文の語彙の変更 → ルール文で書かれた既存のボット

## Architecture

### Existing Architecture Analysis
- 依存の向きは「契約 → モック → 本実装 → integration」。play-console・live-arena はエンジンの公開窓口と契約の形式だけを使う。
- モックの `Match` が試合ループの規則(判断点・適用順・フック・打ち切り・終了処理)の基準。本物はこの規則をそのまま再実装し、テストでモックと比較する。
- 契約の追加は「省略可能・あるときだけ検証・版は不変」が前例(`cause`・`operator_notes`)。

### Architecture Pattern & Boundary Map

```mermaid
graph TB
    Contract[arena interface]
    subgraph Engine[battlecats engine]
        Rules[rules]
        Combat[combat]
        Metrics[metrics]
        Arena[arena]
        MatchMod[match]
    end
    subgraph Bots[battlecats bots]
        ScriptBot[script bot]
        Feasible[feasibility]
        RuleBot[rule bot]
        RuleJa[rule ja]
        Presets[presets]
    end
    ConvertCli[rules to json cli]
    PlayConsole[play console]
    LiveArena[live arena]
    Rules --> Combat
    Rules --> Arena
    Combat --> Arena
    Metrics --> Arena
    Arena --> MatchMod
    Contract --> Arena
    Contract --> MatchMod
    Contract --> RuleBot
    Feasible --> RuleBot
    Feasible --> Presets
    RuleJa --> RuleBot
    RuleBot --> Presets
    ScriptBot --> Presets
    RuleJa --> ConvertCli
    MatchMod --> PlayConsole
    MatchMod --> LiveArena
    Presets --> PlayConsole
    Presets --> LiveArena
```

**Architecture Integration**:
- Selected pattern: 純粋な計算の層(rules → combat / metrics → arena → match)と、観測だけを見るボットの層を分ける。エンジンとボットは辞書(観測・カタログ・行動)だけでつながる。
- Dependency direction(エンジン内): `rules` → `combat`・`metrics` → `arena` → `match` → `__init__`。左から右へだけ import する。ボット内: `script_bot`・`feasibility`・`rule_ja` → `rule_bot` → `presets` → `__init__`。
- Existing patterns preserved: モックと同じ公開名と使い方、契約の省略可能な追加の流儀、日本語のエラー、`tests/<ノード>/` の独立したテスト。
- Steering compliance: 標準ライブラリのみ、戦闘計算は Python 側だけ、ノード間は契約の形式だけ。

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| Runtime | Python 3.10+(開発は 3.14) | エンジン・ボット・コマンド | 新しい依存なし |
| Randomness | `random.Random(seed)` | 戦闘の揺らぎ・召喚位置 | 試合ごとに1本。同じ Python で再現可能 |
| Data | JSON / JSONL(契約) | 観測・行動・ルール・リプレイ | 書き出しは契約の `write_jsonl` |
| CLI | `argparse` | ルール文の変換コマンド | 日本語のメッセージ |
| Test | `unittest` | `tests/game-battlecats/` | ルートで `python -m unittest discover -s tests/game-battlecats -p "<file>"` |

## File Structure Plan

### Directory Structure
```
game-battlecats/
├── README.md                       # (更新) 本物のエンジンとボットの使い方、選択方法
├── rules_to_json.py                # ルール文 → JSON のコマンド(薄い入口。sys.path を整えて battlecats_bots.cli を呼ぶ)
├── battlecats_engine/
│   ├── __init__.py                 # 公開名: Match, MatchResult, Scenario, SCENARIOS, run_match, catalog, Arena
│   ├── rules.py                    # ルールの値の唯一の出どころ(UnitSpec 表・定数・シナリオ)と catalog()
│   ├── combat.py                   # 1tick の戦闘(攻撃先の選択・同時解決・撃破・移動)。状態を受け取りイベントの素を返す
│   ├── metrics.py                  # サマリーの追加指標の集計(MetricsRecorder)
│   ├── arena.py                    # 試合の状態(資金・収入・基地・ユニット・乱数)、観測、行動の判定、tick、状態ログ、サマリー
│   └── match.py                    # Match・MatchResult・run_match(モックと同じ試合ループ規則)
└── battlecats_bots/
    ├── __init__.py                 # 公開名: ScriptBot, RuleBot, RuleBotError, parse_rules_ja, render_rules_ja, RuleTextError, PRESETS, make_preset, can_execute
    ├── script_bot.py               # スクリプト型ボットの窓口(関数 → ボット)
    ├── feasibility.py              # 観測とカタログから行動が実行可能かを返す(can_execute)
    ├── rule_ja.py                  # 日本語ルール文の語彙表・変換(parse)・逆変換(render)・エラー
    ├── rule_bot.py                 # 契約のルールJSONを実行するボット
    ├── presets.py                  # 既定のボット(スクリプト型4種+ルール型1種)の登録表
    ├── cli.py                      # 変換コマンドの本体(引数・終了コード・日本語の表示)
    └── samples/
        └── rule_sample_ja.txt      # 既定のルール型ボットのルール文(日本語)

tests/game-battlecats/
├── README.md                       # テストの置き場・実行方法・各ファイルの対象
├── helpers.py                      # sys.path の設定、drive()、指紋、記録用ボット
├── test_rules.py                   # ルールの値とカタログ
├── test_combat.py                  # 戦闘の規則(移動・射程・同時解決・撃破・基地・揺らぎ)
├── test_actions.py                 # 行動の判定(召喚・クールタイム・上限・収入・形式の誤り)
├── test_observation_state.py       # 観測・状態ログ
├── test_metrics.py                 # サマリーの指標・終わり方
├── test_match.py                   # Match・run_match・フック・打ち切り・由来・リプレイ
├── test_parity.py                  # モックとの窓口・フック呼び順の一致
├── test_determinism.py             # 同じシード→同一、シード違い→差、性能
├── test_script_bot.py              # スクリプト型ボットの窓口・実行可否の判定
├── test_rule_bot.py                # ルール型ボット(JSON)
├── test_rule_ja.py                 # 日本語ルール文の変換・拒否・往復
├── test_cli.py                     # 変換コマンド
├── test_presets.py                 # 既定のボット(無効な行動を出さない)
└── test_balance.py                 # バランス(総当たり・同じ構成・待機・ルール対スクリプト)

tests/arena-interface/test_battlecats_extensions.py   # 契約の追加(理由・spawn_cooldowns・サマリー指標)
tests/play-console/test_engine_select.py             # play-console のエンジン選択と文言
tests/live-arena/test_engine_select.py               # live-arena のエンジン選択
```

### Modified Files
- `arena-interface/arena_interface/validate.py` — `INVALID_REASONS` に `spawn_cooldown`、`END_REASONS` を追加。`validate_spawn_cooldowns` と `validate_summary_metrics` を公開し、観測・サマリーの検証から「キーがあるときだけ」呼ぶ。
- `arena-interface/README.md` — 追加項目と「省略可能・後方互換」を追記。
- `play-console/play_console/messages.py` — `REASON_TEXT["spawn_cooldown"]`・`REASON_DETAIL["spawn_cooldown"]`(残りtick)、にゃんこ型のヘルプ文をカタログに攻撃間隔・射程があるときの文に分岐。
- `play-console/README.md` — 新しい理由の説明、`--engine` の説明。
- `play-console/play_console/bootstrap.py` / `live-arena/live_arena/bootstrap.py` — `NODE_DIRS` に `game-battlecats` を追加。
- `play-console/play_console/games.py` — `GameSpec.engine`、`ENGINES`、`get_game(name, engine="mock")`、本物のにゃんこ型の `GameSpec`(方針に既定のボットを追加)。
- `play-console/play_console/cli.py` / `session.py` — `--engine`、`SessionConfig.engine`。
- `live-arena/live_arena/games.py` — `get_live_game(name, engine="mock")`、`list_options()` にゲームごとの `engines` とエンジンごとの方針。
- `live-arena/live_arena/config.py` / `runner.py` — `MatchConfig.engine`(既定 `mock`)の解析と使用。
- `live-arena/live_arena/static/index.html` — 開始フォームにエンジンの選択(ゲームに2つ以上あるときだけ表示)。
- `live-arena/README.md` / `game-battlecats/README.md` — 選択方法の追記。

## System Flows

### 1tick の処理(`Arena.step`)

```mermaid
graph TB
    Start[tick を1進める] --> Income[収入の加算 INCOME_EVERY ごと]
    Income --> Cool[召喚と攻撃のクールタイムを1減らす]
    Cool --> Plan[攻撃の計画 ID順 攻撃先の選択と乱数でダメージ]
    Plan --> Apply[計画の一括適用 hit と base_hit]
    Apply --> Death[HP0以下のユニットを除去 death]
    Death --> Move[攻撃も停止もしないユニットを移動 追い越し禁止]
    Move --> End[基地HP0以下なら終了判定]
```

- 攻撃の計画は tick の開始時の状態だけを見る(同時解決)。乱数はユニットID昇順に引くので、同じ入力なら同じ列になる。
- 射程内に敵ユニットがいるユニットは、攻撃間隔の待ち中でも止まる(すり抜けない)。敵ユニットがおらず敵の基地が射程内なら、基地を攻撃し、移動しない。
- 移動は「速さ」だけ進むが、最も近い前方の敵ユニットの位置の手前1、および敵の基地の位置を越えない。

### 判断点と試合ループ(`Match` / `run_match`、モックと同じ)

```mermaid
sequenceDiagram
    participant Loop as run_match
    participant M as Match
    participant B as Bot
    Loop->>M: at_decision_point
    Loop->>M: observe 0 and 1
    loop 陣営 0 then 1
        Loop->>B: on_events 前回以降のイベント
        Loop->>M: open_decision
        Loop->>B: decide observation
        alt 例外
            Loop->>M: record_bot_error then wait
        end
        Loop->>B: stop_requested
        Loop->>M: apply action
        Loop->>B: on_action_result
    end
    Loop->>M: advance
    Loop->>M: finish
```

## Requirements Traceability

| Requirement | Summary | Components | Interfaces | Flows |
|-------------|---------|------------|------------|-------|
| 1.1 | モックと同じ公開窓口 | battlecats_engine/__init__, MatchModule | `Match`, `run_match`, `catalog`, `SCENARIOS`, `Scenario`, `MatchResult` | 試合ループ |
| 1.2 | 判断点と適用順 | MatchModule | `Match.at_decision_point`, `apply` | 試合ループ |
| 1.3 | run_match と手回しの一致 | MatchModule | `run_match` | 試合ループ |
| 1.4 | フック | MatchModule | `on_events`, `on_action_result`, `stop_requested` | 試合ループ |
| 1.5 | 打ち切り | MatchModule, Arena | `Match.stop`, `finish` | — |
| 1.6 | 終了処理の冪等 | MatchModule | `Match.finish` | — |
| 1.7 | 由来 | Arena, Combat | `cause` | — |
| 2.1, 2.2, 2.3 | 移動・ユニット攻撃・基地攻撃 | Combat | `resolve_tick` | 1tick |
| 2.4 | 同時解決 | Combat | `resolve_tick` | 1tick |
| 2.5 | 撃破 | Combat, Arena | `death` イベント | 1tick |
| 2.6, 2.7, 2.8, 2.9 | 勝敗・引き分け・終わり方 | Arena, Metrics | `Arena.finished`, `Arena.summary`, `end_reason` | — |
| 3.1 | シード由来の乱数 | Arena, Combat, Rules | `Arena.rng`, `DAMAGE_SPREAD`, `SPAWN_JITTER` | 1tick |
| 3.2, 3.3, 3.4 | 決定性・シード差 | Arena, Combat, MatchModule | — | — |
| 4.1, 4.2 | 召喚とクールタイム | Arena, Rules | `Arena.act`, `spawn_cooldown` | — |
| 4.3, 4.4, 4.5 | 無効な行動・形式の誤り・ボットのエラー | Arena, MatchModule | `Arena.act`, `record_bot_error` | 試合ループ |
| 4.6 | 収入 | Arena, Rules | `INCOME_EVERY`, `MONEY_CAP` | 1tick |
| 4.7 | 行動の結果 | MatchModule | `ActionResult` | — |
| 5.1, 5.2, 5.5 | 観測 | Arena | `Arena.observe` | — |
| 5.3, 5.4 | 状態ログ | Arena, MatchModule | `Arena.snapshot` | — |
| 6.1, 6.2 | イベント | Arena, Combat | イベントの形 | — |
| 6.3, 6.4, 6.5 | サマリー | Metrics, Arena | `MetricsRecorder`, `Arena.summary` | — |
| 6.6 | リプレイ | MatchModule | `MatchResult.replay` | — |
| 7.1, 7.2, 7.3 | カタログ | Rules | `catalog` | — |
| 8.1, 8.2, 8.3 | スクリプト型ボット | ScriptBot | `ScriptBot` | — |
| 9.1, 9.2, 9.3, 9.5 | ルール型ボット | RuleBot | `RuleBot` | — |
| 9.4 | 実行できないルールを飛ばす | RuleBot, Feasibility | `can_execute` | — |
| 10.1, 10.2, 10.3, 10.4, 10.5, 10.6 | ルール文の変換 | RuleJa | `parse_rules_ja`, `render_rules_ja` | — |
| 10.7 | 変換コマンド | ConvertCli | `rules_to_json.py` | — |
| 11.1, 11.2 | 既定のボット | Presets, Feasibility | `PRESETS`, `make_preset` | — |
| 11.3, 11.4, 11.5, 11.6, 11.7 | バランス | Rules, Presets | バランステスト | — |
| 11.8 | 1試合1秒以内 | Combat, Arena | 性能テスト | — |
| 12.1, 12.2, 12.3, 12.4 | 契約の追加 | ContractExtensions | `validate_spawn_cooldowns`, `validate_summary_metrics` | — |
| 13.1, 13.3, 13.4, 13.5, 13.6 | play-console の選択と文言 | PlayConsoleEngineSelect | `get_game(name, engine)`, `--engine` | — |
| 13.2, 13.3, 13.4, 13.5 | live-arena の選択 | LiveArenaEngineSelect | `get_live_game(name, engine)`, `MatchConfig.engine` | — |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies | Contracts |
|-----------|--------------|--------|--------------|------------------|-----------|
| Rules | Engine | ルールの値の唯一の出どころとカタログ | 3.1, 4.1, 4.6, 7.1, 7.2, 7.3, 11.3〜11.7 | なし | Service |
| Combat | Engine | 1tick の戦闘の計算 | 2.1〜2.5, 3.1, 6.2, 11.8 | Rules (P0) | Service |
| Metrics | Engine | サマリーの追加指標 | 6.4, 6.5, 2.9 | Rules (P1) | State |
| Arena | Engine | 試合の状態・観測・行動の判定・状態ログ・サマリー | 1.7, 2.5〜2.9, 3.1〜3.4, 4.1〜4.6, 5.1〜5.5, 6.1〜6.5 | Rules, Combat, Metrics (P0), arena_interface (P0) | Service, State |
| MatchModule | Engine | モックと同じ試合ループ・結果・リプレイ | 1.1〜1.6, 4.5, 4.7, 5.3, 6.6 | Arena (P0), arena_interface.replay (P0) | Service |
| ScriptBot | Bots | 関数 → ボット | 8.1〜8.3 | なし | Service |
| Feasibility | Bots | 行動が実行可能か | 9.4, 11.2 | なし(観測・カタログの辞書) | Service |
| RuleJa | Bots | 日本語ルール文 ⇔ JSON | 10.1〜10.6 | arena_interface.validate (P1) | Service |
| RuleBot | Bots | ルールJSONの実行 | 9.1〜9.5 | Feasibility (P0), RuleJa (P1), arena_interface.validate (P0) | Service |
| Presets | Bots | 既定のボット | 11.1, 11.2 | ScriptBot, RuleBot, Feasibility (P0) | Service |
| ConvertCli | Bots | 変換コマンド | 10.7 | RuleJa (P0) | Batch |
| ContractExtensions | arena-interface | 追加項目の形と検証 | 12.1〜12.4 | なし | Service |
| PlayConsoleEngineSelect | play-console(統合) | エンジンの選択・新しい文言 | 13.1, 13.3〜13.6 | battlecats_engine, battlecats_bots (P0) | Service |
| LiveArenaEngineSelect | live-arena(統合) | エンジンの選択 | 13.2〜13.5 | PlayConsoleEngineSelect (P0) | Service |

### Engine

#### Rules

| Field | Detail |
|-------|--------|
| Intent | ルールの値を1か所に持ち、カタログとして公開する |
| Requirements | 3.1, 4.1, 4.6, 7.1, 7.2, 7.3 |

**Responsibilities & Constraints**
- ユニット性能・経済・レーン・乱数の幅・シナリオを定数として持つ。行動の判定・戦闘・カタログはすべてここを参照する(値の重複定義をしない)。
- バランスの調整はこのファイルの値の変更だけで行う。下表は初期値で、バランステストを通すために変えてよい。

**初期値**

| 種類 | cost | hp | attack | range | attack_interval | speed | spawn_cooldown | 役割 |
|------|------|----|--------|-------|-----------------|-------|----------------|------|
| swordsman | 50 | 100 | 15 | 1 | 2 | 2 | 10 | 速く安い。弓兵に詰め寄る |
| shield | 100 | 300 | 8 | 1 | 3 | 1 | 20 | 壁。剣士を止める |
| archer | 150 | 70 | 18 | 7 | 3 | 1 | 25 | 射程で盾兵を削る |

- 経済: 開始資金 150、開始収入 10、収入の間隔 5 tick、資金の上限 1000(収入による増加の上限)、収入アップ 費用 200・増分 5・上限 30、ユニット数の上限 30(陣営ごと)。
- レーン: 長さ 100。先手の基地は位置 0、後手の基地は位置 100。召喚位置は先手 3 + ずれ、後手 97 − ずれ(ずれ 0〜`SPAWN_JITTER`=2)。
- 乱数: `DAMAGE_SPREAD` = 0.2(ダメージ = attack + 一様整数[−⌊attack×0.2⌋, +⌊attack×0.2⌋]、最小1)。
- シナリオ(名前はモックと同じ): `basic`(seed 1, max_ticks 600, interval 5, state_interval 10, start_money 150, base_hp 1000)、`short`(seed 2, max_ticks 20)、`decisive`(seed 3, max_ticks 600, base_hp 300)。

**Contracts**: Service [x]

##### Service Interface
```python
@dataclass(frozen=True)
class UnitSpec:
    cost: int; hp: int; attack: int; range: int
    attack_interval: int; speed: int; spawn_cooldown: int

UNITS: dict[str, UnitSpec]          # キーは契約の UNITS["battlecats"] と同じ3種
LANE_LENGTH: int; UNIT_LIMIT: int; INCOME_EVERY: int; MONEY_CAP: int
START_INCOME: int; UPGRADE_INCOME_COST: int; UPGRADE_INCOME_STEP: int; INCOME_CAP: int
DAMAGE_SPREAD: float; SPAWN_JITTER: int

@dataclass
class Scenario:                      # モックと同じ項目名(dataclasses.replace で複製できる)
    name: str; seed: int = 1; max_ticks: int = 600; interval: int = 5
    state_interval: int = 10; start_money: int = 150; base_hp: int = 1000

SCENARIOS: dict[str, Scenario]       # "basic", "short", "decisive"

def catalog(scenario: str | Scenario = "basic") -> dict: ...
```
- `catalog` の項目: `game`("battlecats")、`money_cap`、`income_every`、`max_ticks`、`interval`、`state_interval`、`units`(種類ごとに `cost`・`hp`・`speed`・`base_damage`(= attack)・`attack`・`range`・`attack_interval`・`spawn_cooldown`)、`unit_limit`、`upgrade_income`(`cost`・`step`・`cap`)、`lane_length`、`start_income`。モックの `base_attack_every` は本物のルールに一律の値が無いため出さない(7.3)。
- Postconditions: 返す辞書は毎回新しいもの(呼び出し側が変更しても定数に影響しない)。名前の無いシナリオは `KeyError` ではなく選べる名前つきの `ValueError`。

#### Combat

| Field | Detail |
|-------|--------|
| Intent | 1tick の攻撃・撃破・移動を、状態と乱数から計算する |
| Requirements | 2.1〜2.5, 3.1, 6.2, 11.8 |

**Responsibilities & Constraints**
- 入力はユニットの並び(可変)・基地HP(可変)・乱数。資金・行動・ログの書式は知らない。
- 同時解決: 計画(攻撃先とダメージ)を全ユニット分作ってから適用する。乱数はユニットID昇順で、攻撃を行うユニットだけが1回引く。
- 攻撃先: 射程(|位置差| ≤ range)内の敵ユニットのうち最も近いもの、同距離ならIDの小さいもの。敵ユニットが射程内に無く、敵の基地との距離が range 以下なら基地。
- 攻撃間隔: 攻撃したら `attack_interval` を待ち値に入れる。待ち値は tick の初めに1減る(0で攻撃可能)。
- 実ダメージ: 適用時点の残りHP(0未満にはしない)を上限とする。0 になったユニットへの後続の攻撃は実ダメージ 0(イベントは出す)。撃破者は残りHPを0以下にした攻撃のユニット。
- 撃破: 適用後、HP 0 以下のユニットをID昇順に除去する。
- 移動: そのtickに攻撃せず、射程内に敵ユニットも敵の基地も無いユニットだけが、速さだけ進む。前方の最も近い敵ユニットの手前1(先手は位置 −1、後手は +1)と敵の基地の位置で止める。味方同士は重なってよい。

**Contracts**: Service [x]

##### Service Interface
```python
@dataclass
class UnitState:
    id: int; owner: int; type: str; position: int; hp: int
    attack_wait: int = 0
    origin: int | None = None        # 生成元の行動番号(外へは出さない)

@dataclass(frozen=True)
class CombatRecord:                  # Arena がイベントと指標に変換する素
    kind: Literal["hit", "base_hit", "death"]
    attacker: UnitState | None       # hit/base_hit の攻撃者、death の撃破者
    target: UnitState | None         # hit/death の対象ユニット
    target_player: int
    damage: int                      # 実ダメージ(death は 0)
    base_hp_after: int | None        # base_hit のみ

def resolve_tick(units: list[UnitState], base_hp: list[int], rng: random.Random) -> list[CombatRecord]: ...
```
- Preconditions: `units` はID昇順。`base_hp` は2要素。
- Postconditions: 撃破されたユニットは `units` から除かれている。`base_hp` は0未満にならない。記録の順は「hit/base_hit(計画順=攻撃者のID順)→ death(ID順)」。
- Invariants: 同じ入力と同じ乱数の状態なら同じ出力と同じ乱数の消費。

#### Metrics

| Field | Detail |
|-------|--------|
| Intent | サマリーの追加指標を試合中に集計する |
| Requirements | 2.9, 6.4, 6.5 |

**Contracts**: State [x]

##### State Management
```python
class MetricsRecorder:
    def on_income(self, player: int, amount: int) -> None: ...          # 実際に増えた額
    def on_spawn(self, player: int, unit: str, cost: int) -> None: ...
    def on_upgrade(self, player: int, cost: int) -> None: ...
    def on_hit(self, player: int, unit: str, target: str | None, damage: int) -> None: ...  # target None は基地
    def on_death(self, owner: int, unit: str, killer_player: int, killer_unit: str) -> None: ...
    def on_invalid(self, player: int, reason: str) -> None: ...
    def extras(self, end_reason: str) -> dict: ...
```
- `extras` の項目(すべて陣営 0・1 の2要素の並び。`end_reason` のみ文字列):
  - `base_damage_dealt` / `unit_damage_dealt`: 実ダメージの合計(int)
  - `money_earned`(収入で実際に増えた額、開始資金を含まない)/ `money_spent`(召喚と収入アップの費用)(int)
  - `resource_efficiency`: (基地+ユニットへの与ダメージ)/ 使った資金。使った資金 0 なら 0.0。小数第4位で丸める(float)
  - `units_spawned` / `units_lost` / `kills`(int)
  - `invalid_reasons`: 理由 → 件数の辞書(件数0の理由は含めない)
  - `unit_stats`: 3種すべてのキーを持つ辞書。各値は `spawned`・`lost`・`kills`・`damage_dealt`・`damage_taken`(int)
  - `end_reason`: `"base_destroyed"` / `"max_ticks"` / `"stopped"`(投了)/ `"aborted"`(外部からの打ち切り)
- 契約の必須の `damage_dealt` は `base_damage_dealt + unit_damage_dealt`(陣営ごと)とする(モックは基地のみだった。意味の違いは README に記す)。

#### Arena

| Field | Detail |
|-------|--------|
| Intent | 試合の状態を持ち、観測・行動の判定・tick の進行・状態ログ・サマリーを提供する |
| Requirements | 1.7, 2.5〜2.9, 3.1〜3.4, 4.1〜4.6, 5.1〜5.5, 6.1〜6.5 |

**Responsibilities & Constraints**
- 乱数は `random.Random(scenario.seed)` を1本だけ持ち、召喚位置のずれ(`act`)と戦闘(`resolve_tick`)だけが使う。時刻・環境・ボットの応答時間は参照しない。
- 行動の判定順: 契約の形式(`validate_action`)→ 召喚: 資金 → ユニット数の上限 → クールタイム / 収入アップ: 資金 → 収入の上限。形式の誤りの理由はモックと同じ規則(`unknown_action`・`unknown_unit`・`bad_params`)。
- 召喚クールタイムは陣営×種類ごと。召喚が有効になった時点で `spawn_cooldown` を入れ、tick の初めに1減る。
- 終わり方: 基地HPが0以下 → `base_destroyed`(両方なら引き分け)/ 最大tick → `max_ticks`(基地HPの多い方の勝ち、同じなら引き分け)/ 打ち切り → `stopped` か `aborted`(勝者は打ち切り時点の基地HPで決める。モックと同じ)。

**Contracts**: Service [x] / State [x]

##### Service Interface
```python
class Arena:
    def __init__(self, scenario: Scenario, provenance: bool = False) -> None: ...
    tick: int; money: list[int]; income: list[int]; base_hp: list[int]
    units: list[UnitState]; events: list[dict]; states: list[dict]; actions: list[dict]
    rng: random.Random
    def observe(self, player: int) -> dict: ...
    def act(self, player: int, action: object) -> None: ...       # actions と events に記録
    def log(self, kind: str, cause: dict | None = None, **fields) -> None: ...
    def step(self) -> None: ...                                    # 1tick(上のフロー)
    def snapshot(self) -> None: ...
    def finished(self) -> bool: ...
    def summary(self, end_reason: str) -> dict: ...
```
- 観測(契約の観測の検証に適合): `game`, `tick`, `player`, `money`, `income`, `my_base_hp`, `enemy_base_hp`, `my_units` / `enemy_units`(`id`・`type`・`position`・`hp`、ID昇順)、`available_actions`(`["spawn", "upgrade_income", "wait"]`)、`spawn_cooldowns`(自陣の種類 → 残りtick、3種すべて)。
- 状態ログの1件: `tick`, `money`[2], `base_hp`[2], `income`[2], `units`(`id`・`owner`・`type`・`position`・`hp`、ID昇順)。開始時(tick 0)、`state_interval` の倍数の tick、終了時(最後の記録の tick が現在と違うとき)。
- イベント(契約の必須項目+追加項目):

| event | 必須(契約) | 追加 | cause(由来オン時) |
|-------|-------------|------|------------------|
| spawn | player, unit, id | position | 召喚の行動番号, unit_id=新ユニット |
| upgrade_income | player, income | — | 行動番号 |
| hit | player, target_player, unit, target, damage | id, target_id | 攻撃者の origin, unit_id=攻撃者 |
| base_hit | player, target_player, damage, hp | id | 攻撃者の origin, unit_id=攻撃者 |
| death | player(倒された側), unit | id, killer_id | 撃破者の origin, unit_id=撃破者 |
| invalid_action | player, reason | remaining(クールタイム時) | 行動番号 |
| bot_error | player, error | — | これから追加される行動番号 |
| match_end | winner, ticks | base_hp, end_reason, stopped_by / aborted | action_seq なし |

- `summary(end_reason)`: 契約の必須項目(`schema_version`, `game`, `winner`, `ticks`, `seed`, `base_hp`, `money`, `action_count`, `invalid_actions`, `invalid_action_rate`(小数第4位), `damage_dealt`)+ `MetricsRecorder.extras(end_reason)`。

#### MatchModule

| Field | Detail |
|-------|--------|
| Intent | モックと同じ試合ループ規則の段階実行・対戦関数・結果 |
| Requirements | 1.1〜1.6, 4.5, 4.7, 5.3, 6.6 |

**Responsibilities & Constraints**
- メソッド・プロパティ・戻り値の形・例外はモックの `Match` と同じ。違いは内部の `Arena` と、`finish` が終わり方をサマリーに渡すことだけ。
- `run_match` のフック(`on_events`・`on_action_result`・`stop_requested`)の呼び順とカーソルの扱いはモックと同じ。

**Contracts**: Service [x]

##### Service Interface
```python
class Match:
    def __init__(self, scenario: str | Scenario, provenance: bool = False) -> None: ...
    tick: int                                   # property
    events: list[dict]                          # property(内部の列そのもの)
    def finished(self) -> bool: ...
    def at_decision_point(self) -> bool: ...
    def observe(self, player: int) -> dict: ...
    def open_decision(self, player: int) -> None: ...
    def record_bot_error(self, player: int, error: BaseException) -> None: ...
    def apply(self, player: int, action: object) -> "ActionResult": ...   # 判断点外・同じ陣営の2回目は RuntimeError
    def advance(self) -> list[dict]: ...        # この tick のイベント。終了後は []
    def stop(self, player: int | None) -> None: ...
    def finish(self) -> "MatchResult": ...      # 冪等

class ActionResult(TypedDict):
    tick: int; player: int; action: object; valid: bool; reason: str
    money_before: int; money_after: int; events: list[dict]; action_seq: int

@dataclass
class MatchResult:
    scenario: Scenario; events: list; states: list; summary: dict
    actions: list = field(default_factory=list); stopped_by: int | None = None
    def replay(self) -> list[dict]: ...         # build_replay("battlecats", seed, ...)。契約の検証つき

def run_match(bots: Sequence[Bot], scenario: str | Scenario = "basic") -> MatchResult: ...
```

### Bots

#### ScriptBot / Feasibility

| Field | Detail |
|-------|--------|
| Intent | 関数をボットにする。行動が実行可能かを観測とカタログから判定する |
| Requirements | 8.1〜8.3, 9.4, 11.2 |

**Contracts**: Service [x]

```python
class Bot(Protocol):
    def decide(self, observation: dict) -> dict: ...
    # 任意: on_events(events), on_action_result(result), stop_requested() -> bool

class ScriptBot:
    def __init__(self, decide: Callable[[dict], dict], name: str = "script") -> None: ...
    name: str
    def decide(self, observation: dict) -> dict: ...   # 関数の戻り値をそのまま返す(検証・例外の変換はしない)

def can_execute(action: dict, observation: dict, catalog: dict) -> bool: ...
```
- `ScriptBot` はコードの読み込み・隔離・時間制限を行わない(runner の責務)。例外はそのまま伝え、エンジンがボットのエラーとして記録する(4.5)。
- `can_execute`: `wait` は常に真。`spawn` は 資金 ≥ 費用、自陣のユニット数 < 上限、`spawn_cooldowns` の残り(無ければ0)= 0。`upgrade_income` は 資金 ≥ 費用 かつ 収入 < 上限。形式の誤りは偽。カタログの値が無いときは真(判定できないものは止めない)。

#### RuleJa

| Field | Detail |
|-------|--------|
| Intent | 日本語ルール文と契約のルールJSONの相互変換 |
| Requirements | 10.1〜10.6 |

**Responsibilities & Constraints**
- 1行 = 1ルール。形: `<条件>なら<行動>`。空行と `#` で始まる行は無視。前後の空白は無視。
- 条件: `常に`、または `<変数>が<数><比較語>` を `かつ` でつないだもの。数の後ろの単位 `体`・`円` は省略可能。数字は半角・全角の0以上の整数。
- 語彙表(唯一の出どころ。拒否のメッセージの「使える語」もここから作る):

| 種類 | 日本語 | 契約の値 |
|------|--------|----------|
| 変数 | 資金 | money |
| 変数 | 収入 | income |
| 変数 | tick / 経過tick | tick |
| 変数 | 自分の基地HP | my_base_hp |
| 変数 | 敵の基地HP | enemy_base_hp |
| 変数 | 自分のユニット数 / 味方の数 | my_unit_count |
| 変数 | 敵の数 / 敵ユニット数 | enemy_count |
| 比較 | 以上 / より多い / 以下 / 未満 / と同じ / と違う | >= / > / <= / < / == / != |
| 行動 | 剣士を召喚 / 盾兵を召喚 / 弓兵を召喚 | spawn(swordsman / shield / archer) |
| 行動 | 収入アップ / 資金強化 | upgrade_income |
| 行動 | 待機 | wait |

- 出力: `{"schema_version": SCHEMA_VERSION, "game": "battlecats", "rules": [{"when": "always" | {"all": [{"var", "op", "value"}]}, "do": <行動>}]}`。出力は必ず契約の `validate_rule_bot` を通す。
- 拒否: 行ごとの問題をすべて集め、1つも JSON を出さない。各問題は行番号・その行・問題の語・使える語の一覧(種類に応じて変数/比較/行動)を持つ。
- 逆変換 `render_rules_ja` は各語彙の最初の表記(正準形)で書く。`parse(render(doc)) == doc`(10.6)。

**Contracts**: Service [x]

```python
@dataclass(frozen=True)
class RuleTextIssue:
    line_no: int; line: str; term: str; kind: Literal["variable", "operator", "action", "number", "syntax"]
    allowed: tuple[str, ...]
    def message(self) -> str: ...               # 日本語1行

class RuleTextError(ValueError):
    issues: list[RuleTextIssue]                 # str() は全問題の日本語メッセージ

def parse_rules_ja(text: str) -> dict: ...      # 失敗時 RuleTextError
def render_rules_ja(doc: dict) -> str: ...      # 契約に適合しない doc は ValueError
```

#### RuleBot

| Field | Detail |
|-------|--------|
| Intent | 契約のルールJSONを上から評価して行動を返す |
| Requirements | 9.1〜9.5 |

**Contracts**: Service [x]

```python
class RuleBotError(ValueError): ...            # 日本語の理由+契約の検証の詳細

class RuleBot:
    def __init__(self, doc: dict, catalog: dict | None = None, name: str = "rule") -> None: ...
    @classmethod
    def from_text(cls, text: str, catalog: dict | None = None, name: str = "rule") -> "RuleBot": ...
    def decide(self, observation: dict) -> dict: ...
```
- 構築時に `validate_rule_bot` で検証し、不適合なら `RuleBotError`(`game` が battlecats 以外も不適合)。`from_text` の `RuleTextError` はそのまま伝える。
- 変数の対応: `money`, `income`, `tick`, `my_base_hp`, `enemy_base_hp` は観測の同名の値、`my_unit_count` = `len(my_units)`、`enemy_count` = `len(enemy_units)`。
- `catalog` があるとき、条件を満たしても `can_execute` が偽のルールは飛ばす(9.4)。どれも選ばれなければ `{"action": "wait"}`。返す行動は毎回新しい辞書。状態を持たない(9.5)。

#### Presets

| Field | Detail |
|-------|--------|
| Intent | 既定のボットの登録表 |
| Requirements | 11.1, 11.2 |

**Contracts**: Service [x]

```python
PRESETS: dict[str, Callable[[dict], Bot]]       # 名前 -> (catalog) -> ボット
def make_preset(name: str, catalog: dict) -> Bot: ...   # 無い名前は選べる名前つきの ValueError
```
- スクリプト型(すべて `can_execute` で実行できない行動を出さない):
  - `rush`: 剣士を出せるときは常に剣士。
  - `tank`: 前線用の盾兵1体につき弓兵1体の比を保つ(盾兵が少なければ盾兵、そうでなければ弓兵)。
  - `eco`: 収入が上限になるまで収入アップを優先し、その後は盾兵と弓兵を交互に出す。敵が自陣の近く(レーンの1/4以内)に来たら剣士で守る。
  - `counter`: 敵の構成に合わせる(盾兵が多ければ弓兵、弓兵が多ければ剣士、剣士が多ければ盾兵、敵がいなければ収入アップ→剣士)。
- ルール型: `rule_sample`: `samples/rule_sample_ja.txt` を `RuleBot.from_text(..., catalog)` で読む。
- 各戦略の具体的な閾値は実装で決め、バランステストで確かめる。

#### ConvertCli

| Field | Detail |
|-------|--------|
| Intent | ルール文のファイルを JSON ファイルに変換する |
| Requirements | 10.7 |

**Contracts**: Batch [x]

##### Batch / Job Contract
- Trigger: `python game-battlecats/rules_to_json.py <入力.txt> [-o <出力.json>]`(`-o` が無ければ標準出力)。
- Input / validation: UTF-8(BOM可)のテキスト。`parse_rules_ja` で変換。
- Output: 成功時は整形した JSON(UTF-8、`ensure_ascii=False`)、終了コード 0。拒否時は日本語の問題一覧を標準エラーに出し、出力ファイルを作らず、終了コード 1。読めないファイルは終了コード 2。
- Idempotency: 同じ入力から同じ出力。

### arena-interface(契約の追加)

#### ContractExtensions

| Field | Detail |
|-------|--------|
| Intent | 本物のエンジンの追加項目を、省略可能・後方互換で契約に載せる |
| Requirements | 12.1〜12.4 |

**Contracts**: Service [x]

```python
INVALID_REASONS: tuple[str, ...]        # 末尾に "spawn_cooldown" を追加
END_REASONS = ("base_destroyed", "max_ticks", "stopped", "aborted")
SUMMARY_PAIR_INTS = ("base_damage_dealt", "unit_damage_dealt", "money_earned", "money_spent",
                     "units_spawned", "units_lost", "kills")
UNIT_STAT_KEYS = ("spawned", "lost", "kills", "damage_dealt", "damage_taken")

def validate_spawn_cooldowns(value: object, game: str = "battlecats") -> list[str]: ...
    # 辞書。キーは UNITS[game] の種類、値は 0 以上の int
def validate_summary_metrics(sm: dict, game: str = "battlecats") -> list[str]: ...
    # あるキーだけ検証: SUMMARY_PAIR_INTS は [int>=0, int>=0]、resource_efficiency は [num>=0, num>=0]、
    # invalid_reasons は2要素の辞書(キーは INVALID_REASONS、値は int>=0)、
    # unit_stats は2要素の辞書(キーは UNITS[game]、値は UNIT_STAT_KEYS の int>=0)、end_reason は END_REASONS
```
- `validate_observation` は `spawn_cooldowns` があるときだけ、`validate_summary` は常に `validate_summary_metrics` を呼ぶ(キーが無ければ空)。`SCHEMA_VERSION` は `0.1` のまま。既存のサンプル・テストの結果は変わらない。

### 統合(play-console・live-arena)

#### PlayConsoleEngineSelect

| Field | Detail |
|-------|--------|
| Intent | play-console でエンジンを選び、新しい理由と本物のルールを日本語で説明する |
| Requirements | 13.1, 13.3, 13.4, 13.5, 13.6 |

**Contracts**: Service [x]

```python
ENGINES: dict[str, tuple[str, ...]]     # {"battlecats": ("mock", "real"), "clash": ("mock",)}

@dataclass(frozen=True)
class GameSpec:                          # 既存の項目+
    engine: str = "mock"

def get_game(name: str, engine: str = "mock") -> GameSpec: ...
    # 無いエンジン: ValueError「エンジン「real」は クラクラ型 にはありません。選べる値: mock」
```
- `GAMES`(モックの登録表)はそのまま残す。本物のにゃんこ型の `GameSpec` は `battlecats_engine` の `run_match`・`SCENARIOS`・`catalog` と、モックと同じ方針(`threshold`・`random`・`spawn`・`wait`)+ `PRESETS` の名前(方針の関数は `make_preset(name, catalog(scenario)).decide`)。既定の相手は `counter`。
- CLI: `--engine {mock,real}`(既定 mock)→ `SessionConfig.engine` → `get_game(cfg.game, cfg.engine)`。
- 文言: `REASON_TEXT["spawn_cooldown"]` =「召喚の待ち時間(クールタイム)中です」、`REASON_DETAIL["spawn_cooldown"]` =「(あと {remaining} tick)」(観測の `spawn_cooldowns` から取れたときだけ)。にゃんこ型のヘルプ文は、カタログのユニットに `attack_interval` があれば「射程内の敵ユニットを攻撃し、敵がいなければ前進、相手の基地が射程に入れば基地を攻撃(攻撃間隔はユニットごと)」の文にし、無ければ従来の文(モックの結果は不変)。

#### LiveArenaEngineSelect

| Field | Detail |
|-------|--------|
| Intent | live-arena の試合の設定でエンジンを選ぶ |
| Requirements | 13.2, 13.3, 13.4, 13.5 |

**Contracts**: Service [x] / API [x]

```python
def get_live_game(name: str, engine: str = "mock") -> LiveGame: ...   # match_factory はエンジンの Match

@dataclass(frozen=True)
class MatchConfig:                       # 既存の項目+
    engine: str = "mock"
```

##### API Contract
| Method | Endpoint | Request | Response | Errors |
|--------|----------|---------|----------|--------|
| GET | /api/options | — | 既存+ゲームごとの `engines`(並び)と `policies_by_engine`(エンジン → 方針の並び) | — |
| POST | /api/match(開始) | 既存の config + 任意の `engine` | 既存 | 400(無いエンジン。日本語・選べる値つき) |

- 開始画面は、選んだゲームの `engines` が2つ以上のときだけエンジンの選択肢を表示し、エンジンに応じて方針の選択肢を切り替える。

## Data Models

### Domain Model
- 集約: 試合(`Arena`)。資金・収入・基地HP・ユニット・召喚クールタイム・乱数・記録(イベント・状態・行動)・指標をすべて内部に持ち、外からは `Match` を通してだけ変える。
- 値: `UnitSpec`(不変)、`Scenario`(シナリオ)、`CombatRecord`(1tick の戦闘の素)。
- 不変条件: ユニットIDは試合内で一意・単調増加。基地HP ≥ 0。資金 ≥ 0。陣営ごとのユニット数 ≤ `UNIT_LIMIT`。同じ陣営のユニットは敵ユニットを追い越さない。

### Data Contracts & Integration
- 観測・行動・イベント・状態・サマリー・リプレイ・ルールJSONは契約の形式。追加項目は上記の表のとおりで、契約の検証(ContractExtensions)で形を確かめる。
- サマリーの例(抜粋): `{"winner": 0, "ticks": 412, "damage_dealt": [1630, 880], "base_damage_dealt": [1000, 310], "unit_damage_dealt": [630, 570], "money_spent": [2350, 2100], "resource_efficiency": [0.6936, 0.419], "unit_stats": [{"swordsman": {"spawned": 12, "lost": 9, "kills": 4, "damage_dealt": 700, "damage_taken": 1080}, ...}, {...}], "end_reason": "base_destroyed", ...}`

## Error Handling

### Error Strategy
- 試合中のボットの誤り(例外・形式の誤り・実行できない行動)は試合を止めず、待機または無効な行動として記録する(4.3〜4.5)。ボットの例外のメッセージは200文字までに切る(モックと同じ)。
- 試合外の誤り(無いシナリオ・エンジン・プリセット名、ルールJSONの不適合、ルール文の拒否)は、日本語の理由と選べる値つきの `ValueError` 系で即時に失敗させる。
- `Match` の誤用(判断点外の `apply`、同じ陣営の2回目)は `RuntimeError`(モックと同じ)。

### Monitoring
- 記録はイベント・状態・行動・サマリーのみ(ファイル出力は利用者)。由来オン時は全イベントに `cause` を付け、ログから行動→結果をたどれる。

## Testing Strategy
- すべて `tests/game-battlecats/` に置き、リポジトリのルートで `python -m unittest discover -s tests/game-battlecats -p "<file>"` で実行する。`helpers.py` が `arena-interface`・`game-battlecats`・`game-battlecats/mock`・`agent-loop/mock` を `sys.path` に足す。

### Unit Tests
- 戦闘(`test_combat.py`): 射程外で前進・射程内で停止、追い越さない、最も近い敵(同距離はID小)、同時解決で相打ちが起きる(処理順の有利が無い)、撃破者と実ダメージ(残りHPを超えない)、基地攻撃と HP の下限 0、ダメージが ±2割の範囲(2.1〜2.5, 3.1, 6.5)。
- 行動(`test_actions.py`): 召喚の費用と位置、クールタイム中の拒否と残りtick、上限・資金不足・収入上限、形式の誤りの理由、収入の加算と上限(4.1〜4.4, 4.6)。
- 観測・状態(`test_observation_state.py`): 全観測と全状態が契約の検証を通る、`spawn_cooldowns`、状態ログの tick の並び(開始・間隔・終了)、両陣営の観測が同じ時点(5.1〜5.5)。
- 指標(`test_metrics.py`): 指標の合計がイベントの合計と一致(与ダメージ=hit/base_hit の和、撃破数=death の数)、資源効率の計算と 0 除算、終わり方4種、引き分け2種(2.6〜2.9, 6.3〜6.5)。
- ボット(`test_script_bot.py`・`test_rule_bot.py`・`test_rule_ja.py`): `can_execute`、ルールの順序・既定の待機・実行できないルールの飛ばし・不適合JSONの拒否、ルール文の全語彙・別名・全角数字・コメント、定義外の語の拒否(行番号と使える語)、往復(8.x, 9.x, 10.1〜10.6)。

### Integration Tests
- `test_match.py`: 手回しと `run_match` の一致、フックの呼び順、打ち切り(投了・外部)、`finish` の冪等、由来オンの `cause` と由来を除いた一致、リプレイが契約の検証を通る(1.2〜1.7, 4.7, 6.6)。
- `test_parity.py`: 同じボット(待機・`ThresholdPolicy`)とフックでモックと本物を回し、公開名・`Scenario` の項目・行動結果のキー・フックの呼び順・判断点の tick 列が一致する(1.1, 1.4)。
- `test_determinism.py`: 同じシードで指紋が一致、シード違いでイベントが異なる試合がある、基本シナリオの1試合が1秒以内(3.2〜3.4, 11.8)。
- `tests/arena-interface/test_battlecats_extensions.py`: 追加項目の正常・異常、追加項目なしの結果不変(12.x)。
- `tests/play-console/test_engine_select.py`・`tests/live-arena/test_engine_select.py`: 既定はモックで結果不変、`real` で本物のエンジンの試合と文言、クラクラ型の `real` の拒否、既定のボットが方針に出る(13.x)。

### Balance Tests(`test_balance.py`)
- 総当たり: 既定のスクリプト型4種+ルール型1種の異なる組 × シード 1〜10 × 両方の配置。各組の引き分け ≤ 2割(11.3)、各ボットに勝ちと負けが1つ以上(11.4)。
- 同じ構成: 各既定ボットの同士戦 × シード 1〜20。勝敗が付いた試合 ≥ 半数、その中の先手の勝ち 3〜7割(11.5)。
- 待機だけのボット: 全既定ボット × シード 1〜10 × 両配置で既定ボットが勝つ(11.6)。
- ルール対スクリプト: `rule_sample` 対 各スクリプト型 × シード 1〜10 で 8割以上が決着(11.7)。
- 既定ボットの無効な行動のうち資金不足・クールタイムが 0 件(11.2)。
- 失敗時は組・シード・配置ごとの勝敗表をメッセージに出す(調整の根拠)。

## Performance & Scalability
- 目標: 基本シナリオ1試合 ≤ 1秒(開発PC)。1tick の計算はユニット数 n に対し O(n²) 以内(n ≤ 60)。バランステスト一式は数十秒程度。

## Security Considerations
- エンジンはボットのコードを読み込まない。スクリプト型ボットは呼び出し側が渡した関数で、AI生成コードの隔離は runner の責務(steering の方針)。
- ルール文の変換は定義済みの語だけを受け付け、評価(`eval` など)を使わない。
