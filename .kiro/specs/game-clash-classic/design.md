# Design Document: game-clash-classic

## Overview
**Purpose**: クラクラ型(ゲームID `clash`、2人対戦の2次元グリッドのタワーストラテジー)の本物のエンジンを提供する。グリッドのマップ・自陣と地形・建設と強化(兵舎を含む)・資源・兵舎での訓練と出撃・ユニットの索敵と経路探索(壁を壊す判断を含む)・防衛塔の自動攻撃を、tick の開始時の状態からの同時解決と、シードで固定した乱数で計算し、契約(arena-interface)に適合する観測・イベント・状態ログ・詳しいサマリー・リプレイを出す。スクリプト型ボットの窓口、ルール型ボット(構造化JSONの実行、日本語ルール文からの変換)、既定のボットを同じノードで提供する。

**Users**: 開発者と、ボットを作る・改善するAIエージェントが、play-console・live-arena・runner(と将来の ai-agent-improvement-loop)から使う。

**Impact**: 新しいパッケージ `game-clash/clash_engine`(エンジン)と `game-clash/clash_bots`(ボット)を追加する。契約を 0.2 → 0.3 に上げ、兵舎と無効理由2つを足す(あわせて省略可能な観測・サマリーの項目)。クラクラ型のモックに未知の建物の最小の対応を足す。play-console・live-arena の登録表にクラクラ型の `real` を足し、runner に組み込みボットを足す。にゃんこ型のエンジン・ボットと stronghold の spec(`.kiro/specs/game-clash/`)は変更しない。

### Goals
- モックと同じ公開窓口で、経路探索・壁・兵舎・ユニット同士の戦闘を持つ決定的なエンジン(同じシード → 同じ記録)
- 左右対称のマップと同点の決め方で、先手・後手の偏りが無い
- 改善に使えるログ(由来つきのイベント、状態ログ、サマリー指標)
- 既定のボットで勝ち負けが付き、どの戦略も万能でないバランス(テストで確認)
- 日本語ルール文 → 契約のJSON(定義外の語は拒否)、先手視点の座標で両陣営に使えるルール型ボット
- play-console・live-arena・runner で本物を選べる(既定はモック)

### Non-Goals
- stronghold(別のゲーム)、ワールド内戦争、Minecraft、実 LLM
- 飛行ユニット・範囲攻撃・修理・建物の移動・兵舎ごとの訓練の列
- 契約の行動の引数の追加(兵舎の指定、ルールの行動の拡張など)
- にゃんこ型のエンジン・ボット・モックの変更、試合ループの共通化(別ノード化)

## Boundary Commitments

### This Spec Owns
- クラクラ型の本物のルール(マップ・範囲・地形・建物・経済・訓練・出撃・索敵・経路・攻撃・同時解決・勝敗・終わり方)とその計算
- 行動の有効/無効の判定と理由の選択、乱数(シード)の使い方、同点の決め方(左右対称)
- ルールの値の唯一の出どころとその公開(カタログ)
- 本物のエンジンの `Match`・`run_match`・`MatchResult`・`Scenario`・`SCENARIOS`・`catalog`(モックと同じ形)
- サマリーの追加指標の計算、状態ログの内容、イベントの追加項目
- スクリプト型ボットの窓口、実行可否の判定、ルール型ボット(先手視点の座標の反転)、日本語ルール文の変換とそのコマンド、既定のボット
- 契約 0.3 の追加(`barracks`、`no_barracks`、`building_limit`、省略可能な項目)とその文書・検証(契約の変更タスクとして)
- 契約の追加に伴うクラクラ型のモックの最小の修正と、play-console の文言・記号の追従(同じ統合タスク)
- play-console・live-arena の登録表へのクラクラ型の `real` の追加、runner の組み込みボットの登録と読み込み先の追加(統合タスク)

### Out of Boundary
- 契約の既存の項目の意味・必須項目・行動の引数の変更
- にゃんこ型(`game-battlecats/`)のエンジン・ボット・モックの変更
- クラクラ型のモックの振る舞いの変更(未知の建物を記録する最小の修正を除く)、agent-loop-mock の変更
- play-console・live-arena の進行・画面の仕組み、runner の総当たり・評価・サンドボックス(登録表・読み込み先・文言の追加だけ行う)
- stronghold の spec・ブランチ(`feature/game_system_design`)、`.kiro/specs/game-clash/`
- 試合ログの保存先・保存形式(利用者が `MatchResult.replay()` と契約の `write_jsonl` で行う)

### Allowed Dependencies
- `arena_interface`(`SCHEMA_VERSION`、`validate`、`replay.build_replay`)— エンジンとボットの両方から
- Python 標準ライブラリのみ(`random`、`heapq`、`dataclasses`、`fractions`、`typing`、`argparse`、`json`、`re`、`pathlib`)
- `clash_bots` → `clash_engine` は使わない(ボットは観測とカタログの辞書だけを見る)。`clash_engine` → `clash_bots` も使わない
- `battlecats_engine`・`battlecats_bots`・`clash_mock` を製品コードから import しない(にゃんこ型の設計は写すだけ)。テストはモック(`clash_mock`)と `agent_mock` を比較・相手のために import してよい
- play-console・live-arena・runner は `clash_engine` と `clash_bots` の公開名だけを、本物が選ばれたときに遅延して import する

### Revalidation Triggers
- 公開窓口(`Match` のメソッド・`run_match` のフック・`MatchResult`・`Scenario` の項目・`catalog` の項目名)の変更 → play-console・live-arena・runner
- サマリーの追加指標・イベントの追加項目・状態ログの項目の変更 → ai-agent-improvement-loop・live-arena の表示・契約の検証
- 契約の語彙(建物・理由)・観測の追加項目の変更 → play-console・live-arena の文言、HTTP エージェント、モック
- ルールの値(バランス)の変更 → バランステスト、既定のボット、play-console のヘルプ文、runner の組み込みボットの版
- 既定のボットの動作の変更 → runner の組み込みボットの版を上げる
- ルール文の語彙・座標の解釈の変更 → ルール文で書かれた既存のボット
- 契約の版の番号(stronghold との衝突時の 0.3 → 0.4 など)→ 版を固定しているテスト

## Architecture

### Existing Architecture Analysis
- 依存の向きは「契約 → モック → 本実装 → integration」。play-console・live-arena・runner はエンジンの公開窓口と契約の形式だけを使う。
- クラクラ型のモックの `Match` が試合ループの規則(判断点・適用順・フック・打ち切り・終了処理)の基準。にゃんこ型の本実装はこの規則を自分のパッケージに写し、モックとの比較テストで一致を保った。本 spec も同じ方法をとる。
- 契約の値の追加は 0.2 の前例(`spawn_cooldown` を足して版を上げ、play-console の文言を同じタスクで追従)に従う。

### Architecture Pattern & Boundary Map

```mermaid
graph TB
    Contract[arena interface]
    subgraph Engine[clash engine]
        Rules[rules]
        State[state]
        Grid[grid]
        Path[pathfinding]
        Economy[economy]
        Combat[combat]
        Metrics[metrics]
        Arena[arena]
        MatchMod[match]
    end
    subgraph Bots[clash bots]
        ScriptBot[script bot]
        Feasible[feasibility]
        RuleJa[rule ja]
        RuleBot[rule bot]
        Presets[presets]
        Cli[cli]
    end
    Mock[clash mock]
    PlayConsole[play console]
    LiveArena[live arena]
    Runner[runner]
    Rules --> Grid
    State --> Economy
    State --> Combat
    State --> Arena
    Rules --> Economy
    Rules --> Combat
    Grid --> Combat
    Path --> Combat
    Grid --> Arena
    Economy --> Arena
    Combat --> Arena
    Metrics --> Arena
    Arena --> MatchMod
    Contract --> Arena
    Contract --> MatchMod
    Contract --> Feasible
    Contract --> RuleJa
    Feasible --> RuleBot
    RuleJa --> RuleBot
    RuleJa --> Cli
    ScriptBot --> Presets
    RuleBot --> Presets
    Feasible --> Presets
    Contract --> Mock
    MatchMod --> PlayConsole
    Presets --> PlayConsole
    PlayConsole --> LiveArena
    MatchMod --> LiveArena
    MatchMod --> Runner
    Presets --> Runner
```

**Architecture Integration**:
- Selected pattern: 純粋な計算の層(rules → grid・pathfinding・economy → combat・metrics → arena → match)と、観測とカタログだけを見るボットの層を分ける。エンジンとボットは辞書(観測・カタログ・行動)だけでつながる。
- Dependency direction(エンジン内): `rules`・`state` → `grid`・`pathfinding`・`economy`・`metrics` → `combat` → `arena` → `match` → `__init__`。左から右へだけ import する(`pathfinding` は `rules` も import しない純粋な関数)。ボット内: `script_bot`・`feasibility`・`rule_ja` → `rule_bot` → `presets` → `cli`・`__init__`。
- Existing patterns preserved: モックと同じ公開名と使い方、にゃんこ型の本実装の同時解決・乱数1本・`cause`・指標・ルール文の変換、契約の追加の流儀、日本語のエラー、`tests/<ノード>/` の独立したテスト。
- Steering compliance: 標準ライブラリのみ、戦闘計算は Python 側だけ、ノード間は契約の形式と公開名だけ。

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| Runtime | Python 3.10+(開発は 3.14) | エンジン・ボット・コマンド | 新しい依存なし |
| Pathfinding | 標準ライブラリ `heapq` による A* | 経路探索 | 4方向・決定的な同点処理 |
| Randomness | `random.Random(seed)` | ダメージの揺らぎ | 試合ごとに1本 |
| Exact compare | `fractions.Fraction` | 破壊率の比較 | 丸めによる引き分けを避ける |
| Data | JSON / JSONL(契約 0.3) | 観測・行動・ルール・リプレイ | 書き出しは契約の `write_jsonl` |
| CLI | `argparse` | ルール文の変換コマンド | 日本語のメッセージ |
| Test | `unittest` | `tests/game-clash/` ほか | ルートで `python -m unittest discover -s tests/game-clash -p "<file>"` |

