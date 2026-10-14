# Design Document: play-console

## Overview
**Purpose**: Play Console は、AI Bot Arena の開発者が、にゃんこ型・クラクラ型のモックエンジンを、片方の陣営の人間プレイヤーとしてターミナルで遊べるようにする。観測・行動の契約とゲームルールが人間にとって理解しやすいかを、実際の操作体験とプレイ記録で確認できるようにする。

**Users**: AI Bot Arena の開発者が、(1) 対話モードで操作を試す、(2) 疑似プレイモードで自動テストとドキュメント用の実例(プレイ記録)を作る、の2つの流れで使う。

**Impact**: 新しい子ノード `play-console/` を追加する。既存のモックエンジン2つに、(a) ルールの値の公開窓口 `catalog(scenario)`、(b) 行動結果・イベント・中断を任意のボットへ伝えるフック、を足す。にゃんこ型モックの資金上限の切り詰めと `test_unit_limit` を直す。

### Goals
- 人間をボットIF(`decide(observation) -> action`)の一種としてモックエンジンに差し込み、ボット同士の対戦と同じ進行・集計で遊べる
- 判断ごとに、盤面・状態・前回からのイベント要約・選べる操作(説明・コスト・引数)を日本語で示し、操作の直後に結果(成功時の変化/失敗時の理由)を示す
- 疑似プレイで、対話モードと同じ画面出力を最後まで流し、決定論的なプレイ記録を保存する
- `python -m unittest discover -s tests/play-console -p "test_*.py"` で独立して検証できる

### Non-Goals
- 本物のゲームエンジン、LLM接続、GUI、Minecraft、ネットワーク対戦
- 画面の再描画・色付け・カーソル制御(出力は追記のみ)
- ゲームルールの変更(資金上限の切り詰めの修正を除く)や、コンソール側での行動の有効判定

## Boundary Commitments

### This Spec Owns
- `play-console/` 配下のすべて: コンソール本体(パッケージ `play_console`)、起動スクリプト、操作ガイド(README)、実例の入力スクリプトとプレイ記録
- 日本語のメッセージカタログ(行動・ユニット・建物・無効理由・イベントの日本語表現)
- 人間の入力を契約の行動に組み立てる規則(番号・コマンド・引数の解釈)と、盤面・状態の文字描画
- 両モックエンジンの「ボット通知フック」と `catalog(scenario)` の契約(本 spec で定義し、モックに実装する)
- にゃんこ型モックの収入加算の修正と、`test_unit_limit` の修正
- `tests/play-console/`(テストとREADME)、および両モックのテストフォルダに追加するフック・カタログのテスト

### Out of Boundary
- ゲームの計算(移動、攻撃、勝敗、資金、行動の有効/無効の判定)。モックエンジンが持ち、コンソールは再実装しない
- 契約そのもの(`arena-interface` の行動・イベント・無効理由の定義、リプレイ形式)の変更
- ダミーエージェントの方針の追加・変更(`agent-loop/mock` の既存方針をそのまま使う)
- 本実装エンジン(`game-battlecats/`、`game-clash/` 直下)へのフック導入
- クラクラ型モックの資金上限の挙動(同じ切り詰めがあるが、本 spec では変えない)
- リプレイ再生・表示コマンド(minecraft-mock の責務)

### Allowed Dependencies
- `arena-interface`: `arena_interface.validate`(`ACTIONS`、`UNITS`、`BUILDABLE`、`INVALID_REASONS`、`EVENTS`、`COMMON_EVENTS`、`validate_action`)、`arena_interface.replay.write_jsonl`
- `game-battlecats/mock`(`battlecats_mock`): `run_match`、`SCENARIOS`、`Scenario`、`catalog`
- `game-clash/mock`(`clash_mock`): `run_match`、`SCENARIOS`、`Scenario`、`catalog`
- `agent-loop/mock`(`agent_mock`): `AgentMock`、`ThresholdPolicy`、`RandomPolicy`、`ClashScriptPolicy`、`FixedPolicy`
- Python 3.10+ 標準ライブラリのみ(`argparse`、`dataclasses`、`io`、`sys`、`pathlib`、`json`)
- 依存の向きは一方向: 契約 → モック → play-console。モックは play-console を import しない
- `minecraft-world/mock` には依存しない(描画は自前。research.md 参照)

### Revalidation Triggers
- `arena-interface` の `ACTIONS` / `UNITS` / `BUILDABLE` / `INVALID_REASONS` / `EVENTS` の追加・変更(メッセージカタログの網羅テストが失敗して検知する)
- モックの観測の形、`catalog(scenario)` のキー、フックのメソッド名・引数の変更
- モックの `run_match` の判断順序(p=0 → p=1)や判断間隔の変更(イベントの区切り方が変わる)
- `agent_mock` の方針のクラス名・引数の変更
- 本実装エンジンにフックを入れる場合は、本 spec のフック契約に合わせる(または本 spec を改訂する)

## Architecture

### Existing Architecture Analysis
- モックの `run_match(bots, scenario)` は、`tick % interval == 0` のたびに両陣営の観測を作り、p=0, 1 の順に `decide` → `act` を呼ぶ。`act` は `actions` に `{tick, player, action, valid, reason}` を、無効時は `invalid_action` イベントを積む。`decide` の例外は `bot_error` にして待機に置き換える
- ノード間は契約の形式でやり取りし、テストは `tests/<node>/` で各ファイルが `sys.path` にノードのフォルダを足して import する(既存パターンに従う)
- 技術的負債: にゃんこ型の収入加算 `min(1000, money + income)` が初期資金を切り詰める(要件 12 で修正)

### Architecture Pattern & Boundary Map
人間を「ボットの一種」として差し込み、エンジンからは任意フックで結果を受け取る。ゲーム差分は GameSpec に閉じ込める。

