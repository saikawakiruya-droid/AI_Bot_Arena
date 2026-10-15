# Design Document: runner(対戦実行基盤)

## Overview
**Purpose**: AI生成のスクリプト型ボットを Docker のコンテナの中だけで安全に動かし、複数の相手・シナリオ・シード・両陣営の位置で対戦させ、改善前後の版を同じ条件で比べて採用/却下を決める基盤を、改善ループ(agent-loop)と結合(integration)に提供する。

**Users**: agent-loop(Python API で版の登録・評価・採用を呼ぶ)と、ターミナルの利用者(`python runner/run.py ...`)。

**Impact**: 新しいノード `runner/arena_runner/` を作る。エンジン・契約のコードは変更しない(`.gitignore` と README の追記のみ)。

### Goals
- AI生成コードは必ずコンテナで動き、Docker が無ければ日本語のエラーで拒否される(抜け道なし)
- 組み込みボットだけの対戦・評価は Docker 無しで動き、Docker を要する部分以外はすべて偽のコンテナ部品でテストできる
- 採用判定は未使用条件の対応のある比較で行い、開発用条件だけの改善を「過学習の疑い」として却下する

### Non-Goals
- ルール・戦闘計算・行動の有効判定(エンジン)、形式の定義(arena-interface)、AI呼び出しと費用(agent-loop)
- 自然言語ルールボットの解釈(呼び出し側が組み込みボットとして包んで渡す)
- ELO・勝ち抜き表、試合中の外部打ち切り、評価結果のキャッシュ再利用
- gVisor・VM などのより強い隔離(将来の選択肢)、Docker 本体とイメージの自動導入

## Boundary Commitments

### This Spec Owns
- ボットの種類(組み込み/AI生成スクリプト)ごとの実行方針と、その強制(1.1〜1.6)
- Docker の利用可否の判定、コンテナの起動・隔離の設定・受け渡し・後片付け(2, 3, 4)
- 対戦計画の展開(総当たり・挑戦者×相手・比較)、シードの差し替え、並行実行、上限の強制(5, 7)
- 評価条件の組(開発用/未使用)の形式と検証、未使用条件の詳細の秘匿と利用回数(6)
- 指標・信頼区間・対応のある比較・採用判定の規則(8, 9)
- ボットの版・評価・判定の保存(SQLite)と、開発用条件のリプレイの保存(10, 11)
- CLI(12)と、runner のテスト置き場 `tests/runner/`(13)

### Out of Boundary
- エンジンの内部(`MockArena`・`ClashArena` など `__all__` 以外)の利用、エンジン・契約のコードの変更
- AI生成コードの作成・修正、LLM の費用管理、ボットの採否の「次の行動」(agent-loop)
- 試合の表示(live-arena / minecraft-world)
- Docker Desktop の導入、実行用イメージの取得(利用者の操作。runner は案内だけ)

### Allowed Dependencies
- Python 3.10+ の標準ライブラリ(`subprocess`・`sqlite3`・`threading`・`concurrent.futures`・`dataclasses`・`hashlib`・`json`・`argparse`・`math`)
- `arena_interface`(`validate.validate_replay`・`replay.write_jsonl`・`SCHEMA_VERSION`)
- エンジンの公開名だけ: `run_match`・`Scenario`・`SCENARIOS`・`catalog`(`battlecats_mock` / `clash_mock`、将来は同じ公開名を持つ本物)
- 外部コマンド `docker`(Docker Engine 24 以降、Docker Desktop for Windows を想定)と実行用イメージ `python:3.12-slim`(設定で変更可)
- runner は agent-loop・live-arena・play-console を import しない

### Revalidation Triggers
- エンジンの公開API(`run_match` の引数・フック、`MatchResult.summary` の項目、`Scenario.seed`)の変更
- arena-interface のリプレイ形式・`SCHEMA_VERSION` の変更
- 判定規則の既定値、評価条件の組の形式、保存のスキーマの変更(agent-loop の採否処理に影響)
- コンテナの隔離設定・受け渡しの手順の変更(Docker の実地テストの再実行が必要)

## Architecture

### Architecture Pattern & Boundary Map
層状。依存の向き: **types/errors → settings → games / builtin_bots → sandbox(protocol → docker_backend → sandboxed_bot) → recorder → store → conditions → tournament → metrics → evaluator → service → cli**。各層は左側の層だけを import する(違反はレビューで誤りとして扱う)。`harness/bot_host.py` はコンテナ内で動く独立したスクリプトで、runner のどのモジュールも import しない。

```mermaid
graph TB
    Cli --> Service
    AgentLoop --> Service
    Service --> Evaluator
    Service --> Tournament
    Service --> Store
    Service --> Conditions
    Evaluator --> Metrics
    Tournament --> Games
    Tournament --> BotFactory
    BotFactory --> BuiltinBots
    BotFactory --> SandboxedBot
    SandboxedBot --> ContainerBackend
    ContainerBackend --> DockerBackend
    DockerBackend --> DockerCli
    DockerCli --> Container
    Container --> BotHost
    Games --> EngineApi
    Tournament --> Recorder
    Recorder --> EngineApi
    Tournament --> ArenaInterface
```

- **Selected pattern**: 層状 + コンテナ実行の差し替え可能な部品(`ContainerBackend`)。本番の実装は `DockerBackend` の1つだけ。偽の実装はテスト側(`tests/runner/fakes.py`)に置き、本番の設定からは選べない
- **Steering compliance**: 契約とエンジンの公開APIだけで結合、標準ライブラリ中心、AI生成コードは必ず runner のサンドボックスで実行

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| CLI | argparse(標準) | `runner/run.py` のサブコマンド | 出力は日本語 |
| Backend | Python 3.10+(開発 3.14) | 計画・実行・集計・判定 | 型ヒント必須 |
| Data | sqlite3(標準) | 版・評価・試合・判定の保存 | `runner/data/runner.sqlite3`(git 管理外) |
| Infrastructure | Docker Engine 24+ / Docker Desktop(WSL2) | AI生成スクリプトの隔離実行 | CLI を subprocess で呼ぶ。未導入なら拒否 |
| Runtime image | `python:3.12-slim` | コンテナ内の受け渡しプログラムとボット | 追加パッケージなし。取得は利用者が `docker pull` |