## File Structure Plan

### Directory Structure
```
game-clash/
├── README.md                       # (更新) 本物のエンジンとボットの使い方、選択方法、モックとの違い
├── rules_to_json.py                # ルール文 → JSON のコマンド(薄い入口。sys.path を整えて clash_bots.cli を呼ぶ)
├── clash_engine/
│   ├── __init__.py                 # 公開名: Match, MatchResult, Scenario, SCENARIOS, run_match, catalog, Arena
│   ├── rules.py                    # ルールの値の唯一の出どころ(UnitSpec・BuildingSpec・TownHallLevel・経済・シナリオ)と catalog()
│   ├── state.py                    # 盤面の状態の値の型(UnitState・BuildingState・Cell)。計算は持たない
│   ├── grid.py                     # 範囲(建設・出撃)、地形の展開(左右反転)、陣営から見た座標、同点の鍵
│   ├── pathfinding.py              # A*(4方向・マスごとの通過の長さ・射程つきのゴール・決定的な同点処理)
│   ├── economy.py                  # 収入の計算、資金の上限、訓練の列、タウンホールのレベルによる上限
│   ├── combat.py                   # 1tick の戦闘(目標の選択・同時解決・撃破と破壊・移動)。状態を受け取り記録の素を返す
│   ├── metrics.py                  # サマリーの追加指標の集計(MetricsRecorder)と破壊率
│   ├── arena.py                    # 試合の状態、観測、行動の判定、tick、状態ログ、勝敗、サマリー
│   └── match.py                    # Match・MatchResult・run_match(モックと同じ試合ループの規則)
└── clash_bots/
    ├── __init__.py                 # 公開名: ScriptBot, can_execute, RuleBot, RuleBotError, parse_rules_ja, render_rules_ja, RuleTextError, RuleTextIssue, PRESETS, make_preset
    ├── script_bot.py               # スクリプト型ボットの窓口(関数 → ボット)
    ├── feasibility.py              # 観測とカタログから行動が実行可能かを返す(can_execute)と、範囲・上限の写し
    ├── rule_ja.py                  # クラクラ型の日本語ルール文の語彙表・変換(parse)・逆変換(render)・エラー
    ├── rule_bot.py                 # 契約のルールJSONを実行するボット(先手視点の座標の反転)
    ├── presets.py                  # 既定のボット(スクリプト型4種+ルール型1種)の登録表
    ├── cli.py                      # 変換コマンドの本体(引数・終了コード・日本語の表示)
    └── samples/
        └── rule_sample_ja.txt      # 既定のルール型ボットのルール文(日本語)

tests/game-clash/
├── README.md                       # テストの置き場・実行方法・各ファイルの対象
├── helpers.py                      # sys.path の設定、drive()、fingerprint()、RecordingBot、mirror() 補助、小さな盤面の組み立て
├── test_rules.py                   # ルールの値とカタログ(モックと同じ項目名)
├── test_grid.py                    # 範囲・地形の展開・左右対称・タウンホールの位置・連結
├── test_pathfinding.py             # A*(最短・地形の回避・壊して通るかの判断・射程ゴール・経路なし・左右対称)
├── test_economy.py                 # 収入・上限・訓練の列・並行数・兵舎の破壊で停止・タウンホールのレベルの上限
├── test_combat.py                  # 目標の優先・同時解決・壁の破壊・移動・撃破と破壊・防衛塔・揺らぎ・対称性
├── test_actions.py                 # 行動の判定(建設・強化・訓練・出撃・形式の誤り)と理由
├── test_observation_state.py       # 観測・状態ログ
├── test_metrics.py                 # サマリーの指標・破壊率・勝敗・終わり方
├── test_match.py                   # Match・run_match・フック・打ち切り・由来・リプレイ
├── test_parity.py                  # モックとの窓口・フック呼び順・判断点の一致
├── test_determinism.py             # 同じシード→同一、シード違い→差、左右反転の対称性、性能
├── test_script_bot.py              # スクリプト型ボットの窓口・実行可否の判定
├── test_rule_ja.py                 # ルール文の変換・拒否・往復
├── test_rule_bot.py                # ルール型ボット(JSON・座標の反転・実行できないルールの飛ばし)
├── test_cli.py                     # 変換コマンド
├── test_presets.py                 # 既定のボット(無効な行動を出さない)
└── test_balance.py                 # バランス(総当たり・同じ構成・待機・ルール対スクリプト)

tests/arena-interface/test_clash_classic_extensions.py   # 契約 0.3 の追加(建物・理由・省略可能な項目)
tests/game-clash_mock/test_contract_0_3.py              # モックが兵舎の建設を unknown_building にし、既存の結果が不変
tests/play-console/test_clash_engine_select.py          # play-console のクラクラ型の本物の選択・ヘルプ・盤面
tests/live-arena/test_clash_engine_select.py            # live-arena のクラクラ型の本物の選択
tests/runner/test_clash_builtins.py                     # runner の組み込みボットと本物のエンジンの割り当て
```

### Modified Files
- `arena-interface/arena_interface/__init__.py` — `SCHEMA_VERSION = "0.3"`(注記つき)。
- `arena-interface/arena_interface/validate.py` — `BUILDINGS`・`BUILDABLE` の末尾に `barracks`、`INVALID_REASONS` の末尾に `no_barracks`・`building_limit`、`SUMMARY_PAIR_INTS` の末尾に `buildings_destroyed`。`validate_trained_units`・`validate_training`・`validate_obstacles` を公開し、`validate_observation` から「キーがあるときだけ」呼ぶ。
- `arena-interface/CONTRACT.md`・`arena-interface/README.md`・`arena-interface/samples/`(必要なら) — 版の履歴(0.3)、定数カタログ、12. の追加項目の行。
- `tests/arena-interface/test_public_api.py`・`test_version.py`・`test_battlecats_extensions.py`・`test_contract_doc.py` — 版を固定している箇所を 0.3 に、追加項目の名前を `EXTENSIONS` に。
- `game-clash/mock/clash_mock/engine.py` — 建設で自分の表に無い建物(兵舎)を `unknown_building` として記録する(既存の入力の結果は不変)。
- `play-console/play_console/messages.py` — `BUILDING_NAMES["barracks"] = "兵舎"`、`REASON_TEXT["no_barracks"]`・`REASON_TEXT["building_limit"]`(と分かるときの補足)、`_clash_help` の建設の一覧を `BUILDABLE` から作り、カタログに `levels` があるときは本物のルールの説明(兵舎・訓練時間・経路と壁・ユニット同士の戦闘・破壊率)に分岐。
- `play-console/play_console/render.py` — 建物の記号に兵舎 `B`、観測の `map.obstacles` を `#` で描く。
- `play-console/play_console/bootstrap.py`・`live-arena/live_arena/bootstrap.py`・`runner/arena_runner/paths.py` — `NODE_DIRS` に `game-clash` を追加。
- `play-console/play_console/games.py` — `ENGINES["clash"] = ("mock", "real")`、`_real_clash()`(モックの方針+既定のボット、既定の相手 `balanced`)、`get_game` の本物の作り分け。
- `live-arena/live_arena/games.py` — `_MATCH_CLASSES[("clash", "real")] = clash_engine.Match`。
- `runner/arena_runner/builtin_bots.py` — `BUILTIN["clash"]` に `classic_rush`・`classic_turtle`・`classic_eco`・`classic_balanced`・`classic_rule`(版1)。
- `tests/play-console/test_engine_select.py`・`tests/live-arena/test_engine_select.py` — 「クラクラ型の `real` は拒否」の確認を「`real` を選べる」に改める。
- `play-console/README.md`・`live-arena/README.md`・`runner/README.md`・`game-clash/README.md` — 選択方法・組み込みボット・新しい理由の追記。

## System Flows

### 1tick の処理(`Arena.step`)

```mermaid
graph TB
    Start[tick を1進める] --> Income[収入の加算 INCOME_EVERY ごと 上限まで]
    Income --> Train[訓練の列を並行数だけ進める 完了は訓練済みへ]
    Train --> Wait[攻撃と移動の待ちを1減らす]
    Wait --> Plan[攻撃の計画 tick 開始時の状態 攻撃者のID順に乱数]
    Plan --> Apply[計画の一括適用 hit]
    Apply --> Remove[HP0以下のユニット除去 death と建物除去 destroyed]
    Remove --> Move[攻撃も停止もしないユニットを経路に沿って1マス]
    Move --> End[タウンホールのHPで終了判定]
```

- 攻撃の計画は tick の開始時の状態だけを見る。攻撃者(ユニットと防衛塔、IDは共通の番号)の ID 昇順に、攻撃できるものだけが乱数を1回引く。
- ユニットの行動の決め方(上から最初に当てはまるもの):
  1. 射程内に敵ユニットがいる → その中の最も近いものを攻撃(待ち中なら止まるだけ)
  2. 建物の目標(無ければ選ぶ)が射程内 → 目標を攻撃
  3. 経路の次のマスに敵の建物がある → その建物を攻撃(壁を壊す)
  4. それ以外 → 移動の待ちが 0 なら経路の次のマスへ進む(経路が無ければ止まる)
