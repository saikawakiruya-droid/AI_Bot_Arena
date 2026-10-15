# Design Document: live-arena

## Overview
**Purpose**: Live Arena は、開発者が自分のPC上で、にゃんこ型・クラクラ型の試合を壁時計に合わせて1tickずつ進めながらブラウザで観戦し、「行動 → その行動によって起きたイベント」のつながりでログを追い、陣営ごとにエージェントの判断へ介入するための観戦・操作環境を提供する。

**Users**: AI Bot Arena の開発者(人間)が、ダミーエージェント同士・外部HTTPエージェント・人間の組み合わせの試合を観察し、判断に介入し、介入を含む記録を後の分析に回すために使う。

**Impact**: 両モックエンジンに段階実行の試合オブジェクト `Match` を追加し、既存の `run_match` をその利用者に作り直す(結果は不変)。契約(arena-interface)に省略可能な追加項目(イベントの `cause`、観測の `operator_notes`)を足す。新ノード `live-arena/`(Python パッケージ `live_arena`)を追加する。

### Goals
- 速度(0.5x/1x/2x/4x/最速、1x = 5 tick/秒)・一時停止・コマ送り・次の判断点まで、の進行操作
- 判断モード(同期/リアルタイム)と、陣営ごとの操作者(エージェント/人間/エージェント+承認)の切り替え
- イベントの由来(原因の行動・ユニット/建物)つきのリアルタイムログと、時系列/行動ごとの表示
- 介入を含む試合ログ(JSONL)と契約に適合するリプレイの保存
- 同期モード・エージェントのみなら、速度によらず `run_match` と同じ結果(決定性)

### Non-Goals
- 実LLMの接続、試合後の自動分析・ボット修正(`ai-agent-improvement-loop`)
- ネットワーク越しの公開・複数ユーザー・認証・同時に複数の試合
- ゲームルールの変更、本物のエンジン、Minecraft、グラフィカルな盤面

## Boundary Commitments

### This Spec Owns
- 試合の進め方: 壁時計に合わせたtickの進行、速度、一時停止/再開/コマ送り/次の判断点まで、打ち切り
- 判断の確定手続き: 判断モード、操作者、承認・差し替え・待機への変更、期限切れ、予約、遅延・エラー時の待機、指示メモの受け渡し
- ログ: 判断の記録(`DecisionRecord`)、介入の記録、イベントの判断への結び付け、配信(SSE)、試合ログ(JSONL)の形式
- 観戦・操作の Web サーバー(127.0.0.1 のみ)と1ページの画面
- 両モックエンジンの `Match`(段階実行の試合オブジェクト)と、`cause` の割り当て規則
- 契約の省略可能な追加項目 `cause`(イベント)と `operator_notes`(観測)の形と検証

### Out of Boundary
- ゲームのルール・行動の有効/無効・勝敗の判定(エンジンが唯一の判定者。Live Arena は再実装しない)
- 既存イベント・観測・リプレイの必須項目と `SCHEMA_VERSION` の変更
- play-console のコードの変更(公開部品を読むだけ)
- エージェントの方針の中身、指示メモを解釈するエージェント(実LLM 側の責務)
- 試合ログの分析・可視化ツール、トーナメント・評価(runner / ai-agent-improvement-loop)

### Allowed Dependencies
- `arena_interface`(validate, replay, http_client)— 契約・リプレイ・外部エージェント
- `battlecats_mock`, `clash_mock` — `Match`, `Scenario`, `SCENARIOS`, `catalog`, `MatchResult`
- `agent_mock` — 方針と `AgentMock`(ダミーエージェント)
- `play_console` の公開部品のみ: `games`(GAMES, get_game, GameSpec)、`messages`(UNIT_NAMES, BUILDING_NAMES, ACTION_TEXT, REASON_TEXT, EVENT_TEXT, describe_invalid, help_text)、`commands`(build_menu, parse_line, format_command, ParseError, ArgRequest, Meta)、`render`(render_board, UNIT_SYMBOLS, BUILDING_SYMBOLS, OVERLAP, EMPTY, EMPTY_OTHER)、`bootstrap`(add_paths)
- Python 3.10+ 標準ライブラリのみ(http.server, threading, queue, json, time, dataclasses, pathlib, urllib)
- 依存の向き: 契約 → エンジン → play-console → live-arena。エンジン・契約・play-console は live-arena を import しない

### Revalidation Triggers
- `Match` の公開メソッド・`MatchResult` の形の変更(game-battlecats / game-clash の本実装が `Match` を持つときに同じ形を保つ必要がある)
- `cause` / `operator_notes` の形の変更(リプレイの利用者、HTTPエージェント、ai-agent-improvement-loop の分析が影響を受ける)
- 試合ログ(`match_log.jsonl`)の行の形・`decided_by` の値の追加/変更(後の分析が影響を受ける)
- play-console の公開部品の名前・戻り値の変更
- 待ち受けアドレス・ポートの既定値の変更

## Architecture

### Existing Architecture Analysis
- 両エンジンの `run_match` は同じ形のループ(判断点で両陣営の観測を先に作る → 陣営0,1 の順に decide/act → step → state_interval ごとに snapshot → 終了処理)を持ち、任意フック(`on_events`, `on_action_result`, `stop_requested`)を持つ。指紋テストがフックなしの結果を固定している。
- 契約の検証は必須項目だけを確かめ、追加項目を拒まない。
- play-console は観測とカタログだけから文言・盤面を作る公開部品を持つ(視点は「あなた/相手」)。
- 外部エージェントは `HttpBot`(loopback のみ)、ダミーは `AgentMock(policy)`。どちらも `decide(obs) -> action` を持つ。

### Architecture Pattern & Boundary Map
試合スレッドが試合を独占する**アクター型**を採用する。HTTP ハンドラとエージェントのスレッドは、命令・応答を試合スレッドの受信箱(キュー)に積むだけで、試合の状態を直接変えない。判断と記録のロジック(`ArenaSession`, `DecisionCoordinator`)は時刻を引数で受け取る同期的な部品とし、壁時計に合わせて回すのは `MatchRunner` だけにする。

```mermaid
graph TB
    Browser --> LiveServer
    LiveServer --> MatchRunner
    LiveServer --> SseBroker
    MatchRunner --> ArenaSession
    MatchRunner --> Clock
    MatchRunner --> Store
    ArenaSession --> EngineMatch
    ArenaSession --> DecisionCoordinator
    ArenaSession --> LogBook
    ArenaSession --> AgentWorker
    DecisionCoordinator --> LogBook
    LogBook --> SseBroker
    LogBook --> Causality
    ArenaSession --> Texts
    Texts --> PlayConsole
    LiveServer --> PlayConsole
    AgentWorker --> AgentMock
    AgentWorker --> HttpBot
    EngineMatch --> Contract
    AgentWorker --> MatchRunner
```

**Architecture Integration**:
- Selected pattern: アクター型(単一の試合スレッド + 受信箱)。ロックなしで試合の状態を一貫させ、決定性とテスト容易性を得る(比較は research.md)。
- Domain boundaries: エンジン=ルールと由来の割り当て / ArenaSession=判断の確定と記録 / MatchRunner=時間と進行状態 / LiveServer=入出力の変換 / 画面=表示のみ。
- Existing patterns preserved: ノード間は契約の JSON で結合、エンジンが唯一の判定者、テストは `tests/<node>/`、日本語の文言は play-console のカタログ。
- New components rationale: 下の Components 表を参照。各部品は1つの責務を持つ。
- Steering compliance: 標準ライブラリのみ、loopback のみ、AI 呼び出し間隔と tick の独立(リアルタイムモード)。

**Dependency direction(import の向き。左は右を import しない)**:
`config, clock` → `games, texts, causality` → `logbook` → `agents` → `decisions` → `session` → `store` → `runner` → `broker` → `server` → `cli`

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| Frontend | HTML/CSS/JavaScript(1ファイル、外部資源なし)、ブラウザ標準 `EventSource` と `fetch` | 盤面・状態・操作・ログ・介入パネル | フレームワーク・ビルドなし |
| Backend | Python 3.10+ 標準 `http.server.ThreadingHTTPServer` | 静的ページ、REST、SSE | 127.0.0.1 のみ |
| Messaging | Server-Sent Events(`text/event-stream`) | ログ・状態のリアルタイム配信 | `Last-Event-ID` で欠けなく再送 |
| Runtime | `threading`(試合スレッド1、陣営ごとのエージェントスレッド1) + `queue` | 進行と非同期のエージェント呼び出し | アクター型 |
| Data / Storage | JSONL ファイル(試合ログ・リプレイ) | 分析用の記録 | 既定 `live-arena/runs/`(git 管理外) |