## File Structure Plan

### Directory Structure
```
runner/
├── README.md                     # 役割・依存・Docker の準備手順・コマンド・隔離の限界(更新)
├── run.py                        # CLI の入口(sys.path を整えて cli.main を呼ぶ)
├── config.json                   # 任意。エンジンの割り当て(engines)の上書き。無ければ既定値
├── conditions/
│   ├── battlecats.json           # にゃんこ型の評価条件の組(開発用/未使用)
│   └── clash.json                # クラクラ型の評価条件の組
├── data/                         # 保存先(git 管理外。SQLite とリプレイ)
└── arena_runner/
    ├── __init__.py               # 公開名(ArenaRunner, RunLimits, DecisionRule, エラー型)
    ├── paths.py                  # リポジトリのルートを探し、契約とエンジンのフォルダを sys.path に足す
    ├── errors.py                 # RunnerError と派生(日本語メッセージ + 次の操作)
    ├── types.py                  # 共有の値の型(BotRef, MatchSpec, SeatStats, MatchRecord, TournamentResult, VersionInfo, EvaluationSummary, TournamentReport, EvaluationReport)
    ├── settings.py               # RunLimits(既定値・絶対上限・検証)、SandboxSettings、エンジンの割り当て
    ├── games.py                  # GameAdapter: ゲーム名→エンジンの公開API、シードの差し替え、ルールの指紋
    ├── builtin_bots.py           # 信頼できる組み込みボットの登録表(ゲームごとの基準ボット)
    ├── sandbox/
    │   ├── __init__.py
    │   ├── protocol.py           # ContainerBackend / ContainerSession / ContainerSpec / ReceiveResult / DockerState / DockerStatus
    │   ├── docker_backend.py     # Docker の判定(DockerStatus)・run 引数の組み立て・DockerSession
    │   ├── sandboxed_bot.py      # SandboxedBot: decide をコンテナとのやり取りに変換、時間の予算
    │   └── policy.py             # BotFactory: ボットの種類→実行場所の強制(Docker 無しは拒否)
    ├── harness/
    │   └── bot_host.py           # コンテナ内で動く受け渡しプログラム(標準ライブラリのみ、単独で動く)
    ├── recorder.py               # SeatRecorder: 陣営ごとの行動・無効・資金・異常を記録するボットの包み
    ├── store.py                  # SQLite の保存(版・採用中・評価・試合・判定・未使用条件の利用回数)
    ├── conditions.py             # ConditionSet の読み込みと検証(重なり・不足)
    ├── tournament.py             # 計画の展開・上限の事前検査・並行実行・試合ごとの記録
    ├── metrics.py                # Wilson 区間・陣営の指標の集計・対応のある差(BotMetrics, PairedDiff)
    ├── evaluator.py              # 比較と採用判定(DecisionRule, Decision。判定の再現)
    ├── service.py                # ArenaRunner: 登録・対戦・評価・採用の窓口(agent-loop と CLI が使う)
    └── cli.py                    # サブコマンド check/register/versions/tournament/evaluate/adopt

tests/runner/
├── README.md                     # 実行方法、Docker が必要なテストのスキップ条件
├── helpers.py                    # sys.path の設定、一時保存先、決定的な設定
├── fakes.py                      # FakeContainerBackend / FakeCommandRunner(偽の部品)
├── test_bootstrap.py, test_settings.py, test_games.py, test_builtin_bots.py, test_recorder.py,
├── test_metrics.py, test_evaluator.py, test_sandbox_protocol.py, test_docker_status.py, test_docker_args.py,
├── test_bot_host.py, test_sandboxed_bot.py, test_store.py, test_conditions.py, test_policy.py,
├── test_tournament_plan.py, test_tournament_run.py, test_tournament_parallel.py,
├── test_service_versions.py, test_service_eval.py, test_cli_basic.py, test_cli_run.py, test_e2e.py
└── test_docker_live.py           # Docker の実地テスト(Docker が無ければ自動スキップ)
```

### Modified Files
- `.gitignore` — `runner/data/` を追加
- `runner/README.md` — 状態・Docker の準備手順・コマンド・隔離の限界を追記
- `tests/README.md` — `runner/` の行を追加

## System Flows

### 改善前後の評価(1回)
```mermaid
sequenceDiagram
    participant Caller as AgentLoop or Cli
    participant Svc as ArenaRunner
    participant Pol as BotFactory
    participant Tour as Tournament
    participant Eng as Engine run_match
    participant Ev as Evaluator
    participant St as Store
    Caller->>Svc: evaluate bot after before conditions
    Svc->>St: load versions and condition usage
    Svc->>Pol: preflight bot kinds
    Pol-->>Svc: ok or SandboxUnavailableError
    Svc->>Tour: plan dev and holdout specs
    Tour->>Tour: check max matches
    loop each MatchSpec within limits
        Tour->>Pol: create bots for seats
        Tour->>Eng: run_match with SeatRecorders
        Eng-->>Tour: MatchResult
        Tour->>Tour: validate replay and build MatchRecord
        Tour->>Pol: close containers
    end
    Tour-->>Svc: records and truncated flag
    Svc->>Ev: compare and decide
    Ev-->>Svc: Verdict with reasons
    Svc->>St: save evaluation matches decision
    Svc-->>Caller: EvaluationReport
```
- 事前検査(Docker・名前・上限)はすべて1試合目の前に行う。拒否されたら何も保存しない
- 実行時間の上限は試合を始める前ごとに確かめる。超えたら残りを始めず `truncated=True`