```mermaid
graph TB
    Cli --> Session
    Session --> GameRegistry
    Session --> HumanBot
    Session --> Screen
    HumanBot --> InputSource
    HumanBot --> Commands
    HumanBot --> Render
    HumanBot --> Messages
    HumanBot --> Screen
    InputSource --> Commands
    Commands --> GameRegistry
    Commands --> Contract
    Render --> GameRegistry
    Messages --> Contract
    GameRegistry --> BattlecatsMock
    GameRegistry --> ClashMock
    GameRegistry --> AgentMock
    BattlecatsMock --> Contract
    ClashMock --> Contract
    BattlecatsMock -.->|hooks| HumanBot
    ClashMock -.->|hooks| HumanBot
```

**Architecture Integration**:
- Selected pattern: 人間ボット+エンジンの任意フック(research.md の Option A)。`run_match` の進行と集計をそのまま使い、二重計算を避ける
- Domain/feature boundaries: ゲームごとの差分(エンジン、カタログ、操作一覧、コマンド解釈、描画、方針)は `GameSpec` に集約。人間ボット・セッション・入力源・画面出力はゲーム共通
- Existing patterns preserved: ボットIF(`decide`)、契約の検証(`validate_action`)、リプレイ(`MatchResult.replay()` → `write_jsonl`)、テストの `sys.path` 方式
- New components rationale: 下記 Components 参照。各部品は1つの責務に限る
- Steering compliance: 標準ライブラリのみ、ノード間は契約経由、テストはプロジェクトから独立

**Dependency direction (play_console 内)**: `bootstrap` → `messages` → `games` → `commands` → `render` → `console_io` → `inputs` → `human` → `session` → `cli`。各モジュールは左側のモジュールだけを import する(`console_io` は他に依存しない)。逆向きの import はレビューで誤りとして扱う。

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| CLI | Python 3.10+ 標準ライブラリ(`argparse`) | 起動オプションの解釈、対話・疑似プレイの切り替え | 開発環境は Python 3.14 |
| Engine | 既存モック `battlecats_mock` / `clash_mock` | 試合の進行・計算・集計 | フックと `catalog` を追加 |
| Opponent / Autopilot | 既存 `agent_mock` の方針 | 相手陣営、自動操縦 | 変更なし |
| Data / Storage | テキスト(UTF-8)、リプレイ(JSONL、契約形式) | プレイ記録、リプレイ | `arena_interface.replay.write_jsonl` |
| Runtime | Windows の PowerShell(UTF-8) | 実行環境 | 標準出力を UTF-8(errors=replace)に設定 |

## File Structure Plan

### Directory Structure
```
play-console/
├── README.md                    # 操作ガイド(役割・依存・起動方法・各ゲームの操作一覧・無効条件・画面の見方・PowerShell設定)
├── play.py                      # 起動スクリプト: 自分のフォルダを sys.path に足して play_console.cli.main() を呼ぶ
├── examples/
│   ├── battlecats_input.txt     # にゃんこ型の実例の入力スクリプト
│   ├── battlecats_transcript.txt# 上の入力で疑似プレイしたプレイ記録(生成物、テストで一致を確認)
│   ├── clash_input.txt          # クラクラ型の実例の入力スクリプト
│   └── clash_transcript.txt     # 同上
└── play_console/
    ├── __init__.py              # パッケージ説明と公開名(main)
    ├── __main__.py              # python -m play_console → cli.main()
    ├── bootstrap.py             # リポジトリのルートを探し、契約・モック・ダミーエージェントのフォルダを sys.path に足す
    ├── messages.py              # 日本語カタログ: 名前、操作の説明、無効理由の説明、イベントの要約
    ├── games.py                 # GameSpec と登録表(battlecats / clash): エンジン、シナリオ、catalog、相手・自動操縦の方針
    ├── commands.py              # 操作一覧(MenuItem)の生成、入力の解釈(番号・コマンド・引数)、行動→コマンド文字列の変換
    ├── render.py                # 観測 → 盤面・状態・凡例・ユニット/建物一覧のテキスト
    ├── console_io.py            # Screen(画面とプレイ記録への同時出力)、標準出力の UTF-8 設定
    ├── inputs.py                # 入力源: ConsoleInput / ScriptInput / AutopilotInput / ChainedInput
    ├── human.py                 # HumanBot: decide と3つのフック(on_events / on_action_result / stop_requested)
    ├── session.py               # 1試合の実行: 開始表示、run_match、残りイベント、結果表示、リプレイ保存
    └── cli.py                   # 引数の解釈と検証、モードの決定、session の呼び出し、終了コード

tests/play-console/
├── README.md                    # テストの対象・構成・実行方法
├── helpers.py                   # sys.path の設定と、疑似プレイを StringIO で回す共通関数
├── test_bootstrap.py            # パッケージ import でノードが import できること
├── test_games.py                # ゲーム定義の登録表(シナリオ・方針・カタログ・不正名)
├── test_messages.py             # カタログが契約を網羅すること、無効理由の説明の値埋め込み、要約、結果、ヘルプ
├── test_commands.py             # 操作一覧、入力の解釈、引数の促し、validate_action 適合、format_command
├── test_render.py               # 盤面・状態・凡例の描画
├── test_console_io.py           # Screen の二重出力、UTF-8 と置換の設定
├── test_inputs.py               # 入力源(スクリプトのエコー、自動操縦、連結、終端)
├── test_human.py                # HumanBot とフックの受け取り、結果・イベント要約の表示
├── test_session.py              # 疑似プレイの通し(両ゲーム)、決定論、投了、入力終端、スクリプト切れ、リプレイ保存
├── test_cli.py                  # 引数の検証、エラー表示、プレイ記録ファイル(UTF-8)
└── test_examples.py             # 実例のプレイ記録を再生成して一致を確認
```

