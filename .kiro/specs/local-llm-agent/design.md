# Design Document

## Overview
**Purpose**: ローカル LLM サーバー(Ollama、`127.0.0.1:11434`)に試合中の判断をさせる LLM ボットと、複数のモデルを同じ条件の試合で比べるベンチマークを提供する。
**Users**: 実験をする開発者が、エンジン・runner・live-arena で LLM ボットを対戦させ、ベンチマークでこの PC に合うモデル(`qwen3.5:4b`・`qwen3.5:9b`・`gemma4:e4b` など)を選ぶ。
**Impact**: 新しいパッケージ `agent-loop/llm/llm_agent/` を足す。live-arena に外部エージェントの種類 `ollama` を足す(既存の種類の動作は変えない)。エンジン・契約・runner・play-console は変更しない。

### Goals
- 観測とカタログから日本語の問い合わせを作り、契約の行動を返す `decide(obs)` のボット(にゃんこ型・クラクラ型)
- 不正な応答・時間切れ・通信エラーで試合を止めず、理由と計測値を判断ごとに残す
- モデル × シナリオ × シード × 相手 × 両陣営の試合を上限つきで回し、JSON・Markdown・判断ごとの JSONL に保存するベンチマーク
- LLM サーバーが無くても通るテスト(偽サーバー)と、あるときだけ動く実サーバーのテスト

### Non-Goals
- 試合後のログ分析・ボットの自動修正(ai-agent-improvement-loop)
- モデルの取得・サーバーの起動、このPC以外やクラウドの LLM
- 実行できる行動の絞り込み・戦略の助言など、ルールの計算をボット側で行うこと
- play-console の相手の方針への追加、runner の評価・保存の仕組みへの組み込み
- 再試行・会話の履歴・ストリーミング・並行実行

## Boundary Commitments

### This Spec Owns
- `agent-loop/llm/` 以下のすべて(LLM ボット、Ollama への接続、行動の形、問い合わせ、出来事の要約、判断の記録と集計、ベンチマークと CLI、README)
- 判断の記録(`DecisionRecord`)とベンチマークの出力(JSON・Markdown・JSONL)の形
- live-arena の種類 `ollama` の追加分(設定の解釈・エージェントの組み立て・画面の選択肢・読み込みパス)
- `tests/local-llm-agent/`(偽の Ollama サーバー、テスト、README)

### Out of Boundary
- 契約(arena-interface)の項目・語彙・検証。LLM ボットは `validate_action` を使うだけ
- エンジンの行動の有効・無効の判定、戦闘、カタログの値
- live-arena の判断の確定の規則(同期・リアルタイム・承認・`error_text`)と既存の種類 `policy`・`http`
- runner の総当たり・評価・保存・組み込みボットの登録表の中身(読むだけ)
- play-console(変更しない)

### Allowed Dependencies
- 標準ライブラリ(`urllib`・`json`・`http.server`・`argparse`・`statistics`・`dataclasses`・`threading`)
- `arena_interface.validate`(`validate_action`・`UNITS`・`ACTIONS`・`BUILDABLE`)
- 本物のエンジンの公開名(`battlecats_engine`・`clash_engine` の `run_match`・`SCENARIOS`・`catalog`)と既定のボット(`battlecats_bots.make_preset`・`clash_bots.make_preset`)— ベンチマークだけ
- `arena_runner.metrics.wilson`、`arena_runner.builtin_bots.get_builtin`・`builtin_names` — ベンチマークだけ
- 依存の向き: Settings → OllamaClient / ActionSchema / EventDigest → PromptBuilder → LlmBot → DecisionStats → bench(plan → run → report)→ cli。左の層は右を import しない。ボット本体(`bench` 以外)は runner とエンジンを import しない
- live-arena は `llm_agent` の公開名(`LlmBot`・`LlmSettings`・`LlmConfigError`)だけを import する

### Revalidation Triggers
- 契約の行動の語彙・引数の変更(行動の形と整形の表を直す)
- エンジンのフック(`on_events`・`on_action_result`)の呼び方や行動結果の項目の変更
- live-arena の `AgentSpec`・`make_agent`・`error_text` の変更
- runner の `wilson`・`get_builtin` の名前や引数の変更
- Ollama の `/api/chat` の要求・応答の項目の変更(版の更新時)

## Architecture

### Existing Architecture Analysis
- エンジン(`run_match`)は判断点ごとに `on_events` → `decide` → `on_action_result` を呼び、`decide` の例外を `bot_error` と待機にする。LLM ボットはこの形に合わせる
- live-arena は `AgentWorker` が別スレッドで `decide` を呼び、例外を `error_text` で日本語にして `error_wait` にする。種類は `config.AGENT_KINDS` と `agents.make_agent` の分岐で決まる
- runner は `wilson` と組み込みボットの登録表を公開関数として持つ

### Architecture Pattern & Boundary Map

```mermaid
graph TB
    subgraph LlmAgent
        Settings
        OllamaClient
        ActionSchema
        EventDigest
        PromptBuilder
        LlmBot
        DecisionStats
    end
    subgraph Bench
        BenchPlan
        BenchRunner
        BenchReport
        BenchCli
    end
    LlmBot --> PromptBuilder
    LlmBot --> OllamaClient
    LlmBot --> ActionSchema
    PromptBuilder --> EventDigest
    PromptBuilder --> ActionSchema
    LlmBot --> Settings
    BenchCli --> BenchPlan
    BenchCli --> BenchRunner
    BenchCli --> BenchReport
    BenchRunner --> LlmBot
    BenchRunner --> Engines
    BenchPlan --> RunnerBuiltins
    BenchReport --> DecisionStats
    BenchReport --> RunnerWilson
    OllamaClient --> OllamaServer
    LiveArena --> LlmBot
    Engines --> LlmBot
    LlmBot --> Contract
```

**Architecture Integration**:
- Selected pattern: 同じプロセスのボット(`decide(obs)`)+ 薄い HTTP クライアント。HTTP の外部エージェントにしない理由はフック(直近の出来事・前回の無効理由)を使うため(research.md)
- Domain/feature boundaries: ゲームに依存する部分は ActionSchema・PromptBuilder・EventDigest の表に閉じ込め、LlmBot・DecisionStats・Bench はゲームに依存しない
- Existing patterns preserved: `agent_mock` と同じパッケージの置き方・偽サーバーの方式・loopback のみの接続・日本語のエラー(選べる値つき)
- New components rationale: 各部品は1ファイル1責務(File Structure Plan)
- Steering compliance: 標準ライブラリのみ、契約経由の結合、テストは `tests/local-llm-agent/`

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| CLI | Python 3.10+ `argparse` | ベンチマークの起動 | 開発環境は 3.14 |
| Backend / Services | `urllib.request`、`json` | Ollama `/api/chat`・`/api/tags`・`/api/version` | 追加の依存なし |
| Data / Storage | JSON・Markdown・JSONL のファイル | ベンチマークの保存 | 既定の保存先 `agent-loop/llm/results/`(Git の対象外) |
| Infrastructure / Runtime | Ollama v0.35.1(`127.0.0.1:11434`、Vulkan・内蔵 GPU) | LLM の実行 | 利用者が起動する。このspecは起動・取得をしない |
| Test | `unittest`、`http.server` | 偽の Ollama サーバー | 実サーバーのテストは自動で飛ばす |