## File Structure Plan

### Directory Structure
```
live-arena/
├── README.md                 # 役割・依存・起動方法・ローカル専用(認証なし)の明記・テスト置き場
├── .gitignore                # runs/ を除外
├── live.py                   # 起動スクリプト(python live-arena/live.py)
└── live_arena/
    ├── __init__.py           # main を公開
    ├── __main__.py           # python -m live_arena
    ├── bootstrap.py          # リポジトリのルートを探し、play-console と各ノードを sys.path に足す
    ├── config.py             # MatchConfig / SideConfig / AgentSpec / ApprovalPolicy / 速度表 / JSON からの検証
    ├── clock.py              # Clock(now, wait)、RealClock、FakeClock
    ├── games.py              # LiveGame 登録表(play_console の GameSpec + エンジンの Match)
    ├── texts.py              # 観戦者視点(先手/後手)の日本語: イベント・判断・介入・盤面・状態
    ├── causality.py          # CausalityIndex: action_seq → decision_id、イベントの判断への結び付け
    ├── logbook.py            # LogEntry、LogBook(連番・履歴・購読者、スレッド安全)
    ├── agents.py             # AgentWorker(陣営ごとのスレッドで decide を呼び、応答と所要時間を返す)、エージェント生成
    ├── decisions.py          # DecisionCoordinator / DecisionTicket / DecisionRecord(判断の確定手続き)
    ├── session.py            # ArenaSession(Match・判断・記録・予約・メモ・操作者を束ねる。同期的)
    ├── store.py              # 試合ログ(match_log.jsonl)とリプレイ(replay.jsonl)の保存
    ├── runner.py             # MatchRunner(試合スレッド、受信箱、進行状態、速度、時計)
    ├── broker.py             # SseBroker(接続ごとの送信、状態フレームのまとめ、再送)
    ├── server.py             # LiveServer(ルーティング、Host 検証、JSON 入出力、静的ページ)
    ├── cli.py                # 引数の解釈、起動表示、ポート使用中の扱い
    └── static/
        └── index.html        # 1ページの画面(CSS/JS 内包、日本語)
tests/live-arena/
├── README.md                 # テストの範囲と実行方法
├── test_bootstrap.py
├── helpers.py                # sys.path 設定、テスト用エージェント(GatedAgent: イベントで応答を解放)、試合の短縮シナリオ
├── test_config.py
├── test_clock.py
├── test_games.py
├── test_texts.py
├── test_causality.py
├── test_logbook.py
├── test_agents.py
├── test_decisions.py
├── test_decisions_approval.py
├── test_session.py
├── test_determinism.py
├── test_store.py
├── test_runner.py
├── test_runner_flow.py
├── test_broker.py
├── test_server.py
├── test_server_control.py
├── test_page.py
├── test_cli.py
├── test_e2e.py
└── test_e2e_flow.py
tests/game-battlecats_mock/test_match.py   # Match と cause(にゃんこ型)
tests/game-clash_mock/test_match.py        # Match と cause(クラクラ型)
tests/arena-interface/test_extensions.py   # cause / operator_notes の検証
```

### Modified Files
- `game-battlecats/mock/battlecats_mock/engine.py` — `Match` を追加し、`run_match` を `Match` の利用者に作り直す。`MockArena` に由来の追跡(`provenance` 時のみ `cause` を付与、ユニットの内部 `origin`)を足す。
- `game-battlecats/mock/battlecats_mock/__init__.py` — `Match` を公開する。
- `game-battlecats/mock/README.md` — `Match` と `cause` の説明を追記。
- `game-clash/mock/clash_mock/engine.py`, `__init__.py`, `README.md` — にゃんこ型と同じ変更(建物の内部 `origin` を含む)。
- `arena-interface/arena_interface/validate.py` — `validate_event` に `cause` の任意検証、`validate_observation` に `operator_notes` の任意検証を追加。`validate_cause` を公開。
- `arena-interface/README.md` — 省略可能な追加項目を契約に追記。
- `README.md`(ルート)— ノード一覧に live-arena を追記(一覧がある場合)。

## System Flows

### 判断点の処理(同期モード、先手=エージェント+承認、後手=エージェント)
```mermaid
sequenceDiagram
    participant R as MatchRunner
    participant S as ArenaSession
    participant C as DecisionCoordinator
    participant W as AgentWorker
    participant B as Browser
    R->>S: open decision point at tick T
    S->>C: open tickets with observations
    C->>W: request side0 and side1
    W-->>R: reply side1 action
    R->>S: handle reply
    W-->>R: reply side0 proposal
    R->>S: handle reply
    S-->>R: auto pause for approval
    S-->>B: log proposal via SSE
    B->>R: approval replace with command line
    R->>S: handle approval
    S->>S: apply side0 then side1 to Match
    S-->>B: log decisions and events with cause
    R->>S: advance tick
```
- 両陣営の観測は判断点を開いた時点で先に作り、行動は必ず陣営0 → 1 の順にエンジンへ渡す(`run_match` と同じ順)。
- エージェントの例外は、行動を渡す直前に `Match.record_bot_error` で記録し、待機を渡す(`run_match` と同じイベント列)。

### 進行状態(MatchRunner)
```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Paused: start match
    Paused --> Running: resume
    Paused --> Stepping: step
    Paused --> ToDecision: next decision
    Running --> Paused: pause
    Running --> Holding: decision unresolved
    Stepping --> Holding: decision unresolved
    ToDecision --> Paused: decision point opened
    Holding --> Running: resolved and was running
    Holding --> Paused: auto pause for approval
    Stepping --> Paused: one tick done
    Running --> Finished: match over
    Stepping --> Finished: match over
    Paused --> Finished: end command
    Holding --> Finished: end command
    Finished --> Paused: start new match
```
- `Holding` は判断点で未確定の判断(エージェント応答待ち・人間の入力待ち・承認待ち)がある状態。tick は進めない。一時停止・終了・介入の命令は受け付ける。
- 自動一時停止(承認)は「元の状態」を覚え、承認・差し替え・待機への変更で元に戻す(4.5)。利用者が明示的に一時停止した場合は戻さない。
- 速度の待ち時間は `Running` のときだけ入れる。`Stepping`・`ToDecision`・最速は待たない。

### リアルタイムモードの応答の扱い
```mermaid
sequenceDiagram
    participant S as ArenaSession
    participant W as AgentWorker
    S->>W: request r1 with observation at D1
    Note over S: tick continues without waiting
    W-->>S: reply r1 before D2
    S->>S: at D2 execute reply r1 and send r2
    Note over S: r2 not back at D3
    S->>S: at D3 record late wait and do not send r3 while r2 in flight
    W-->>S: reply r2 after D3
    S->>S: log late reply r2 with latency and discard
    S->>W: request r4 at D4
```
- 判断点 D_k で送った観測への応答の期限は D_{k+1}(tick で測る)。間に合えば D_{k+1} で実行、間に合わなければ D_{k+1} は `late_wait`、遅れた応答は実行せずに遅延をログに残す(3.3, 3.4)。
- 送信は陣営ごとに同時に1件まで。最初の判断点(応答がまだ無い)は `late_wait`。

## Requirements Traceability