### コンテナ内ボットの状態
```mermaid
stateDiagram-v2
    [*] --> Starting
    Starting --> Ready: ready line within startup timeout
    Starting --> Halted: timeout or exit
    Ready --> Ready: action line within decision timeout
    Ready --> Ready: timeout or garbage or error line counted as anomaly
    Ready --> Halted: budget exceeded or exit or oversize
    Halted --> Closed: close
    Ready --> Closed: match end
    Closed --> [*]
```
- 判断ごとの制限時間超過は「その判断だけ待機」。ただし応答が遅れて届いた場合に取り違えないよう、各メッセージに連番 `seq` を付け、古い `seq` の応答は捨てる
- Halted 以降の判断はコンテナに送らず、毎回「停止済み」の異常として待機になる(3.4, 3.5)

## Requirements Traceability

| Requirement | Summary | Components | Interfaces | Flows |
|-------------|---------|------------|------------|-------|
| 1.1, 1.2, 1.3, 1.5, 1.6 | 種類ごとの実行場所 | BotFactory, BuiltinBots, Store | `BotFactory.create`, `BotRef.kind` | 評価 |
| 1.4 | Docker 無しは拒否 | BotFactory, DockerBackend | `BotFactory.preflight` | 評価 |
| 2.1〜2.5 | 隔離の設定 | DockerBackend, BotHost | `build_run_args`, `ContainerSpec` | 状態 |
| 2.6 | 1試合1陣営ごと | Tournament, BotFactory | `BotFactory.create` | 評価 |
| 2.7 | 後片付け | DockerSession, Tournament, Service | `ContainerSession.close`, `cleanup_stale` | 状態 |
| 3.1〜3.6 | やり取りと異常 | SandboxedBot, BotHost, SeatRecorder | `SandboxedBot.decide`, `ReceiveResult` | 状態 |
| 4.1〜4.3 | Docker の判定 | DockerBackend, Cli | `DockerBackend.check`, `DockerStatus` | — |
| 4.4 | 組み込みだけなら Docker 不要 | BotFactory | `preflight` | — |
| 5.1〜5.4 | 組み合わせ・両陣営・シード | Tournament, GameAdapter | `plan_round_robin`, `plan_gauntlet`, `GameAdapter.scenario` | 評価 |
| 5.5 | 名前の検証 | GameAdapter, Tournament | `ConfigError` | — |
| 5.6 | 並行実行 | Tournament | `run_plan` | 評価 |
| 5.7 | リプレイの検証 | Tournament | `validate_replay` | 評価 |
| 6.1〜6.3 | 条件の組 | ConditionSet | `load_condition_set` | — |
| 6.4 | 未使用条件の秘匿 | Tournament, Service, Store | `MatchSpec.split` | 評価 |
| 6.5 | 利用回数の警告 | Store, Service | `holdout_usage_count` | 評価 |
| 6.6 | ルールの指紋 | GameAdapter, Store | `rules_fingerprint` | 評価 |
| 7.1〜7.4 | 上限 | RunLimits, Tournament | `RunLimits.validate`, `check_plan_size` | 評価 |
| 8.1〜8.6 | 指標 | SeatRecorder, Metrics | `summarize`, `wilson` | — |
| 9.1〜9.7 | 比較と判定 | Tournament, Evaluator, Store | `plan_comparison`, `Evaluator.decide` | 評価 |
| 10.1〜10.6 | 版の管理 | Store, Service | `register_version`, `adopt` | — |
| 11.1〜11.3 | 再現性と記録 | Tournament, Store, BuiltinBots | `MatchRecord`, `replay_path` | 評価 |
| 12.1〜12.3 | CLI | Cli | サブコマンド | — |
| 13.1, 13.2 | 公開APIだけ・差し替え | GameAdapter, Settings | `engine_modules` | — |
| 13.3, 13.4 | 偽の部品・スキップ | ContainerBackend, tests | `FakeContainerBackend`, `skipUnless` | — |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies | Contracts |
|-----------|--------------|--------|--------------|------------------|-----------|
| Errors / Types | 基盤 | 日本語エラーと共有の値の型 | 1.4, 1.6, 5.5, 7.2, 7.4 | — | State |
| RunLimits / Settings | 設定 | 上限の既定値・絶対上限・エンジンの割り当て | 7.1, 7.4, 13.2 | — | Service |
| GameAdapter | アダプタ | エンジンの公開APIの窓口 | 5.4, 5.5, 6.6, 13.1, 13.2 | Engine API (P0) | Service |
| BuiltinBots | アダプタ | 信頼できる組み込みボットの登録 | 1.1, 1.2, 1.6, 11.1 | — | Service |
| ContainerBackend 契約 | サンドボックス | コンテナ実行の差し替え点 | 13.3 | — | Service |
| DockerBackend | サンドボックス | Docker の判定・起動・後片付け | 2.1〜2.7, 4.1〜4.3 | docker CLI (P0) | Service |
| BotHost | コンテナ内 | ソースの読み込みと行の受け渡し | 2.5, 3.1, 3.3 | — | Event |
| SandboxedBot | サンドボックス | decide ↔ コンテナ、時間の予算 | 3.1〜3.5 | ContainerBackend (P0) | Service, State |
| BotFactory | サンドボックス | 種類→実行場所の強制 | 1.2〜1.6, 2.6, 4.4 | DockerBackend (P0), BuiltinBots (P0), Store (P1) | Service |
| SeatRecorder | 実行 | 陣営ごとの記録 | 3.6, 8.4, 8.5 | Engine hooks (P0) | State |
| Store | 保存 | 版・評価・試合・判定 | 6.5, 6.6, 9.7, 10.1〜10.6, 11.2 | sqlite3 (P0) | Service, State |
| ConditionSet | 評価条件 | 開発用/未使用の条件の組 | 6.1〜6.3 | Store (P1) | Service |
| Tournament | 実行 | 計画・上限・並行・記録 | 2.6, 5.1〜5.7, 6.4, 7.2, 7.3, 11.1〜11.3 | GameAdapter, BotFactory, SeatRecorder (P0) | Batch |
| Metrics | 集計 | 指標と区間 | 8.1〜8.6, 9.2 | — | Service |
| Evaluator | 判定 | 採用/却下/判定不能 | 9.1〜9.7 | Metrics (P0) | Service |
| ArenaRunner | 窓口 | 登録・対戦・評価・採用 | 6.4, 6.5, 10.3, 10.4 ほか全体の組み立て | すべて | Service |
| Cli | CLI | ターミナルの操作 | 4.1, 4.2, 12.1〜12.3 | ArenaRunner, DockerBackend | Batch |