- 建物が壊れたら「マップの版」を1上げる。建設・強化でも上げる。経路は、目標が変わったかマップの版が変わったときだけ作り直す。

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
| 1.1 | モックと同じ公開窓口 | clash_engine/__init__, MatchModule, Rules | `Match`, `run_match`, `catalog`, `SCENARIOS`, `Scenario`, `MatchResult` | 試合ループ |
| 1.2, 1.3, 1.4 | 判断点・手回しとの一致・フック | MatchModule | `Match.at_decision_point`, `apply`, `run_match` | 試合ループ |
| 1.5, 1.6 | 打ち切り・終了処理の冪等 | MatchModule, Arena | `Match.stop`, `finish` | — |
| 1.7 | 由来 | Arena, Combat | `cause` | 1tick |
| 2.1, 2.2, 2.3, 2.4 | マップ・範囲・地形・左右反転 | Rules, Grid | `Scenario`, `build_x_range`, `deploy_x_range`, `obstacles` | — |
| 3.1, 3.2, 3.3 | 建設・範囲・建物数の上限 | Arena, Grid, Economy | `Arena.act` | — |
| 3.4, 3.5 | 強化 | Arena, Rules | `Arena.act`, `BuildingSpec.levels` | — |
| 3.6 | 収入と資金の上限 | Economy, Rules | `income_of`, `money_cap_of` | 1tick |
| 3.7 | 資金不足 | Arena | `Arena.act` | — |
| 4.1, 4.2 | 訓練の列と並行数 | Economy | `TrainingQueue` | 1tick |
| 4.3, 4.4 | 兵舎なし・ユニット数の上限 | Arena, Economy | `Arena.act`, `army_cap_of` | — |
| 4.5, 4.6, 4.7 | 出撃と出撃の制限 | Arena, Grid | `Arena.act`, `in_deploy_zone` | — |
| 5.1, 5.2 | 目標の優先 | Combat, Grid | `choose_unit_target`, `tie_key` | 1tick |
| 5.3, 5.4, 5.6, 5.7 | 経路・壁の破壊・経路なし・味方の通過 | Pathfinding, Combat | `find_path`, `step_cost` | 1tick |
| 5.5 | 目標の選び直し | Combat | `resolve_tick` | 1tick |
| 6.1 | 防衛塔 | Combat, Rules | `resolve_tick` | 1tick |
| 6.2, 6.3, 6.4 | 同時解決・撃破・破壊 | Combat, Arena | `resolve_tick`, `CombatRecord` | 1tick |
| 6.5 | 左右対称の同点処理 | Grid, Pathfinding, Combat | `tie_key`, `neighbor_order` | 1tick |
| 7.1, 7.2, 7.3, 7.4, 7.5 | 勝敗・破壊率・終わり方 | Arena, Metrics | `Arena.winner`, `DestructionLedger`, `end_reason` | — |
| 8.1, 8.2, 8.3, 8.4 | 乱数と決定性 | Arena, Combat, Rules | `Arena.rng`, `DAMAGE_SPREAD` | 1tick |
| 9.1, 9.2, 9.3 | 形式の誤り・ボットのエラー・理由の語彙 | Arena, MatchModule | `Arena.act`, `record_bot_error` | 試合ループ |
| 9.4 | 行動の結果 | MatchModule | `ActionResult` | — |
| 10.1, 10.2, 10.5 | 観測 | Arena | `Arena.observe` | — |
| 10.3, 10.4 | 状態ログ | Arena, MatchModule | `Arena.snapshot` | — |
| 11.1, 11.2 | イベント | Arena, Combat | イベントの形 | 1tick |
| 11.3, 11.4, 11.5 | サマリー | Metrics, Arena | `MetricsRecorder`, `Arena.summary` | — |
| 11.6 | リプレイ | MatchModule | `MatchResult.replay` | — |
| 12.1, 12.2, 12.3 | カタログ | Rules | `catalog` | — |
| 13.1 | スクリプト型ボット | ScriptBot | `ScriptBot` | — |
| 13.2, 13.3, 13.5, 13.6 | ルール型ボット | RuleBot | `RuleBot` | — |
| 13.4 | 実行できないルールを飛ばす | RuleBot, Feasibility | `can_execute` | — |
| 14.1, 14.2, 14.3, 14.4, 14.5, 14.6 | ルール文の変換 | RuleJa | `parse_rules_ja`, `render_rules_ja` | — |
| 14.7 | 変換コマンド | ConvertCli | `rules_to_json.py` | — |
| 15.1, 15.2 | 既定のボット | Presets, Feasibility | `PRESETS`, `make_preset` | — |
| 15.3, 15.4, 15.5, 15.6, 15.7 | バランス | Rules, Presets | バランステスト | — |
| 15.8 | 1試合2秒以内 | Pathfinding, Combat, Arena | 性能テスト | — |
| 16.1, 16.2, 16.3, 16.4 | 契約 0.3 | ContractExtensions | `validate_*` | — |
| 16.5 | モックの追従 | ClashMockFollowUp | `ClashArena.act` | — |
| 16.6 | 文言の追従 | PlayConsoleTexts | `BUILDING_NAMES`, `REASON_TEXT` | — |
| 17.1, 17.3, 17.4 | play-console の選択 | PlayConsoleEngineSelect | `get_game("clash", "real")` | — |
| 17.2, 17.3, 17.4 | live-arena の選択 | LiveArenaEngineSelect | `get_live_game("clash", "real")` | — |
| 17.5, 17.6 | runner | RunnerBuiltins | `BUILTIN["clash"]`, `engines` 設定 | — |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies | Contracts |
|-----------|--------------|--------|--------------|------------------|-----------|
| Rules | Engine | ルールの値の唯一の出どころとカタログ | 2.1〜2.4, 3.4, 3.6, 8.1, 12.1〜12.3 | なし | Service |
| State | Engine | ユニット・建物の状態の値の型(計算なし) | 6.2, 10.3 | なし | State |
| Grid | Engine | 範囲・地形・陣営から見た座標・同点の鍵 | 2.2〜2.4, 3.2, 4.7, 5.2, 6.5 | Rules (P0) | Service |
| Pathfinding | Engine | A* | 5.3, 5.4, 5.6, 5.7, 6.5, 15.8 | なし | Service |
| Economy | Engine | 収入・上限・訓練の列 | 3.3, 3.6, 4.1, 4.2, 4.4 | Rules (P0) | Service, State |
| Combat | Engine | 1tick の戦闘と移動 | 5.1〜5.7, 6.1〜6.5, 8.1, 11.2 | Rules, Grid, Pathfinding (P0) | Service |
| Metrics | Engine | 指標と破壊率 | 7.3, 7.4, 11.4, 11.5 | Rules (P1) | State |
| Arena | Engine | 状態・観測・行動の判定・tick・状態ログ・勝敗・サマリー | 1.7, 3.1〜3.7, 4.1〜4.7, 7.1〜7.5, 8.1〜8.4, 9.1〜9.3, 10.1〜10.5, 11.1〜11.5 | Rules, Grid, Economy, Combat, Metrics, arena_interface (P0) | Service, State |
| MatchModule | Engine | モックと同じ試合ループ・結果・リプレイ | 1.1〜1.6, 9.2, 9.4, 10.3, 11.6 | Arena, arena_interface.replay (P0) | Service |
| ScriptBot | Bots | 関数 → ボット | 13.1 | なし | Service |
| Feasibility | Bots | 行動が実行可能か | 13.4, 15.2 | arena_interface.validate (P1) | Service |
| RuleJa | Bots | 日本語ルール文 ⇔ JSON | 14.1〜14.6 | arena_interface (P0) | Service |
| RuleBot | Bots | ルールJSONの実行と座標の反転 | 13.2〜13.6 | Feasibility, RuleJa (P0) | Service |
| Presets | Bots | 既定のボット | 15.1, 15.2 | ScriptBot, RuleBot, Feasibility (P0) | Service |
| ConvertCli | Bots | 変換コマンド | 14.7 | RuleJa (P0) | Batch |
| ContractExtensions | arena-interface | 0.3 の値と省略可能な項目の検証 | 16.1〜16.4 | なし | Service |
| ClashMockFollowUp | game-clash-mock(統合) | 未知の建物の記録 | 16.5 | ContractExtensions (P0) | Service |
| PlayConsoleTexts | play-console(統合) | 新しい建物・理由の文言と記号 | 16.6, 17.1 | ContractExtensions (P0) | Service |
| PlayConsoleEngineSelect | play-console(統合) | クラクラ型の `real` | 17.1, 17.3, 17.4 | clash_engine, clash_bots (P0) | Service |
| LiveArenaEngineSelect | live-arena(統合) | クラクラ型の `real` | 17.2〜17.4 | PlayConsoleEngineSelect (P0) | Service, API |
| RunnerBuiltins | runner(統合) | 組み込みボットと読み込み先 | 17.5, 17.6 | clash_engine, clash_bots (P0) | Service |

### Engine

#### Rules

| Field | Detail |
|-------|--------|
| Intent | ルールの値を1か所に持ち、カタログとして公開する |
| Requirements | 2.1〜2.4, 3.4, 3.6, 8.1, 12.1〜12.3 |

