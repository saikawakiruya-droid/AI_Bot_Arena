# Design Document

## Overview
**Purpose**: 共通の契約 `arena-interface` を、既存の暫定実装 v0.1 のまま明文化し、版と互換性の方針を定め、契約に属する検証の抜けを補う。
**Users**: ゲームエンジン(モック・本実装)、エージェント、表示、play-console、live-arena、runner の開発者と、契約に沿ってデータを作るAIエージェント。
**Impact**: 既存の公開名・項目は変えない。検証関数の内部で型・順序・版を確かめるようにし、版の判定モジュール・契約文書・サンプル・テストを足す。

### Goals
- 観測・行動・イベント・状態・サマリー・リプレイ・ルールボット・HTTP `/decide`・追加項目を、1つの契約文書と検証で一致させる
- 破壊的な変更・MINOR を上げる変更・版を変えない変更の区別と、`schema_version` の受け入れ規則を定め、検証で強制する
- v0.1 の検証の抜け(状態とサマリーの型、リプレイの順序と重複、サマリーとルールボットの版)を、既存データを壊さずに補う

### Non-Goals
- 既存の項目の削除・改名・型の変更(MAJOR の変更)
- 行動の有効性判定、戦闘計算、状態の出力間隔、乱数の扱い(エンジンの責務)
- サマリーへの新しい指標(資源利用効率・ユニットごとの戦績)の追加
- イベントの必須項目ごとの型検証(将来の補強候補)
- JSON Schema など外部ライブラリによる検証

## Boundary Commitments

### This Spec Owns
- 契約の形式の定義(`arena-interface/CONTRACT.md`)と、その版 `SCHEMA_VERSION`
- 形の検証(`arena_interface.validate`)と版の判定(`arena_interface.version`)
- リプレイの組み立てと JSONL の読み書き(`arena_interface.replay`)
- 参照HTTPクライアント(`arena_interface.http_client`)の約束(loopback 限定、タイムアウト、上限サイズ、HTTPエラーの通知)
- サンプル(`arena-interface/samples/`)と契約のテスト(`tests/arena-interface/`)

### Out of Boundary
- 行動の有効/無効の判定と無効理由の選択(エンジン)
- 状態を出す間隔、`match_end` を出す条件、勝敗の決め方(エンジン)
- HTTPサーバー側(agent-loop モック、外部エージェント)と、応答の適用・遅延の扱い(エンジン・live-arena)
- live-arena 独自のログ形式(`log_version`)
- サンプル再生成スクリプト `tests/tools/make_samples.py`(モックに依存するためテスト側にあり、本仕様では変更しない)

### Allowed Dependencies
- Python 標準ライブラリのみ(`json`・`urllib`・`unittest`・`http.server`(テストのみ))
- `arena_interface` 内の依存の向き: `__init__`(版の定数)→ `version` → `validate` → `replay`。`http_client` は他に依存しない
- 他ノードのパッケージを import しない(テストを含む)

### Revalidation Triggers
- `SCHEMA_VERSION` の変更(MINOR・MAJOR)
- 列挙値(行動・ユニット・建物・イベント・無効理由・ゲーム・ルール変数・演算子)の追加
- 検証関数の受け入れ範囲の変更(補強を含む)
- 省略可能な追加項目の追加
- 上記のいずれかでは、全ノードのテスト(タスク 6.1 の一覧)を回し直す

## Architecture

### Existing Architecture Analysis
- 検証関数はエラー文字列のリストを返し(空なら適合)、`assert_valid` で例外にする。この形を保つ
- 追加項目は「あるときだけ形を確かめる」(`validate_cause`・`validate_operator_notes`)。未知の項目は無視する
- リプレイは `build_replay` が組み立て時に `validate_replay` で自己検証する
- 版の確認は `validate_replay_line` の `header` だけで、完全一致

### Architecture Pattern & Boundary Map

