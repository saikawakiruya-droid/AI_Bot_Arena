# Research & Design Decisions

## Summary
- **Feature**: `live-arena`
- **Discovery Scope**: Extension(既存のモックエンジン・契約・play-console を拡張して使う新ノード。外部ライブラリは追加しない)。`design-discovery-light.md` に従い、統合点・互換性・既存パターンを中心に調査した。
- **Key Findings**:
  - 両モックエンジンの `run_match` は「判断点(`tick % interval == 0`)で両陣営の観測を先に作る → 陣営0, 1 の順に decide/act → `step` → `state_interval` ごとに snapshot → 最後に snapshot・summary・`match_end`」という同じ形のループを持つ。これをそのまま「段階実行の試合オブジェクト(`Match`)」のメソッドに分ければ、`run_match` は `Match` を回すだけになり、ループの二重化を避けられる。
  - 既存テストの指紋(`tests/game-*_mock/test_mock.py::EXPECTED_FINGERPRINTS`)は `events / states / summary / actions` の JSON 全体のハッシュ。イベントに由来の項目を常時足すと指紋が変わるため、由来の付与は `Match(provenance=True)` のときだけにする必要がある。状態・観測は明示したキーだけを書き出すので、ユニット・建物の内部に由来の行動番号を持たせても外に漏れない。
  - 契約の `validate_event` / `validate_observation` / `validate_replay` は必須キーだけを確かめ、追加のキーを拒まない。由来(`cause`)・指示メモ(`operator_notes`)を「省略可能な追加項目」として足しても、既存のデータはすべて適合のまま。追加項目の形だけを、ある場合にのみ検証する形で拡張できる。

## Research Log

### モックエンジンの試合ループと既存フック
- **Context**: 段階実行のために、ループを二重に持たず1tickずつ進める必要がある。
- **Sources Consulted**: `game-battlecats/mock/battlecats_mock/engine.py`, `game-clash/mock/clash_mock/engine.py`, `tests/game-battlecats_mock/test_mock.py`, `tests/game-clash_mock/test_mock.py`
- **Findings**:
  - ループの要素: 判断点の判定、両陣営の観測、`on_events`(カーソル管理)、`decide` の例外 → `bot_error` を記録して待機に置換、`stop_requested` → 行動を処理せず打ち切り、`act`、`on_action_result`(判断開始時点からのイベント・資金の前後)、`step`、`snapshot`、終了処理。
  - `bot_error` は decide の直後・stop 判定の前に記録される。行動結果の `events` は「判断を始めた時点(decide 前)」以降のイベント。
  - `actions` の記録は `{tick, player, action, valid, reason}`。行動番号(何番目の行動か)は `len(actions)` で決定論的に得られる。
  - にゃんこ型は `spawn / upgrade_income / invalid_action / bot_error / base_hit / match_end` を出す(`hit`, `death` は出さない)。クラクラ型は `build / upgrade / train / deploy / hit / destroyed / death / invalid_action / bot_error / match_end`。塔の攻撃はユニットへの `hit`。
- **Implications**: `Match` に「判断の区切りを開く(`open_decision`)」「エラーの記録」「行動の適用」「1tick進める」「打ち切り」「終了処理」を分けて持たせる。`run_match` はフックの呼び出しとカーソル管理だけを持つ。

### 契約の拡張可能性
- **Context**: イベントの由来と観測の指示メモを、既存の形を壊さずに足したい。
- **Sources Consulted**: `arena-interface/arena_interface/validate.py`, `replay.py`, `http_client.py`, `agent-loop/mock/agent_mock/server.py`
- **Findings**: すべての validate は必須キーの存在と型を見るだけで、未知のキーを拒まない。`build_replay` はイベントの辞書をそのまま `{"type": "event", **e}` にする。ダミーエージェントのサーバーは観測を `validate_observation` で検証してから decide に渡す。`SCHEMA_VERSION` は `"0.1"`。
- **Implications**: 追加項目は「あれば形を検証する」省略可能項目として定義し、`SCHEMA_VERSION` は変えない(既存のリプレイ・ツールはそのまま読める)。

### play-console の再利用範囲
- **Context**: 日本語メッセージ・操作一覧と入力の解釈・文字の盤面を再利用する。
- **Sources Consulted**: `play-console/play_console/{messages,commands,render,games,bootstrap}.py`, `.kiro/specs/play-console/design.md`
- **Findings**:
  - 公開して使える部品: `messages.UNIT_NAMES / BUILDING_NAMES / ACTION_TEXT / REASON_TEXT / EVENT_TEXT / describe_invalid / help_text`、`commands.build_menu / parse_line / format_command / ParseError / ArgRequest / Meta`、`render.render_board / render_legend`、`games.GAMES / get_game / GameSpec`(シナリオ・方針・カタログ)、`bootstrap.add_paths`。
  - `messages` のイベント文は「あなた/相手」の視点で作られる(`_event_fields` は非公開)。観戦者向けには「先手/後手」の視点が必要。
  - `parse_line` は不足引数で `ArgRequest` を返す対話型。Web では1行で完全なコマンドを受け取り、不足時は促しの文を誤りとして返せば足りる。