## File Structure Plan

### Directory Structure
```
agent-loop/llm/
├── README.md                 # 役割・使い方(ボット・live-arena・ベンチマーク)・既定値・注意(リアルタイムモードの遅れ)
├── benchmark.py              # 起動用: bootstrap で読み込みパスを足し llm_agent.cli.main を呼ぶ
├── results/                  # ベンチマークの既定の保存先(生成物。.gitignore)
└── llm_agent/
    ├── __init__.py           # 公開名: LlmBot, LlmSettings, LlmConfigError, LlmDecisionError, DecisionRecord, OllamaClient, OllamaError, summarize_decisions
    ├── bootstrap.py          # リポジトリのルートを探し、契約・本物のエンジン・runner のフォルダを sys.path に足す
    ├── settings.py           # LlmSettings(判断の設定と既定値)・from_dict の検証・LlmConfigError
    ├── ollama_client.py      # OllamaClient(loopback のみ・期限・本文の上限)・ChatResult・OllamaError
    ├── schemas.py            # ゲームごとの応答の JSON スキーマ・応答の文字列を契約の行動に整形して確かめる
    ├── digest.py             # 契約のイベントを自陣から見た短い日本語の1行にする(ゲームごとの表)
    ├── prompts.py            # システム文(試合中固定)とユーザー文(観測・出来事・前回の結果・指示メモ)の組み立て
    ├── bot.py                # LlmBot(decide・on_events・on_action_result・判断の記録)・DecisionRecord・LlmDecisionError
    ├── stats.py              # 判断の記録の集計(DecisionStats・summarize_decisions)
    ├── cli.py                # ベンチマークの引数の解釈・終了コード・中断の扱い
    └── bench/
        ├── __init__.py
        ├── plan.py           # BenchConfig・相手の名前の解決・試合の計画の展開・上限の事前検査
        ├── run.py            # 事前の確認と読み込み・1試合の実行・時間の上限と中断・試合ごとの結果
        └── report.py         # モデルごとの集計(全体・相手ごと・陣営ごと)・JSON/Markdown/JSONL の保存

tests/local-llm-agent/
├── README.md                 # 置き場・実行方法・各テストの対象・実サーバーのテストの条件(環境変数)
├── helpers.py                # 読み込みパスの設定・小さな観測とカタログ・記録用のボット
├── fake_ollama.py            # 偽の Ollama サーバー(台本どおりの応答・遅延・状態コード・切断・要求の記録)
├── test_bootstrap.py
├── test_fake_ollama.py
├── test_settings.py
├── test_ollama_client.py
├── test_schemas.py
├── test_digest.py
├── test_prompts.py
├── test_bot.py
├── test_bot_hooks.py         # フック・例外で知らせる動作・runner 向けの作り方
├── test_stats.py
├── test_engines.py           # 本物のエンジン2種と runner の実行時登録での試合
├── test_bench_plan.py
├── test_bench_run.py
├── test_bench_report.py
├── test_cli.py
├── test_live_arena.py        # live-arena の種類 ollama(設定・組み立て・試合・失敗の表示)
├── test_live_arena_page.py   # live-arena の画面の選択肢とモデル名の欄
└── test_live_ollama.py       # 実サーバー(サーバーとモデルが無ければ自動で飛ばす)
```

### Modified Files
- `live-arena/live_arena/config.py` — `AGENT_KINDS` に `ollama`、`AgentSpec.model` を追加、`_parse_agent` に `ollama` の検証(モデル名・接続先・期限の既定 60 秒)
- `live-arena/live_arena/agents.py` — `make_agent` に `ollama` の分岐(カタログつきの `LlmBot(on_failure="raise")`)
- `live-arena/live_arena/bootstrap.py` — `NODE_DIRS` に `agent-loop/llm` を追加
- `live-arena/live_arena/static/index.html` — 種類の選択肢「ローカルLLM(Ollama)」、モデル名の入力欄、`toggleAgentKind`・`buildConfig` の対応
- `tests/live-arena/helpers.py` — 読み込みパスに `agent-loop/llm` を追加(既存のテストが種類 `ollama` の組み立てを読み込めるように)
- `.gitignore` — `agent-loop/llm/results/` を追加
- `tests/README.md`、`agent-loop/README.md` — 置き場と子フォルダ `llm/` の行を追加

## System Flows

### 1回の判断
```mermaid
sequenceDiagram
    participant Engine
    participant LlmBot
    participant PromptBuilder
    participant OllamaClient
    participant Ollama
    Engine->>LlmBot: on_events new events
    Engine->>LlmBot: decide obs
    LlmBot->>PromptBuilder: user message from obs digest last result notes
    LlmBot->>OllamaClient: chat model messages schema options
    OllamaClient->>Ollama: POST api chat
    Ollama-->>OllamaClient: message content and counts
    OllamaClient-->>LlmBot: ChatResult or OllamaError
    LlmBot->>LlmBot: normalize and validate action
    LlmBot-->>Engine: action or wait
    Engine->>LlmBot: on_action_result valid reason
```

- 失敗(`OllamaError` の種類 timeout・unavailable・server_error、整形・検証の失敗 malformed)は記録してから、`on_failure` に従い待機を返すか `LlmDecisionError` を出す
- `on_action_result` は直前の判断の記録にエンジンでの結果を書き足し、次のユーザー文の「前回の行動の結果」に使う

### ベンチマーク
```mermaid
graph TB
    Start --> Parse
    Parse --> Plan
    Plan --> LimitCheck
    LimitCheck --> Preflight
    Preflight --> ModelLoop
    ModelLoop --> Warmup
    Warmup --> MatchLoop
    MatchLoop --> TimeCheck
    TimeCheck --> RunMatch
    RunMatch --> MatchLoop
    TimeCheck --> Save
    MatchLoop --> ModelLoop
    ModelLoop --> Save
    Save --> Done
```

- 計画と上限の検査は試合の前に終える(誤りは終了コード 2)。事前の確認(サーバー・全モデルの有無)の失敗は終了コード 3
- 各試合の前に経過時間を確かめ、上限を超えていれば残りを始めず `truncated` で保存する。Ctrl+C は `interrupted` で保存してから終了コード 130

## Requirements Traceability