| Requirement | Summary | Components | Interfaces | Flows |
|-------------|---------|------------|------------|-------|
| 1.1 | ゲーム・シナリオ・シードを選んで開始 | MatchConfig, LiveGame, MatchRunner | POST /api/match, GET /api/options | — |
| 1.2 | エージェントの種類の選択 | AgentSpec, agents.make_agent | POST /api/match | — |
| 1.3 | 操作者の選択 | SideConfig | POST /api/match | — |
| 1.4 | 自分のPC以外のURLを拒否 | config.parse_match_config, HttpBot | 400 + 日本語 | — |
| 1.5 | 不正な名前で選べる値を表示 | config.parse_match_config | 400 + 日本語 | — |
| 1.6 | 一時停止で tick 0 を表示 | MatchRunner, ArenaSession.snapshot | GET /api/state, SSE state | 進行状態 |
| 1.7 | 進行中は新しい試合を拒否 | MatchRunner | 409 + 日本語 | — |
| 2.1 | 速さに合わせて1tickずつ | MatchRunner, Clock | — | 進行状態 |
| 2.2 | 速度の選択肢と既定 | config.SPEEDS | POST /api/control speed | — |
| 2.3 | 速度の変更とログ | MatchRunner, LogBook | POST /api/control | — |
| 2.4 | 一時停止 | MatchRunner | POST /api/control pause | 進行状態 |
| 2.5 | コマ送り | MatchRunner | POST /api/control step | 進行状態 |
| 2.6 | 次の判断点まで | MatchRunner, ArenaSession.open_decision_point | POST /api/control next_decision | 進行状態 |
| 2.7 | 打ち切り | MatchRunner, Match.stop | POST /api/control end | 進行状態 |
| 2.8 | 終了時の表示 | ArenaSession.finish, Texts | SSE state, log | — |
| 3.1 | 判断間隔はシナリオの値 | Match.at_decision_point | — | 判断点の処理 |
| 3.2 | 同期モードで待つ | DecisionCoordinator | — | 判断点の処理 |
| 3.3 | リアルタイムで待たずに進む | DecisionCoordinator, AgentWorker | — | リアルタイム |
| 3.4 | 期限切れは待機・遅延を記録 | DecisionCoordinator | DecisionRecord.decided_by=late_wait | リアルタイム |
| 3.5 | 応答時間を記録 | AgentWorker, DecisionRecord.latency_ms | — | — |
| 3.6 | 同期・エージェントのみなら run_match と同じ | ArenaSession, Match | — | 判断点の処理 |
| 3.7 | 実行された行動の列で再現 | Match, DecisionRecord.action, store | match_log.jsonl | — |
| 3.8 | 判断モードの変更 | MatchRunner, DecisionCoordinator | POST /api/control mode | — |
| 3.9 | エラーは待機・理由を記録 | DecisionCoordinator, Match.record_bot_error | decided_by=error_wait | — |
| 4.1 | 操作者の切り替え | ArenaSession.set_operator | POST /api/operator | — |
| 4.2 | 承認モードの自動一時停止 | DecisionCoordinator, MatchRunner | SSE log, POST /api/approval | 判断点の処理 |
| 4.3 | 期限つきの承認待ち | ApprovalPolicy, DecisionCoordinator.next_deadline | — | — |
| 4.4 | 期限切れの扱い | DecisionCoordinator | decided_by=timeout_executed/timeout_wait | — |
| 4.5 | 選択で確定し再生状態を戻す | DecisionCoordinator, MatchRunner | POST /api/approval | 進行状態 |
| 4.6 | 人間の操作者の入力待ち/待機 | DecisionCoordinator | decided_by=human/no_input_wait | — |
| 4.7 | 承認待ちが無い承認を拒否 | ArenaSession.approve | 409 + 日本語 | — |
| 5.1 | play-console と同じ操作一覧と解釈 | LiveServer(commands.build_menu/parse_line) | GET /api/menu, POST /api/reserve | — |
| 5.2 | 形式不正は理由を表示 | LiveServer, commands.ParseError | 400 + 日本語 | — |
| 5.3 | 有効・無効はエンジンの判定 | Match.apply, texts | DecisionRecord.valid/reason | — |
| 5.4 | 予約を次の判断点で1回実行 | ArenaSession.reserve, DecisionCoordinator | POST /api/reserve | — |
| 5.5 | 予約の取り消し | ArenaSession.cancel_reservation | POST /api/reserve/cancel | — |
| 5.6 | 予約中の表示 | Snapshot.reservations, index.html | SSE state | — |
| 6.1 | メモを次の観測に付ける | ArenaSession.add_note, DecisionCoordinator | observation.operator_notes | — |
| 6.2 | メモをログに残す | LogBook(intervention note) | POST /api/note | — |
| 6.3 | メモつき観測も契約に適合 | validate.validate_observation 拡張 | — | — |
| 6.4 | メモで進行が変わらない | agent_mock(追加キーを無視) | — | — |
| 7.1 | イベントを発生と同時に届ける | ArenaSession, LogBook, SseBroker | SSE log | — |
| 7.2 | 判断の記録の項目 | DecisionRecord, texts.decision_text | SSE log | — |
| 7.3 | イベントに由来の判断と ID を表示 | Match(provenance), CausalityIndex | event.cause | — |
| 7.4 | 生まれたユニット・建物の後のイベントを元の判断に結ぶ | Match(origin), CausalityIndex | cause.action_seq | — |
| 7.5 | 行動に由来しないイベントの区別 | Match, CausalityIndex | cause.action_seq=null | — |
| 7.6 | 介入もログに届ける | LogBook(intervention) | SSE log | — |
| 7.7 | 開き直し・再接続で欠けなく | LogBook.since, SseBroker | Last-Event-ID | — |
| 8.1 | 時系列/行動ごとの切り替え | index.html | — | — |
| 8.2 | 行動ごとの表示に追記 | index.html(decision_id で集約) | LogEntry.decision_id | — |
| 8.3 | 由来しないイベントの別まとまり | index.html | LogEntry.decision_id=null | — |
| 8.4 | 陣営・種類で絞り込み | index.html | LogEntry.player/kind | — |
| 8.5 | 日本語・play-console と同じ名前 | texts | — | — |
| 9.1 | 試合ログ(JSONL)の保存 | store.save_match | match_log.jsonl | — |
| 9.2 | 契約に適合するリプレイの保存 | store.save_match, MatchResult.replay | replay.jsonl | — |
| 9.3 | 誰が決めたかを機械的に区別 | DecisionRecord.decided_by/human_involved | match_log.jsonl | — |
| 9.4 | イベントに由来の判断の ID | LogEntry.decision_id, event.cause | match_log.jsonl | — |
| 9.5 | 保存先の表示 | MatchRunner, Snapshot.saved | SSE state/log | — |
| 9.6 | 保存失敗の表示 | MatchRunner, Snapshot.save_error | SSE state/log | — |
| 10.1 | 1ページの構成 | index.html, Snapshot | GET / | — |
| 10.2 | tick に合わせて更新 | SseBroker(state フレーム) | SSE state | — |
| 10.3 | play-console と同じ文字の盤面 | texts.render_spectator_board(render.render_board) | Snapshot.board | — |
| 10.4 | 日本語 | texts, index.html | — | — |
| 10.5 | 外部資源を読み込まない | index.html | — | — |
| 10.6 | 承認待ちを目立たせる | index.html, Snapshot.approvals | — | — |
| 11.1 | 127.0.0.1 のみ | LiveServer, cli | — | — |
| 11.2 | 認証なし・ローカル専用の明記 | cli, README | — | — |
| 11.3 | 起動時にアドレスを表示 | cli | — | — |
| 11.4 | ポート使用中で起動しない | cli | 終了コード 2 | — |
| 12.1 | ルールを再実装しない | Match, ArenaSession | — | — |
| 12.2 | 既存の試合結果を変えない | Match, run_match | 既存の指紋テスト | — |
| 12.3 | 追加項目として扱う | validate 拡張, Match(provenance) | cause, operator_notes | — |
| 12.4 | 両ゲームで同じ画面・操作 | LiveGame, texts, index.html | — | — |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies (P0/P1) | Contracts |
|-----------|--------------|--------|--------------|--------------------------|-----------|
| EngineMatch(battlecats/clash) | Engine | 段階実行の試合と由来の割り当て | 3.1, 3.6, 3.7, 7.3, 7.4, 7.5, 12.1, 12.2, 12.3 | MockArena/ClashArena (P0) | Service, State |
| ContractExtensions | Contract | `cause`・`operator_notes` の任意検証 | 6.3, 9.2, 12.3 | validate.py (P0) | Service |
| MatchConfig 群 | live/config | 試合設定の型と検証 | 1.1, 1.2, 1.3, 1.4, 1.5, 2.2, 4.3 | LiveGame (P0), HttpBot (P1) | Service |
| Clock | live/clock | 時刻と待機の差し替え | 2.1, 4.3 | — | Service |
| LiveGame | live/games | ゲームごとの部品の束 | 1.1, 12.4 | play_console.games (P0), engines (P0) | Service |
| Texts | live/texts | 観戦者視点の日本語 | 2.8, 7.2, 8.5, 10.3, 10.4, 12.4 | play_console.messages/render (P0) | Service |
| CausalityIndex | live/causality | イベント → 判断の結び付け | 7.3, 7.4, 7.5, 9.4 | — | Service, State |
| LogBook | live/logbook | ログの連番・履歴・購読 | 7.1, 7.6, 7.7, 9.1 | — | Service, Event, State |
| AgentWorker | live/agents | 非同期の decide 呼び出しと所要時間 | 1.2, 3.3, 3.5, 3.9 | AgentMock/HttpBot (P0), Clock (P1) | Service |
| DecisionCoordinator | live/decisions | 判断点ごとの判断の確定 | 3.2, 3.3, 3.4, 3.8, 3.9, 4.2, 4.3, 4.4, 4.5, 4.6, 5.4, 6.1 | AgentWorker (P0), LogBook (P0) | Service, State |
| ArenaSession | live/session | 1試合の進行・記録の束ね | 1.6, 2.6, 2.7, 2.8, 3.6, 4.1, 4.7, 5.3, 5.4, 5.5, 6.1, 6.2, 7.1, 7.2, 12.1 | Match (P0), DecisionCoordinator (P0), LogBook (P0) | Service, State |
| Store | live/store | 試合ログとリプレイの保存 | 9.1, 9.2, 9.3, 9.4 | arena_interface.replay (P0) | Batch |
| MatchRunner | live/runner | 試合スレッドと進行状態 | 1.6, 1.7, 2.1, 2.3, 2.4, 2.5, 2.6, 2.7, 3.8, 4.2, 4.5, 9.5, 9.6 | ArenaSession (P0), Clock (P0), Store (P1) | Service, State |
| SseBroker | live/broker | 接続ごとの配信と再送 | 7.1, 7.7, 10.2 | LogBook (P0) | Event |
| LiveServer | live/server | REST・SSE・静的ページ | 1.1, 1.4, 1.5, 1.7, 4.7, 5.1, 5.2, 11.1 | MatchRunner (P0), SseBroker (P0), play_console.commands (P0) | API |
| LivePage | live/static | 1ページの画面 | 8.1, 8.2, 8.3, 8.4, 10.1, 10.2, 10.4, 10.5, 10.6 | LiveServer (P0) | — |
| Cli | live/cli | 起動と表示 | 11.1, 11.2, 11.3, 11.4 | LiveServer (P0) | — |