### 基盤

#### Errors / Types
**Responsibilities & Constraints**
- `RunnerError(message_ja: str, hint_ja: str | None)` を基底に、`ConfigError`(名前・条件・設定)、`LimitExceededError`(計画の試合数)、`SandboxUnavailableError`(Docker の状態 `DockerStatus` を持つ)、`StoreError`。`str()` は「原因 + 次に行う操作」の日本語
- 共有の値の型(すべて `@dataclass(frozen=True)`):

```python
BotKind = Literal["builtin", "script"]

@dataclass(frozen=True)
class BotRef:              # 版を一意に指す。表記 "builtin:rush@1" / "script:my_bot@3"
    kind: BotKind
    name: str
    version: int

@dataclass(frozen=True)
class MatchSpec:
    index: int                       # 計画内の通し番号(結果の並びの基準)
    game: str
    scenario: str
    seed: int
    seats: tuple[BotRef, BotRef]     # 陣営0, 陣営1
    split: Literal["dev", "holdout", "free"]   # free は条件の組を使わない総当たり
    pair_key: str                    # 比較の対応づけ: 相手の版|シナリオ|シード|挑戦者の陣営

@dataclass(frozen=True)
class SeatStats:
    actions: int; invalid: int; spent: int
    damage_dealt: int; damage_taken: int
    anomalies: int; anomaly_kinds: dict[str, int]   # timeout/garbage/oversize/error/halted/startup_failed

@dataclass(frozen=True)
class MatchRecord:
    spec: MatchSpec
    winner: int | None; ticks: int
    seats: tuple[SeatStats, SeatStats]
    rules_fingerprint: str
    replay_path: str | None          # dev / free のみ。holdout は常に None
    engine_error: str | None         # リプレイの検証に失敗した場合(集計から除く)
```

### 設定とアダプタ

#### RunLimits / Settings

| 項目 | 既定 | 絶対上限 | 要件 |
|---|---|---|---|
| `max_matches` | 500 | 10000 | 7.2 |
| `max_wall_seconds` | 1800 | 21600 | 7.3 |
| `parallelism` | 1 | 8 | 5.6 |
| `decision_timeout_s` | 1.0 | 10.0 | 3.2 |
| `match_think_budget_s` | 30.0 | 600.0 | 3.4 |
| `startup_timeout_s` | 30.0 | 120.0 | 3.5 |

- `RunLimits.validate() -> None`: 正の数でない・絶対上限超過で `ConfigError`(7.4)
- `SandboxSettings`: `image="python:3.12-slim"`, `memory="256m"`, `cpus="1.0"`, `pids_limit=64`, `tmpfs_size="16m"`, `max_line_bytes=65536`, `max_source_bytes=262144`, `user="65534:65534"`
- `engine_modules: dict[str, str] = {"battlecats": "battlecats_mock", "clash": "clash_mock"}`。`runner/config.json`(任意、git 管理外にしない設定ファイル)の `engines` で上書きできる(13.2)

#### GameAdapter
```python
class GameAdapter:
    def __init__(self, game: str, module_name: str) -> None: ...   # importlib で公開名だけ取得
    def scenario_names(self) -> list[str]: ...                     # SCENARIOS のキー
    def scenario(self, name: str, seed: int) -> Scenario: ...       # dataclasses.replace(SCENARIOS[name], seed=seed)
    def run(self, bots: tuple[Bot, Bot], scenario: Scenario) -> MatchResult: ...   # run_match
    def rules_fingerprint(self, scenario_name: str) -> str: ...    # sha256(json.dumps(catalog(name), sort_keys=True))[:16]
def get_game(game: str, settings: Settings) -> GameAdapter         # 未知のゲームは ConfigError(選べる値つき)
```
- 取得する名前は `run_match`・`Scenario`・`SCENARIOS`・`catalog` のみ(13.1)。`Match` は v1 では使わない
- 未知のシナリオは `ConfigError`(選べる値つき、5.5)

#### BuiltinBots
- 登録表 `BUILTIN: dict[str, dict[str, BuiltinEntry]]`(ゲーム→名前)。`BuiltinEntry(version: int, factory: Callable[[int, int], Bot])`(引数は試合のシードと陣営。乱数を使うボットはこれから乱数を作り決定的にする、11.1)
- にゃんこ型: `idle`(常に待機)、`rush`(資金があれば剣士)、`eco`(収入アップ優先の後に盾)、`random`(シードつき)。クラクラ型: `idle`、`turtle`(塔を建てる)、`raider`(訓練→出撃)
- 組み込みボットの版は登録表の `version` 定数。動作を変えたら版を上げる(相手の母集団の固定、6.3)
- 自然言語ルールボットなど他ノードの信頼できるボットは、`ArenaRunner.register_builtin(game, name, version, factory)` で実行時に登録できる(呼び出し側のコードとして信頼される)

### サンドボックス