| Requirement | Summary | Components | Interfaces | Flows |
|-------------|---------|------------|------------|-------|
| 1.1 | 観測→問い合わせ→行動 | LlmBot, PromptBuilder, OllamaClient | `LlmBot.decide` | 1回の判断 |
| 1.2 | 両ゲーム | ActionSchema, PromptBuilder, EventDigest | `action_schema`, `build_system`, `build_user` | 1回の判断 |
| 1.3 | ルールの計算を加えない | PromptBuilder | `build_system`, `build_user` | — |
| 1.4 | 指示メモ | PromptBuilder | `build_user` | — |
| 1.5 | 前回の無効理由 | LlmBot, PromptBuilder | `on_action_result`, `build_user` | 1回の判断 |
| 1.6 | 直近の出来事の件数 | LlmBot, EventDigest, PromptBuilder | `on_events`, `digest_event` | — |
| 1.7 | 毎回独立の問い合わせ | LlmBot, PromptBuilder | `decide` | — |
| 2.1 | 行動の形の指定 | ActionSchema, OllamaClient | `action_schema`, `chat(format=)` | — |
| 2.2 | 必要な項目だけ返す | ActionSchema | `parse_action` | — |
| 2.3 | 不正な応答→待機 | LlmBot, ActionSchema | `decide`, `parse_action` | — |
| 2.4 | 時間切れ→待機 | LlmBot, OllamaClient | `OllamaError(kind="timeout")` | — |
| 2.5 | 通信・サーバーのエラー→待機 | LlmBot, OllamaClient | `OllamaError` | — |
| 2.6 | 例外で知らせる動作 | LlmBot | `on_failure="raise"`, `LlmDecisionError` | — |
| 2.7 | 有効・無効を判定しない | LlmBot, ActionSchema | `parse_action` | — |
| 3.1 | 設定の項目 | Settings | `LlmSettings` | — |
| 3.2 | 設定の検証 | Settings | `LlmSettings.from_dict`, `validate` | — |
| 3.3 | 既定値 | Settings | `LlmSettings` | — |
| 3.4 | 思考モード | Settings, OllamaClient, LlmBot | `think`, `ChatResult.thinking_chars` | — |
| 4.1 | このPCだけ | OllamaClient, Settings | `OllamaClient.__init__` | — |
| 4.2 | サーバー無し | OllamaClient, BenchRunner | `ensure_ready`, `OllamaError(kind="unavailable")` | ベンチマーク |
| 4.3 | モデル無し | OllamaClient, BenchRunner | `ensure_ready`, `OllamaError(kind="model_not_found")` | ベンチマーク |
| 4.4 | 応答の大きさの上限 | OllamaClient | `MAX_RESPONSE_BYTES` | — |
| 4.5 | 追加の部品なし | 全体 | — | — |
| 5.1 | 判断の記録 | LlmBot | `DecisionRecord` | — |
| 5.2 | トークン数・時間 | OllamaClient, LlmBot | `ChatResult` | — |
| 5.3 | エンジンの結果 | LlmBot | `on_action_result` | 1回の判断 |
| 5.4 | 集計 | DecisionStats | `summarize_decisions` | — |
| 6.1 | エンジンにそのまま渡す | LlmBot | `decide` | 1回の判断 |
| 6.2 | フックの有無 | LlmBot | `on_events`, `on_action_result` | — |
| 6.3 | runner の実行時登録 | LlmBot | `LlmBot.factory` | — |
| 6.4 | 例外を出さない | LlmBot | `on_failure="wait"` | — |
| 7.1 | 種類 ollama | LiveArenaOllamaKind | `AgentSpec(kind="ollama", model)`, 画面 | — |
| 7.2 | 設定エラー | LiveArenaOllamaKind | `_parse_agent` | — |
| 7.3 | 判断の確定の規則で扱う | LiveArenaOllamaKind | `make_agent` | — |
| 7.4 | 失敗の表示 | LiveArenaOllamaKind, LlmBot | `LlmDecisionError` → `error_text` | — |
| 7.5 | 既存の種類を変えない | LiveArenaOllamaKind | — | — |
| 8.1 | 計画の展開 | BenchPlan | `plan_matches` | ベンチマーク |
| 8.2 | 相手の選択 | BenchPlan | `resolve_opponent` | — |
| 8.3 | 名前の誤り | BenchPlan, BenchCli | `BenchConfigError` | ベンチマーク |
| 8.4 | 試合数の上限 | BenchPlan | `check_limits` | ベンチマーク |
| 8.5 | 時間の上限 | BenchRunner | `run_benchmark` | ベンチマーク |
| 8.6 | 最大tickの差し替え | BenchPlan, BenchRunner | `make_scenario` | — |
| 8.7 | 事前の確認と読み込み | BenchRunner, OllamaClient | `preflight`, `warm_up` | ベンチマーク |
| 8.8 | 中断 | BenchRunner, BenchCli | `run_benchmark`, `main` | ベンチマーク |
| 9.1 | 集計の項目 | BenchReport, DecisionStats | `aggregate` | — |
| 9.2 | 相手ごと・陣営ごと | BenchReport | `aggregate` | — |
| 9.3 | JSON と Markdown | BenchReport | `write_report` | — |
| 9.4 | 判断ごとの JSONL | BenchReport | `write_report` | — |
| 9.5 | 日時入りの名前・上書きなし | BenchReport | `output_paths` | — |
| 9.6 | エンジンの例外 | BenchRunner, BenchReport | `MatchOutcome.error` | — |
| 10.1 | 偽サーバー | FakeOllama | `FakeOllama` | — |
| 10.2 | 自動で飛ばす | LiveTests | `test_live_ollama` | — |
| 10.3 | テストの置き場と README | TestsLayout | `tests/local-llm-agent/README.md` | — |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies (P0/P1) | Contracts |
|-----------|--------------|--------|--------------|--------------------------|-----------|
| Settings | 設定 | 判断の設定・既定値・検証 | 3.1, 3.2, 3.3, 3.4, 4.1 | — | State |
| OllamaClient | 接続 | Ollama への HTTP | 2.1, 2.4, 2.5, 4.1–4.5, 5.2 | Ollama (P0) | Service, API |
| ActionSchema | 行動の形 | スキーマと整形・検証 | 1.2, 2.1, 2.2, 2.3, 2.7 | arena_interface.validate (P0) | Service |
| EventDigest | 問い合わせ | イベントの日本語1行 | 1.2, 1.6 | — | Service |
| PromptBuilder | 問い合わせ | システム文・ユーザー文 | 1.1–1.7, 3.4 | ActionSchema, EventDigest (P0) | Service |
| LlmBot | ボット | 判断・失敗の扱い・記録 | 1.1, 1.5, 1.7, 2.2–2.7, 5.1–5.3, 6.1–6.4 | OllamaClient, PromptBuilder (P0) | Service, State |
| DecisionStats | 集計 | 判断の記録の集計 | 5.4, 9.1 | — | Service |
| BenchPlan | ベンチマーク | 設定・相手・計画・上限 | 8.1–8.4, 8.6 | runner builtins, エンジン (P1) | Service |
| BenchRunner | ベンチマーク | 事前の確認・試合の実行 | 4.2, 4.3, 8.5, 8.7, 8.8, 9.6 | LlmBot, エンジン (P0) | Batch |
| BenchReport | ベンチマーク | 集計と保存 | 9.1–9.6 | DecisionStats, runner wilson (P0) | Batch |
| BenchCli | ベンチマーク | 引数・終了コード | 8.3, 8.8 | BenchPlan, BenchRunner, BenchReport (P0) | Service |
| LiveArenaOllamaKind | 結合(live-arena) | 種類 ollama | 7.1–7.5 | LlmBot (P0) | Service |
| FakeOllama / LiveTests / TestsLayout | テスト | 偽サーバー・実サーバーのテスト・置き場 | 10.1, 10.2, 10.3 | — | — |