### Engine

#### EngineMatch(`battlecats_mock.Match`, `clash_mock.Match`)

| Field | Detail |
|-------|--------|
| Intent | 判断1回・1tickずつ進められる試合。`run_match` はこれを回すだけになる |
| Requirements | 3.1, 3.6, 3.7, 7.3, 7.4, 7.5, 12.1, 12.2, 12.3 |

**Responsibilities & Constraints**
- 試合ループの規則(判断点の判定、両陣営の観測、bot_error の記録、行動の適用、step、snapshot、終了処理)を唯一保持する。
- `provenance=False`(既定)のとき、出力(events/states/summary/actions)は現行の `run_match` と1バイトも違わない。
- `provenance=True` のとき、イベントに `cause` を付けるだけで、ゲーム状態・乱数の消費は変えない。

**Contracts**: Service [x] / State [x]

##### Service Interface
```python
class Match:
    def __init__(self, scenario: Scenario | str, provenance: bool = False) -> None: ...
    scenario: Scenario
    tick: int                                   # 読み取り専用プロパティ
    events: list[dict]                          # 追記のみ(読み取りは events[cursor:])
    def finished(self) -> bool: ...             # ルール上の終了 or stop 済み
    def at_decision_point(self) -> bool: ...    # not finished and tick % interval == 0 and まだ判断を適用していない tick
    def observe(self, player: int) -> dict: ... # 契約の観測(現行と同じ)
    def open_decision(self, player: int) -> None: ...
        # 判断の区切り: 行動結果の events と money_before の起点を記録する(run_match では decide の前に呼ぶ)
    def record_bot_error(self, player: int, error: BaseException) -> None: ...
        # bot_error イベント(現行と同じ文字列 "Type: msg[:200]")を記録する
    def apply(self, player: int, action: object) -> dict: ...
        # 行動を処理し ActionResult を返す:
        # {tick, player, action, valid, reason, money_before, money_after, events, action_seq}
        # events は open_decision 以降(未呼び出しなら apply 直前以降)のイベント。action_seq は actions の添字
    def advance(self) -> list[dict]: ...
        # 1tick 進め(step)、state_interval の倍数なら snapshot。この tick で起きたイベントを返す
    def stop(self, player: int | None) -> None: ...
        # 打ち切り。player は投了した陣営(run_match の stop_requested)、None は外部からの打ち切り
    def finish(self) -> MatchResult: ...
        # 冪等。最後の snapshot(必要時)・summary・match_end を記録して MatchResult を返す
        # match_end の追加項目: stopped_by(player が int のとき、現行どおり)/ aborted=True(player が None のとき)
```
- Preconditions: `apply` は `at_decision_point()` が真の tick でのみ呼ぶ。同じ tick・同じ陣営に2回 apply しない。`advance` は判断点では両陣営の apply 後に呼ぶ。
- Postconditions: `run_match(bots, sc)` は `Match(sc)` を使い、現行と同じ順序でフックを呼び、同じ `MatchResult` を返す。
- Invariants: `at_decision_point` の間隔はシナリオの `interval` だけで決まる(3.1)。

`run_match` の新しい形(要点): `m = Match(sc)`。`while not m.finished()`: 判断点なら `obs = [m.observe(0), m.observe(1)]` → 各陣営で `on_events`(カーソル)→ `m.open_decision(p)` → `decide`(例外なら `m.record_bot_error`)→ `stop_requested` なら `m.stop(p)` して抜ける → `m.apply` → `on_action_result`。続いて `m.advance()`。最後に `return m.finish()`。

##### State Management — 由来(`cause`)の割り当て規則
- 形: `cause = {"action_seq": int | None, "unit_id"?: int, "building_id"?: int}`。`action_seq` は同じ試合の `actions` の添字(0始まり)。`None` は「行動に由来しない」。
- 判断の処理中(open_decision〜apply)のイベント(spawn, upgrade_income, build, upgrade, train, deploy, invalid_action, bot_error): `action_seq` = その判断で追加される行動の添字。生成・強化したユニット/建物があればその ID を付ける。
- ユニット・建物は内部に生成元の `origin`(action_seq)を持つ(状態・観測には書き出さない)。初期配置のタウンホールは `origin=None`。
- tick の進行中のイベントは「イベントの主体を生んだ行動」に結ぶ: にゃんこ型 `base_hit` = 攻撃したユニット(`unit_id`)。クラクラ型 ユニットの `hit` と `destroyed` = 攻撃したユニット(`unit_id`)、塔の `hit` = 塔(`building_id`、建てた行動)、`death` = 倒れたユニット自身(`unit_id`)。
- `match_end` は `{"action_seq": None}`。

**Implementation Notes**
- Integration: `MockArena.log` / `ClashArena.log` に「現在の由来」を受け取る引数を足し、`provenance` のときだけ `cause` を付ける。
- Validation: 既存の `tests/game-*_mock/test_mock.py`(指紋を含む)を無変更で通すことが完了条件。`provenance=True` でも `cause` を除いた出力が同じであることを新テストで確かめる。
- Risks: 判断中の bot_error が stop で打ち切られた場合、その `action_seq` を持つ行動は存在しない(打ち切りの判断としてのみ記録)。

### Contract

#### ContractExtensions(`arena_interface.validate`)

| Field | Detail |
|-------|--------|
| Intent | 省略可能な追加項目を「あれば形を検証する」 |
| Requirements | 6.3, 9.2, 12.3 |

```python
def validate_cause(cause: object) -> list[str]: ...
    # dict であること。action_seq は int >= 0 または None(キー必須)。unit_id / building_id は int(あれば)
def validate_event(ev, game="battlecats") -> list[str]: ...      # "cause" があれば validate_cause を追加で適用
def validate_observation(obs, game="battlecats") -> list[str]: ... # "operator_notes" があれば:
    # list で、各要素は {"tick": int >= 0, "text": str(1〜1000 文字)}
```
- `SCHEMA_VERSION` は変えない。追加項目の無いデータの検証結果は変わらない(12.3)。

### live-arena: 設定・時計・ゲーム

#### MatchConfig 群(`config.py`)