#### ContainerBackend 契約
```python
@dataclass(frozen=True)
class ContainerSpec:
    label: str                 # 片付け用のラベル値(実行ごとの ID)
    name: str                  # "arena-runner-<uuid>"
    settings: SandboxSettings

@dataclass(frozen=True)
class ReceiveResult:
    kind: Literal["line", "timeout", "eof", "oversize"]
    line: str | None = None

class ContainerSession(Protocol):
    def send_line(self, line: str) -> None: ...            # 失敗は ContainerExited
    def receive_line(self, timeout_s: float) -> ReceiveResult: ...
    def stderr_tail(self) -> str: ...                      # 末尾 4 KiB(診断用)
    def close(self) -> None: ...                           # 停止+削除。冪等

class ContainerBackend(Protocol):
    def check(self) -> DockerStatus: ...
    def start(self, spec: ContainerSpec) -> ContainerSession: ...
    def cleanup_stale(self, label: str | None = None) -> int: ...   # ラベルつきの残骸を削除した数
```

#### DockerBackend
`DockerState` / `DockerStatus` は `ContainerBackend.check` の戻り値のため `sandbox/protocol.py` に置く。
```python
class DockerState(Enum):
    NOT_INSTALLED = "not_installed"; DAEMON_DOWN = "daemon_down"
    IMAGE_MISSING = "image_missing"; AVAILABLE = "available"

@dataclass(frozen=True)
class DockerStatus:
    state: DockerState
    server_version: str | None
    message_ja: str            # 状態の説明
    hint_ja: str | None        # 次の操作(導入URL・起動・`docker pull python:3.12-slim`)

class CommandRunner(Protocol):   # 既定は subprocess.run。テストは FakeCommandRunner
    def run(self, args: list[str], timeout_s: float) -> CompletedCommand: ...
    def which(self, name: str) -> str | None: ...

def build_run_args(spec: ContainerSpec, harness_source: str) -> list[str]: ...
```
- 判定(4.1〜4.3): `which("docker")` 無し→NOT_INSTALLED。`docker version --format {{.Server.Version}}`(5秒)失敗→DAEMON_DOWN。`docker image inspect <image>`(5秒)失敗→IMAGE_MISSING。合計10秒以内。外部通信・pull をしない
- `build_run_args` が返す引数(2.1〜2.6):
  `docker run --rm -i --name <name> --label arena-runner=<label> --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=16m --memory 256m --memory-swap 256m --cpus 1.0 --pids-limit 64 --cap-drop ALL --security-opt no-new-privileges --user 65534:65534 --env PYTHONDONTWRITEBYTECODE=1 <image> python -I -u -c <harness_source>`
  - `-v`/`--mount`/`-p`/`--privileged` を含めない(テストで検査する)
- `DockerSession`: `subprocess.Popen(args, stdin=PIPE, stdout=PIPE, stderr=PIPE)`。標準出力は読み取りスレッドが `readline(max_line_bytes + 1)` で読み `queue.Queue` に積む(上限超過は `oversize`)。標準エラーは別スレッドで吸い出し末尾 4 KiB を保持。`close()` は stdin を閉じ、`docker rm -f <name>` を実行し、プロセスを待つ(冪等、2.7)
- `cleanup_stale`: `docker ps -aq --filter label=arena-runner` の結果を `docker rm -f`。`ArenaRunner` の実行の開始時と終了時に呼ぶ

#### BotHost(コンテナ内の受け渡しプログラム)
**Event Contract**(1行1 JSON、UTF-8、64 KiB 以下)
- 受信1行目: `{"type": "load", "source": str}`
- 送信: `{"type": "ready"}` または `{"type": "load_error", "error": str}`(ソースに `decide(obs)` 関数も `Bot` クラス(`decide` メソッド)も無い・構文エラー)
- 受信: `{"type": "decide", "seq": int, "obs": object}` → 送信: `{"type": "action", "seq": int, "action": object}` または `{"type": "error", "seq": int, "error": str}`(例外。200文字に切る)
- 受信: `{"type": "close"}` または EOF で終了
- ボットの読み込みは `exec(compile(source, "bot.py", "exec"), module.__dict__)`。読み込み前に `sys.stdout` を `sys.stderr` に差し替え、プロトコルの出力は元の標準出力の記述子だけを使う(ボットの print が行を壊さない)
- 標準ライブラリのみ。Python 3.10〜3.14 で動く。runner の他のモジュールを import しない(コンテナには1ファイルだけが渡る)

#### SandboxedBot
```python
class SandboxedBot:
    def __init__(self, session: ContainerSession, source: str, limits: RunLimits, clock: Callable[[], float] = time.monotonic) -> None: ...
    def start(self) -> None: ...          # load を送り ready を startup_timeout_s 待つ。失敗で Halted(startup_failed)
    def decide(self, obs: dict) -> dict:  # 正常なら行動。異常は SandboxDecisionError(kind) を送出
        ...
    def close(self) -> None: ...
    @property
    def think_seconds(self) -> float: ...
```
- `decide` の異常(3.2〜3.5): `timeout`(判断の制限時間)、`garbage`(JSON でない・`type` が違う・`seq` 不一致は読み捨てて待ち続ける)、`oversize`、`error`(ボットの例外)、`halted`(停止後)、`startup_failed`。`think_seconds` が `match_think_budget_s` を超えた・`eof` → セッションを閉じて Halted
- 例外を送出するだけで、エンジンの `run_match` が `bot_error` を記録し待機に置き換える(エンジンの既存の経路)。行動の形の検証はエンジンが行う

#### BotFactory(実行方針の強制)
```python
class BotFactory:
    def __init__(self, store: Store, backend: ContainerBackend, limits: RunLimits, settings: SandboxSettings) -> None: ...
    def preflight(self, refs: Iterable[BotRef], game: str) -> None: ...
    def create(self, ref: BotRef, game: str, seed: int, seat: int) -> ManagedBot: ...
```
- `preflight`(1.4, 1.6, 4.4): 組み込みは登録表にあるか(無ければ `ConfigError`、選べる名前つき)。`script` が1つでもあれば `backend.check()` を呼び、AVAILABLE 以外なら `SandboxUnavailableError`(状態と次の操作つき)。組み込みだけなら Docker を確かめない
- `create`(1.2, 1.3, 2.6): `builtin` → 登録表の factory を同じプロセスで呼ぶ。`script` → Store からソースを取り、`backend.start` で新しいコンテナを起動して `SandboxedBot` を返す。**`script` を同じプロセスで動かす分岐は存在しない**(1.5)。`ManagedBot` は `decide` と `close()` を持つ(組み込みの `close` は何もしない)
- 本番の `ArenaRunner` は `DockerBackend` を使う。`backend` を差し替える引数は `ArenaRunner` のコンストラクタ(Python API)にだけあり、CLI・設定ファイルからは指定できない