### 設定と接続

#### Settings(`llm_agent/settings.py`)

| Field | Detail |
|-------|--------|
| Intent | 判断の設定の値と既定値を1か所に持ち、範囲を確かめる |
| Requirements | 3.1, 3.2, 3.3, 3.4, 4.1 |

**Contracts**: State [x]

```python
DEFAULT_BASE_URL = "http://127.0.0.1:11434"

@dataclass(frozen=True)
class LlmSettings:
    model: str                         # 1〜200文字、空白だけは不可
    think: bool | None = False         # False: think=false を送る / True: think=true / None: 送らない
    temperature: float = 0.2           # 0.0〜2.0
    max_tokens: int | None = None      # 1〜8192。None は think=True なら 2048、それ以外は 256
    timeout_s: float = 60.0            # 0 より大きく 600 以下(判断1回の期限)
    load_timeout_s: float = 300.0      # 0 より大きく 1800 以下(読み込みの問い合わせの期限)
    recent_events: int = 8             # 0〜50(ユーザー文に入れる直近の出来事の上限)
    num_ctx: int = 8192                # 512〜131072
    keep_alive: str = "10m"
    with_reason: bool = False          # True なら応答の先頭に短い理由の欄を加える
    base_url: str = DEFAULT_BASE_URL   # http://127.0.0.1 または http://localhost のみ

    def resolved_max_tokens(self) -> int: ...
    @classmethod
    def from_dict(cls, d: dict) -> "LlmSettings": ...   # 未知のキー・型違い・範囲外は LlmConfigError

class LlmConfigError(ValueError): ...   # 日本語。項目名と許される範囲を含む
```
- `__post_init__` で検証し、作った時点で不正な値を拒む(3.2)。bool を数値として受け取らない

#### OllamaClient(`llm_agent/ollama_client.py`)

| Field | Detail |
|-------|--------|
| Intent | Ollama の HTTP API を urllib で呼び、結果と失敗を型で返す |
| Requirements | 2.1, 2.4, 2.5, 4.1, 4.2, 4.3, 4.4, 4.5, 5.2 |

**Dependencies**: External: Ollama v0.35.1 `/api/chat`・`/api/tags`・`/api/version`(P0)

**Contracts**: Service [x] / API [x]

```python
MAX_RESPONSE_BYTES = 1_048_576
SHORT_TIMEOUT_S = 5.0

OllamaErrorKind = Literal["unavailable", "timeout", "server_error", "model_not_found", "bad_response"]

class OllamaError(RuntimeError):
    kind: OllamaErrorKind
    status: int | None                 # HTTP の状態コード(あれば)
    detail: str                        # サーバーの error 文など(200文字まで)
    # str(e) は日本語の理由。unavailable は起動方法の案内(ollama serve)、model_not_found は ollama pull <名前> の案内を含む

@dataclass(frozen=True)
class ChatResult:
    content: str
    thinking_chars: int
    wall_ms: int                       # 送信から受信完了まで(time.monotonic)
    prompt_tokens: int | None          # prompt_eval_count
    eval_tokens: int | None            # eval_count
    prompt_eval_ms: float | None       # prompt_eval_duration / 1e6
    eval_ms: float | None              # eval_duration / 1e6
    load_ms: float | None              # load_duration / 1e6
    done_reason: str | None

class OllamaClient:
    def __init__(self, base_url: str = DEFAULT_BASE_URL) -> None: ...   # loopback 以外は接続前に ValueError(日本語)
    def version(self) -> str: ...                                       # GET /api/version
    def list_models(self) -> list[str]: ...                             # GET /api/tags の name 一覧
    def chat(self, model: str, messages: list[dict], schema: dict, *, think: bool | None,
             options: dict, keep_alive: str, timeout_s: float) -> ChatResult: ...
    def ensure_ready(self, models: list[str]) -> str: ...               # 版を返す。サーバー無し→unavailable、無いモデル→model_not_found(一覧つき)
```

##### API Contract
| Method | Endpoint | Request | Response | Errors |
|--------|----------|---------|----------|--------|
| GET | /api/version | — | `{"version": str}` | 接続不能→unavailable |
| GET | /api/tags | — | `{"models": [{"name": str, ...}]}` | 接続不能→unavailable |
| POST | /api/chat | `{"model", "messages", "stream": false, "format": schema, "think"?: bool, "options": {"temperature", "num_predict", "num_ctx"}, "keep_alive"}` | `{"message": {"content", "thinking"?}, "done_reason", "prompt_eval_count", "eval_count", "prompt_eval_duration", "eval_duration", "load_duration", ...}` | 404→model_not_found、その他 4xx/5xx→server_error、ソケットの期限→timeout、接続不能→unavailable、JSON でない・`message.content` が文字列でない・上限超え→bad_response |

- `think` が None のときは要求に `think` を含めない。期限は `urlopen(timeout=timeout_s)`(`stream: false` のため応答全体の期限として働く)
- 応答の本文は `MAX_RESPONSE_BYTES + 1` まで読み、超えたら bad_response(4.4)
- 計測値の項目が無い・型違いなら None にする(成功のまま)

**Implementation Notes**
- Integration: `HttpBot` と同じく loopback を `urlparse(...).hostname` で確かめる。`http` 以外の scheme も拒む
- Validation: 偽サーバーで各状態コード・遅延・切断・巨大な本文・壊れた JSON を確かめる
- Risks: 成功時の応答の形は文書による(research.md)。実サーバーのテストで確かめる

### 行動の形と問い合わせ

#### ActionSchema(`llm_agent/schemas.py`)

| Field | Detail |
|-------|--------|
| Intent | ゲームごとの応答の JSON スキーマと、応答の文字列から契約の行動への整形・検証 |
| Requirements | 1.2, 2.1, 2.2, 2.3, 2.7 |

**Contracts**: Service [x]