```python
Operator = Literal["agent", "human", "agent_approval"]
DecisionMode = Literal["sync", "realtime"]
SPEEDS: dict[str, float | None] = {"0.5x": 2.5, "1x": 5.0, "2x": 10.0, "4x": 20.0, "max": None}  # tick/秒、None=最速
DEFAULT_SPEED = "1x"

@dataclass(frozen=True)
class AgentSpec:
    kind: Literal["policy", "http"]
    name: str | None = None          # kind=policy: play_console の方針名
    url: str | None = None           # kind=http: loopback の /decide
    timeout_s: float = 10.0

@dataclass(frozen=True)
class ApprovalPolicy:
    pause_on_proposal: bool = True
    timeout_s: float | None = None   # None=期限なし
    on_timeout: Literal["execute", "wait"] = "wait"

@dataclass(frozen=True)
class SideConfig:
    agent: AgentSpec                 # 省略時はゲームの既定の方針
    operator: Operator = "agent"

@dataclass(frozen=True)
class MatchConfig:
    game: str
    scenario: str
    seed: int | None
    max_ticks: int | None
    sides: tuple[SideConfig, SideConfig]
    mode: DecisionMode = "sync"
    speed: str = DEFAULT_SPEED
    approval: ApprovalPolicy = ApprovalPolicy()

class ConfigError(ValueError): ...   # 日本語の理由。選べる値の一覧を含む

def parse_match_config(doc: dict) -> MatchConfig: ...  # 不正なら ConfigError
```
- 名前の検証は `LiveGame`(play_console の `GameSpec.make_scenario / make_policy` の日本語エラー)に委ねる(1.5)。URL は `HttpBot(url)` の構築と同じ規則(127.0.0.1 / localhost のみ)で検証する(1.4)。

#### Clock(`clock.py`)

```python
class Clock(Protocol):
    def now(self) -> float: ...                                       # 単調増加の秒
    def wait(self, wake: threading.Event, timeout: float | None) -> bool: ...
        # wake が立つか timeout 経過まで待つ。wake が立てば True(wake はクリアしない)

class RealClock: ...   # time.monotonic と Event.wait
class FakeClock:       # テスト用: wait(timeout=数値) は時刻を timeout 進めて即座に戻る(wake が立っていれば進めない)
    def advance(self, seconds: float) -> None: ...                    # timeout=None の wait は本当に wake を待つ
```

#### LiveGame(`games.py`)

```python
@dataclass(frozen=True)
class LiveGame:
    spec: GameSpec                                   # play_console.games の定義(シナリオ・方針・カタログ・タイトル)
    match_factory: Callable[[Scenario, bool], Match] # (scenario, provenance) -> Match
def get_live_game(name: str) -> LiveGame: ...        # 無ければ play_console と同じ日本語の ValueError
def list_options() -> dict: ...                      # 画面の選択肢: games/scenarios/policies/speeds/modes/operators
```

### live-arena: 文言・因果・ログ

#### Texts(`texts.py`)— Summary only
- 視点は観戦者(先手/後手)。名前は play-console のカタログ(UNIT_NAMES, BUILDING_NAMES, ACTION_TEXT, REASON_TEXT)、イベント文は `EVENT_TEXT` のテンプレートに「先手/後手」の値を入れて作る(play-console のコードは変えない)。
- 関数: `event_text(game, ev, state_hint) -> str`、`action_text(game, action) -> str`、`decision_text(game, record) -> str`(例「tick 12 先手: 剣士を召喚(エージェント提案・人間が承認)」)、`intervention_text(kind, data) -> str`、`render_spectator_board(game, obs0, cat) -> list[str]`(`render.render_board(game, obs0, cat, me=0)`)、`spectator_legend(game) -> str`(大文字=先手、小文字=後手)、`status_lines(game, obs_pair, cat, run_info) -> list[str]`、`result_text(game, summary, aborted) -> str`。
- 無効な行動の説明は `messages.describe_invalid` を使う(5.3)。

#### CausalityIndex(`causality.py`)

```python
class CausalityIndex:
    def register(self, action_seq: int, decision_id: str) -> None: ...
    def attribute(self, event: dict, current_decision_id: str | None) -> str | None: ...
        # 判断の処理中のイベントは current_decision_id。それ以外は cause.action_seq から引く。
        # cause が無い・action_seq が None・未登録なら None(行動に由来しない)
```

#### LogBook(`logbook.py`)

```python
LogKind = Literal["decision", "event", "intervention", "agent", "system"]

@dataclass(frozen=True)
class LogEntry:
    seq: int                    # 試合内の連番(1始まり)。SSE の id に使う
    kind: LogKind
    tick: int
    player: int | None          # 陣営に関係しないものは None
    text: str                   # 日本語の表示文
    decision_id: str | None     # decision: 自身の ID / event: 由来する判断の ID(由来しなければ None)/ agent: 対象の判断
    data: dict                  # kind ごとの機械可読な中身(下の Data Models)

class LogBook:                  # スレッド安全(追記は試合スレッドのみ、読み取りは任意のスレッド)
    def append(self, kind, tick, player, text, decision_id, data) -> LogEntry: ...
    def since(self, seq: int) -> list[LogEntry]: ...      # seq より後のすべて
    def subscribe(self, fn: Callable[[LogEntry], None]) -> None: ...  # 追記と同時に呼ぶ(7.1)
    def entries(self) -> list[LogEntry]: ...
```

### live-arena: エージェントと判断

#### AgentWorker(`agents.py`)

```python
@dataclass(frozen=True)
class AgentReply:
    player: int
    request_id: str             # 観測を作った判断点の decision_id
    action: object | None       # decide の戻り値(形式不正もそのまま。判定はエンジン)
    error: BaseException | None
    latency_ms: int             # Clock で測った所要時間

class AgentWorker:
    def __init__(self, player: int, agent: SupportsDecide, clock: Clock,
                 on_reply: Callable[[AgentReply], None]) -> None: ...
    def submit(self, request_id: str, observation: dict) -> None: ...  # 先着順に別スレッドで decide
    def busy(self) -> bool: ...
    def close(self) -> None: ...

def make_agent(spec: AgentSpec, game: LiveGame, scenario: Scenario, player: int) -> SupportsDecide: ...
    # policy → AgentMock(policy)、http → HttpBot(url, timeout=timeout_s)
```
- decide の例外はすべて捕まえて `error` に入れる(3.9)。試合スレッドは待たない。

#### DecisionCoordinator(`decisions.py`)

| Field | Detail |
|-------|--------|
| Intent | 判断点ごとに陣営1つにつき1つの行動を確定する(誰が決めたかを含む) |
| Requirements | 3.2, 3.3, 3.4, 3.8, 3.9, 4.2, 4.3, 4.4, 4.5, 4.6, 5.4, 6.1 |

**Responsibilities & Constraints**
- 状態を変える入力はすべて試合スレッドから呼ばれ、現在時刻を引数で受け取る(時計に依存しない純粋なロジック)。
- 予約は操作者によらず最優先(その判断点で消費、`decided_by="human"`)。
- 操作者・判断モードの変更は「まだ確定していない判断」から適用する(確定済みの判断は変えない)。

**Contracts**: Service [x] / State [x]

```python
DecidedBy = Literal["agent", "human", "approved", "replaced", "changed_to_wait",
                    "timeout_executed", "timeout_wait", "late_wait", "error_wait", "no_input_wait"]
HUMAN_INVOLVED = {"human", "approved", "replaced", "changed_to_wait"}

@dataclass
class DecisionRecord:
    decision_id: str            # "t{exec_tick}p{player}"(試合内で一意)
    player: int
    operator: Operator
    mode: DecisionMode
    obs_tick: int               # 判断の対象の観測の tick(リアルタイムでは前の判断点)
    exec_tick: int
    proposal: object | None     # エージェントの提案(無ければ None)
    action: dict                # 最終的に実行した行動(待機を含む)
    decided_by: DecidedBy
    human_involved: bool
    latency_ms: int | None
    error: str | None
    notes_delivered: list[int]  # 観測に付けて渡したメモの ID
    valid: bool | None = None   # 適用後にエンジンの結果で埋める
    reason: str | None = None
    action_seq: int | None = None

TicketState = Literal["waiting_agent", "waiting_human", "waiting_approval", "ready"]

@dataclass
class SideRuntime:
    player: int
    operator: Operator
    worker: AgentWorker
    reservation: dict | None = None
    pending_notes: list[dict] = field(default_factory=list)   # {"note_id", "tick", "text"}

@dataclass(frozen=True)
class ApprovalEvent:            # 自動一時停止の要求(MatchRunner が paused/approval にする)
    player: int
    decision_id: str

class NoPendingApproval(Exception): ...   # 日本語の理由(HTTP 409 に写す)

class DecisionCoordinator:
    def __init__(self, game: str, sides: list[SideRuntime], mode: DecisionMode,
                 approval: ApprovalPolicy, log: LogBook) -> None: ...
    def open(self, tick: int, observations: list[dict], now: float) -> None: ...
        # 各陣営の DecisionTicket を作る。同期: エージェントへ観測(未配達メモつき)を送る。
        # リアルタイム: 前の判断点の応答があれば使い、無ければ late_wait。送信中でなければ今の観測を送る。
    def on_agent_reply(self, reply: AgentReply, now: float) -> ApprovalEvent | None: ...
        # 期待する request_id 以外は「遅れた応答」として記録し捨てる。承認の操作者なら提案を承認待ちにし、
        # pause_on_proposal なら ApprovalEvent(自動一時停止の要求)を返す
    def on_human_action(self, player: int, action: dict, now: float) -> None: ...   # 入力待ちの解消
    def on_approval(self, player: int, choice: Literal["approve", "replace", "wait"],
                    action: dict | None, now: float) -> None: ...   # 承認待ちが無ければ NoPendingApproval
    def on_tick(self, now: float) -> None: ...                    # 承認の期限切れを処理(4.4)
    def next_deadline(self) -> float | None: ...                  # 最も近い承認期限
    def resolved(self) -> bool: ...                               # 全陣営が ready
    def take(self) -> list[DecisionRecord]: ...                   # 陣営0,1 の順。resolved のときだけ
    def waiting_for(self) -> list[dict]: ...                      # 画面表示用: [{"player", "what"}]
    def set_mode(self, mode: DecisionMode) -> None: ...
```
- 判断の確定規則(操作者 × モード):