```mermaid
graph LR
    Engines[ゲームエンジン] --> Validate
    Engines --> Replay
    Agents[エージェント] --> Validate
    Agents --> HttpClient
    Viewers[表示と観戦] --> Replay
    Viewers --> Validate
    subgraph ArenaInterface
        Version --> Validate
        Validate --> Replay
        HttpClient
        Contract[契約文書とサンプル]
    end
```

- 選んだ形: 標準ライブラリの手書き検証 + 文書(文書とのずれはテストで検出)
- 既存パターンを維持: エラー文字列のリスト、`game` 引数でゲームを切り替える、寛容な読み手
- 新しい部品: `version.py`(版の判定を1か所に置くため)、`CONTRACT.md`(契約文書)

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| Runtime | Python 3.10+(開発は 3.14) | 検証・リプレイ・HTTPクライアント | 標準ライブラリのみ |
| Data | JSON / JSONL(UTF-8) | 観測・行動・ルール / リプレイ | 変更なし |
| Test | unittest、http.server | 契約テスト | テストは `tests/arena-interface/` |

## File Structure Plan

### Directory Structure
```
arena-interface/
├── CONTRACT.md                     # 新規: 契約文書(全形式・追加項目の一覧・版の方針)
├── README.md                       # 変更: 状態の更新と CONTRACT.md への案内
├── arena_interface/
│   ├── __init__.py                 # 変更なし: SCHEMA_VERSION = "0.1"
│   ├── version.py                  # 新規: 版の解析と互換判定
│   ├── validate.py                 # 変更: 型・順序・版の確認を追加(公開名は不変)
│   ├── replay.py                   # 変更なし
│   └── http_client.py              # 変更なし(テストで挙動を固定)
└── samples/
    ├── rule_bot_clash.json         # 新規: クラクラ型のルールボット定義の例
    ├── actions_battlecats.json     # 新規: にゃんこ型の行動の例(全行動)
    └── actions_clash.json          # 新規: クラクラ型の行動の例(全行動)
tests/arena-interface/
├── README.md                       # 新規: テストの一覧と実行方法
├── test_validate.py                # 既存(変更しない)
├── test_extensions.py              # 既存(変更しない)
├── test_version.py                 # 新規: 版の判定と3か所への適用
├── test_state_summary.py           # 新規: 状態・サマリーの型
├── test_replay_order.py            # 新規: リプレイの順序と重複
├── test_compat.py                  # 新規: 未知の項目の無視と既知の追加項目
├── test_samples.py                 # 新規: 追加サンプルの適合
├── test_http_client.py             # 新規: HTTPの約束(loopback のサーバーで確認)
└── test_contract_doc.py            # 新規: 契約文書と定数の照合
```

### Modified Files
- `arena-interface/arena_interface/validate.py` — `validate_state`・`validate_summary`・`validate_replay`・`validate_replay_line`・`validate_rule_bot` の内部に確認を追加。`version.check_schema_version` を使う
- `arena-interface/README.md` — 「状態: 未着手」を更新し、契約文書と版の方針への案内を加える

## System Flows

```mermaid
flowchart TD
    Start[schema_version を受け取る] --> Shape{MAJOR.MINOR の形か}
    Shape -- いいえ --> Bad[不適合 形式の誤り]
    Shape -- はい --> Major{MAJOR が現行と同じか}
    Major -- いいえ --> BadMajor[不適合 MAJOR が異なる]
    Major -- はい --> Minor{MINOR が現行以下か}
    Minor -- いいえ --> BadMinor[不適合 新しすぎる]
    Minor -- はい --> Ok[適合]
```

- 判定は `header`・`summary`・ルールボット定義の3か所で同じ関数を使う。理由の文字列には受け取った版と対応する版を含める

## Requirements Traceability