```python
ACTION_FIELDS: dict[str, dict[str, tuple[str, ...]]]   # ゲーム→行動→残す引数。契約 5. の表と同じ
# battlecats: spawn→("unit",), upgrade_income→(), wait→()
# clash: build→("building","x","y"), upgrade→("building_id",), train→("unit",), deploy→("unit","x","y"), wait→()

def action_schema(game: str, with_reason: bool = False) -> dict: ...
def parse_action(text: str, game: str) -> tuple[dict | None, str | None]: ...  # (行動, None) か (None, 日本語の詳細)
```
- スキーマ: 型は `object`、`additionalProperties: false`、全項目を `required`。にゃんこ型は `action`(`ACTIONS["battlecats"]` の enum)・`unit`(`UNITS["battlecats"]` の enum)。クラクラ型は `action`・`building`(`BUILDABLE`)・`unit`(`UNITS["clash"]`)・`x`・`y`・`building_id`(integer)。`with_reason` なら先頭に `reason`(string)を足す。語彙は `arena_interface.validate` の定数から作る(重複定義しない)
- `parse_action`: JSON として読めない・オブジェクトでない・`action` が無い/未知 → 詳細つきで失敗。`ACTION_FIELDS` の項目だけを残した辞書を `validate_action(action, game)` で確かめ、エラーがあれば失敗。理由の欄は行動に含めない(呼び出し側が記録用に別に取り出す `extract_reason(text) -> str | None`、80文字で切る)
- 資金・範囲・クールタイムは見ない(2.7)

#### EventDigest(`llm_agent/digest.py`)

| Field | Detail |
|-------|--------|
| Intent | 契約のイベントを自陣から見た短い日本語の1行にする |
| Requirements | 1.2, 1.6 |

```python
def digest_event(event: dict, game: str, me: int) -> str | None: ...   # 要約しない種類(match_end など)は None
```
- 例: `t35 味方の剣士(id3)が敵の弓兵に12ダメージ`、`t40 敵が盾兵を召喚`、`t45 味方の行動が無効: 資金不足`、`t50 敵の防衛塔(id7)を破壊`。陣営は「味方」「敵」、ユニット・建物・無効理由は日本語の名前の表(契約の語彙を網羅。未知の語は語のまま)
- 値はイベントの項目をそのまま写す(計算しない)

#### PromptBuilder(`llm_agent/prompts.py`)

| Field | Detail |
|-------|--------|
| Intent | システム文(試合中固定)とユーザー文(毎回)を作る |
| Requirements | 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 3.4 |

**Contracts**: Service [x]

```python
MAX_UNITS_LISTED = 12

@dataclass(frozen=True)
class PromptContext:
    recent: tuple[str, ...]            # 直近の出来事の行(古い順。最大 recent_events 件)
    omitted: int                       # 上限を超えて省いた件数
    last_action: dict | None           # 前回の自分の行動
    last_valid: bool | None            # エンジンでの結果(未通知なら None)
    last_reason: str | None            # 無効の理由

def build_system(game: str, catalog: dict, player: int, with_reason: bool) -> str: ...
def build_user(game: str, obs: dict, ctx: PromptContext) -> str: ...
def build_messages(system: str, user: str) -> list[dict]: ...
```
- システム文の構成(日本語): (1) 役割(「あなたは{ゲーム名}の陣営{0/1}の指揮官。各判断で行動を1つ選ぶ」)、(2) ゲームの説明の固定文(にゃんこ型: 1本のレーン・基地・召喚・収入、クラクラ型: グリッド・建設・訓練・出撃・破壊率)、(3) ルールの値: カタログを区切り文字の少ない JSON(`separators=(",", ":")`、`ensure_ascii=False`)で載せる。陣営ごとの2要素の配列(`build_x_range`・`deploy_x_range`・`town_hall_positions`)は自陣の要素だけに置き換える(選択であり計算しない)、(4) 出力の約束(「JSON だけを返す」「実行できない行動はエンジンが無効にし、その判断は何もしない」「行動に不要な項目は任意の値でよい」)、(5) 行動の種類ごとの JSON の形の例。戦略の助言・有利不利の表・few-shot の対局例は入れない(1.3)
- ユーザー文の構成: `tick {t}/{max}`、資金・収入・基地HP(味方・敵)、召喚のクールタイム(にゃんこ型)/訓練済み・訓練中(クラクラ型)、味方・敵のユニット(種類・HP・位置。前線に近い順の表示に並べ、`MAX_UNITS_LISTED` を超えた分は「ほか N 体」)、建物(クラクラ型。種類・id・座標・HP・レベル)、選べる行動(`available_actions`)、前回の自分の行動と結果(無効なら理由。1.5)、直近の出来事(`omitted > 0` なら「(ほか N 件は省略)」。1.6)、操作者の指示メモ(`operator_notes` があれば「操作者の指示」として全文。1.4)、最後に「行動を JSON で1つ返してください」
- 並べ替えは表示の順だけで、値は観測のまま。システム文はボットの生成時に1回だけ作る(1.7)

### ボットと集計

#### LlmBot(`llm_agent/bot.py`)

| Field | Detail |
|-------|--------|
| Intent | 観測から行動を決め、失敗を待機か例外にし、判断を記録する |
| Requirements | 1.1, 1.5, 1.7, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 3.4, 5.1, 5.2, 5.3, 6.1, 6.2, 6.3, 6.4 |

**Dependencies**: Outbound: OllamaClient, PromptBuilder, ActionSchema, EventDigest(P0)。Inbound: エンジンの `run_match`、live-arena の `AgentWorker`、ベンチマーク(P0)

**Contracts**: Service [x] / State [x]

```python
Outcome = Literal["ok", "malformed", "timeout", "unavailable", "server_error"]

@dataclass
class DecisionRecord:
    tick: int
    outcome: Outcome
    action: dict                       # 返した行動(失敗なら待機)
    waited: bool                       # 返した行動が待機か(選んだ待機と失敗の待機の両方)
    latency_ms: int                    # decide の開始から終了まで
    detail: str | None = None          # 失敗の詳細(日本語、200文字まで)
    reason_text: str | None = None     # with_reason のときの LLM の理由(80文字まで)
    prompt_chars: int = 0
    prompt_tokens: int | None = None
    eval_tokens: int | None = None
    prompt_eval_ms: float | None = None
    eval_ms: float | None = None
    load_ms: float | None = None
    thinking_chars: int = 0
    engine_valid: bool | None = None   # on_action_result で埋める
    engine_reason: str | None = None
    def to_dict(self) -> dict: ...

class LlmDecisionError(RuntimeError): ...   # 日本語の理由。record 属性に DecisionRecord

class LlmBot:
    def __init__(self, game: str, catalog: dict, settings: LlmSettings, *, player: int | None = None,
                 client: OllamaClient | None = None, on_failure: Literal["wait", "raise"] = "wait",
                 name: str | None = None) -> None: ...
    name: str                          # 既定 "llm:<model>"
    decisions: list[DecisionRecord]
    def decide(self, observation: dict) -> dict: ...
    def on_events(self, events: list[dict]) -> None: ...
    def on_action_result(self, result: dict) -> None: ...
    def stats(self) -> "DecisionStats": ...
    @staticmethod
    def factory(game: str, catalog: dict, settings: LlmSettings,
                client: OllamaClient | None = None) -> Callable[[int, int], "LlmBot"]: ...  # runner の (seed, seat) -> bot
```
- `decide`: 観測の `player` でシステム文を(初回だけ)作る → ユーザー文 → `client.chat(...)`(`options = {"temperature", "num_predict": resolved_max_tokens, "num_ctx"}`)→ `parse_action` → 記録。失敗の種類は `OllamaError.kind` を Outcome に写す(`model_not_found`・`bad_response` はそれぞれ `server_error`・`malformed`)
- `on_failure="wait"` では例外を外に出さない(6.4)。`"raise"` では記録してから `LlmDecisionError(日本語の理由)` を出す(2.6)。日本語の理由の例: 「ローカルLLMの応答が60秒以内に届きませんでした」「ローカルLLMの応答が行動の形ではありません: ...」「ローカルLLMのサーバーに接続できません(ollama serve で起動してください)」
- `on_events`: 自陣から見た要約を `deque(maxlen=recent_events)` に積み、溢れた件数を数える(1.6)。`recent_events == 0` なら積まない
- `on_action_result`: `result["player"]` が自陣のときだけ、最後の記録に `valid`・`reason` を書き足し、次の `PromptContext` の前回の結果にする(1.5, 5.3)。フックが呼ばれない仕組みでも `decide` は動く(6.2)
- 状態はボット1体の中だけ(試合ごとに新しいボットを作る)。スレッドからは1件ずつしか呼ばれない前提(live-arena の `AgentWorker`・エンジンともに満たす)