| 操作者 | 同期 | リアルタイム |
|--------|------|--------------|
| agent | 応答を待つ → `agent` / 例外は `error_wait` | 前の判断点の応答 → `agent`、無ければ `late_wait`、例外は `error_wait` |
| human | 予約が無ければ入力を待つ → `human` | 予約が無ければ `no_input_wait` |
| agent_approval | 応答を待つ → 承認待ち → `approved` / `replaced` / `changed_to_wait` / 期限切れ `timeout_executed` / `timeout_wait`。例外は `error_wait`(承認を求めない) | 応答が届いた時点で承認待ち(自動一時停止)。判断点で未決なら確定まで保持。応答が無ければ `late_wait` |

#### ArenaSession(`session.py`)

| Field | Detail |
|-------|--------|
| Intent | 1試合の判断・適用・記録・介入を束ねる同期的な部品(試合スレッドからだけ呼ぶ) |
| Requirements | 1.6, 2.6, 2.7, 2.8, 3.6, 4.1, 4.7, 5.3, 5.4, 5.5, 6.1, 6.2, 7.1, 7.2, 12.1 |

**Contracts**: Service [x] / State [x]

```python
class ArenaSession:
    def __init__(self, config: MatchConfig, game: LiveGame, clock: Clock,
                 log: LogBook, post: Callable[[object], None]) -> None: ...
        # Match(scenario, provenance=True) と陣営ごとの AgentWorker を作る(post は受信箱への投函)
    def at_decision_point(self) -> bool: ...
    def decision_open(self) -> bool: ...
    def open_decision_point(self, now: float) -> None: ...   # 観測を作り判断を開く(2.6 の停止位置)
    def try_resolve(self, now: float) -> bool: ...
        # 全陣営が確定していれば陣営0,1 の順に: error なら Match.record_bot_error → open_decision → apply。
        # DecisionRecord に valid/reason/action_seq を埋め、decision と(apply 中の)event をログへ。True を返す
    def advance_tick(self) -> None: ...                       # Match.advance。イベントを由来つきでログへ(7.1)
    def finished(self) -> bool: ...
    def end(self) -> None: ...                                # Match.stop(None)
    def finish(self) -> MatchResult: ...                      # Match.finish。match_end と結果をログへ
    # 介入(すべてログに残す: 7.6)
    def handle_reply(self, reply: AgentReply, now: float) -> ApprovalEvent | None: ...
    def set_operator(self, player: int, operator: Operator) -> None: ...
    def set_mode(self, mode: DecisionMode) -> None: ...
    def reserve(self, player: int, action: dict) -> None: ...     # 入力待ちなら即座に解消
    def cancel_reservation(self, player: int) -> None: ...
    def approve(self, player: int, choice: str, action: dict | None, now: float) -> None: ...  # 無ければ NoPendingApproval
    def add_note(self, player: int, text: str) -> int: ...        # メモ ID を返す
    def snapshot(self) -> dict: ...                               # 画面用(Data Models の Snapshot)
    def export(self) -> MatchExport: ...                          # 保存用(設定・ログ・MatchResult)
```
- エージェントに渡す観測: 未配達のメモがあるときだけ `operator_notes` を足した複製(無ければ元の観測と同一。3.6 の等価性を保つ)。配達済みのメモ ID を判断の記録に残す(6.1)。
- 形式の検証: 予約・差し替えの行動は `validate_action` を通ったものだけ受け付ける(呼び出し側でも検証済み。二重の防御)。

### live-arena: 実行と保存

#### MatchRunner(`runner.py`)

| Field | Detail |
|-------|--------|
| Intent | 試合スレッド。命令とエージェント応答を受信箱で受け、時計と速度に合わせて ArenaSession を進める |
| Requirements | 1.6, 1.7, 2.1, 2.3, 2.4, 2.5, 2.6, 2.7, 3.8, 4.2, 4.5, 9.5, 9.6 |

**Contracts**: Service [x] / State [x]

```python
RunState = Literal["idle", "paused", "running", "stepping", "to_decision", "holding", "finished"]

@dataclass(frozen=True)
class Command:
    name: str                   # start/pause/resume/step/next_decision/end/speed/mode/operator/
                                # reserve/cancel_reservation/approval/note
    args: dict

@dataclass(frozen=True)
class CommandResult:
    ok: bool
    error: str | None = None    # 日本語
    status: int = 200           # HTTP への写像: 400 入力不正 / 409 状態の競合

class MatchRunner:
    def __init__(self, clock: Clock, on_new_match: Callable[[int, LogBook], None],
                 on_state: Callable[[dict], None], out_dir: Path) -> None: ...
        # on_new_match / on_state は SseBroker の attach / publish_state を渡す(runner は broker を import しない)
    def start(self) -> None: ...                                      # スレッド起動
    def submit(self, cmd: Command, timeout: float = 5.0) -> CommandResult: ...   # 受信箱に積み結果を待つ
    def snapshot(self) -> dict: ...                                   # 最新の Snapshot(不変の辞書)
    def close(self) -> None: ...
```
- ループ(要点): 受信箱を処理 → 試合が無い/一時停止なら命令を待つ → 判断点で未開なら開く(`to_decision` ならここで一時停止)→ 判断が未確定なら `holding`(受信箱か `next_deadline` まで待つ)→ `running` かつ速度が有限なら次の tick 時刻まで待つ(命令で中断可能)→ `advance_tick` → 状態を配信 → 終了なら `finish` と保存。
- tick 時刻は「再生を始めた時刻と tick 数」から計算し、待ちや一時停止の後は基準を取り直す(遅れを取り戻すための連続実行をしない)。
- 新しい試合(`start`)は `idle` か `finished` のときだけ受け付け、それ以外は 409(1.7)。開始直後は `paused` で tick 0 の Snapshot を配信(1.6)。
- 試合の終了時に Store で保存し、保存先(または失敗の理由)を system ログと Snapshot に載せる(9.5, 9.6)。

#### Store(`store.py`)

```python
@dataclass(frozen=True)
class MatchExport:              # session.py で定義(store は session から import する)
    config: MatchConfig
    entries: list[LogEntry]
    result: MatchResult
    aborted: bool

@dataclass(frozen=True)
class SavedPaths:
    folder: Path
    log: Path
    replay: Path

def save_match(out_dir: Path, export: MatchExport, now_label: str) -> SavedPaths: ...
    # out_dir/<now_label>_<game>_<scenario>_s<seed>/ に match_log.jsonl と replay.jsonl を書く。
    # replay は MatchResult.replay()(build_replay が契約の検証を通す)。失敗は OSError/ValueError を送出
```
- Batch Contract: Trigger=試合の終了(打ち切りを含む)。Idempotency=同じ export を2回保存しない(Runner が1回だけ呼ぶ)。

### live-arena: 配信と Web

#### SseBroker(`broker.py`)