### 実行

#### SeatRecorder
- `run_match` に渡すボットの包み。`decide(obs)` は内側に委ね、例外なら種類(`SandboxDecisionError.kind`、それ以外は `error`)を異常として数えて再送出する(3.6)
- `on_action_result(result)`: 行動数・無効数(`valid` が偽)・使った資金(`max(0, money_before - money_after)`)を数える(8.4, 8.5)
- `stats(damage_dealt, damage_taken) -> SeatStats`

#### Tournament
```python
def plan_round_robin(game: str, bots: list[BotRef], scenarios: list[str], seeds: list[int]) -> list[MatchSpec]
def plan_gauntlet(game: str, challenger: BotRef, opponents: list[BotRef], scenarios: list[str], seeds: list[int], split: str) -> list[MatchSpec]
def plan_comparison(before: BotRef, after: BotRef, cs: ConditionSet) -> list[MatchSpec]
def check_plan_size(plan: list[MatchSpec], limits: RunLimits) -> None      # 超過で LimitExceededError(7.2)
def run_plan(plan: list[MatchSpec], factory: BotFactory, games: Callable[[str], GameAdapter], limits: RunLimits,
             replay_dir: Path | None, clock: Callable[[], float] = time.monotonic) -> TournamentResult
```
- 展開(5.1〜5.3): 組 × シナリオ × シード × 陣営の位置2通り。`plan_comparison` は before と after のそれぞれについて、開発用と未使用条件の gauntlet を作る。`pair_key` = `相手の版|シナリオ|シード|挑戦者の陣営`
- 空の一覧・未知の名前は計画の段階で `ConfigError`(5.5)
- 実行(5.6, 7.3): `ThreadPoolExecutor(parallelism)`。同時に投入するのは `parallelism` 件まで。投入の前ごとに経過時間を確かめ、超えたら投入をやめて `truncated=True`。結果は `index` 順に並べる
- 1試合: 両陣営の `factory.create` → `SeatRecorder` で包む → `GameAdapter.run` → `finally` で両方の `close()`(2.7)→ `validate_replay(result.replay())` が失敗なら `engine_error` を入れた記録(5.7)→ 成功なら `MatchRecord`。`split` が `holdout` ならリプレイを書かず、記録にイベントを含めない(6.4)。それ以外は `replay_dir/<evaluation_id>/<index>.jsonl` に `write_jsonl`(11.3)
- `TournamentResult(records: list[MatchRecord], truncated: bool, elapsed_s: float)`

### 集計と判定

#### Metrics
```python
def wilson(successes: float, n: int, z: float = 1.96) -> tuple[float, float]
def summarize(records: list[MatchRecord], bot: BotRef, by: Literal["all", "opponent", "scenario", "seat"] = "all") -> dict[str, BotMetrics]
def paired_diff(records: list[MatchRecord], before: BotRef, after: BotRef, split: str) -> PairedDiff

@dataclass(frozen=True)
class BotMetrics:
    games: int; wins: int; losses: int; draws: int
    win_rate: float; win_rate_ci: tuple[float, float]
    score_rate: float; score_rate_ci: tuple[float, float]       # 勝ち1・引き分け0.5
    avg_damage_dealt: float; avg_damage_taken: float
    resource_efficiency: float | None                           # 与ダメージ合計 / 使った資金合計。資金0は None
    invalid_action_rate: float; anomaly_rate: float              # anomaly_rate = 異常数 / 判断数

@dataclass(frozen=True)
class PairedDiff:
    pairs: int; mean: float; ci: tuple[float, float] | None      # 正規近似(平均 ± z×標準偏差/√n)。pairs < 2 は None
```
- `engine_error` のある記録は除く(5.7)。`by` で相手・シナリオ・陣営ごとに分ける(8.6)
- 得点率の区間は成功数「勝ち + 0.5×引き分け」で Wilson を使う近似(research.md に記録)

#### Evaluator
```python
@dataclass(frozen=True)
class DecisionRule:
    min_holdout_pairs: int = 20
    max_invalid_rate_increase: float = 0.01    # after − before の無効行動率の許容
    max_anomaly_rate: float = 0.05             # after の異常の率の上限
    z: float = 1.96

Verdict = Literal["adopt", "reject", "inconclusive"]

@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reasons_ja: list[str]
    rule: DecisionRule
    dev: PairedDiff | None; holdout: PairedDiff | None
    before_metrics: BotMetrics; after_metrics: BotMetrics

class Evaluator:
    def decide(self, records: list[MatchRecord], before: BotRef, after: BotRef, truncated: bool, rule: DecisionRule = DecisionRule()) -> Decision
```
- 判定不能(9.6)を先に調べる: `truncated`、未使用条件の対の数 < `min_holdout_pairs`、記録の `rules_fingerprint` がシナリオ内で一致しない
- 採用(9.3): 未使用条件の差の区間の下限 > 0、かつ after の無効行動率 ≤ before + 許容、かつ after の異常の率 ≤ 上限
- 却下(9.4, 9.5): 満たさない条件をすべて理由に入れる。開発用の下限 > 0 かつ未使用条件の下限 ≤ 0 なら「過学習の疑い: 開発用の条件では改善したが、未使用条件では有意な改善がない」を含める
- 純粋関数。保存した記録と規則から同じ判定を再現できる(9.7)