- **Implications**: 観戦者視点の文は live-arena 側の `texts` が `EVENT_TEXT` などのカタログ(公開値)を使って組み立てる。play-console のコードは変更しない。

### 標準ライブラリだけでのリアルタイム配信
- **Context**: イベントを発生と同時にブラウザへ流す必要がある(外部ライブラリ不可)。
- **Sources Consulted**: WHATWG HTML Living Standard「Server-sent events」(`text/event-stream`、`id:`・`event:`・`data:` 行、`Last-Event-ID` による再接続、`:` で始まるコメント行)、Python 標準ライブラリ `http.server.ThreadingHTTPServer`(接続ごとにスレッド、`daemon_threads`)
- **Findings**:
  - SSE はブラウザ標準の `EventSource` で受けられ、切断時は自動再接続し、最後に受けた `id` を `Last-Event-ID` ヘッダで送る。サーバーは `id` より後のものだけ再送すれば欠けも重複もない。
  - `ThreadingHTTPServer` は接続ごとにスレッドを使うため、長時間開いたままの SSE 接続があっても REST の要求を処理できる。`daemon_threads = True` で終了時に残らない。
  - プロキシを通さないローカル用途では、定期的なコメント行(心拍)で切断を検知できる。
- **Implications**: 配信は SSE、操作は REST(POST)。ログは連番 `seq` を SSE の `id` に使う。

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| A. 試合スレッドが試合を独占し、外からの操作は命令キューで渡す(アクター型) | HTTP・エージェントのスレッドは命令/応答をキューに積むだけ。試合の状態を変えるのは試合スレッドだけ | ロック不要で決定性を保ちやすい。純粋な判断ロジックを単体テストできる | 命令の往復ぶん反映が1回遅れる(数ミリ秒) | 採用 |
| B. 共有ロックで HTTP スレッドが直接試合を操作 | 各ハンドラがロックを取って変更 | 実装が直感的 | 競合・デッドロック・順序の非決定性。テストが難しい | 不採用 |
| C. asyncio でサーバーと試合を1つのイベントループに | 単一スレッド | 競合なし | 標準の http.server と相性が悪く、自前の HTTP 実装が必要。エージェントの同期 I/O をスレッドに逃がす必要 | 不採用 |

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| SSE + REST | 配信は EventSource、操作は fetch POST | 標準ライブラリだけで書ける。再接続と再送がブラウザ標準 | 片方向なので操作は別の要求 | 採用 |
| WebSocket | 双方向 | 1本の接続 | 標準ライブラリにサーバー実装がなく、フレーム処理を自作する必要 | 不採用 |
| ポーリング | 定期的に GET | 最も単純 | 「発生と同時」にならない。無駄な要求 | 不採用 |

## Design Decisions

### Decision: 段階実行の試合オブジェクト `Match` を各エンジンに置き、`run_match` はそれを使う
- **Context**: 12.1, 12.2。ルールを再実装せず、ループを二重に持たない。
- **Alternatives Considered**:
  1. live-arena 側で `MockArena` を直接回す — ループの知識(観測の順、bot_error の位置、snapshot 規則)が二重になる
  2. `run_match` にフックを足して止める — 壁時計・一時停止とフックの呼び出し側の制御が逆転し、複雑
  3. エンジンに `Match` を置き、`run_match` を `Match` の薄い利用者に作り直す
- **Selected Approach**: 3。`Match` は `open_decision / record_bot_error / apply / advance / stop / finish` を持ち、`run_match` はフックとカーソルの管理だけを行う。
- **Rationale**: ループの規則(判断点、観測の順、snapshot、終了処理)が1か所に集まる。既存の指紋テストがそのまま回帰テストになる。
- **Trade-offs**: エンジンのファイルを変更する(両エンジンで同じ形)。
- **Follow-up**: 既存の `tests/game-*_mock/test_mock.py` が無変更で通ることを各タスクの完了条件にする。

### Decision: 由来は `Match(provenance=True)` のときだけイベントに `cause` を付ける
- **Context**: 7.3〜7.5, 12.3。既存の指紋を変えない。
- **Alternatives Considered**:
  1. 常にイベントへ `cause` を付ける — 指紋・既存の記録が変わる
  2. イベントと並行する別リスト(添字対応)で由来を持つ — リプレイに由来が残らず、後の分析で使えない
  3. 既定オフのフラグで、オンのときだけイベントに省略可能な `cause` を付ける
- **Selected Approach**: 3。`cause = {"action_seq": int | None, "unit_id"?: int, "building_id"?: int}`。`action_seq` はその試合の `actions` の添字(0始まり)。`None` は「行動に由来しない」。
- **Rationale**: フラグがオフなら出力は完全に同じ。オンでもゲーム状態には触れないため、勝敗・状態は同じ(決定性に影響しない)。
- **Trade-offs**: ユニット・建物の内部辞書に生成元の行動番号(`origin`)を持たせる(外へは書き出さない)。