| Requirement | Summary | Components | Interfaces | Flows |
|-------------|---------|------------|------------|-------|
| 1.1-1.6 | 観測 | Validate、ContractDoc | `validate_observation` | — |
| 2.1-2.4 | 行動 | Validate、Samples | `validate_action` | — |
| 3.1-3.6 | イベント | Validate | `validate_event` | — |
| 4.1-4.5 | 状態 | Validate | `validate_state` | — |
| 5.1-5.6 | サマリー | Validate、Version | `validate_summary` | 版の判定 |
| 6.1-6.6 | リプレイ | Validate、Replay | `validate_replay`、`validate_replay_line`、`build_replay`、`read_jsonl`、`write_jsonl` | 版の判定 |
| 7.1-7.5 | ルールボット | Validate、Version、Samples | `validate_rule_bot` | 版の判定 |
| 8.1-8.6 | HTTP | HttpClient | `HttpBot`、`AgentHttpError`、`MAX_BODY` | — |
| 9.1-9.5 | 追加項目 | Validate、ContractDoc | `validate_cause`、`validate_operator_notes` | — |
| 10.1-10.8 | 版と互換性 | Version、Validate、ContractDoc | `parse_version`、`is_compatible`、`check_schema_version` | 版の判定 |
| 11.1-11.4 | 文書とサンプル | ContractDoc、Samples | `CONTRACT.md`、`samples/*` | — |
| 12.1-12.4 | 既存の利用者との互換 | 全部品 | 既存の公開名 | — |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies | Contracts |
|-----------|--------------|--------|--------------|------------------|-----------|
| Version | 契約コア | 版の解析と互換判定 | 5.1, 6.1, 7.1, 10.1-10.6 | `SCHEMA_VERSION`(P0) | Service |
| Validate | 契約コア | 全形式の形の検証 | 1-7, 9, 10.5-10.8, 12.1-12.2 | Version(P0) | Service |
| Replay | 契約コア | リプレイの組み立てと読み書き | 6.1, 6.2, 6.6 | Validate(P0) | Service |
| HttpClient | 外部接続 | `/decide` の参照クライアント | 8.1-8.6 | 標準ライブラリ(P0) | API |
| ContractDoc | 文書 | 契約文書と版の方針 | 9.5, 10.1-10.4, 11.1-11.3 | Validate の定数(P1) | — |
| Samples | 文書 | 形式ごとの実例 | 11.4 | Validate(P1) | — |

### 契約コア

#### Version

| Field | Detail |
|-------|--------|
| Intent | `"MAJOR.MINOR"` の解析と、現行の版との互換判定 |
| Requirements | 10.1, 10.5, 10.6 |

**Responsibilities & Constraints**
- 現行の版は `arena_interface.SCHEMA_VERSION` のみを正とする
- 受け入れ: MAJOR が同じで MINOR が現行以下

**Contracts**: Service [x]

##### Service Interface
```python
def parse_version(value: object) -> tuple[int, int] | None: ...
    # "0.1" -> (0, 1)。str でない、"数字.数字" でない(先頭の + や空白、"1"、"0.1.2" を含む)なら None
def is_compatible(value: object, current: str = SCHEMA_VERSION) -> bool: ...
def check_schema_version(value: object, where: str) -> list[str]: ...
    # 適合なら []。不適合なら ["{where}: schema_version {value!r} is not supported (supported: {MAJOR}.0-{current})"] の1件
```
- Preconditions: なし(任意の値を受け取る)
- Postconditions: 例外を出さない

#### Validate

| Field | Detail |
|-------|--------|
| Intent | 各形式の形を確かめ、エラー文字列のリストを返す |
| Requirements | 1.1-1.6, 2.1-2.4, 3.1-3.6, 4.1-4.5, 5.1-5.6, 6.3-6.5, 7.1-7.5, 9.1-9.4, 10.5-10.8, 12.1, 12.2, 12.4 |

**Responsibilities & Constraints**
- 形のみを見る。ゲーム状態に依存する判定をしない
- 未知の項目を拒否しない
- 公開名・引数・定数を変えない。既存のエラー文字列の書式(`"<where>: <理由>"`)を保つ