### Modified Files
- `game-battlecats/mock/battlecats_mock/engine.py` — 定数化(`MONEY_CAP`、`INCOME_EVERY`、`UPGRADE_INCOME_COST`、`UPGRADE_INCOME_STEP`)、収入加算の切り詰め修正、`catalog(scenario)`、`run_match` へのフック、`MatchResult.stopped_by`
- `game-battlecats/mock/battlecats_mock/__init__.py` — `catalog` を公開
- `game-clash/mock/clash_mock/engine.py` — 定数化(`UPGRADE_COST_PER_LEVEL`、`UPGRADE_HP_GAIN`、`MINE_INCOME`、`INCOME_EVERY`、`MONEY_CAP`)、`build_x_range(width, player)`(`_own_half` が使う)、`upgrade_cost(level)`、`catalog(scenario)`、`run_match` へのフック、`MatchResult.stopped_by`
- `game-clash/mock/clash_mock/__init__.py` — `catalog` を公開
- `tests/game-battlecats_mock/test_mock.py` — `test_unit_limit` のシナリオの基地HPを十分大きくする。フック・カタログ・資金上限のテストを追加
- `tests/game-clash_mock/test_mock.py` — フック・カタログのテストを追加
- `tests/README.md` — `tests/play-console/` の行を追記(フォルダ命名の例外なし: ノード名がそのまま)

## System Flows

### 判断1回分の流れ(人間が先手の場合)
```mermaid
sequenceDiagram
    participant Engine as run_match
    participant Human as HumanBot
    participant Input as InputSource
    participant Screen
    participant Opp as Opponent
    Engine->>Human: on_events since last result
    Engine->>Human: decide observation
    Human->>Screen: events summary board status menu
    loop until an action is confirmed
        Human->>Input: read prompt
        Input-->>Human: line
        Human->>Screen: help status or parse error
    end
    Human-->>Engine: action
    Engine->>Human: stop_requested
    Engine->>Engine: act
    Engine->>Human: on_action_result
    Human->>Screen: result message
    Engine->>Opp: decide observation
    Engine->>Engine: act and step until next decision
```

- 判断の機会を消費しない入力(ヘルプ、状態表示、解釈できない入力、引数入力の取り消し)は `decide` 内のループで処理する
- 投了は `decide` が待機を返し `stop_requested()` が真になる。エンジンは `act` を呼ばずにループを抜け、通常どおり集計して `MatchResult(stopped_by=p)` を返す
- 試合終了後、セッションは `MatchResult.events` のうち人間ボットがまだ受け取っていない末尾(最後の判断以降の攻撃や `match_end`)を要約して表示する

### 入力の解釈(1行)
```mermaid
graph TB
    Line --> Meta{help status quit}
    Meta -->|yes| NoConsume
    Line --> Number{menu number}
    Line --> Command{command word}
    Number --> NeedArgs{args missing}
    Command --> NeedArgs
    NeedArgs -->|yes| Prompt
    Prompt --> NeedArgs
    NeedArgs -->|no| Validate
    Validate -->|errors| NoConsume
    Validate -->|ok| Action
    Line -->|unknown| NoConsume
```

## Requirements Traceability

| Requirement | Summary | Components | Interfaces | Flows |
|-------------|---------|------------|------------|-------|
| 1.1, 1.2, 1.3 | ゲーム・陣営・条件・相手の指定 | Cli, GameRegistry, Session | `cli.main`, `GameSpec.make_scenario`, `GameSpec.make_policy` | — |
| 1.4 | 既定値 | Cli, GameRegistry, README | `GameSpec.default_*` | — |
| 1.5 | 不正な指定のエラー | Cli | `cli.main` の終了コード2 | — |
| 1.6 | 開始時の条件表示 | Session | `run_session` | — |
| 2.1, 2.2, 2.3, 2.4, 2.5, 2.6 | 盤面・状態・一覧・凡例 | Render | `render_turn` | 判断1回分 |
| 2.7 | 観測だけから描く | Render | `render_turn(obs, cat)` | — |
| 3.1 | 操作一覧 | Commands, Messages | `build_menu` | 判断1回分 |
| 3.2, 3.3, 3.4 | 番号・コマンド・引数の促し | Commands, HumanBot, InputSource | `parse_line`, `ArgRequest` | 入力の解釈 |
| 3.5 | 解釈できない入力 | Commands, HumanBot | `ParseError` | 入力の解釈 |
| 3.6 | validate_action 適合・1判断1行動 | Commands, HumanBot | `parse_line` → `validate_action` | 入力の解釈 |
| 3.7 | 有効判定はエンジンに委ねる | HumanBot, Engine hooks | `on_action_result` | 判断1回分 |
| 4.1, 4.2, 4.3, 4.5 | 結果の通知 | HumanBot, Messages | `ActionResult`, `describe_result` | 判断1回分 |
| 4.4 | 全行動・全無効理由の説明 | Messages | `ACTION_TEXT`, `REASON_TEXT` | — |
| 5.1–5.5 | イベント要約 | HumanBot, Messages, Engine hooks | `on_events`, `summarize_events` | 判断1回分 |
| 5.6 | 全イベントの要約表現 | Messages | `EVENT_TEXT` | — |
| 6.1, 6.3 | ヘルプ・状態表示 | HumanBot, Messages, Render | `help_text`, `render_turn` | 入力の解釈 |
| 6.2, 6.4 | 投了・入力終端 | HumanBot, InputSource, Engine hooks | `stop_requested`, `InputEnded` | 判断1回分 |
| 7.1, 7.2 | 結果表示 | Session, Messages | `describe_summary` | — |
| 7.3, 7.4, 7.5 | リプレイ保存 | Session | `save_replay` | — |
| 8.1, 8.3 | スクリプト入力とエコー | ScriptInput, Screen | `InputSource.read` | — |
| 8.2 | 自動操縦 | AutopilotInput, Commands | `format_command` | — |
| 8.4 | スクリプト切れ | ChainedInput | `InputSource.read` | — |
| 8.5 | プレイ記録の保存 | Screen, Cli | `Screen(record=...)` | — |
| 8.6 | 決定論 | Session, 全体 | — | — |
| 8.7 | 入力待ちで止まらない | ScriptInput, AutopilotInput, Session | 疑似プレイで ConsoleInput を使わない | — |
| 9.1, 9.4 | 日本語表示・半角の盤面 | Messages, Render | — | — |
| 9.2, 9.3 | UTF-8 と置換 | ConsoleIO | `configure_stdio` | — |
| 10.1 | ボットIFで渡す | HumanBot | `decide` | 判断1回分 |
| 10.2, 10.3 | 二重計算しない・値はエンジンから | GameRegistry, Engine catalog | `catalog(scenario)` | — |
| 10.4, 10.5 | フック追加で既存結果不変 | Engine hooks | `run_match` | — |
| 11.1, 11.5 | 操作ガイド・テストREADME | README(play-console, tests/play-console) | — | — |
| 11.2, 11.3, 11.4 | 実例とその再現 | examples, test_examples | `run_session` | — |
| 12.1–12.4 | ユニット上限テストの修正 | Battlecats engine, test_mock | `MONEY_CAP` | — |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies (P0/P1) | Contracts |
|-----------|--------------|--------|--------------|--------------------------|-----------|
| Engine hooks + catalog | Mock engines | 行動結果・イベント・中断を任意ボットへ通知し、ルールの値を公開する | 3.7, 4.1, 5.1, 6.2, 10.2–10.5 | arena-interface (P0) | Service, Event |
| Battlecats money fix | Mock engine | 収入加算で資金を減らさない | 12.1–12.4 | — | State |
| GameRegistry (`games.py`) | Console core | ゲームごとの差分を `GameSpec` にまとめる | 1.1–1.5, 8.2, 10.3 | mocks (P0), agent_mock (P0) | Service |
| Messages (`messages.py`) | Console core | 日本語カタログと文章化 | 4.1–4.5, 5.1–5.6, 6.1, 7.1, 9.1 | arena-interface (P0) | Service |
| Commands (`commands.py`) | Console core | 操作一覧と入力→行動の解釈 | 3.1–3.6, 8.2 | GameRegistry (P0), validate_action (P0) | Service |
| Render (`render.py`) | Console UI | 観測→盤面・状態テキスト | 2.1–2.7, 6.3, 9.4 | GameRegistry (P1) | Service |
| ConsoleIO (`console_io.py`) | Console UI | 画面とプレイ記録への出力、UTF-8 設定 | 8.3, 8.5, 9.2, 9.3 | — | Service |
| InputSource (`inputs.py`) | Console input | 入力行の供給(対話・スクリプト・自動操縦・連結) | 6.4, 8.1–8.4, 8.7 | Commands (P1), ConsoleIO (P1) | Service |
| HumanBot (`human.py`) | Console core | ボットIFとフックの受け手 | 3.2–3.7, 4.*, 5.*, 6.*, 10.1 | 上記すべて (P0) | Service, State |
| Session (`session.py`) | Console app | 1試合の実行と結果・リプレイ | 1.6, 7.1–7.5, 8.6 | HumanBot (P0), GameRegistry (P0) | Batch |
| Cli (`cli.py`, `__main__.py`, `play.py`, `bootstrap.py`) | Console app | 起動・引数検証・モード決定 | 1.1–1.5, 8.1, 8.2, 8.5, 9.2 | Session (P0) | Service |
| Docs & examples | Docs | 操作ガイド、実例、テストREADME | 11.1–11.5 | Session (P1) | — |