#### DecisionStats(`llm_agent/stats.py`)

| Field | Detail |
|-------|--------|
| Intent | 判断の記録の集計 |
| Requirements | 5.4, 9.1 |

```python
@dataclass(frozen=True)
class DecisionStats:
    decisions: int
    latency_mean_ms: float | None
    latency_median_ms: float | None
    latency_max_ms: int | None
    outcome_counts: dict[str, int]     # Outcome の全キー(0 を含む)
    malformed_rate: float              # malformed / decisions(0件は 0.0)
    failure_rate: float                # ok 以外 / decisions
    wait_rate: float                   # waited / decisions
    engine_invalid_rate: float | None  # engine_valid が False の数 / engine_valid が None でない数(0件は None)
    tokens_per_s: float | None         # eval_tokens の合計 / eval_ms の合計 × 1000(両方ある記録だけ)
    mean_prompt_tokens: float | None
    mean_eval_tokens: float | None
    def to_dict(self) -> dict: ...

def summarize_decisions(records: Iterable[DecisionRecord]) -> DecisionStats: ...
```

### ベンチマーク

#### BenchPlan(`llm_agent/bench/plan.py`)

| Field | Detail |
|-------|--------|
| Intent | ベンチマークの設定の検証・相手の解決・試合の計画・上限の事前検査 |
| Requirements | 8.1, 8.2, 8.3, 8.4, 8.6 |

**Contracts**: Service [x]

```python
DEFAULT_OPPONENTS = {"battlecats": ("preset:counter",), "clash": ("preset:balanced",)}

class BenchConfigError(ValueError): ...   # 日本語。選べる値を含む

@dataclass(frozen=True)
class BenchConfig:
    models: tuple[str, ...]
    game: str                          # "battlecats" | "clash"
    scenarios: tuple[str, ...]
    seeds: tuple[int, ...]
    opponents: tuple[str, ...]         # "builtin:<名前>"(runner の組み込みボット)| "preset:<名前>"(ゲームの既定のボット)
    settings: LlmSettings              # model は計画の各モデルで差し替える
    max_ticks: int | None = None
    max_matches: int = 50
    max_seconds: float = 7200.0

@dataclass(frozen=True)
class PlannedMatch:
    index: int
    model: str
    scenario: str
    seed: int
    opponent: str
    llm_seat: int                      # 0 | 1

def validate_config(cfg: BenchConfig) -> None: ...
def resolve_opponent(game: str, name: str, catalog: dict, seed: int, seat: int) -> Any: ...   # decide を持つボット
def plan_matches(cfg: BenchConfig) -> list[PlannedMatch]: ...   # モデル → シナリオ → シード → 相手 → 陣営(0, 1) の順
def check_limits(cfg: BenchConfig, planned: list[PlannedMatch]) -> None: ...   # 超過は試合数と上限を含む BenchConfigError
def make_scenario(game: str, name: str, seed: int, max_ticks: int | None) -> Any: ...   # dataclasses.replace で seed と max_ticks だけ差し替え
```
- `builtin:` は `arena_runner.builtin_bots.get_builtin(game, name).factory(seed, seat)`(未登録は `builtin_names` を選べる値として示す)。`preset:` は `battlecats_bots.make_preset(name, catalog)` / `clash_bots.make_preset(name, catalog)`(未知は `PRESETS` を示す)。接頭辞が無い・未知は両方の書式を示す
- モデル名の空・重複、シナリオ・シードの空、整数でないシード、`max_ticks < 1`、`max_matches < 1`、`max_seconds <= 0` は `BenchConfigError`

#### BenchRunner(`llm_agent/bench/run.py`)

| Field | Detail |
|-------|--------|
| Intent | 事前の確認・モデルの読み込み・試合の順次実行・時間の上限と中断 |
| Requirements | 4.2, 4.3, 8.5, 8.7, 8.8, 9.6 |

**Contracts**: Batch [x]

```python
@dataclass
class MatchOutcome:
    planned: PlannedMatch
    winner: int | None                 # エンジンのサマリーの winner
    llm_result: Literal["win", "loss", "draw", "error"]
    ticks: int | None
    end_reason: str | None
    wall_s: float
    decisions: list[DecisionRecord]
    error: str | None = None           # エンジンの例外(型名と200文字まで)

@dataclass
class BenchResult:
    config: BenchConfig
    server_version: str
    planned: int
    outcomes: list[MatchOutcome]
    status: Literal["completed", "truncated", "interrupted"]
    started_at: str                    # ISO 8601
    finished_at: str
    warmup: dict[str, dict]            # モデル → {"wall_ms", "load_ms"}(集計に含めない)

def preflight(cfg: BenchConfig, client: OllamaClient) -> str: ...   # ensure_ready(cfg.models)。失敗は OllamaError
def warm_up(model: str, cfg: BenchConfig, client: OllamaClient) -> dict: ...   # 最初の判断と同じ形の問い合わせを load_timeout_s で1回。think の指定でのエラーは案内つきの OllamaError
def run_match(pm: PlannedMatch, cfg: BenchConfig, client: OllamaClient) -> MatchOutcome: ...
def run_benchmark(cfg: BenchConfig, client: OllamaClient, *, clock: Callable[[], float] = time.monotonic,
                  on_progress: Callable[[MatchOutcome, int, int], None] | None = None) -> BenchResult: ...
```
- `run_match`: エンジンのモジュール(`battlecats_engine` / `clash_engine`)とカタログ(シナリオ名で)を取り、LLM ボット(`on_failure="wait"`、`player=llm_seat`)と相手を席に並べて `run_match((bot0, bot1), scenario)`。エンジンの例外は捕まえて `llm_result="error"`(9.6)
- `run_benchmark`: 計画の順に、モデルが変わるたびに `warm_up`。各試合の前に `clock() - start > max_seconds` なら残りを始めず `truncated`(8.5)。`KeyboardInterrupt` は捕まえて `interrupted` の結果を返す(8.8)