**Responsibilities & Constraints**
- ユニット・建物(レベルごと)・タウンホールのレベル・経済・乱数の幅・経路の長さの係数・シナリオを定数として持つ。行動の判定・戦闘・カタログはすべてここを参照する(値の重複定義をしない)。
- バランスの調整はこのファイルの値と既定ボットの閾値の変更だけで行う。下表は初期値で、バランステストを通すために変えてよい(調整後の値は README に記す)。

**初期値: ユニット**

| 種類 | train_cost | train_time | hp | attack | range | attack_interval | move_every | prefers |
|------|-----------|-----------|----|--------|-------|-----------------|-----------|---------|
| soldier | 30 | 4 | 90 | 10 | 1 | 2 | 2 | tower(無ければ最も近い建物) |
| archer | 50 | 6 | 45 | 9 | 3 | 2 | 2 | なし(最も近い建物) |

- 射程・距離はマンハッタン距離(モックと同じ)。移動は4方向、`move_every` tick ごとに1マス。

**初期値: 建物(レベル 1 / 2 / 3)**

| 種類 | cost | 強化費用(→2, →3) | hp | 性能 |
|------|------|------------------|----|------|
| town_hall | 建てない | 250, 500 | 600 / 800 / 1000 | 下のタウンホールの表 |
| tower | 100 | 80, 160 | 220 / 280 / 340 | attack 12 / 15 / 18、range 4、attack_interval 2 |
| mine | 80 | 60, 120 | 120 / 150 / 180 | 収入 +4 / +6 / +8 |
| wall | 15 | 15, 30 | 150 / 250 / 400 | なし |
| barracks | 120 | 100, 200 | 200 / 250 / 300 | 訓練の並行数 1 / 2 / 3 |

- 強化すると HP は「新しいレベルの最大HP −(古い最大HP − 現在のHP)」になる(失った分は戻らない)。`MAX_LEVEL` = 3。

**初期値: タウンホールのレベル(1 / 2 / 3)**

| 値 | 1 | 2 | 3 |
|----|---|---|---|
| money_cap(収入で到達できる資金の上限) | 800 | 1200 | 1600 |
| army_cap(出撃中+訓練済み+訓練中) | 10 | 16 | 22 |
| 建物数の上限 tower / mine / wall / barracks | 2 / 2 / 12 / 1 | 3 / 3 / 20 / 2 | 4 / 4 / 28 / 2 |

- 経済: 開始資金 300(シナリオ)、基本の収入 `START_INCOME` = 6、収入の間隔 `INCOME_EVERY` = 5 tick(観測の `income` は1回に加わる額 = 基本+鉱山の合計。モックと同じ意味)。
- 乱数: `DAMAGE_SPREAD` = 0.2(ダメージ = attack + 一様整数[−⌊attack×0.2⌋, +⌊attack×0.2⌋]、最小1)。
- 経路: `BREAK_HP_PER_STEP` = 25(敵の建物のマスの通過の長さ = 1 + ⌈そのレベルの最大HP / 25⌉)。

**シナリオ(名前はモックと同じ)**

| 名前 | seed | width × height | max_ticks | interval | state_interval | start_money | 地形(先手側。後手側は左右反転で自動) |
|------|------|----------------|-----------|----------|----------------|-------------|------|
| basic | 1 | 20 × 12 | 600 | 5 | 10 | 300 | (8,2) (8,3) (8,8) (8,9) |
| short | 2 | 20 × 12 | 20 | 5 | 10 | 300 | なし |
| wide | 3 | 30 × 16 | 800 | 5 | 10 | 300 | (12,3) (12,4) (12,11) (12,12) (14,7) |

- 幅は偶数に限る(左右の半分が整数になる)。タウンホールは先手 (1, ⌊H/2⌋)、後手 (W−2, ⌊H/2⌋)。建設範囲の幅 `BD` = ⌊W×2/5⌋(先手 x ∈ [0, BD−1]、後手 x ∈ [W−BD, W−1])。出撃範囲は自陣側の半分(先手 x ∈ [0, W/2−1]、後手 x ∈ [W/2, W−1])。

**Contracts**: Service [x]

##### Service Interface
```python
@dataclass(frozen=True)
class UnitSpec:
    train_cost: int; train_time: int; hp: int; attack: int; range: int
    attack_interval: int; move_every: int; prefers: str | None   # 優先する建物の種類

@dataclass(frozen=True)
class BuildingLevel:
    hp: int; upgrade_cost: int | None            # 次のレベルへの費用(最大レベルは None)
    attack: int = 0; income: int = 0; slots: int = 0

@dataclass(frozen=True)
class BuildingSpec:
    cost: int | None                              # town_hall は None(建てない)
    levels: tuple[BuildingLevel, ...]             # 長さ MAX_LEVEL
    range: int = 0; attack_interval: int = 0      # tower のみ

@dataclass(frozen=True)
class TownHallLevel:
    money_cap: int; army_cap: int; limits: dict[str, int]   # キーは BUILDABLE

UNITS: dict[str, UnitSpec]                        # キーは契約の UNITS["clash"]
BUILDINGS: dict[str, BuildingSpec]                # キーは契約の BUILDINGS(0.3)
TOWN_HALL_LEVELS: tuple[TownHallLevel, ...]
MAX_LEVEL: int; START_INCOME: int; INCOME_EVERY: int
DAMAGE_SPREAD: float; BREAK_HP_PER_STEP: int; BUILD_DEPTH_RATIO: tuple[int, int]

@dataclass
class Scenario:                                   # モックと同じ項目名 + obstacles(dataclasses.replace で複製できる)
    name: str; seed: int = 1; width: int = 20; height: int = 12
    max_ticks: int = 600; interval: int = 5; state_interval: int = 10; start_money: int = 300
    obstacles: tuple[tuple[int, int], ...] = ()   # 先手側の地形。後手側は grid が反転して足す

SCENARIOS: dict[str, Scenario]                    # "basic", "short", "wide"
def resolve_scenario(scenario: str | Scenario) -> Scenario: ...   # 無い名前は選べる名前つきの ValueError
def catalog(scenario: str | Scenario = "basic") -> dict: ...
```
- `catalog` の項目(モックと同じ名前・意味のもの): `game`("clash")、`money_cap`(タウンホール レベル1の値)、`income_every`、`max_ticks`、`interval`、`units`(種類ごとに `hp`・`damage`(= attack)・`range`・`train_cost`)、`buildings`(建てられる種類ごとに `hp`(レベル1)・`cost`)、`town_hall_hp`(レベル1)、`mine_income`(レベル1)、`tower`(`damage`・`range`・`every`)、`map`(`width`・`height`)、`build_x_range`(陣営ごとの [x0, x1])、`upgrade`(`max_level` のみ。モックの `cost_per_level`・`hp_gain` は本物のルールに一律の値が無いため出さない)。
- 本物だけの項目: `state_interval`、`start_money`、`start_income`、`units.<u>` の `attack`・`train_time`・`attack_interval`・`move_every`・`prefers`、`buildings.<b>.levels`(各レベルの `hp`・`upgrade_cost`・`attack`・`income`・`slots`)、`town_hall`(`levels`: 各レベルの `hp`・`upgrade_cost`・`money_cap`・`army_cap`・`limits`)、`deploy_x_range`、`obstacles`(両陣営の地形の [x, y] の並び)、`town_hall_positions`、`damage_spread`、`break_hp_per_step`。
- Postconditions: 返す辞書は毎回新しいもの。値はすべて上の定数から作る。

#### Grid

| Field | Detail |
|-------|--------|
| Intent | マップの範囲・地形・左右反転・同点の鍵を1か所で定める |
| Requirements | 2.2〜2.4, 3.2, 4.7, 5.2, 6.5 |

**Contracts**: Service [x]

```python
def build_x_range(width: int, player: int) -> tuple[int, int]: ...
def deploy_x_range(width: int, player: int) -> tuple[int, int]: ...
def town_hall_position(scenario: Scenario, player: int) -> Cell: ...
def mirror_x(width: int, x: int) -> int: ...                       # W - 1 - x
def all_obstacles(scenario: Scenario) -> frozenset[Cell]: ...      # 先手側 + 反転した後手側
def in_build_zone(scenario: Scenario, player: int, cell: Cell) -> bool: ...
def in_deploy_zone(scenario: Scenario, player: int, cell: Cell) -> bool: ...
def tie_key(width: int, owner: int, cell: Cell) -> tuple[int, int]: ...   # (y, 陣営から見た x)
```
- Invariants: 先手の範囲・タウンホール・地形を `mirror_x` で写すと後手のものになる。`all_obstacles` はタウンホールのマス・建設範囲と重ならない(シナリオの定義をテストで確かめる)。両タウンホールの間は地形だけでは塞がれない(連結)。

#### Pathfinding

| Field | Detail |
|-------|--------|
| Intent | 射程つきのゴールまでの、通過の長さが最小の経路を決定的に求める |
| Requirements | 5.3, 5.4, 5.6, 5.7, 6.5, 15.8 |

**Contracts**: Service [x]

```python
def find_path(width: int, height: int, start: Cell, target: Cell, reach: int,
              step_cost: Callable[[Cell], int | None],      # None は通れない(地形)
              neighbor_order: Sequence[tuple[int, int]],     # 陣営から見た 前・上・下・後 の (dx, dy)
              ) -> list[Cell] | None: ...                    # start を含まない経路。ゴールにいれば []、無ければ None
```
- ゴール: `step_cost` が None でないマスで、`target` とのマンハッタン距離が `reach` 以下のもの(`target` のマス自身は通れない建物のマスなのでゴールに含めない)。
- ヒューリスティック: max(0, マンハッタン距離 − reach)。ヒープの鍵は (f, h, 挿入順)。隣のマスは `neighbor_order` の順に展開する(陣営ごとに x を反転した順を渡すので、左右反転の状況で反転した経路になる)。
- `step_cost` は Combat が作る: 地形 → None、敵の建物 → 1 + ⌈最大HP / BREAK_HP_PER_STEP⌉、それ以外(空き・味方の建物・ユニットのいるマス)→ 1。
- 計算量: マップのマス数 N に対し O(N log N)(基本シナリオ N = 240)。