### Mock engines

#### Engine hooks + catalog(両モック共通の契約)

| Field | Detail |
|-------|--------|
| Intent | 人間ボットへの通知と、ルールの値の公開 |
| Requirements | 3.7, 4.1, 5.1, 6.2, 10.2, 10.3, 10.4, 10.5 |

**Responsibilities & Constraints**
- `run_match(bots, scenario)` の署名・戻り値の形は変えない。`MatchResult` に `stopped_by: int | None = None` を足す(既定値で互換)
- フックは `getattr(bot, name, None)` で探し、なければ何もしない。フックの例外はエンジンで捕まえない
- フックで渡すイベントは、エンジンのイベント列を、陣営ごとに重複・欠落なく先頭から順に分けたもの(下記の不変条件)
- `act` と `catalog` は同じ定数・関数を使う(リテラルの重複を残さない)

**Contracts**: Service [x] / Event [x]

##### Service Interface
```python
from typing import TypedDict, Protocol, Any

class ActionResult(TypedDict):
    tick: int
    player: int
    action: dict[str, Any]       # エンジンが記録した行動(actions[-1]["action"])
    valid: bool
    reason: str                  # "ok" または INVALID_REASONS の1つ
    money_before: int
    money_after: int
    events: list[dict[str, Any]] # この act が記録したイベント(invalid_action を含む)

class NotifiableBot(Protocol):  # すべて任意。decide だけのボットも従来どおり動く
    def decide(self, obs: dict[str, Any]) -> dict[str, Any]: ...
    def on_events(self, events: list[dict[str, Any]]) -> None: ...
    def on_action_result(self, result: ActionResult) -> None: ...
    def stop_requested(self) -> bool: ...

def catalog(scenario: "Scenario | str") -> dict[str, Any]: ...
```

`run_match` の判断ループ(陣営 p ごと)の順序:
1. `on_events(events[cursor[p]:])` を呼び、`cursor[p] = len(events)` とする
2. `decide(obs[p])`(例外時は従来どおり `bot_error` → 待機)
3. `stop_requested()` が真なら、`act` を呼ばずに `stopped_by = p` として判断ループと試合ループを抜ける
4. `n0 = len(events)`、`m0 = money[p]` を記録して `act(p, action)`
5. `on_action_result(ActionResult(..., events=events[n0:]))` を呼び、`cursor[p] = len(events)` とする

- Preconditions: `bots` は2要素。フックを持つボットは例外を投げない
- Postconditions: フックを持たないボットだけの試合では、`events` / `states` / `summary` / `actions` が追加前と完全に同じ。中断時も終了処理(最後の状態ログ、`summary`、`match_end` イベント)は通常どおり行い、`match_end` に `stopped_by` を追加フィールドとして載せる
- Invariants: ある陣営が `on_events` と `on_action_result` で受け取ったイベントを順に連結すると、`events[0:cursor[p]]` に一致する(重複・欠落なし)

`catalog(scenario)` の内容(値はすべてエンジンの定数・関数から作る):