**Contracts**: Service [x]

##### Service Interface(変更点のみ。シグネチャは不変)
```python
def validate_state(st: object, game: str = "battlecats") -> list[str]: ...
    # 追加: tick は int >= 0。battlecats のユニットは数値の position、clash のユニットは int の x, y
def validate_summary(sm: object, game: str = "battlecats") -> list[str]: ...
    # 追加: check_schema_version(sm["schema_version"], "summary")
    #       ticks, action_count, invalid_actions は int >= 0。seed は int(負も許す。play-console・live-arena が負のシードを受け付けるため)
    #       invalid_action_rate は数値で 0 <= x <= 1
    #       damage_dealt, money, base_hp / destruction_pct は数値の2要素リスト
def validate_replay_line(line: object, game: str | None = None) -> tuple[list[str], str | None]: ...
    # 変更: header の版は完全一致から check_schema_version に置き換える
def validate_replay(lines: list[object]) -> list[str]: ...
    # 追加: header / summary が先頭・末尾以外にある、または2行以上ある場合に行番号つきの理由
    #       state / event の tick が直前の本体行の tick より小さい場合に行番号つきの理由
def validate_rule_bot(doc: object) -> list[str]: ...
    # 追加: check_schema_version(doc["schema_version"], "rule bot")
```
- Invariants: 既存の同梱サンプルと、両モックが出すリプレイ・サマリーは適合のまま

#### Replay
- 変更なし。`build_replay` は本体を `(tick, state 先)` の順に並べ、`validate_replay` で自己検証する(6.2)。`read_jsonl` は空行を読み飛ばし、`write_jsonl` は UTF-8・`\n` 改行・`ensure_ascii=False` で書く(6.6)

### 外部接続

#### HttpClient

| Field | Detail |
|-------|--------|
| Intent | 観測を `POST` し、行動のJSONを受け取る参照クライアント |
| Requirements | 8.1-8.6 |

**Contracts**: API [x]

##### API Contract
| Method | Endpoint | Request | Response | Errors |
|--------|----------|---------|----------|--------|
| POST | `/decide`(URLは利用者が指定) | 観測のJSON(`Content-Type: application/json`) | 行動のJSON | 4xx・5xx → `AgentHttpError(code)`、接続不能・タイムアウト → `urllib`/`OSError` 系の例外、本文がJSONでない → `ValueError` |

- 既定: loopback(`127.0.0.1`・`localhost`)以外の URL は `ValueError`(`allow_remote=True` で解除)、`timeout=2.0` 秒、応答は `MAX_BODY = 65536` バイトまで読む
- 応答の行動を検証・適用するかは呼び出し側が決める(`validate_action` を使える)

**Implementation Notes**
- 変更しない。挙動をテスト(`test_http_client.py`、テスト内で `http.server` を loopback・ポート0で起動)で固定する

### 文書

#### ContractDoc(`arena-interface/CONTRACT.md`)
- 章立て: 版と互換性の方針 / 共通の約束(整数の扱い: bool は整数として扱わない、未知の項目は無視)/ 観測 / 行動 / イベント / 状態 / サマリー / リプレイ / ルールボット / HTTP `/decide` / 省略可能な追加項目の一覧 / 契約外(エンジンの責務)
- 定数カタログ(`GAMES`・`UNITS`・`BUILDINGS`・`BUILDABLE`・`ACTIONS`・`INVALID_REASONS`・`EVENTS`・`COMMON_EVENTS`・`RULE_VARS`・`RULE_OPS`)の値と `SCHEMA_VERSION` を、バッククォートで囲んだ識別子として載せる。照合テストはこの表記を探す
- 追加項目の一覧(9.5): `cause`・`operator_notes`・`aborted`・`match_end` の `base_hp`/`destruction_pct`・`header` の `scenario`/`map`・ルールボットの `name`/`source`