#### BenchReport(`llm_agent/bench/report.py`)

| Field | Detail |
|-------|--------|
| Intent | モデルごとの集計と、JSON・Markdown・JSONL の保存 |
| Requirements | 9.1, 9.2, 9.3, 9.4, 9.5, 9.6 |

**Contracts**: Batch [x]

```python
@dataclass(frozen=True)
class ModelSummary:
    games: int; wins: int; losses: int; draws: int; errors: int
    win_rate: float; win_rate_ci: tuple[float, float]       # arena_runner.metrics.wilson(wins, games)
    score_rate: float; score_rate_ci: tuple[float, float]   # 勝ち1・引き分け0.5
    avg_match_s: float | None
    decisions: DecisionStats

def aggregate(result: BenchResult) -> dict[str, dict[str, dict[str, ModelSummary]]]: ...
    # model → {"all": {"all": ..}, "opponent": {名前: ..}, "seat": {"0": .., "1": ..}}。error の試合は勝敗・所要時間から除き errors に数える
def output_paths(out_dir: pathlib.Path, now: datetime) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]: ...
    # bench_YYYYmmdd-HHMMSS.json / .md / _decisions.jsonl。同名があれば -2, -3 ... を付ける
def render_markdown(result: BenchResult, summary: dict) -> str: ...
def write_report(result: BenchResult, out_dir: pathlib.Path, now: datetime) -> tuple[pathlib.Path, ...]: ...
```
- JSON: `{"format": "llm-bench/1", "status", "started_at", "finished_at", "server_version", "config": {...判断の設定・上限を含む}, "planned", "warmup", "matches": [試合ごとの結果(判断の記録は含めず判断数と集計)], "summary": aggregate の辞書}`(UTF-8、`ensure_ascii=False`)
- Markdown: 見出し(状態・日時・条件)、モデルの表(モデル | 試合 | 勝-負-分 | 勝率 [95%区間] | 応答時間 平均/中央/最大 ms | 不正な応答率 | 待機率 | 無効率 | tok/s | 1試合の平均秒)、相手ごと・陣営ごとの表、打ち切り・中断・エラーの注記
- JSONL: 1行1判断。`{"match": index, "model", "scenario", "seed", "opponent", "llm_seat", **DecisionRecord.to_dict()}`
- 保存先のフォルダが無ければ作る

#### BenchCli(`llm_agent/cli.py`、`agent-loop/llm/benchmark.py`)

| Field | Detail |
|-------|--------|
| Intent | 引数の解釈・計画の表示・実行・保存・終了コード |
| Requirements | 8.3, 8.8 |

```python
def build_parser() -> argparse.ArgumentParser: ...
def parse_config(argv: list[str]) -> tuple[BenchConfig, pathlib.Path, str]: ...   # (設定, 保存先, Ollama の URL)。誤りは BenchConfigError / LlmConfigError
def main(argv: list[str] | None = None, *, stdout=None, stderr=None,
         client_factory: Callable[[str], OllamaClient] = OllamaClient,
         now: Callable[[], datetime] = datetime.now) -> int: ...
```
- 引数: `--models`(必須、カンマ区切り)、`--game`(既定 battlecats)、`--scenarios`(既定 basic)、`--seeds`(既定 1,2)、`--opponents`(既定はゲームごとの `DEFAULT_OPPONENTS`)、`--max-ticks`、`--max-matches`(既定 50)、`--max-minutes`(既定 120)、`--think on|off|default`(既定 off)、`--temperature`、`--max-tokens`、`--timeout`、`--recent-events`、`--num-ctx`、`--with-reason`、`--out`(既定 `agent-loop/llm/results`)、`--ollama-url`(既定 `http://127.0.0.1:11434`)
- 終了コード: 0 完了・打ち切り(保存済み)、2 指定の誤り、3 サーバー・モデルが使えない(事前の確認・読み込みの失敗)、130 中断(保存してから)。開始前に計画の試合数を表示し、各試合の後に進み具合(n/N、勝敗、平均応答時間)を1行出す。エラーは日本語でトレースバックを出さない

### 結合(live-arena)

#### LiveArenaOllamaKind(`live-arena/live_arena/{config,agents,bootstrap}.py`・`static/index.html`)

| Field | Detail |
|-------|--------|
| Intent | 陣営のエージェントの種類 `ollama` を追加する |
| Requirements | 7.1, 7.2, 7.3, 7.4, 7.5 |

**Contracts**: Service [x]

- `AGENT_KINDS = ("policy", "http", "ollama")`。`AgentSpec` に `model: Optional[str] = None` を追加(既存の項目の意味は変えない)
- `_parse_agent` の `ollama`: `model` が空でない文字列(前後の空白を除いて1〜200文字)でなければ「ローカルLLMのモデル名を指定してください(例: qwen3.5:4b)」。`url` は省略可(既定 `http://127.0.0.1:11434`)、指定時は既存の `_check_url` と同じ規則。`timeout_s` は省略時 60.0。結果は `AgentSpec(kind="ollama", model=..., url=..., timeout_s=...)`
- `policy`・`http` の解釈と結果は変えない(`model` は None のまま。7.5)。`to_dict`/`parse_match_config` の往復を保つ
- `make_agent` の `ollama`: `game_spec = getattr(game, "spec", game)` から `catalog = game_spec.catalog(scenario)`、`LlmBot(game_spec.name, catalog, LlmSettings(model=spec.model, timeout_s=spec.timeout_s, base_url=spec.url or DEFAULT_BASE_URL), player=player, on_failure="raise")`。`llm_agent` はこの分岐の中で読み込む
- 失敗は `LlmDecisionError` として `AgentWorker` に届き、既存の `error_text` が「エージェントでエラーが起きました(LlmDecisionError: <日本語の理由>)」として判断の記録と画面に出す(7.4。decisions.py は変えない)
- 画面: 種類の選択に `<option value="ollama">ローカルLLM(Ollama)</option>`、モデル名の入力欄(`setup-model-{p}`、placeholder `qwen3.5:4b`)。`toggleAgentKind` は種類に応じて方針・URL・モデルの欄を出し分け、`buildConfig` は `ollama` なら `agent.model` を入れる

**Implementation Notes**
- Integration: `bootstrap.NODE_DIRS` と `tests/live-arena/helpers.py` の読み込みパスに `agent-loop/llm` を足す
- Risks: リアルタイムモードでは応答が判断の間隔より遅いと既存の規則で捨てられる(late_wait)。README に同期モードか遅い速さを勧める旨を書く

## Data Models