| キー | にゃんこ型 | クラクラ型 |
|------|-----------|-----------|
| `game` | `"battlecats"` | `"clash"` |
| `money_cap`, `income_every` | 1000, 5 | 1000, 5 |
| `max_ticks`, `interval` | シナリオの値 | シナリオの値 |
| `units` | `{name: {cost, hp, speed, base_damage}}` | `{name: {hp, damage, range, train_cost}}` |
| `unit_limit` | 30 | — |
| `upgrade_income` | `{cost: 200, step: 5, cap: 30}` | — |
| `lane_length`, `base_attack_every` | 100, 5 | — |
| `buildings` | — | `{name: {hp, cost}}`(建設可能な3種)、`town_hall_hp` |
| `upgrade` | — | `{cost_per_level: 50, max_level: 3, hp_gain: 20}` |
| `mine_income` | — | 5 |
| `tower` | — | `{damage, range, every}` |
| `map` | — | `{width, height}` |
| `build_x_range` | — | `[[x0, x1], [x0, x1]]`(陣営ごとの建設可能な x の範囲。`build_x_range(width, p)` から) |

**Implementation Notes**
- Integration: クラクラ型の `_own_half` は `build_x_range` を使う形に置き換える。`upgrade` のコストは `upgrade_cost(level)` を使う
- Validation: 既存のモックのテスト全件、フックなしの試合のイベント列が追加前と同じであること(固定シナリオの期待値と比較)、イベント分割の不変条件、中断時の `MatchResult` とリプレイの契約適合をテストする
- Risks: 判断順序(p=0 → p=1)が変わるとイベントの区切りが変わる(Revalidation Triggers に記載)

#### Battlecats money fix
- 収入加算を「`money < MONEY_CAP` のときだけ `min(MONEY_CAP, money + income)` にする。上限以上の資金は変えない」に改める(12.1)
- `test_unit_limit` のシナリオを `Scenario("rich", seed=1, max_ticks=300, start_money=3000, base_hp=1_000_000)` にする(12.2)。実測で、召喚ちょうど30体、tick 150 から `unit_limit`(research.md)
- 既存シナリオでは資金が1000を超えないため、結果は変わらない(12.3)。テストで basic/short/decisive の `summary` が修正前の値と一致することを確認する

### Console core

#### GameRegistry (`games.py`)

| Field | Detail |
|-------|--------|
| Intent | ゲームごとの差分(エンジン・シナリオ・カタログ・方針)を1つの定義にまとめる |
| Requirements | 1.1, 1.2, 1.3, 1.4, 1.5, 8.2, 10.3 |

**Contracts**: Service [x]

```python
@dataclass(frozen=True)
class GameSpec:
    name: str                       # "battlecats" | "clash"
    title: str                      # "にゃんこ型" | "クラクラ型"
    run_match: Callable[[list, Any], Any]
    scenarios: dict[str, Any]       # エンジンの SCENARIOS
    default_scenario: str           # "basic"
    policies: dict[str, Callable[[Any], Callable[[dict], dict]]]  # 名前 → (scenario → 方針)
    default_opponent: str           # battlecats: "threshold", clash: "script"
    def make_scenario(self, name: str, seed: int | None, max_ticks: int | None) -> Any: ...  # dataclasses.replace
    def make_policy(self, name: str, scenario: Any, player: int) -> Callable[[dict], dict]: ...
    def catalog(self, scenario: Any) -> dict[str, Any]: ...

GAMES: dict[str, GameSpec]
```
- 方針の登録: にゃんこ型 `threshold`(ThresholdPolicy)、`random`(RandomPolicy、seed=シナリオのseed+陣営)、`spawn`(FixedPolicy 剣士召喚)、`wait`。クラクラ型 `script`(ClashScriptPolicy)、`random`(RandomPolicy clash、マップの幅・高さ)、`wait`
- 相手は `AgentMock(policy)` で包む。自動操縦は方針の関数をそのまま使う
- 不正な名前は `KeyError` ではなく、選べる名前の一覧を持つ `ValueError` を投げる(Cli が表示)

#### Messages (`messages.py`)

| Field | Detail |
|-------|--------|
| Intent | 契約の語彙に対応する日本語カタログと、結果・イベント・サマリーの文章化 |
| Requirements | 4.1, 4.2, 4.3, 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 6.1, 7.1, 7.2, 9.1 |

**Contracts**: Service [x]

```python
UNIT_NAMES: dict[str, dict[str, str]]       # game → unit → 日本語名(剣士・盾兵・弓兵 / 兵士・弓兵)
BUILDING_NAMES: dict[str, str]              # タウンホール・防衛塔・鉱山・壁
ACTION_TEXT: dict[str, dict[str, str]]      # game → action → 日本語の説明(召喚、収入アップ、待機、建設、強化、訓練、出撃)
REASON_TEXT: dict[str, str]                 # INVALID_REASONS → 説明テンプレート(値は str.format の名前つき引数)
EVENT_TEXT: dict[str, dict[str, str]]       # game → event(EVENTS[game] と COMMON_EVENTS)→ 要約テンプレート

def side_label(player: int, me: int) -> str: ...            # "あなた" | "相手"
def describe_result(game: str, result: ActionResult, obs: dict, cat: dict) -> str: ...
def describe_invalid(game: str, reason: str, action: dict, obs: dict, cat: dict, money: int) -> str: ...
def summarize_events(game: str, events: list[dict], me: int) -> list[str]: ...
def describe_summary(game: str, summary: dict, me: int, stopped_by: int | None) -> list[str]: ...
def help_text(game: str, cat: dict, obs: dict | None) -> str: ...
```
- `describe_result`: 有効時は `result.events` の主イベント(spawn/upgrade_income/build/upgrade/train/deploy)から「剣士を召喚しました(ID 3)。資金 150→100」のように書く。待機は「待機しました」
- `describe_invalid` の値の埋め込み(4.3): `insufficient_money` → 必要額(カタログのコスト。クラクラ型の強化は観測の建物レベルと `upgrade.cost_per_level`)と所持額(`money_before`)、`unit_limit` → `unit_limit`、`income_cap` → `upgrade_income.cap`、`out_of_bounds` → `build_x_range` と `map`、`max_level` → `upgrade.max_level`。値が得られない場合は値なしの文で出す
- `summarize_events`: 陣営(あなた/相手)× 種類でまとめる。`hit` / `base_hit` は件数と合計ダメージ(`base_hit` は最後の `hp` も)、それ以外は同一文を「×n」でまとめる。空なら「(前回の判断から、出来事はありません)」
- テンプレートは契約の全キーを網羅する(テストで `validate.py` の定数と突き合わせる)