#### Economy

| Field | Detail |
|-------|--------|
| Intent | 収入・資金の上限・訓練の列・タウンホールのレベルによる上限を計算する |
| Requirements | 3.3, 3.6, 4.1, 4.2, 4.4 |

**Contracts**: Service [x] / State [x]

```python
def income_of(buildings_of_player: Iterable[BuildingState]) -> int: ...      # START_INCOME + 鉱山のレベルごとの income(BuildingState は state.py)
def money_cap_of(town_hall_level: int) -> int: ...
def army_cap_of(town_hall_level: int) -> int: ...
def building_limit_of(town_hall_level: int, kind: str) -> int: ...
def training_slots_of(buildings_of_player: Iterable[BuildingState]) -> int: ...   # 残っている兵舎のレベルごとの slots の合計

@dataclass
class TrainingEntry:
    unit: str; remaining: int; origin: int | None   # origin は訓練の行動番号(外へは出さない)

class TrainingQueue:
    entries: list[TrainingEntry]                    # 先入れ先出し
    def push(self, unit: str, origin: int | None) -> None: ...
    def advance(self, slots: int) -> list[TrainingEntry]: ...   # 先頭 slots 件の remaining を1減らし、0 になったものを返す(順序を保つ)
    def counts(self) -> dict[str, int]: ...
```
- 収入の加算: `money = min(money_cap, money + income)`(すでに上限以上なら変えない。支出は上限と無関係)。実際に増えた額を指標に渡す。

#### Combat

| Field | Detail |
|-------|--------|
| Intent | 1tick の攻撃・撃破・破壊・移動を、状態と乱数から計算する |
| Requirements | 5.1〜5.7, 6.1〜6.5, 8.1, 11.2 |

**Responsibilities & Constraints**
- 入力はユニットと建物の並び(可変)・シナリオ・乱数・マップの版。資金・行動・ログの書式は知らない。
- 目標の選択(ユニット): 射程内の敵ユニット → 最も近いもの。建物の目標 → `prefers` の種類が残っていればその中から、無ければ壁以外の全種類(タウンホールを含む)から、最も近いもの。同点は `(距離, tie_key(自分の陣営), ID)` の小さい方。目標は壊れるまで保つ。
- 防衛塔: 射程内の敵ユニットのうち `(距離, tie_key(塔の陣営), ID)` が最小のもの。攻撃間隔は塔ごとの待ち値。
- 同時解決: 全攻撃者の計画(対象とダメージ)を作ってから適用する。攻撃者は ID 昇順で、攻撃する者だけが乱数を1回引く。実ダメージは適用時点の残りHPが上限(0 になった対象への後続の攻撃は実ダメージ 0、イベントは出す)。撃破者・破壊者は残りHPを 0 以下にした攻撃の攻撃者。
- 除去: 適用後、HP 0 以下のユニットを ID 昇順に、HP 0 以下のタウンホール以外の建物を ID 昇順に取り除く(タウンホールは HP 0 で残す)。建物を取り除いたらマップの版を上げる。
- 移動: そのtickに攻撃も「止まる理由」(上のフローの 1〜3)も無いユニットだけが、移動の待ちが 0 のとき経路の次のマスへ進み、待ちを `move_every` にする。経路は目標が変わったかマップの版が変わったときだけ作り直す。ユニットはマスに重なってよい。

**Contracts**: Service [x]

```python
# state.py(1.1 で用意する値の型。Economy・Combat・Arena が共有する)
Cell = tuple[int, int]

@dataclass
class UnitState:
    id: int; owner: int; type: str; x: int; y: int; hp: int
    attack_wait: int = 0; move_wait: int = 0
    target_id: int | None = None; path: list[Cell] | None = None; path_version: int = -1
    origin: int | None = None                       # 生成元(出撃)の行動番号

@dataclass
class BuildingState:
    id: int; owner: int; type: str; x: int; y: int; hp: int; level: int = 1
    attack_wait: int = 0; origin: int | None = None # 建設の行動番号(初期のタウンホールは None)

@dataclass(frozen=True)
class CombatRecord:
    kind: Literal["hit", "death", "destroyed"]
    attacker_id: int; attacker_owner: int; attacker_kind: Literal["unit", "building"]
    attacker_type: str; attacker_origin: int | None
    target_id: int; target_owner: int; target_kind: Literal["unit", "building"]; target_type: str
    damage: int                                      # 実ダメージ(death・destroyed は 0)

class World(Protocol):
    scenario: Scenario; units: list[UnitState]; buildings: list[BuildingState]; map_version: int

def resolve_tick(world: World, rng: random.Random) -> list[CombatRecord]: ...
```
- Preconditions: `units`・`buildings` は ID 昇順。
- Postconditions: 撃破されたユニット・壊れた建物(タウンホール以外)は取り除かれている。HP は 0 未満にならない。記録の順は「hit(攻撃者の ID 順)→ death(ID 順)→ destroyed(ID 順)」。
- Invariants: 同じ入力と同じ乱数の状態なら同じ出力と同じ乱数の消費。左右反転した入力(ID の並びは同じ)なら、目標・経路・移動は反転したものになる(乱数の揺らぎを 0 にした場合)。

#### Metrics

| Field | Detail |
|-------|--------|
| Intent | サマリーの追加指標と破壊率を試合中に集計する |
| Requirements | 7.3, 7.4, 11.4, 11.5 |

**Contracts**: State [x]

```python
class MetricsRecorder:
    def on_income(self, player: int, amount: int) -> None: ...
    def on_spend(self, player: int, amount: int) -> None: ...                  # 建設・強化・訓練
    def on_deploy(self, player: int, unit: str) -> None: ...
    def on_hit(self, player: int, attacker_type: str, attacker_kind: str,
               target_owner: int, target_kind: str, target_type: str, damage: int) -> None: ...
    def on_death(self, owner: int, unit: str, killer_player: int, killer_type: str, killer_kind: str) -> None: ...
    def on_destroyed(self, owner: int, building: str, by_player: int) -> None: ...
    def on_invalid(self, player: int, reason: str) -> None: ...
    def extras(self, end_reason: str) -> dict: ...

class DestructionLedger:                     # 壁を除く建物の「最大HPの合計」と「失ったHP」
    def on_built(self, owner: int, kind: str, max_hp: int) -> None: ...        # 初期のタウンホール・建設
    def on_upgraded(self, owner: int, kind: str, gained_max_hp: int) -> None: ...
    def on_damaged(self, owner: int, kind: str, damage: int) -> None: ...
    def ratio(self, owner: int) -> Fraction: ...                                # 0〜1
    def pct(self) -> list[float]: ...                                           # 小数第1位の百分率 [陣営0, 陣営1]
```
- `extras` の項目(陣営 0・1 の2要素。`end_reason` のみ文字列): `base_damage_dealt`(建物への実ダメージ。クラクラ型では「拠点=建物」の意味)、`unit_damage_dealt`、`money_earned`、`money_spent`、`resource_efficiency`(与ダメージ合計 / 使った資金、0 除算は 0.0、小数第4位)、`units_spawned`(出撃数)、`units_lost`、`kills`、`buildings_destroyed`、`invalid_reasons`(件数0の理由は含めない)、`unit_stats`(2種すべてのキー。防衛塔の与ダメージ・撃破はユニットの戦績に入れない)、`end_reason`。
- 契約の必須の `damage_dealt` は `base_damage_dealt + unit_damage_dealt`(防衛塔の分を含む)。

#### Arena

| Field | Detail |
|-------|--------|
| Intent | 試合の状態を持ち、観測・行動の判定・tick の進行・状態ログ・勝敗・サマリーを提供する |
| Requirements | 1.7, 3.1〜3.7, 4.1〜4.7, 7.1〜7.5, 8.1〜8.4, 9.1〜9.3, 10.1〜10.5, 11.1〜11.5 |

**Responsibilities & Constraints**
- 乱数は `random.Random(scenario.seed)` を1本だけ持ち、戦闘(`resolve_tick`)だけが使う。時刻・環境・ボットの応答時間は参照しない。
- 初期状態: 両タウンホール(先手 ID 1、後手 ID 2、レベル1)、資金 `start_money`、訓練の列は空。地形は `grid.all_obstacles`。
- 行動の判定順(最初に当てはまった理由で無効):
  - 共通: 契約の形式(`validate_action`)→ 形式の誤りはモックと同じ規則で `unknown_action`・`unknown_building`・`unknown_unit`・`bad_params`(行動が辞書でなければ待機として記録)
  - `build`: 範囲(盤面の外・自陣の建設範囲の外 → `out_of_bounds`)→ 使用中(建物・地形 → `occupied`)→ 建物数の上限(`building_limit`)→ 資金(`insufficient_money`)
  - `upgrade`: 自分の建物に無い ID(`not_found`)→ 最大レベル(`max_level`)→ 資金(`insufficient_money`)
  - `train`: 兵舎なし(`no_barracks`)→ ユニット数の上限(`unit_limit`)→ 資金(`insufficient_money`)
  - `deploy`: 訓練済みなし(その種類が 0 → `no_trained_unit`)→ 範囲(盤面の外・出撃範囲の外 → `out_of_bounds`)→ 使用中(建物・地形 → `occupied`)