**Contracts**: Event [x]
- 接続ごとに1つのクライアント(HTTP ハンドラのスレッドがループで送信)。
- 送るもの:
  - `event: reset` / `data: {"match_id": int}` — 接続直後と新しい試合の開始時
  - `id: <match_id>:<seq>` / `event: log` / `data: LogEntry` — 欠けなく全件、発生順
  - `event: state` / `data: Snapshot` — 接続ごとに最新のみ、最短 50ms 間隔にまとめる
  - `: ping` — 15 秒ごとの心拍
- 再接続: `Last-Event-ID` の match_id が現在の試合と同じなら seq より後だけ、違えば reset と全件を送る(7.7)。
- 配信の失敗(切断)はその接続だけを閉じる。

#### LiveServer(`server.py`)

**Contracts**: API [x]

| Method | Endpoint | Request | Response | Errors |
|--------|----------|---------|----------|--------|
| GET | / | — | index.html | — |
| GET | /api/options | — | ゲーム・シナリオ・方針・速度・モード・操作者の選択肢 | — |
| GET | /api/state | — | Snapshot | — |
| GET | /api/stream | `Last-Event-ID`(任意) | SSE | — |
| GET | /api/menu?player=0 | — | `{"items": [MenuItem], "help": str}`(play-console と同じ) | 404 試合なし |
| POST | /api/match | MatchConfig の JSON | `{"ok": true, "match_id"}` | 400 設定不正, 409 進行中 |
| POST | /api/control | `{"command": "pause"\|"resume"\|"step"\|"next_decision"\|"end"}` / `{"command": "speed", "speed": "2x"}` / `{"command": "mode", "mode": "realtime"}` | `{"ok": true}` | 400, 409 |
| POST | /api/operator | `{"player": 0, "operator": "agent_approval"}` | `{"ok": true}` | 400, 409 |
| POST | /api/reserve | `{"player": 0, "line": "spawn swordsman"}` | `{"ok": true, "action"}` | 400 解釈・形式の誤り(日本語), 409 |
| POST | /api/reserve/cancel | `{"player": 0}` | `{"ok": true}` | 409 予約なし |
| POST | /api/approval | `{"player": 0, "choice": "approve"\|"replace"\|"wait", "line"?: str}` | `{"ok": true}` | 400, 409 承認待ちなし |
| POST | /api/note | `{"player": 0, "text": "..."}` | `{"ok": true, "note_id"}` | 400 空・長すぎ |

- エラー応答は `{"ok": false, "error": "日本語の理由"}`。
- 行の解釈(5.1, 5.2): Snapshot の観測とカタログで `build_menu` → `parse_line`。行動なら `validate_action` を確かめて命令へ。`ArgRequest` は「不足している引数の促し文」を 400 で返す。`Meta.HELP` は `help_text` を返す。`ParseError` は理由を 400 で返す。
- 待ち受け: `ThreadingHTTPServer(("127.0.0.1", port))`、`daemon_threads=True`。host に 127.0.0.1 / localhost 以外を渡すと `ValueError`(11.1)。
- 要求の検証: `Host` ヘッダが `127.0.0.1:<port>` か `localhost:<port>` でなければ 403。POST は `Content-Type: application/json` かつ 64KB 以下のみ。CORS ヘッダは返さない。

#### LivePage(`static/index.html`)— Summary only
- 構成: 試合の準備フォーム / 盤面(`<pre>`)と凡例 / 状態 / 進行操作(再開・一時停止・コマ送り・次の判断点・終了・速度・判断モード)/ 陣営ごとの操作者・予約・指示メモ / 承認パネル(提案・残り時間・承認/差し替え/待機)/ ログ(時系列 ⇔ 行動ごと、陣営・種類の絞り込み)。
- 行動ごとの表示: `decision` のエントリを見出しにし、同じ `decision_id` の `event`・`agent` を発生順に下へ追記する。`decision_id` が null のイベントは「行動に由来しない出来事」のまとまりに入れる(8.2, 8.3)。判断より先に届いたイベント(判断の記録はイベントの後に追記される)は、判断の見出しが届いた時点で同じまとまりに入る。
- 外部資源(CDN・外部フォント・外部画像)を参照しない。`fetch` と `EventSource` は同一オリジンの相対パスのみ(10.5)。

#### Cli(`cli.py`)— Summary only
- `python live-arena/live.py [--port 8780] [--out <dir>]`。起動時に「http://127.0.0.1:<port>/ を開いてください」「認証はありません。このPCの中だけで使ってください」を日本語で表示(11.2, 11.3)。ポート使用中(OSError)は日本語の理由を表示して終了コード 2(11.4)。既定の保存先は `live-arena/runs/`。

## Data Models

### Domain Model
- **試合(Match)**: エンジンが所有。tick・イベント・状態・行動の記録。Live Arena は読み取りと `apply/advance/stop/finish` だけを行う。
- **判断点**: `tick % interval == 0` の tick。陣営ごとに1つの `DecisionTicket` → `DecisionRecord`。
- **判断(DecisionRecord)**: 1つの判断点・1陣営の確定した行動と「誰が決めたか」。`action_seq` でエンジンの行動の記録と1対1。
- **由来**: イベント → `cause.action_seq` → `DecisionRecord.decision_id`(CausalityIndex)。
- 不変条件: 1つの判断点で各陣営の判断は1つ。行動の有効・無効はエンジンの結果のみ。予約は1回だけ消費。

### Data Contracts & Integration

**LogEntry.data(kind ごと)**
- `decision`: DecisionRecord の全項目
- `event`: `{"event": <エンジンのイベント(cause を含む)>}`
- `intervention`: `{"type": "operator"|"mode"|"speed"|"pause"|"resume"|"step"|"next_decision"|"end"|"reserve"|"cancel_reservation"|"approval"|"note", ...}`(note は `note_id`, `text`、approval は `choice`, `action`)
- `agent`: `{"type": "request"|"reply"|"late_reply"|"error", "request_id", "latency_ms"?}`
- `system`: `{"type": "match_start"|"match_end"|"saved"|"save_failed", ...}`

**Snapshot(GET /api/state と SSE state)**
```json
{"match_id": 1, "run_state": "paused", "pause_reason": "user|approval|decision_point|step|null",
 "game": "battlecats", "title": "にゃんこ型", "scenario": "basic", "seed": 1,
 "tick": 0, "max_ticks": 400, "interval": 5, "speed": "1x", "mode": "sync",
 "operators": ["agent", "agent_approval"], "waiting_for": [{"player": 0, "what": "approval"}],
 "board": ["|....|", "0  100"], "legend": "凡例: ...", "status_lines": ["..."],
 "observations": [{}, {}], "catalog": {},
 "reservations": [null, {"action": "spawn", "unit": "archer"}],
 "approvals": [{"decision_id": "t10p0", "proposal": {}, "proposal_text": "...", "remaining_s": null}, null],
 "result": null, "saved": null, "save_error": null, "last_seq": 42}
```

**試合ログ(match_log.jsonl)**
- 1行目 `{"type": "header", "kind": "live_arena_log", "log_version": 1, "schema_version": "0.1", "game", "scenario", "seed", "config": {...}}`
- 続いて `{"type": "entry", ...LogEntry}` を seq 順に全件(判断・イベント・介入・エージェント・system)
- 最終行 `{"type": "footer", "summary": {...}, "aborted": bool, "decisions": {"total": n, "human_involved": m}}`
- 分析での区別: `entry.kind == "decision"` の `data.decided_by` と `data.human_involved`(9.3)、`entry.kind == "event"` の `decision_id`(null は行動に由来しない)(9.4)。

**リプレイ(replay.jsonl)**: `MatchResult.replay()` をそのまま書く。イベントは `cause` を含む(契約の省略可能項目)。

**観測の拡張**: `operator_notes: [{"tick": int, "text": str}]`(未配達のメモがあるときだけ)。

## Error Handling

### Error Strategy
- 入力の誤り(設定・行の解釈・状態の競合)は試合を変えずに日本語で返す(400/409)。
- エージェントの失敗(例外・HTTP エラー・タイムアウト・形式不正)は試合を止めない。例外は待機+`bot_error`、形式不正はエンジンが無効と判定(`invalid_action`)。
- 保存の失敗は試合結果の表示を続け、理由を表示(9.6)。
- 試合スレッドの予期しない例外は system ログ「内部エラー」として配信し、試合を `finished`(打ち切り)にして保存を試みる。サーバーは落とさない。