#### Commands (`commands.py`)

| Field | Detail |
|-------|--------|
| Intent | 操作一覧の生成と、入力行から契約の行動への解釈 |
| Requirements | 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 8.2 |

**Contracts**: Service [x]

```python
@dataclass(frozen=True)
class MenuItem:
    number: int                 # ゲームごとに固定(観測で選べない行動の番号は欠番として表示しない)
    action: str                 # 契約の行動名
    fixed: dict[str, Any]       # 例 {"unit": "swordsman"}
    args: tuple[str, ...]       # 不足時に促す引数名("x", "y", "building_id")
    command: str                # 例 "spawn swordsman", "build tower <x> <y>"
    label: str                  # 例 "剣士を召喚(50円)"

@dataclass(frozen=True)
class ArgRequest:               # 引数が不足しているときの「次に聞くこと」
    item: MenuItem
    filled: dict[str, Any]
    name: str
    prompt: str                 # 例 "x座標(建設できるのは 0〜9)"

class Meta(Enum): HELP, STATUS, QUIT

ParseOutcome = dict[str, Any] | ArgRequest | Meta     # 行動 / 引数の促し / メタコマンド
class ParseError(ValueError): ...                      # 日本語の理由を持つ

def build_menu(game: str, obs: dict, cat: dict) -> list[MenuItem]: ...
def parse_line(game: str, line: str, menu: list[MenuItem], obs: dict, cat: dict) -> ParseOutcome: ...
def fill_arg(req: ArgRequest, line: str, obs: dict, cat: dict) -> ParseOutcome: ...   # 空行は ParseError("取り消しました")
def format_command(game: str, action: dict) -> str | None: ...                        # 自動操縦用。変換不能なら None
```
- 操作一覧(固定番号): にゃんこ型 1 剣士を召喚 / 2 盾兵を召喚 / 3 弓兵を召喚 / 4 収入アップ / 5 待機。クラクラ型 1 防衛塔を建設 / 2 鉱山を建設 / 3 壁を建設 / 4 建物を強化 / 5 兵士を訓練 / 6 弓兵を訓練 / 7 兵士を出撃 / 8 弓兵を出撃 / 9 待機。コストと補足(収入+5・上限30、強化は 50×現在のレベル、出撃は訓練済み n 体)はカタログと観測から作る
- コマンド: `spawn <unit>`、`upgrade`(にゃんこ型)、`build <building> <x> <y>`、`upgrade <建物ID>`、`train <unit>`、`deploy <unit> <x> <y>`、`wait`(両方)。ユニット・建物は契約の英語名と日本語名のどちらでも受け付ける。メタコマンドは `help`/`h`/`?`、`status`/`s`、`quit`/`q`
- 行動を返す前に `validate_action(action, game)` を必ず通し、エラーなら `ParseError`(3.6)。資金・範囲などのゲーム状態による判定はしない(3.7)
- 引数の促しの候補(3.4): x は `map` と `build_x_range`(出撃は盤面全体)、y は `0〜height-1`、`building_id` は観測の自分の建物の一覧

### Console UI

#### Render (`render.py`) — summary only
- `render_turn(game: str, obs: dict, cat: dict, me: int) -> str`: 見出し(tick / max_ticks、陣営)、盤面、凡例、状態(資金・収入・基地HP、クラクラ型は訓練済み数)、ユニット一覧、建物一覧(クラクラ型)を返す。入力は観測とカタログだけ(2.7)
- にゃんこ型: レーン長100を50列に写す(`col = min(49, int(position * 50 / 101))`、viewer と同じ写像)。自分=大文字、相手=小文字、剣士 S / 盾兵 D / 弓兵 A、同じ列に2体以上は `*`。左端・右端に「先手基地」「後手基地」と、どちらが自分かを表示
- クラクラ型: 上に x の目盛り2行(十の位・一の位)、左に y の目盛り。建物 H/T/M/W・ユニット S/A(自分=大文字、相手=小文字、重なりは `*`)。空きマスは自分の建設可能範囲を `.`、それ以外を `,` で描く
- 盤面は半角英数字と記号のみ(9.4)。凡例は日本語

#### ConsoleIO (`console_io.py`)

**Contracts**: Service [x]

```python
def configure_stdio() -> None: ...   # sys.stdout / sys.stderr を reconfigure(encoding="utf-8", errors="replace")。reconfigure がなければ何もしない

class Screen:
    def __init__(self, out: TextIO, record: TextIO | None = None) -> None: ...
    def write(self, text: str) -> None: ...        # 画面とプレイ記録の両方へ
    def line(self, text: str = "") -> None: ...    # write(text + "\n")
    def record_only(self, text: str) -> None: ...  # プレイ記録だけへ(対話入力の写し)
```
- プレイ記録のファイルは Cli が `open(path, "w", encoding="utf-8", newline="\n")` で開いて `record` に渡す(8.5)
- 画面とプレイ記録には、実行環境に依存する値(時刻、絶対パス)を出さない(8.6)

### Console input

#### InputSource (`inputs.py`)

**Contracts**: Service [x]