- 有効な建設・強化・タウンホールの破壊でマップの版を上げる。
- 勝敗: `winner()` = タウンホールの HP が 0 以下の陣営がちょうど1つならもう一方、両方なら引き分け(None)、どちらも残っていれば `DestructionLedger.ratio` を比べ、相手を多く壊した方(相手の ratio が大きい方)、同じなら None。
- 終わり方: タウンホールの破壊 → `base_destroyed`、最大tick → `max_ticks`、投了 → `stopped`、外部からの打ち切り → `aborted`。

**Contracts**: Service [x] / State [x]

```python
class Arena:
    def __init__(self, scenario: Scenario, provenance: bool = False) -> None: ...
    tick: int; money: list[int]; units: list[UnitState]; buildings: list[BuildingState]
    trained: list[dict[str, int]]; queues: list[TrainingQueue]; map_version: int
    events: list[dict]; states: list[dict]; actions: list[dict]; rng: random.Random
    def observe(self, player: int) -> dict: ...
    def act(self, player: int, action: object) -> None: ...        # actions と events に記録
    def log(self, kind: str, cause: dict | None = None, **fields) -> None: ...
    def step(self) -> None: ...                                     # 1tick(上のフロー)。state_interval の倍数なら snapshot
    def snapshot(self) -> None: ...
    def finished(self) -> bool: ...
    def end_reason(self) -> str: ...
    def winner(self) -> int | None: ...
    def summary(self, end_reason: str) -> dict: ...
    def close(self, end_reason: str, **extra) -> dict: ...         # 最後の状態の記録・サマリー・match_end
```
- 観測(契約の観測の検証に適合): `game`, `tick`, `player`, `money`, `income`, `my_base_hp`・`enemy_base_hp`(タウンホールの HP)、`my_units`・`enemy_units`(`id`・`type`・`x`・`y`・`hp`、ID 昇順)、`available_actions`(5種)、`map`(`width`・`height`・`obstacles`: 両陣営の地形の [x, y] の並び)、`my_buildings`・`enemy_buildings`(`id`・`type`・`x`・`y`・`hp`・`level`、ID 昇順)、`trained`(訓練済みの合計)、`trained_units`(種類 → 数、2種すべて)、`training`(自陣の列: `[{"unit", "remaining"}]`、先頭から)。
- 状態ログの1件: `tick`, `money`[2], `base_hp`[2], `income`[2], `units`(`id`・`owner`・`type`・`x`・`y`・`hp`)、`buildings`(`id`・`owner`・`type`・`x`・`y`・`hp`・`level`)、`trained_units`[2]。開始時(tick 0)、`state_interval` の倍数の tick、終了時(最後の記録の tick が現在と違うとき)。
- イベント(契約の必須項目+追加項目):

| event | 必須(契約) | 追加 | cause(由来オン時) |
|-------|-------------|------|------------------|
| build | player, building, id, x, y | level | 行動番号, building_id=新しい建物 |
| upgrade | player, id, level | building | 行動番号, building_id |
| train | player, unit | remaining | 行動番号 |
| deploy | player, unit, id, x, y | — | 行動番号, unit_id=新しいユニット |
| hit | player, target_player, damage, target_id | id(攻撃者), attacker(`unit`/`building`), target(`unit`/`building`), unit または building(攻撃者の種類) | 攻撃者の origin, unit_id または building_id=攻撃者 |
| destroyed | player(壊した側), building, id | owner, killer_id | 破壊者の origin, unit_id または building_id=破壊者 |
| death | player(倒された側), unit | id, killer_id | 撃破者の origin, unit_id または building_id=撃破者 |
| invalid_action | player, reason | — | 行動番号 |
| bot_error | player, error | — | これから追加される行動番号 |
| match_end | winner, ticks | destruction_pct, end_reason, stopped_by / aborted | action_seq なし |

- `summary(end_reason)`: 契約の必須項目(`schema_version`, `game`, `winner`, `ticks`, `seed`, `destruction_pct`, `money`, `action_count`, `invalid_actions`, `invalid_action_rate`(小数第4位), `damage_dealt`)+ `MetricsRecorder.extras(end_reason)`。

#### MatchModule

| Field | Detail |
|-------|--------|
| Intent | モックと同じ試合ループ規則の段階実行・対戦関数・結果 |
| Requirements | 1.1〜1.6, 9.2, 9.4, 10.3, 11.6 |

**Contracts**: Service [x]

```python
class Match:
    def __init__(self, scenario: str | Scenario, provenance: bool = False) -> None: ...
    tick: int                                   # property
    events: list[dict]                          # property(内部の列そのもの)
    def finished(self) -> bool: ...
    def at_decision_point(self) -> bool: ...
    def observe(self, player: int) -> dict: ...
    def open_decision(self, player: int) -> None: ...
    def record_bot_error(self, player: int, error: BaseException) -> None: ...   # 200 文字で切る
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
    def replay(self) -> list[dict]: ...         # build_replay("clash", seed, ..., {"scenario", "map": {"width", "height"}})

def run_match(bots: Sequence[Bot], scenario: str | Scenario = "basic") -> MatchResult: ...
```
- メソッド・プロパティ・戻り値の形・例外・フックの呼び順とカーソルの扱いはクラクラ型のモックと同じ。違いは内部の `Arena` と、`finish` が終わり方をサマリーと `match_end` に渡すことだけ。

### Bots

#### ScriptBot / Feasibility

| Field | Detail |
|-------|--------|
| Intent | 関数をボットにする。行動が実行可能かを観測とカタログから判定する |
| Requirements | 13.1, 13.4, 15.2 |

**Contracts**: Service [x]

```python
class Bot(Protocol):
    def decide(self, observation: dict) -> dict: ...
    # 任意: on_events(events), on_action_result(result), stop_requested() -> bool

class ScriptBot:
    def __init__(self, decide: Callable[[dict], dict], name: str = "script") -> None: ...
    name: str
    def decide(self, observation: dict) -> dict: ...   # 関数の戻り値をそのまま返す(例外はそのまま伝える)

def can_execute(action: dict, observation: dict, catalog: dict) -> bool: ...
```
- `can_execute`: 形式の誤りは偽、`wait` は真。`build` は 建設範囲(`build_x_range` と観測の `map`)・空き(観測の自分と敵の建物、`map.obstacles`)・建物数の上限(自分のタウンホールのレベルと `town_hall.levels[].limits`)・資金。`upgrade` は 自分の建物にある・最大レベル未満・資金(`levels[].upgrade_cost`)。`train` は 兵舎がある・自分のユニット数+訓練済み+訓練中 < `army_cap`・資金。`deploy` は その種類の訓練済み(`trained_units`、無ければ `trained`)> 0・出撃範囲(`deploy_x_range`)・空き。カタログ・観測に値が無い項目は判定しない(止めない)。
- エンジンを import せず、カタログと観測の辞書だけを使う(エンジンの判定の写し。一致はテストで確かめる)。

#### RuleJa

| Field | Detail |
|-------|--------|
| Intent | クラクラ型の日本語ルール文と契約のルールJSONの相互変換 |
| Requirements | 14.1〜14.6 |

**Responsibilities & Constraints**
- 1行 = 1ルール。形: `<条件>なら<行動>`。空行と `#` で始まる行は無視。条件の書き方はにゃんこ型と同じ(`常に`、`<変数>が<数><比較語>` を `かつ` でつなぐ。数の後ろの `体`・`円` は省略可能。半角・全角の0以上の整数)。
- 座標は `(x,y)`。括弧は半角・全角、区切りは `,`・`、`・`,`。数は0以上の整数。座標は先手(左側)から見たもの。
- 語彙表(唯一の出どころ。拒否のメッセージの「使える語」もここから作る):

| 種類 | 日本語(先頭が正準形) | 契約の値 |
|------|--------|----------|
| 変数 | 資金 / 収入 / tick・経過tick / 自分の基地HP・自分のタウンホールHP / 敵の基地HP・敵のタウンホールHP / 自分のユニット数・味方の数 / 敵の数・敵ユニット数 | `RULE_VARS` の7つ |
| 比較 | 以上 / より多い / 以下 / 未満 / と同じ / と違う | `>=` `>` `<=` `<` `==` `!=` |
| 行動 | `(x,y)に防衛塔を建設` / `(x,y)に鉱山を建設` / `(x,y)に壁を建設` / `(x,y)に兵舎を建設` | build(tower / mine / wall / barracks, x, y) |
| 行動 | 兵士を訓練 / 弓兵を訓練 | train(soldier / archer) |
| 行動 | `(x,y)に兵士を出撃` / `(x,y)に弓兵を出撃` | deploy(soldier / archer, x, y) |
| 行動 | 待機 | wait |

- 強化は語彙に入れない(建物の ID は試合中に決まるため。research.md)。
- 出力: `{"schema_version": SCHEMA_VERSION, "game": "clash", "rules": [...]}`。必ず契約の `validate_rule_bot` を通す。
- 拒否: 行ごとの問題をすべて集め、1つも JSON を出さない。各問題は行番号・その行・問題の語・使える語の一覧(変数/比較/行動/数/座標/書き方)を持つ。
- 逆変換 `render_rules_ja` は正準形で書き、`parse(render(doc)) == doc`。強化の行動・負の値・ゲーム違いは ValueError。