### Error Categories and Responses
- **User Errors (400)**: 設定不正(選べる値の一覧つき)、コマンド行の解釈失敗(play-console と同じ理由)、メモが空/1000 文字超。
- **State Conflicts (409)**: 進行中の新しい試合、承認待ちが無い承認、予約が無い取り消し、試合が無い操作。
- **Forbidden (403)**: Host ヘッダの不一致。
- **Agent Failures**: `error_wait` / `late_wait` として判断の記録と agent ログに残る。

## Testing Strategy
すべて `tests/<node>/` の unittest。スレッドを使うテストは `FakeClock`・最速・GatedAgent(テストがイベントで応答を解放する)で決定論的にし、テスト1ファイル数秒以内。

### Unit Tests
- `Match`: 既存の指紋テストが無変更で通る / `provenance=True` で cause を除いた出力が同じ / spawn・build・deploy の cause が行動の action_seq と ID を持ち、後の base_hit・hit・destroyed・death・塔の hit が規則どおりの action_seq と ID を持つ / match_end と初期タウンホールの塔でない攻撃が `action_seq=None`。
- 契約拡張: cause・operator_notes の正常/異常、追加項目の無い既存サンプルの結果が不変。
- DecisionCoordinator: 操作者×モードの表のすべての行(sync 待ち、realtime の late_wait と遅れた応答の破棄、予約の優先と1回消費、承認の3択、期限切れ execute/wait、error_wait、承認待ちなしの拒否、操作者変更が未確定の判断から適用)。
- CausalityIndex / LogBook: 判断中のイベント、後の tick のイベント、未登録/None の扱い、連番と since、購読者の即時呼び出し。
- Texts: 両ゲームの全イベント種別が日本語文になる、名前が play-console のカタログと一致、盤面が `render_board` と同じ行、凡例が先手/後手。

### Integration Tests
- ArenaSession の決定性: 同期・両陣営エージェント(ダミー方針)・最速で、cause を除いた MatchResult が `run_match` の結果と一致(両ゲーム・複数シナリオ)(3.6)。
- メモ: メモつき観測が `validate_observation` を通り、ダミー方針の試合結果がメモの有無で変わらない(6.3, 6.4)。
- MatchRunner(FakeClock): 1x で 10 tick 進むと時計が 2.0 秒進む、0.5x/4x の比、pause/resume/step(1tick)/next_decision(判断点で停止)、承認での自動一時停止と復帰、進行中の start が 409、終了時に保存して保存先が Snapshot に載る。
- Store: match_log.jsonl の header/entry/footer の形、replay.jsonl が `validate_replay` を通る、human_involved の集計。

### E2E Tests
- サーバーを port 0 で起動し、POST /api/match → /api/control next_decision → /api/reserve → resume(最速)→ 終了まで。SSE を読み、decision の後に同じ decision_id の event が届き、`Last-Event-ID` での再接続が欠け・重複なしであることを確かめる(7.1, 7.7)。
- 承認フロー: エージェント+承認で提案が届くと run_state が paused(approval)、/api/approval replace で差し替えが実行され、ログの decided_by が `replaced`。
- 安全: 不正な Host が 403、非 JSON の POST が 400、127.0.0.1 以外の host 指定で起動が ValueError。
- 画面: index.html に http(s):// の外部参照が無い、必須の操作要素(日本語ラベル)と API パスを含む。

### Performance
- 最速で basic シナリオ(400 tick)を1試合、ダミー方針同士で 2 秒以内に終える(SSE 接続1本あり)。

## Security Considerations
- 127.0.0.1 のみで待ち受け、認証は持たない(ローカル専用であることを起動表示と README に明記)。
- DNS リバインディング対策として Host ヘッダを検証、ブラウザ経由の他サイトからの単純な POST を防ぐため `application/json` のみ受理、CORS ヘッダを返さない。
- 外部エージェントは loopback の URL のみ(`HttpBot` の既定)。
- 試合ログ・リプレイにローカルの絶対パスを書かない(保存先の表示は画面だけ。ログ内は相対名)。

## 追補: 画面の見た目の改修(2026-10-15、ユーザー指示)

ユーザーが示した参考の観戦ページ(AIエージェントのバトルロイヤル観戦画面)の見た目に合わせる。機能・要素ID・API・SSE の契約は変えない。参考ページの画像・ロゴ・名称・CSS をそのまま複製しない(雰囲気と構成だけを参考にする)。外部リソースを使わない制約は維持する。

- **配色(ダーク基調・単一テーマ):** 背景は濃紺(#060a13 前後)、面は一段明るい紺(#0d1320 / 浮き上がり #121a2b)、文字は白に近い淡色、補助文字は灰紫。強調色はピンク(#f9a3ab 系)、副色は紫(#5a4c97 / #8d80c4 系)。成功=緑、警告=黄、危険=赤、ワールド(行動に由来しない出来事)=水色。罫線は半透明の灰紫。背景にごく薄い放射グラデーションと走査線状の横縞
- **文字:** 本文は日本語ゴシック(システムフォント。"IBM Plex Sans JP" が入っていれば優先、なければ Yu Gothic UI / Meiryo)。英字の小見出し(eyebrow: "LIVE / BATTLE · AI AGENT" のような大文字・字間広め・ピンク)と数値・tick・seq は等幅("IBM Plex Mono" → Cascadia Mono → Consolas)。大見出しは太く詰めた字間
- **ヘッダー:** 左に eyebrow + 大見出し「観戦」+ 一行の説明。右に接続状態(丸いランプ付き、接続中=緑・切断=赤・読み込み中=黄)。下罫線の左半分にピンクのグラデーション線
- **試合の見出し行:** CURRENT MATCH(ゲーム名・シナリオ・シード)、MATCH TIME(tick / 最大)、SPEED、STATE(再生状態)を、縦罫線で区切った数値表示で並べる
- **数値タイル(4枚):** 先手の基地HP、後手の基地HP、資金(先手/後手)、試合結果(未確定 / 勝者)。ラベル + 大きな数値 + 英字の小さな補助行(例: BASE HP / P0)
- **ログ(LIVE STORY):** 出来事フィードの形にする。各行は「左: seq(ピンク等幅)と種類」「中: 題(太字)+ 詳細(由来・誰が決めたか)」「右: tick」の3列。左端の色帯で種類を示す(判断=紫、行動の結果=ピンク、無効・エラー=赤、介入=黄、行動に由来しない出来事=水色、結果=緑)。新しい行は短くフェードイン。「行動ごと」表示は、判断を見出しにした枠(紫の枠と薄い紫グラデーション)の中に、その判断から起きた出来事を並べる
- **操作パネル・陣営パネル・承認パネル:** 同じ面の色と罫線のカード。ボタンは紫地(主要)と枠線のみ(副)。承認待ちがあるときは承認パネルをピンクの枠で目立たせる
- **配置:** 広い画面では「左: 盤面・操作・陣営」「右: LIVE STORY」の2列。狭い画面では1列

## 追補2: ダメージログの専用ページへの分離(2026-10-15、ユーザー指示)

ユーザーの意見: ダメージのログは数が多く、メイン画面ではそれほど見たくない。専用ページに分ける。

- **ダメージイベントの定義:** 攻撃のヒットを表すイベント(にゃんこ型の `hit`・`base_hit`、クラクラ型の `hit`)。撃破(`death`)・建物の破壊(`destroyed`)・召喚・無効な行動などはダメージイベントに含めず、メイン画面に残す
- **メイン画面(`/`):**
  - 時系列表示・行動ごと表示のどちらにも、ダメージイベントを1行ずつは出さない
  - 行動ごと表示では、判断の枠に「攻撃 n回・合計 x ダメージ(最新 tick t)」の集計を1行だけ表示し、ダメージが起きるたびに更新する。集計行からダメージページの、その判断に絞った表示へ移れる
  - LIVE STORY の見出しに「ダメージ n件」のリンクを置き、専用ページへ移れる
- **ダメージページ(`/damage`):** 同じ SSE(`/api/stream`)を購読し、ダメージイベントだけを表で表示する。列は tick・攻撃側の陣営・攻撃したユニット(ID)・対象(ユニット/建物/基地)・ダメージ・対象の残りHP(分かる場合)・由来の判断(誰が決めたか)。陣営・由来の判断で絞り込める(URL のクエリ `?decision=<id>` で初期の絞り込み)。上部に陣営ごとの合計ダメージと、由来の判断ごとの合計を表示する。見た目はメイン画面(追補)に合わせ、外部リソースを使わない
- **サーバー:** `/damage` で専用ページの静的ファイルを返すだけ。API・SSE・ログの記録は変えない(画面側の振り分けだけで実現する)