```python
class InputEnded(Exception): ...     # 入力の終端

@dataclass(frozen=True)
class InputContext:
    game: str
    obs: dict
    stage: str                        # "menu" | "arg" | "confirm" | "replay"

class InputSource(Protocol):
    def read(self, prompt: str, ctx: InputContext, screen: Screen) -> str: ...  # プロンプト表示とエコーも担う

class ConsoleInput:     # prompt を表示し stdin から1行。端末が表示済みの入力は screen.record_only で記録へ。EOF で InputEnded
class ScriptInput:      # 行のリスト(UTF-8 ファイルから)。prompt+行を screen へエコー。空白行・"#" で始まる行は読み飛ばす。尽きたら InputEnded
class AutopilotInput:   # stage=="menu" で policy(obs) → format_command。None なら "wait"。confirm/replay では "n"/""
class ChainedInput:     # 先頭の入力源が InputEnded を投げたら、通知を1行表示して次の入力源へ切り替える
```
- 疑似プレイの構成(8.4): `--script` だけ → `ChainedInput([ScriptInput, AutopilotInput(wait)])`、`--script` と `--autopilot` → `ChainedInput([ScriptInput, AutopilotInput(policy)])`、`--autopilot` だけ → `AutopilotInput(policy)`。切り替え時に「(入力スクリプトが終わりました。以降は自動操縦(<名前>)で進めます)」を表示
- 疑似プレイでは `ConsoleInput` を使わない(8.7)
- エコーは対話モードで端末に表示される形(プロンプト+入力+改行)と同じにする(8.3)

### Console core

#### HumanBot (`human.py`)

| Field | Detail |
|-------|--------|
| Intent | 人間の入力をボットIFに載せ、フックで受けた結果とイベントを表示する |
| Requirements | 2.1–2.6, 3.2–3.7, 4.1–4.5, 5.1–5.5, 6.1–6.4, 10.1 |

**Contracts**: Service [x] / State [x]

```python
class HumanBot:
    def __init__(self, game: GameSpec, cat: dict, me: int, inp: InputSource, screen: Screen) -> None: ...
    def decide(self, obs: dict) -> dict: ...              # 行動が確定するまでループ。確定した行動は validate_action 済み
    def on_events(self, events: list[dict]) -> None: ...  # 次の decide で要約表示するため保持
    def on_action_result(self, result: ActionResult) -> None: ...  # 直ちに describe_result を表示
    def stop_requested(self) -> bool: ...
    delivered: int                                        # 受け取ったイベントの総数(= エンジンのイベント列の位置)
    last_obs: dict | None
```

##### State Management
- 状態: `pending_events`(未表示のイベント)、`delivered`(受け取ったイベント数)、`stopped`(投了済み)、`last_obs`
- `decide` の流れ: 前回からのイベント要約 → `render_turn` → 操作一覧 → 入力ループ。`Meta.HELP` はヘルプ、`Meta.STATUS` は再描画、`Meta.QUIT` は確認(`y` で投了)、`ParseError` は理由を表示して再入力。いずれも判断を消費しない
- 投了・`InputEnded`(対話モードの入力終端)では `stopped = True` として `{"action": "wait"}` を返す(エンジンは `stop_requested()` を見て `act` を呼ばない)
- 疑似プレイの `InputEnded` は `ChainedInput` が吸収するため、HumanBot に届くのは最後の入力源が尽きたときだけ(自動操縦は尽きない)

### Console app

#### Session (`session.py`)

**Contracts**: Batch [x]

```python
@dataclass
class SessionConfig:
    game: str; side: int; scenario: str; seed: int | None; max_ticks: int | None
    opponent: str; interactive: bool; replay_path: str | None

def run_session(cfg: SessionConfig, inp: InputSource, screen: Screen) -> int: ...  # 終了コード
def save_replay(result: Any, path: str, screen: Screen) -> bool: ...
```
- Trigger: Cli から1回呼ばれる
- 流れ: 開始表示(1.6)→ `HumanBot` と相手 `AgentMock` を陣営の位置に置いて `run_match` → `result.events[bot.delivered:]` の要約 → `describe_summary`(投了時は 7.2)→ リプレイ保存
- リプレイ: `replay_path` があれば保存(7.3)。対話モードで指定がなければ入力源に保存先を尋ね、空欄なら保存しない(7.4)。`OSError` は理由を表示して `False`、結果表示は先に済ませてある(7.5)
- 終了コード: 0(正常終了・投了)、1(リプレイ保存失敗)

#### Cli (`cli.py`、`__main__.py`、`play.py`、`bootstrap.py`)
- 起動: `python play-console/play.py <game> [options]`、または `play-console` をカレントにして `python -m play_console <game> [options]`
- 引数: `game`(battlecats | clash)、`--side {0,1}`(既定0)、`--scenario`(既定 basic)、`--seed`、`--max-ticks`、`--opponent`(既定: にゃんこ型 threshold、クラクラ型 script)、`--script FILE`、`--autopilot NAME`、`--transcript FILE`、`--replay FILE`
- モード: `--script` または `--autopilot` があれば疑似プレイ、なければ対話
- 検証(1.5): 不正なゲーム名・シナリオ名・方針名・陣営は、選べる値の一覧を日本語で標準エラーに出し、終了コード2。スクリプトファイルが読めない場合も同様
- `bootstrap.add_paths()`: `play_console` の2階層上をリポジトリのルートとし、`arena-interface`、`game-battlecats/mock`、`game-clash/mock`、`agent-loop/mock` を `sys.path` の先頭に足す(重複は足さない)。`games.py` が import する前に `__init__.py` で呼ぶ
- 起動直後に `configure_stdio()`(9.2)

## Data Models

### Domain Model
- **観測(observation)**: エンジンが作る(契約)。コンソールは読むだけ
- **ActionResult**: エンジンが作る通知(上記)。コンソールは読むだけ
- **Catalog**: エンジンが作るルールの値(上記)。コンソールは読むだけ
- **MenuItem / ArgRequest**: コンソール内の一時的な値。判断ごとに観測とカタログから作り直す
- **プレイ記録**: 画面出力と同一のテキスト(UTF-8、改行 LF)
- **リプレイ**: `MatchResult.replay()` の行を `write_jsonl` で保存(契約形式。中断時も適合)