**Contracts**: Service [x]

```python
@dataclass(frozen=True)
class RuleTextIssue:
    line_no: int; line: str; term: str
    kind: Literal["variable", "operator", "action", "number", "coordinate", "syntax"]
    allowed: tuple[str, ...]
    def message(self) -> str: ...

class RuleTextError(ValueError):
    issues: list[RuleTextIssue]

def parse_rules_ja(text: str) -> dict: ...      # 失敗時 RuleTextError
def render_rules_ja(doc: dict) -> str: ...
```

#### RuleBot

| Field | Detail |
|-------|--------|
| Intent | 契約のルールJSONを上から評価し、先手視点の座標を陣営に合わせて返す |
| Requirements | 13.2〜13.6 |

**Contracts**: Service [x]

```python
class RuleBotError(ValueError): ...            # 日本語の理由+契約の検証の詳細

class RuleBot:
    def __init__(self, doc: dict, catalog: dict | None = None, name: str = "rule") -> None: ...
    @classmethod
    def from_text(cls, text: str, catalog: dict | None = None, name: str = "rule") -> "RuleBot": ...
    def decide(self, observation: dict) -> dict: ...
```
- 構築時に `validate_rule_bot` で検証し、不適合・`game` が clash 以外なら `RuleBotError`。
- 変数の対応はにゃんこ型と同じ(`my_unit_count` = `len(my_units)`、`enemy_count` = `len(enemy_units)`)。
- 座標の反転: 観測の `player` が 1 のとき、`build`・`deploy` の x を `map.width − 1 − x` にした行動を作り、それを `can_execute`(catalog があるとき)にかけ、返す。状態を持たず、返す行動は毎回新しい辞書。どれも選ばれなければ `{"action": "wait"}`。

#### Presets

| Field | Detail |
|-------|--------|
| Intent | 既定のボットの登録表 |
| Requirements | 15.1, 15.2 |

**Contracts**: Service [x]

```python
PRESETS: dict[str, Callable[[dict], Bot]]      # 名前 -> (catalog) -> ボット
def make_preset(name: str, catalog: dict) -> Bot: ...   # 無い名前は選べる名前つきの ValueError
```
- すべて `can_execute` で実行できない行動を出さない(出せる行動が無ければ待機)。マップの大きさは観測から読み、座標は陣営から見た座標で計算する(どのシナリオでも動く)。ボットは状態を持ってよいが、乱数を使わない(決定的)。
  - `rush`: 兵舎を最前列に1つ建て、兵士を訓練し続け、出撃範囲の最前列から波状に出撃させる。余れば鉱山1つ。
  - `turtle`: 鉱山を上限まで、タウンホールのまわりに防衛塔と壁、タウンホールを強化。上限に達したら弓兵を貯めて一斉に出撃させる(破壊率を取るため)。
  - `eco`: 鉱山を上限まで建てて強化し、タウンホールを強化して鉱山を増やしてから、兵舎2つで兵士と弓兵を混ぜた大きな波で攻める。
  - `balanced`: 鉱山・兵舎・防衛塔を1つずつ、兵士と弓兵を 1:1 で訓練し、一定数たまったら出撃。迎撃(自陣に来た敵の近くに出撃)も行う。
- ルール型: `rule_sample`: `samples/rule_sample_ja.txt` を `RuleBot.from_text(..., catalog)` で読む(鉱山・兵舎・防衛塔の建設と兵士・弓兵の訓練と出撃)。
- 各戦略の具体的な閾値は実装で決め、バランステストで確かめる。

#### ConvertCli

| Field | Detail |
|-------|--------|
| Intent | ルール文のファイルを JSON ファイルに変換する |
| Requirements | 14.7 |

**Contracts**: Batch [x]

##### Batch / Job Contract
- Trigger: `python game-clash/rules_to_json.py <入力.txt> [-o <出力.json>]`(`-o` が無ければ標準出力)。
- Input / validation: UTF-8(BOM可)。`parse_rules_ja` で変換。
- Output: 成功時は整形した JSON(UTF-8、`ensure_ascii=False`)、終了コード 0。拒否時は日本語の問題一覧を標準エラーに出し、出力ファイルを作らず、終了コード 1。読めない・書けないファイルは終了コード 2。
- Idempotency: 同じ入力から同じ出力。

### arena-interface(契約 0.3)

#### ContractExtensions

| Field | Detail |
|-------|--------|
| Intent | 兵舎・新しい理由を版の方針どおりに足し、省略可能な項目の形を検証する |
| Requirements | 16.1〜16.4 |

**Contracts**: Service [x]

```python
SCHEMA_VERSION = "0.3"
BUILDINGS = ("town_hall", "tower", "mine", "wall", "barracks")
BUILDABLE = ("tower", "mine", "wall", "barracks")
INVALID_REASONS: tuple[str, ...]        # 末尾に "no_barracks", "building_limit"
SUMMARY_PAIR_INTS: tuple[str, ...]      # 末尾に "buildings_destroyed"

def validate_trained_units(value: object, game: str = "clash") -> list[str]: ...  # {UNITS[game] の種類: int >= 0}
def validate_training(value: object, game: str = "clash") -> list[str]: ...       # [{"unit": UNITS[game], "remaining": int >= 0}]
def validate_obstacles(value: object) -> list[str]: ...                           # [[int, int], ...]
```
- `validate_observation` は `trained_units`・`training`・`map.obstacles` があるときだけ形を確かめる。既存のデータ(0.0〜0.2)の検証結果は変わらない(兵舎・新しい理由は語彙の追加なので、旧データに現れない)。
- 文書(`CONTRACT.md`): 版の履歴に 0.3、3. の定数カタログ、12. に `trained_units`・`training`・`obstacles`・`buildings_destroyed` の行を足す。文書テストの `EXTENSIONS` も同時に足す。

### 統合

#### ClashMockFollowUp
- Requirements: 16.5。`ClashArena.act` の `build` で、契約の形式は通ったが自分の表(`BUILD`)に無い建物を `unknown_building` の無効な行動として記録する。既存の入力の試合結果(指紋)は変わらない。

#### PlayConsoleTexts / PlayConsoleEngineSelect

| Field | Detail |
|-------|--------|
| Intent | 新しい語彙の文言、クラクラ型の本物の選択、本物のルールの説明と盤面 |
| Requirements | 16.6, 17.1, 17.3, 17.4 |

**Contracts**: Service [x]

```python
ENGINES = {"battlecats": ("mock", "real"), "clash": ("mock", "real")}
def get_game(name: str, engine: str = "mock") -> GameSpec: ...   # ("clash", "real") は _real_clash()
```
- `_real_clash()`: モックの定義を `dataclasses.replace` し、`run_match`・`SCENARIOS`・`catalog` を `clash_engine` に、方針にモックの方針(`script`・`random`・`wait`)と `PRESETS` の名前(`make_preset(name, catalog(sc)).decide`)を足す。既定の相手は `balanced`。本物は選ばれたときだけ import する。
- 文言: `BUILDING_NAMES["barracks"]` =「兵舎」、`REASON_TEXT["no_barracks"]` =「兵舎がありません」、`REASON_TEXT["building_limit"]` =「この建物は今のタウンホールのレベルではこれ以上建てられません」(カタログと観測から分かるときは「(上限 N)」を補足)。
- ヘルプ: 建設の一覧は `BUILDABLE` の順。カタログの `buildings.<b>` に `levels` があるときは本物の説明(強化費用は建物ごと、兵舎で訓練に時間がかかる、ユニットは壁を壊すか回り込む、ユニット同士も戦う、時間切れは壁を除く破壊率)、無いときは従来の文(モックの出力は不変)。
- 盤面: 兵舎 `B`/`b`、地形 `#`(観測の `map.obstacles`)。記号の凡例に足す。

#### LiveArenaEngineSelect
- Requirements: 17.2, 17.3, 17.4。`_MATCH_CLASSES[("clash", "real")] = clash_engine.Match`。選択肢の一覧(`list_options`)と開始画面は、エンジンが2つになったクラクラ型でも既存の仕組み(にゃんこ型で実装済み)で選べる。既定はモック。
- API Contract(既存の変更なし): `GET /api/options` のクラクラ型に `engines: ["mock", "real"]` と `policies_by_engine["real"]` が出る。`POST /api/match` の `engine: "real"` でクラクラ型の本物の試合。

#### RunnerBuiltins

| Field | Detail |
|-------|--------|
| Intent | 本物のクラクラ型の既定のボットを runner の組み込みボットとして選べるようにする |
| Requirements | 17.5, 17.6 |

**Contracts**: Service [x]
- `paths.NODE_DIRS` に `game-clash` を足す(`clash_engine`・`clash_bots` を読み込める)。
- `BUILTIN["clash"]` に `classic_rush`・`classic_turtle`・`classic_eco`・`classic_balanced`・`classic_rule`(版1)。factory `(seed, seat)` は `clash_bots.make_preset(<元の名前>, clash_engine.catalog("basic"))` を遅延 import で作る(既定のボットは盤面の大きさを観測から読むので、どのシナリオでも動く)。既存の `idle`・`turtle`・`raider` の名前と版は変えない。
- エンジンの割り当ては既存の設定(`runner/config.json` の `{"engines": {"clash": "clash_engine"}}`)で行う(コードの変更なし。`GameAdapter` が `clash_engine` の公開名を確かめられることをテストする)。既定はモックのまま。

## Data Models