### 保存・評価条件・窓口

#### Store
- `Store(path: Path)`。各公開メソッドは1トランザクション(`with conn:`)。書き込みは呼び出し側のスレッド(主スレッド)だけで行う(並行実行のスレッドは書かない)
```python
def register_version(self, bot: str, source: str, parent: int | None, note: str) -> tuple[BotRef, bool]   # (版, 新規か)。同じ sha256 は既存を返す(10.2)
def get_source(self, ref: BotRef) -> str
def list_versions(self, bot: str) -> list[VersionInfo]
def adopted(self, bot: str) -> BotRef | None
def adopt(self, ref: BotRef, decision_id: int) -> None        # decision が adopt で ref が after のときだけ(10.3)
def save_evaluation(self, ev: EvaluationRow, records: list[MatchRecord], decision: Decision | None) -> int
def history(self, bot: str) -> list[EvaluationSummary]        # 10.4
def holdout_usage_count(self, condition_set_id: str) -> int    # 6.5
```
- ソースの上限 `max_source_bytes`(256 KiB)。超過は `ConfigError`

#### ConditionSet
- JSON 形式(`runner/conditions/<game>.json`):
```json
{"id": "battlecats-v1", "game": "battlecats",
 "dev":     {"opponents": ["builtin:idle@1", "builtin:rush@1", "builtin:eco@1"], "scenarios": ["basic", "decisive"], "seeds": [101, 102, 103, 104, 105]},
 "holdout": {"opponents": ["builtin:random@1", "builtin:rush@1"], "scenarios": ["basic", "decisive"], "seeds": [9001, 9002, 9003, 9004, 9005]},
 "holdout_reuse_warn": 20}
```
- `load_condition_set(path, store, games) -> ConditionSet`(6.1〜6.3): 相手は `kind:name@version` の固定の版のみ(名前だけは `ConfigError`)。開発用と未使用のシードの重なり、未使用の空の一覧、未知のシナリオ・存在しない版は `ConfigError`(重なった値・不足した項目を示す)
- 既定の未使用条件の対の数: 2相手 × 2シナリオ × 5シード × 2陣営 = 40(≥ `min_holdout_pairs`)

#### ArenaRunner(窓口)
```python
class ArenaRunner:
    def __init__(self, data_dir: Path | None = None, limits: RunLimits = RunLimits(), sandbox: SandboxSettings = SandboxSettings(),
                 backend: ContainerBackend | None = None, settings: Settings | None = None) -> None: ...
    def docker_status(self) -> DockerStatus: ...
    def register_script(self, bot: str, source: str, parent: int | None = None, note: str = "") -> BotRef: ...
    def register_builtin(self, game: str, name: str, version: int, factory: Callable[[int, int], Bot]) -> BotRef: ...
    def versions(self, bot: str) -> list[VersionInfo]: ...
    def tournament(self, game: str, bots: list[BotRef], scenarios: list[str], seeds: list[int]) -> TournamentReport: ...
    def evaluate(self, game: str, after: BotRef, before: BotRef | None = None, conditions: str | Path | None = None,
                 rule: DecisionRule = DecisionRule()) -> EvaluationReport: ...
    def adopt(self, decision_id: int) -> BotRef: ...
```
- `evaluate`: before 省略時は採用中の版(無ければ `ConfigError`)。preflight → 計画 → 上限の事前検査 → `run_plan` → `Evaluator.decide` → 保存。報告(`EvaluationReport`)は判定・理由・指標・開発用の試合の記録とリプレイのパス・未使用条件は集計値だけ(6.4)・利用回数の警告(6.5)を持つ
- 実行の前後に `backend.cleanup_stale` を呼ぶ(Docker が使えるときだけ)

### CLI
- `python runner/run.py <command>`(12.1):
  - `check` — Docker の状態と次の操作(4.1, 4.2)
  - `register <bot> <file.py> [--parent N] [--note TEXT]` — 版の登録
  - `versions <bot>` — 版の一覧・採用中・判定の履歴
  - `tournament --game G --bots REF... [--scenarios ...] [--seeds ...]` — 総当たり
  - `evaluate --game G --after REF [--before REF] [--conditions PATH]` — 改善前後の評価
  - `adopt <decision_id>` — 採用の記録
- 入口は `main(argv: list[str], runner: ArenaRunner | None = None) -> int`。`runner` はテストが偽の部品を差し込んだ窓口を渡すためのもので、コマンドの引数・設定ファイルからコンテナ部品は選べない
- 成功は要点を日本語で表示し終了コード0。`RunnerError` は原因と次の操作を表示し終了コード2、想定外の例外は1(12.2, 12.3)

## Data Models

### Physical Data Model(SQLite)
| テーブル | 列 | 制約 |
|---|---|---|
| `bots` | `name TEXT PK`, `adopted_version INTEGER NULL` | |
| `versions` | `id INTEGER PK`, `bot TEXT`, `number INTEGER`, `source TEXT`, `sha256 TEXT`, `parent INTEGER NULL`, `note TEXT`, `created_at TEXT` | `UNIQUE(bot, number)`, `UNIQUE(bot, sha256)` |
| `evaluations` | `id INTEGER PK`, `kind TEXT`(tournament/compare), `game TEXT`, `condition_set_id TEXT NULL`, `uses_holdout INTEGER`, `limits_json TEXT`, `fingerprints_json TEXT`, `truncated INTEGER`, `created_at TEXT` | |
| `matches` | `evaluation_id INTEGER`, `idx INTEGER`, `split TEXT`, `scenario TEXT`, `seed INTEGER`, `seat0 TEXT`, `seat1 TEXT`, `pair_key TEXT`, `winner INTEGER NULL`, `ticks INTEGER`, `stats_json TEXT`, `rules_fingerprint TEXT`, `replay_path TEXT NULL`, `engine_error TEXT NULL` | `PK(evaluation_id, idx)` |
| `decisions` | `id INTEGER PK`, `evaluation_id INTEGER`, `bot TEXT`, `before_ref TEXT`, `after_ref TEXT`, `verdict TEXT`, `reasons_json TEXT`, `rule_json TEXT`, `metrics_json TEXT`, `adopted_at TEXT NULL` | |
- スキーマの版を `PRAGMA user_version = 1` で持つ。組み込みボットは `versions` に入れない(登録表が正)。`BotRef` は文字列表記で保存する
- 未使用条件の行の `replay_path` は常に NULL(6.4)