### 画面のレイアウト(判断1回分、要点)
```
==== tick 15 / 400 ・ あなた: 先手 ====
[前回からの出来事]
  相手: 盾兵を召喚しました(ID 4)
  あなた: 相手の基地を攻撃 3回、合計 30 ダメージ(相手の基地HP 90)
[盤面]
先手基地(あなた) |S.....D......a.....| 後手基地(相手)
凡例: 大文字=あなた 小文字=相手 S=剣士 D=盾兵 A=弓兵 *=2体以上
[状態] 資金 120円 収入 10/5tick 基地HP あなた 1000 / 相手 90
[ユニット] あなた: 剣士#1 HP90 位置45 ... / 相手: 盾兵#4 HP220 位置93
[操作] 1) 剣士を召喚(50円) spawn swordsman ... 5) 待機 wait
       help=ヘルプ status=再表示 quit=投了
> 番号かコマンドを入力: 1
剣士を召喚しました(ID 5)。資金 120→70
```

## Error Handling

### Error Strategy
- **入力の誤り**(解釈できない、引数が範囲外の整数でない、`validate_action` が通らない): 判断を消費せずに理由を表示して再入力(3.5)
- **ゲーム上の無効**(資金不足、上限、範囲外など): エンジンに渡し、エンジンの理由を日本語で表示(4.2)。判断は消費される(ボットと同じ扱い)
- **起動時の指定の誤り**: 一覧つきのメッセージと終了コード2(1.5)
- **入力の終端**: 対話モードでは投了扱い(6.4)。疑似プレイではスクリプト切れとして次の入力源へ(8.4)
- **リプレイ保存の失敗**: 理由を表示、終了コード1(7.5)
- **表示できない文字**: `errors="replace"` で置換して続行(9.3)
- **コンソール自身の不具合**: フック内の例外はエンジンで握りつぶされないため、そのまま表面化する。`decide` 内の例外はエンジンが `bot_error` にするので、HumanBot は `decide` 内で想定外の例外を捕まえず、要約に `bot_error` として表示される

## Testing Strategy

テストはすべて `tests/<node>/` に置き、各ファイル(または `helpers.py`)が `sys.path` にノードのフォルダを足す既存パターンに従う。入力は `ScriptInput`、出力は `io.StringIO` で行う。

### Unit Tests
- Messages(`test_messages.py`): `UNIT_NAMES`・`BUILDING_NAMES`・`ACTION_TEXT`・`REASON_TEXT`・`EVENT_TEXT` が `validate.py` の `UNITS`・`BUILDINGS`・`ACTIONS`・`INVALID_REASONS`・`EVENTS`+`COMMON_EVENTS` を網羅する(4.4, 5.6)。`describe_invalid` が `insufficient_money` に必要額と所持額、`out_of_bounds` に建設範囲を含める(4.3)。`summarize_events` が陣営を分け、`base_hit` を件数・合計にまとめ、空のとき「出来事はありません」を返す(5.2, 5.3, 5.5)
- Commands(`test_commands.py`): 番号とコマンドが同じ行動になる(3.2, 3.3)。引数なしの `build` が x → y の順に `ArgRequest` を返す(3.4)。範囲外の文字列・未知の語・`validate_action` 不適合が `ParseError` になる(3.5, 3.6)。返る行動はすべて `validate_action` が空。`format_command` の結果を `parse_line` に通すと元の行動に戻る(8.2)
- Render(`test_render.py`): にゃんこ型で自分/相手・種類が大文字/小文字・S/D/A で描かれ、重なりが `*`。クラクラ型の目盛りと座標の対応、建設範囲の `.`/`,`。盤面が ASCII のみ(2.2, 2.3, 2.6, 9.4)
- Engine(`tests/game-battlecats_mock`、`tests/game-clash_mock`): フックなしボットの試合が追加前と同一(10.4)。イベント分割の不変条件。`ActionResult` の `money_before/after` と `reason`。`stop_requested` で中断した `MatchResult` とリプレイが契約に適合し `stopped_by` を持つ。`catalog` の値がエンジンの判定と一致(例: カタログの剣士のコストちょうどの資金で召喚が有効)。資金上限の修正と `test_unit_limit`(12.1–12.4)

### Integration Tests
- HumanBot(`test_human.py`): スクリプト入力で、ヘルプ・状態・誤入力が判断を消費しないこと(エンジンの `actions` の件数で確認)、有効な召喚で「資金 a→b」が表示されること、資金不足で無効理由の日本語が表示されること(3.5, 4.1, 4.2, 6.1, 6.3)
- 投了(`test_session.py`): `quit` → `y` で試合が打ち切られ、「投了」と集計が表示され、`MatchResult.stopped_by` が人間の陣営(6.2, 7.2)。対話モードの入力終端も同様(6.4)
- 相手の無効行動(`RandomPolicy` 相手)が要約に「相手」として出る(5.4)

### E2E Tests(疑似プレイ)
- 両ゲーム × 両陣営で、スクリプト+自動操縦の疑似プレイが最後まで進み、結果(勝敗・tick・基地HPまたは破壊率)が表示される(1.1, 1.2, 7.1, 8.1, 8.2)
- 同じ条件で2回疑似プレイしたプレイ記録が一致し、プレイ記録ファイルが UTF-8 で画面出力と同一(8.5, 8.6)
- スクリプト切れで切り替えの通知が出て、最後まで進む(8.4)
- `--replay` で保存したリプレイが `validate_replay` で空。書けない保存先で理由が表示され終了コード1(7.3, 7.5)
- Cli: 不正なゲーム名・シナリオ名・方針名で終了コード2と一覧(1.5)
- 実例(`test_examples.py`): README に書いたコマンドと同じ条件で実例を再生成し、`examples/*_transcript.txt` と一致する。実例に成功・無効・イベント要約・結果の各見出しが含まれる(11.2, 11.3, 11.4)

### Performance
- 疑似プレイ1試合(basic、最大400tick)が通常のPCで数秒以内に終わる(テストスイート全体の実行時間を抑えるため、テストでは `--max-ticks` で短くする)

## Security Considerations
- 入力スクリプトはデータとして読むだけで、評価・実行しない
- プレイ記録・リプレイ・実例に、ローカルの絶対パスや個人情報を出さない(保存先は指定された文字列のまま表示する。実例の生成は相対パスで行う)