### Domain Model
- 集約: 試合(`Arena`)。資金・ユニット・建物・訓練の列と訓練済みの数・マップの版・乱数・記録(イベント・状態・行動)・指標・破壊率の台帳をすべて内部に持ち、外からは `Match` を通してだけ変える。
- 値: `UnitSpec`・`BuildingSpec`・`BuildingLevel`・`TownHallLevel`(不変)、`Scenario`、`CombatRecord`、`TrainingEntry`。
- 不変条件: ユニットと建物の ID は試合内で一意・単調増加(共通の番号)。HP ≥ 0。資金 ≥ 0。1マスに建物は1つまで、地形のマスに建物は無い。陣営ごとの「出撃中+訓練済み+訓練中」≤ army_cap(訓練の時点で確かめる。タウンホールのレベルは下がらない)。種類ごとの建物の数 ≤ 上限(建設の時点で確かめる)。

### Data Contracts & Integration
- 観測・行動・イベント・状態・サマリー・リプレイ・ルールJSONは契約 0.3 の形式。追加項目は上の表のとおりで、ContractExtensions で形を確かめる。
- サマリーの例(抜粋): `{"winner": 1, "ticks": 412, "destruction_pct": [100.0, 37.5], "damage_dealt": [910, 2480], "base_damage_dealt": [560, 1900], "unit_damage_dealt": [350, 580], "buildings_destroyed": [2, 7], "money_spent": [1460, 1720], "resource_efficiency": [0.6233, 1.4419], "unit_stats": [{"soldier": {...}, "archer": {...}}, {...}], "end_reason": "base_destroyed", ...}`
- `destruction_pct` は小数第1位の数値(モックは整数で、壁を含む)。意味の違いは README に記す。

## Error Handling

### Error Strategy
- 試合中のボットの誤り(例外・形式の誤り・実行できない行動)は試合を止めず、待機または無効な行動として記録する(9.1〜9.3)。例外のメッセージは200文字までに切る(モックと同じ)。
- 経路が無いユニットは止まるだけで、試合を止めない(5.6)。
- 試合外の誤り(無いシナリオ・エンジン・プリセット名、ルールJSONの不適合、ルール文の拒否)は、日本語の理由と選べる値つきの `ValueError` 系で即時に失敗させる。
- `Match` の誤用(判断点外の `apply`、同じ陣営の2回目)は `RuntimeError`(モックと同じ)。

### Monitoring
- 記録はイベント・状態・行動・サマリーのみ(ファイル出力は利用者)。由来オン時は全イベントに `cause` を付け、攻撃・破壊・撃破は攻撃者の生成元(出撃・建設の行動番号)にたどれる。

## Testing Strategy
- すべてリポジトリのルートで `python -m unittest discover -s tests/game-clash -p "<file>"` で実行する。`helpers.py` が `arena-interface`・`game-clash`・`game-clash/mock`・`agent-loop/mock` を `sys.path` に足す。テストを先に書き、失敗を確かめてから実装する。

### Unit Tests
- ルール・盤面(`test_rules.py`・`test_grid.py`): カタログの値が定数と一致、モックの項目名(本物に当てはまるもの)が同じ名前、範囲と地形とタウンホールの左右対称、地形が建設範囲・タウンホールと重ならない、両タウンホールの連結(2.1〜2.4, 12.1〜12.3)。
- 経路(`test_pathfinding.py`): 空の盤面で最短、地形を回避、薄い壁は壊して通り厚い壁の列は回り込む(通過の長さで選ぶ)、射程つきのゴール(弓兵は3マス手前で止まる)、経路なしは None、左右反転の盤面で反転した経路(5.3, 5.4, 5.6, 5.7, 6.5)。
- 経済(`test_economy.py`): 収入=基本+鉱山のレベルごとの値、上限で止まる、訓練の列の並行数=兵舎のレベルの合計、兵舎が無いと止まり再建で再開、タウンホールのレベルで上限が変わる(3.3, 3.6, 4.1, 4.2, 4.4)。
- 戦闘(`test_combat.py`): 敵ユニットが射程内なら最優先、兵士は防衛塔を優先、弓兵は最も近い建物、次のマスの壁を攻撃して壊れたら進む、目標が壊れたら選び直し、同時解決で相打ち、実ダメージが残りHPを超えない、撃破者・破壊者の記録、タウンホールは HP 0 で残る、防衛塔が射程内の最も近い敵を攻撃間隔ごとに攻撃、ダメージが ±2割、同じ乱数の状態から同じ結果、反転した盤面で反転した行動(5.1〜5.7, 6.1〜6.5, 8.1, 11.5)。
- 行動(`test_actions.py`): 各行動の有効時の効果(費用・配置・レベル・列・出撃)と、判定順どおりの各理由、形式の誤りの理由(3.1〜3.5, 3.7, 4.1, 4.3〜4.7, 9.1, 9.3)。
- 観測・状態(`test_observation_state.py`): 全観測と全状態が契約(0.3)の検証を通る、`trained_units`・`training`・`map.obstacles`、状態ログの tick の並び、両陣営の観測が同じ時点(10.1〜10.5)。
- 指標(`test_metrics.py`): 指標の合計がイベントの合計と一致、破壊率が壁を除く、丸める前の値で勝敗、引き分け2種、終わり方4種、サマリーが契約の検証を通る(7.1〜7.5, 11.3〜11.5)。
- ボット(`test_script_bot.py`・`test_rule_ja.py`・`test_rule_bot.py`・`test_cli.py`): `can_execute` がエンジンの判定と一致する(ランダムな行動の列で比べる)、ルール文の全語彙・別名・全角・座標の書き方・拒否・往復、ルール型ボットの順序・既定の待機・座標の反転・飛ばし・不適合の拒否、コマンドの終了コード(13.x, 14.x)。

### Integration Tests
- `test_match.py`: 手回しと `run_match` の一致、フックの呼び順、打ち切り(投了・外部)、`finish` の冪等、ボットの例外、行動結果のキー、由来オンの `cause` と由来を除いた一致、リプレイが契約の検証を通りヘッダーに `map`(1.2〜1.7, 9.2, 9.4, 11.6)。
- `test_parity.py`: 同じボット(待機・`ClashScriptPolicy`)とフックでモックと本物を回し、公開名・`Scenario` の項目(モックの項目を含む)・行動結果のキー・フックの呼び順・判断点の tick 列が一致する(1.1, 1.4)。
- `test_determinism.py`: 同じシードで指紋が一致、シード違いでイベントが異なる試合がある、左右を入れ替えた同じボット同士で結果が反転に近い(乱数の揺らぎを除けば反転)、基本シナリオの1試合が2秒以内(8.2〜8.4, 6.5, 15.8)。
- `tests/arena-interface/test_clash_classic_extensions.py`: 0.3 の語彙と版、省略可能な項目の正常・異常、0.0〜0.2 のサンプルと追加項目なしの結果不変(16.1〜16.4)。
- `tests/game-clash_mock/test_contract_0_3.py`: 兵舎の建設が `unknown_building` で試合が続く、既存の指紋が不変(16.5)。
- `tests/play-console/test_clash_engine_select.py`・`tests/live-arena/test_clash_engine_select.py`: 既定はモックで結果不変、`real` で本物の試合とリプレイの検証、本物のヘルプ・盤面(兵舎・地形)・新しい理由の文、既定のボットが方針に出る(16.6, 17.1〜17.4)。
- `tests/runner/test_clash_builtins.py`: `classic_*` が登録され既存の名前と版が不変、`engines` の割り当てで `clash_engine` を読み込み試合が進む(17.5, 17.6)。

### Balance Tests(`test_balance.py`)
- 総当たり: 既定のスクリプト型4種+ルール型1種の異なる組 × シード 1〜10 × 両方の配置。各組の引き分け ≤ 2割(15.3)、各ボットに勝ちと負けが1つ以上・勝率 ≤ 8割(15.4)。
- 同じ構成: 各既定ボットの同士戦 × シード 1〜20。勝敗が付いた試合 ≥ 半数、その中の先手の勝ち 3〜7割(15.5)。
- 待機だけのボット: 全既定ボット × シード 1〜10 × 両配置で既定ボットが勝つ(15.6)。
- ルール対スクリプト: `rule_sample` 対 各スクリプト型 × シード 1〜10 で 8割以上が決着(15.7)。
- 既定ボットの無効な行動のうち 15.2 の理由が 0 件(15.2)。
- 失敗時は組・シード・配置ごとの勝敗表をメッセージに出す。試合の結果は1回だけ計算してテスト間で使い回す。

## Performance & Scalability
- 目標: 基本シナリオ1試合 ≤ 2秒(開発PC)。経路の作り直しはマップの版か目標が変わったときだけ。1tick の目標の選択は ユニット数 × 建物数 程度(各 ≤ 30)。バランステスト一式は数分以内を目安にする。

## Security Considerations
- エンジンはボットのコードを読み込まない。スクリプト型ボットは呼び出し側が渡した関数で、AI生成コードの隔離は runner の責務(steering の方針)。
- ルール文の変換は定義済みの語と数だけを受け付け、評価(`eval` など)を使わない。

## Open Questions / Risks
- 契約の版: 別セッションの stronghold が先に契約へ値を足すと版がぶつかる。先にマージした方を 0.3、後の方を 0.4 にし、版を固定しているテストを直す(マージ順はユーザーが決める)。
- ルール文に強化が無い: 将来、契約のルールの行動に「自分のタウンホールを強化」などを足すかを検討する。
- バランスの初期値は推定。調整はルールの値と既定ボットの閾値だけで行い、調整後の値を README に記す。