### Domain Model
- 判断の記録(`DecisionRecord`): 1回の `decide` に1件。エンジンの結果は後から書き足す
- 試合の結果(`MatchOutcome`): 計画の1件に1件。判断の記録の列を持つ
- ベンチマークの結果(`BenchResult`): 設定・状態・試合の結果の列。集計(`ModelSummary`)は結果から毎回計算する(保存するのは計算結果の写し)

### Data Contracts & Integration
- ベンチマークの JSON は `format: "llm-bench/1"` で版を示す。項目の追加は版を変えない、意味の変更は版を上げる
- 判断の記録の JSONL は試合の `index` で JSON の `matches` と対応づける

## Error Handling

### Error Strategy
- 判断の失敗(時間切れ・通信・サーバー・不正な応答)は、試合を止めない(既定は待機、live-arena は例外→既存の error_wait)
- 開始前の誤り(設定・名前・上限・サーバー無し・モデル無し・思考モードの不一致)は試合を始めずに日本語で止める

### Error Categories and Responses
| 場面 | 例 | 応答 |
|------|----|------|
| 設定の誤り | 温度が 3、モデル名が空 | `LlmConfigError`(項目名と範囲)。CLI は終了コード 2 |
| ベンチマークの指定の誤り | 未知の相手、空のシード | `BenchConfigError`(選べる値)。終了コード 2 |
| 接続先がこのPC以外 | `http://example.com` | 接続前に `ValueError` / 設定エラー |
| サーバー無し | 接続拒否 | `OllamaError(unavailable)`「ローカルLLMのサーバー(http://127.0.0.1:11434)に接続できません。ollama serve で起動してください」。終了コード 3 |
| モデル無し | 404 | `OllamaError(model_not_found)`「モデル qwen3.5:9b がありません。サーバーにあるモデル: ...。ollama pull qwen3.5:9b で取得してください」。終了コード 3 |
| 判断中の失敗 | 期限切れ・500・壊れた JSON | 判断の記録の outcome と detail、待機(または `LlmDecisionError`) |
| エンジンの例外 | 試合中の例外 | その試合を error とし続行 |
| 中断 | Ctrl+C | 結果を interrupted で保存、終了コード 130 |

### Monitoring
- 判断ごとの記録(応答時間・トークン数・読み込み時間・結果)と、CLI の進み具合の1行。ログファイルは作らない(ベンチマークの JSONL が記録)

## Testing Strategy

テストは `tests/local-llm-agent/`。偽の Ollama サーバー(`fake_ollama.py`)は `http.server` をスレッドで起動し、台本(要求ごとの応答: 内容の文字列・思考・計測値・遅延・状態コードと error 文・切断・巨大な本文)を順に返し、受け取った要求の本文を記録する。

### Unit Tests
- Settings: 既定値(think=False、max_tokens の解決 256/2048)、各項目の範囲の境界と型違い(bool を数値として拒む)、未知のキー、loopback 以外の base_url(3.1–3.3, 4.1)
- OllamaClient: 要求の本文(`stream: false`、`format`、`think` の有無の3通り、`options`、`keep_alive`)、応答の計測値の写し(ナノ秒→ミリ秒、欠けは None)、404→model_not_found、500→server_error、遅延→timeout、接続拒否→unavailable、壊れた JSON・上限超え→bad_response、`ensure_ready` の一覧つきのエラー(2.1, 2.4, 2.5, 4.1–4.4, 5.2)
- ActionSchema: 両ゲームのスキーマが全項目必須で契約の語彙と一致、`parse_action` が不要な項目を捨てる、未知の行動・型違い・JSON でない応答を詳細つきで拒む、資金が足りない行動でも適合なら通す(1.2, 2.1–2.3, 2.7)
- EventDigest・PromptBuilder: 契約の全イベントの種類で1行または None、陣営の向き。システム文がカタログの値をそのまま含み戦略の助言を含まない・自陣の範囲だけを含む・同じ入力で同じ文字列。ユーザー文が観測の値・指示メモ・前回の無効理由・省いた件数・ユニットの上限を含む(1.1–1.6)
- DecisionStats: 平均・中央値・最大、0件、率の分母、tok/s の計算(5.4)

### Integration Tests
- LlmBot と偽サーバー: 成功・不正な応答・時間切れ・サーバーのエラー・接続不能の各場合の行動と記録、`on_failure="raise"` の例外と記録、思考の文字数、毎回同じシステム文で履歴を含まない、`on_events`・`on_action_result` が次の問い合わせに反映される(1.5–1.7, 2.3–2.6, 3.4, 5.1–5.3)
- 本物のエンジン: にゃんこ型・クラクラ型の `run_match` で LLM ボット(偽サーバー)が両陣営の位置で試合を最後まで進め、契約に適合するリプレイができる。偽サーバーが毎回壊れた応答でも試合が終わる。runner の `register_builtin` に `LlmBot.factory` で登録して作ったボットで試合できる(6.1–6.4)
- ベンチマーク: 計画の展開の数と順・同じ条件、相手の解決と誤り、上限の超過、時間の上限で truncated(偽の時計)、中断で interrupted、エンジンの例外の試合が error、集計(相手ごと・陣営ごと・Wilson 区間)、保存のファイル名と上書きなし、JSON・Markdown・JSONL の内容(8.1–8.8, 9.1–9.6)
- CLI: 既定値、誤りの終了コード 2、サーバー無し・モデル無しの終了コード 3(偽サーバー)、短い試合での完了とファイルの保存(8.3, 8.8)
- live-arena: 種類 ollama の解釈(モデル名の誤り・URL の誤り・期限の既定)、往復、既存の種類の解釈が変わらない、`make_agent` が LLM ボットを作る、偽サーバーで同期モードの試合が進む、失敗が error_wait と日本語の理由になる(7.1–7.5)

### E2E / 実サーバー
- `test_live_ollama.py`: `GET /api/tags` に接続できない、または対象モデル(環境変数 `LLM_AGENT_TEST_MODEL`、無ければ候補モデルのうちサーバーにある最初のもの)が無ければ `skipTest`(理由つき)。あれば、にゃんこ型の観測1件で適合する行動が返る・計測値が入ることと、`short` シナリオの1試合が最後まで進むことを確かめる(10.2)

### Performance
- 判断1回の応答時間とトークン数はベンチマークで測る。テストでは偽サーバーの遅延で期限の扱いだけを確かめる(期限は短く、例: 0.2 秒)

## Security Considerations
- 接続先は loopback のみ(ボット・CLI・live-arena の3か所で確かめる)。観測を外部に送らない
- ベンチマークの出力・README に個人情報やローカルの絶対パスを書かない(保存先は相対パスで表示)
- 応答本文の大きさの上限で、壊れたサーバーによる過大なメモリ使用を防ぐ

## Performance & Scalability
- 判断1回の問い合わせは固定のシステム文+短いユーザー文(ユニットは各陣営 12 体まで、出来事は既定 8 件まで)。会話の履歴を送らない
- ベンチマークは並行実行しない。上限(既定 50 試合・120 分)と最大tickの差し替えで所要時間を抑える