#### Samples
- `rule_bot_clash.json`: クラクラ型の `build`・`train`・`deploy`・`wait` を使う定義(`source` つき)
- `actions_<game>.json`: そのゲームの全行動を1つずつ含む行動のリスト
- 既存の `observation_*.json`・`replay_*.jsonl`・`rule_bot_battlecats.json` は変更しない

## Data Models

### Data Contracts & Integration
契約の形式そのもの。詳細は Requirements 1-9 の項目定義のとおりで、`CONTRACT.md` に表で載せる。

**版と互換性の規則**
| 変更の種類 | 版 | 例 |
|---|---|---|
| 省略可能な追加項目の追加 | 変えない | `cause`、`operator_notes` |
| 列挙値の追加(行動・ユニット・建物・イベント・無効理由・ゲーム・ルール変数) | MINOR を上げる | スキル発動の行動 |
| 契約が元々定めていた形を確かめる検証の補強 | 変えない(既存データが適合のままの場合) | 本仕様のサマリーの型確認 |
| 削除・改名・型や意味の変更・必須化・列挙値の削除・適合データの拒否 | MAJOR を上げる | (本仕様では行わない) |

- 読み手は MAJOR が同じで MINOR が自分以下のデータを受け入れ、未知の項目は無視する

## Error Handling
- 検証は例外を出さず、理由の文字列のリストを返す。リプレイの理由には `line N:` を付ける
- 版の不一致の理由は、受け取った値と対応する範囲を含む
- HTTP のエラーは `AgentHttpError(code)` で呼び出し側に渡し、試合を続けるかどうかは呼び出し側が決める

## Testing Strategy

すべて `tests/arena-interface/` に置き、他ノードを import しない。

- Unit(`test_version.py`): `"0.1"`・`"0.0"` は適合、`"0.2"`・`"1.0"`・`"0.1.0"`・`"x"`・`0.1`(数値)・`None` は不適合で理由に受け取った値と範囲が入る。`header`・`summary`・ルールボットの3か所で同じ判定になる(10.1, 10.5, 10.6)
- Unit(`test_state_summary.py`): 状態の負の tick・bool の tick・にゃんこ型の位置なし・クラクラ型の x,y なしを拒否。サマリーの負の ticks・小数の seed(負の seed は適合)・rate 1.5・3要素の money を拒否。同梱サンプルのサマリーと状態は適合(4.1-4.4, 5.1-5.5, 12.1)
- Unit(`test_replay_order.py`): tick の逆行、`header` の2重、途中の `summary` を行番号つきで拒否。同 tick の state→event は適合(6.1-6.5)
- Unit(`test_compat.py`): 全形式で未知の項目を足しても結果が変わらない。既知の追加項目(`aborted`、`match_end` の `base_hp`、`header` の `scenario`・`map`、ルールの `source`)を含むデータが適合(9.3-9.5, 12.1)
- Unit(`test_samples.py`): 追加サンプルがすべて適合、行動サンプルがそのゲームの全行動を含む(2.1, 2.2, 7.5, 11.4)
- Integration(`test_http_client.py`): loopback のテストサーバーに観測が `POST /decide` で JSON として届き、行動が返る。非 loopback の URL は接続前に拒否。500 で `AgentHttpError.code == 500`。`MAX_BODY` は 65536、既定タイムアウトは 2.0(8.1-8.5)
- Doc(`test_contract_doc.py`): 定数カタログの全値・`SCHEMA_VERSION`・追加項目名が `CONTRACT.md` に現れる(11.1-11.3)
- Regression(タスク 6.1): 既存の `test_validate.py`・`test_extensions.py` と、他ノードのテスト一式(`game-battlecats_mock`・`game-clash_mock`・`agent-loop_mock`・`minecraft-world_mock`・`play-console`・`live-arena`)がすべて成功し、サンプル再生成で既存サンプルに差分が出ない(12.1, 12.4)