### Decision: 時計は差し替え可能にし、試合の進行(論理)と時間の扱い(実行)を分ける
- **Context**: 2.1〜2.6、テストを短時間で終える。
- **Selected Approach**: 判断と記録のロジック(`ArenaSession`)は時刻を引数で受け取る同期的な部品とし、壁時計に合わせて回すのは `MatchRunner`(スレッド)だけにする。`Clock` は `now()` と `wait(event, timeout)` を持ち、テスト用 `FakeClock` は `wait` で時刻を進めて即座に戻る(timeout なしのときだけ本当に待つ)。
- **Rationale**: 速度・期限の振る舞いを、実時間を待たずに決定論的に検証できる。

### Decision: リアルタイムモードの期限は「次の判断点」(tick で測る)
- **Context**: 3.3, 3.4。AI 呼び出し間隔を tick と独立させる方針。
- **Alternatives Considered**: 秒で期限を決める / 次の判断点まで
- **Selected Approach**: 判断点 D_k で送った観測への応答は、D_{k+1} に届いていれば D_{k+1} で実行し、届いていなければ D_{k+1} は待機・遅延として記録し、遅れて届いた応答は実行しない。
- **Rationale**: 期限がゲーム時間に結び付き、速度を変えても「何判断ぶん遅れたか」の意味が保たれる。秒の期限は速度により意味が変わる。
- **Trade-offs**: リアルタイムモードの結果はエージェントの実際の応答時間に依存する(非決定的)。再現は「実行された行動の列」で行う(3.7)。

### Decision: 承認モードの既定は「提案で自動一時停止、期限なし」
- **Context**: 4.2〜4.5。
- **Selected Approach**: `ApprovalPolicy(pause_on_proposal=True, timeout_s=None, on_timeout="wait")`。期限を設定した場合は期限まで待ち、期限切れは `on_timeout` に従う(`execute` / `wait`)。判断点に達しても決まっていなければ、その判断点で止めて待つ。
- **Rationale**: 介入の取りこぼしを防ぐ安全側の既定。期限つきは観戦を止めたくない場合の選択肢。

### Generalization(synthesis)
- 「エージェント」「人間」「エージェント+承認」「予約」「遅延」「エラー」は、すべて「判断点ごとに1つの行動を確定する手続き(`DecisionTicket`)」の違いとして一般化できる。確定した結果は同じ `DecisionRecord`(誰が決めたか `decided_by` を含む)にまとまり、記録・表示・分析が1つの形で済む。
- 「速さ」「一時停止」「コマ送り」「次の判断点まで」は、すべて「次のtickをいつ進めるか」の規則(実行状態 + 残り歩数 + 停止条件)として一般化できる。

### Build vs. Adopt(synthesis)
- 配信: SSE(WHATWG 標準・ブラウザ標準の EventSource)を採用。自作プロトコルは作らない。
- HTTP: 標準ライブラリの `ThreadingHTTPServer` を採用(FastAPI 等は steering 上「必要になった段階で」であり、ローカル専用の1ページには不要)。
- 文言・操作一覧・盤面: play-console の公開部品を採用。観戦者視点の文だけを live-arena で組み立てる。
- エージェント: `agent_mock` の方針と `arena_interface.http_client.HttpBot` をそのまま使う。

### Simplification(synthesis)
- 画面は1ファイルの HTML(CSS・JS を内包)。フレームワーク・ビルドなし。
- 状態の永続化は試合ログとリプレイのファイルだけ。データベースは使わない。
- 同時に扱う試合は1つだけ(複数試合・複数ユーザーは対象外)。
- 不足引数の対話(`ArgRequest`)は Web では行わず、完全なコマンド行を求め、不足時は促しの文を返す。

## Risks & Mitigations
- 最速での配信量が多すぎる — 状態フレームは接続ごとに「最新のみ・最短 50ms 間隔」にまとめ、ログは間引かない。
- エージェントの呼び出しが戻らない(HTTP のタイムアウトまで固まる) — 呼び出しは陣営ごとの別スレッドで行い、試合スレッドは待たない(同期モードでも一時停止・終了は受け付ける)。
- スレッドを使うテストが遅い・不安定 — 論理部品は同期的に単体テストし、スレッドのテストは `FakeClock`・最速・制御可能なテスト用エージェント(イベントで応答を解放)で決定論的にする。全体で数秒以内。
- DNS リバインディング等によるブラウザ経由の外部からの操作 — 127.0.0.1 だけで待ち受け、`Host` ヘッダを検証し、POST は `application/json` だけ受ける。
- 由来の割り当て規則の誤解 — 「イベントの主体(行為者、死亡ではそのユニット)を生んだ行動」を規則として design とテストに明記する。

## References
- WHATWG HTML Living Standard, Server-sent events — `text/event-stream` の書式、`Last-Event-ID` による再接続
- Python 標準ライブラリ `http.server`(`ThreadingHTTPServer`)、`threading`、`queue`、`json`
- `.kiro/specs/play-console/design.md` — 再利用する部品の API
- `docs/decisions.md`、`.kiro/steering/tech.md` — 標準ライブラリ中心・loopback のみ・AI 呼び出し間隔と tick の独立