## Error Handling

### Error Strategy
- 実行前に検出できるもの(Docker の状態・名前・条件の組・上限・ソースの大きさ)はすべて1試合目の前に `RunnerError` の派生で止め、何も保存しない
- 試合中のボットの異常は試合を止めず、待機に置き換えて数える(3章)
- エンジンの異常(リプレイの検証失敗、`run_match` の例外)はその試合だけ `engine_error` として記録し、集計から除き、報告に含める
- コンテナは `finally` で必ず閉じる。プロセスの異常終了で残ったものは次の実行の開始時に `cleanup_stale` で消す

### Error Categories and Responses
| 状況 | 例外 / 記録 | 日本語の表示例 |
|---|---|---|
| Docker 未導入 | `SandboxUnavailableError` | 「Docker が見つかりません。AI生成ボットは Docker のコンテナの中でしか実行しません。Docker Desktop を導入してから `python runner/run.py check` で確認してください」 |
| エンジン停止 | 同上 | 「Docker は導入済みですが動いていません。Docker Desktop を起動してください」 |
| イメージ未取得 | 同上 | 「実行用イメージ python:3.12-slim がありません。`docker pull python:3.12-slim` を実行してください」 |
| 計画が上限超過 | `LimitExceededError` | 「計画した試合数 1200 が上限 500 を超えています。相手・シナリオ・シードを減らすか上限を見直してください」 |
| 条件の組の不正 | `ConfigError` | 「開発用と未使用条件のシードが重なっています: 101」 |

### Monitoring
- 標準のログ(`logging`、名前 `arena_runner`)に、試合の開始・終了・異常・コンテナの起動と削除を INFO/WARNING で出す。コンテナの標準エラーの末尾は異常時だけ DEBUG で出す

## Testing Strategy
テストは `tests/runner/`。コマンドはリポジトリのルートで `python -m unittest discover -s tests/runner -p "<pattern>"`。

### Unit Tests
- `build_run_args` が隔離の引数(ネットワークなし・read-only・tmpfs・メモリ/CPU/pids・cap-drop・no-new-privileges・非root)をすべて含み、マウント・ポート・privileged を含まない(2.1〜2.5)
- Docker の判定が、偽のコマンド実行部品で4状態と日本語の案内を返し、10秒の上限内の時間指定で呼ぶ(4.1〜4.3)
- BotHost を文字列のストリームで動かし、`decide` 関数/`Bot` クラスの読み込み・例外・print の逸らし・load_error を確かめる(3.1, 3.3)
- Wilson 区間・対応のある差・指標の分割(8.1〜8.6、9.2)、判定規則の全分岐(9.3〜9.6)
- 条件の組の検証(重なり・空・名前だけの相手)と上限の検証(6.2, 6.3, 7.4)

### Integration Tests(偽のコンテナ部品)
- AI生成ボットを含む評価が、偽の部品の状態が「未導入」のとき1試合も始めず `SandboxUnavailableError` になり、組み込みだけなら成功する(1.4, 4.4)
- 偽の部品で、制限時間超過・壊れた応答・大きすぎる応答・例外・予算超過・起動失敗のそれぞれが待機と異常の数になり、試合が最後まで進み、コンテナが閉じられる(2.6, 2.7, 3.2〜3.6)
- 両エンジンのモックで総当たり・比較の計画が両陣営・全シードを含み、並行数1と4で結果が同じ(5.1〜5.6, 11.1)
- 未使用条件の試合のリプレイが保存されず、報告に詳細が無い(6.4)。利用回数の警告(6.5)
- 版の登録・重複・採用・履歴が再起動(Store の開き直し)後も残る(10.1〜10.5)

### E2E Tests
- CLI の `check`・`register`・`versions`・`tournament`・`evaluate`・`adopt` を一時保存先で実行し、日本語の出力と終了コードを確かめる(12.1〜12.3)

### Docker の実地テスト(`test_docker_live.py`、Docker が使えなければ `unittest.skipUnless` で理由つきスキップ、13.4)
- ネットワーク接続が失敗する、`/tmp` 以外への書き込みが失敗する、uid が0でない、メモリの上限で落ちても試合が続く、制限時間超過で待機になる、終了後にラベルつきのコンテナが残らない(2.1〜2.7, 3.2, 3.4)

## Security Considerations
- 脅威: AI生成コードによるネットワーク送信、PCのファイルの読み書き、資源の占有(フォーク爆弾・メモリ)、相手ボットへの干渉、試合間の情報の持ち越し、プロトコルを壊す出力
- 対策: 上記の Docker の引数、マウントなし、1試合1陣営ごとのコンテナ、行の大きさの上限、`seq` による応答の対応づけ、ホスト側での行動の形の検証(エンジン)
- 限界: コンテナはホストのカーネル(Docker Desktop では WSL2 の VM のカーネル)を共有する。README に明記し、より強い隔離は将来の選択肢とする
- AI生成コードを同じプロセスで動かす経路を作らない。偽のコンテナ部品はテスト側にだけ置く

## Performance & Scalability
- 組み込みボットだけの1試合(にゃんこ型 basic、400 tick)は 0.1 秒程度。既定の比較(200試合)は数十秒
- コンテナを使う1試合は起動2回(Docker Desktop で各1〜3秒)+ 判断の時間。既定の比較で数分〜十数分。並行数(既定1、最大8)で短縮する
