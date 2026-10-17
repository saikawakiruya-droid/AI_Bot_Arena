# Research & Design Decisions

## Summary
- **Feature**: `local-llm-agent`
- **Discovery Scope**: Extension(既存のエンジン・live-arena・runner に、新しい外部連携(ローカル LLM サーバー)を持つボットとベンチマークを足す)。外部 API が1つ加わるため、外部 API の部分だけ詳しく確かめた
- **Key Findings**:
  - 既存の仕組みはどれも「`decide(obs)` を持つボット」と「任意のフック `on_events`・`on_action_result`」で結合しており、LLM ボットはこの形に合わせるだけで本物のエンジン・runner・live-arena に差し込める(エンジン側の変更は不要)
  - Ollama v0.35.1 はこの PC で起動中だが、モデルは未取得(`GET /api/tags` → `{"models":[]}`)。存在しないモデルへの `POST /api/chat` は HTTP 404 と `{"error":"model '<名前>' not found"}` を返すことを実測で確かめた
  - 判断の質より先に「形の崩れない応答」と「判断1回の時間」が律速になる(専用 GPU なし)。応答の形の制約(JSON スキーマ)・思考モードの既定オフ・問い合わせの固定部分(システム文)の共通化で、時間と不正な応答を減らす

## Research Log

### Ollama の HTTP API の形
- **Context**: LLM ボットとベンチマークの接続先。標準ライブラリ(urllib)だけで扱えるかを確かめる
- **Sources Consulted**: この PC の Ollama への実際の問い合わせ(`GET /api/version` → `{"version":"0.35.1"}`、`GET /api/tags` → `{"models":[]}`、`GET /api/ps` → `{"models":[]}`、存在しないモデルへの `POST /api/chat` → 404 `{"error":"model 'qwen3.5:4b' not found"}`)。Ollama の公式 API 文書(`docs/api.md`。`/api/chat` の `format`・`think`・`options`・`keep_alive`、応答の項目)
- **Findings**:
  - `POST /api/chat` の要求: `model`、`messages`(`role` = `system`/`user`/`assistant`、`content`)、`stream`(false で1つの JSON を返す)、`format`(`"json"` または JSON スキーマのオブジェクト。構造化出力)、`think`(bool。思考モード。対応しないモデルで true にするとエラー)、`options`(`temperature`・`num_predict`(最大生成トークン)・`num_ctx`(文脈長)・`seed` など)、`keep_alive`(モデルをメモリに残す時間。例 `"10m"`)
  - 応答(`stream: false`): `model`・`created_at`・`message`(`role`・`content`、思考モードでは `thinking`)・`done`・`done_reason`・`total_duration`・`load_duration`・`prompt_eval_count`・`prompt_eval_duration`・`eval_count`・`eval_duration`(時間はナノ秒の整数)
  - エラーは HTTP の状態コードと `{"error": "<文>"}`。モデルが無いと 404
  - `GET /api/tags` は `{"models": [{"name": ..., "model": ..., "size": ..., "details": {...}}]}`
  - 成功時の応答の形は、モデル未取得のため実測していない(公式文書による)。偽サーバーは文書の形を返し、実サーバーのテストは自動で飛ばす(モデル取得後に確かめる)
- **Implications**: urllib の `Request`/`urlopen` で十分。`stream: false` では応答が終わるまで何も届かないため、ソケットのタイムアウトが実質的に「1回の問い合わせ全体の期限」になる。トークン数と時間は応答から取れるので、計測のための仕組みは要らない

### 既存の結合点
- **Context**: LLM ボットを差し込む先の公開窓口を確かめる
- **Sources Consulted**: `game-battlecats/battlecats_engine/{match,rules,arena}.py`、`game-clash/clash_engine/{__init__,rules}.py`、`agent-loop/mock/agent_mock/{agent,server}.py`、`live-arena/live_arena/{config,agents,session,decisions,games,bootstrap}.py`、`live-arena/live_arena/static/index.html`、`play-console/play_console/{games,cli}.py`、`runner/arena_runner/{builtin_bots,metrics,games,tournament,recorder}.py`、`arena-interface/arena_interface/{validate,http_client}.py`、`arena-interface/CONTRACT.md`
- **Findings**:
  - エンジン: `run_match(bots, scenario)` は判断点ごとに `on_events(新しいイベント)` → `decide(obs)` → `on_action_result(結果)` を呼ぶ。`decide` の例外は `bot_error` として記録され待機になる。`catalog(scenario)` がルールの値を返す。シード・最大tickは `dataclasses.replace(SCENARIOS[name], seed=..., max_ticks=...)` で差し替える(runner・play-console と同じ)
  - にゃんこ型の観測は小さい(資金・収入・基地HP・ユニット・`spawn_cooldowns`)。クラクラ型は建物・マップ・`trained_units`・`training`・`obstacles` が加わり大きい
  - live-arena: `AgentSpec(kind, name, url, timeout_s)`、`AGENT_KINDS = ("policy", "http")`、`make_agent(spec, game, scenario, player)` が種類ごとにボットを作り、`AgentWorker` が別スレッドで `decide` を呼ぶ。`decide` の例外は `error_text` で日本語にされ `error_wait` で確定する。観測には未配達の指示メモが `operator_notes` として付く。`MatchConfig.to_dict()` と `parse_match_config` の往復が既存のテストで確かめられている
  - runner: `register_builtin(game, name, version, factory)` で `(seed, seat) -> ボット` を実行時に登録できる。`metrics.wilson(successes, n)` が Wilson 区間を返す。組み込みボットの登録表 `BUILTIN` と `get_builtin` がある(クラクラ型の本物向けは `classic_*`)
  - play-console: 相手の方針はゲーム定義の固定の辞書(`policies`)で、モデル名のような引数を渡す口が無い
- **Implications**: エンジンと runner は変更不要。live-arena は種類の追加(設定・組み立て・画面)だけで足りる。play-console に入れるには方針の辞書と CLI の変更が要るため、今回は範囲外にする(未決事項)

### 小さなモデルの構造化出力
- **Context**: 4B〜9B のモデルで、行動の JSON が崩れない形の指定を選ぶ
- **Sources Consulted**: Ollama の構造化出力の文書(`format` に JSON スキーマを渡すと文法で生成を制約する)、llama.cpp の JSON スキーマ→文法の変換の対応範囲(`enum`・`required`・`properties` は確実、`anyOf`/`oneOf`・`maxLength` は実装の版に依存)
- **Findings**: 必須の項目と `enum` だけで書いた平らなスキーマが最も確実。引数を省略可能にすると、小さなモデルは `spawn` で `unit` を落としやすい
- **Implications**: ゲームごとに「全項目を必須にした平らなスキーマ」を使い、行動の種類に不要な項目は受け取った後に捨てる(→ Design Decisions)

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| A. HTTP の外部エージェントとして作る(`POST /decide` のサーバー) | 既存の `http` 種類と `HttpBot` でつなぐ | live-arena の変更が不要 | フック(イベント・行動結果)を受け取れず、直近の出来事と前回の無効理由を渡せない。ベンチマークでもサーバーの起動が要る | 却下 |
| B. `decide(obs)` を持つ同じプロセスのボット(採用) | エンジン・runner・live-arena に直接渡す | フックを使える。偽サーバーだけでテストできる。ベンチマークが単純 | live-arena に種類の追加が要る | brief の「decide(obs) を持つボット」に一致 |
| C. OpenAI 互換 `/v1/chat/completions` を使う | 他の LLM サーバーにも使える | 汎用 | `think` やトークン時間など Ollama 固有の計測が取りにくい | 今回はローカル Ollama だけが対象。接続部を1か所にまとめ、将来差し替えられるようにする |

## Design Decisions

### Decision: 置き場所とパッケージの分け方
- **Context**: `agent-loop/llm/` に置く(brief)。既存のモックは `agent-loop/mock/agent_mock/`
- **Alternatives Considered**:
  1. 1つのモジュールにまとめる
  2. 判断(ボット)とベンチマークを同じパッケージ内で分ける(採用)
- **Selected Approach**: パッケージ `agent-loop/llm/llm_agent/`。設定・接続・行動の形・問い合わせ・出来事の要約・ボット・集計を1ファイル1責務で置き、ベンチマークは下位パッケージ `llm_agent/bench/`(計画・実行・報告)と `cli.py`、起動用の `agent-loop/llm/benchmark.py`
- **Rationale**: 既存の `agent_mock` と同じ並び。ベンチマークだけが runner に依存するので、ボット本体は runner なしで読み込める
- **Trade-offs**: ファイル数は増えるが、並行実装の境界が明確になる

### Decision: 応答の形(JSON スキーマ)は全項目必須の平らな形
- **Context**: 2.1〜2.3。小さなモデルでの不正な応答を減らす
- **Alternatives Considered**:
  1. 行動ごとの `anyOf`(正確だが文法の変換の対応が版に依存)
  2. 引数を省略可能にした平らな形(引数の欠けが起きやすい)
  3. 全項目必須の平らな形(採用)
- **Selected Approach**: にゃんこ型 `{"action": enum, "unit": enum}`、クラクラ型 `{"action": enum, "building": enum, "unit": enum, "x": int, "y": int, "building_id": int}`。すべて `required`、`additionalProperties: false`。理由の欄を使う設定では先頭に `"reason": string` を加える。受け取った後、行動の種類に必要な項目だけを残して `validate_action` で確かめる
- **Rationale**: 文法の制約が確実に効き、引数の欠けが起きない。不要な項目を捨てるのは契約の形への整形で、ルールの計算ではない
- **Trade-offs**: 毎回数トークン多く生成する。クラクラ型で不要な座標を出させる
- **Follow-up**: モデル取得後の実サーバーのテストで、各候補モデルの不正な応答の率を確かめる

### Decision: 思考モードは既定でオフ、3通りで指定
- **Context**: 3.1, 3.4。思考モードは判断の時間を大きく延ばす
- **Selected Approach**: 設定 `think` は `False`(既定。`think: false` を送る)・`True`(`think: true`。最大トークンの既定を大きくする)・`None`(項目を送らずモデルの既定に任せる)。思考の本文は記録せず文字数だけを残す
- **Rationale**: 速さの比較が主目的。モデルによっては `think` の指定でエラーになるため、送らない選択肢を残す。事前の確認(読み込みの問い合わせ)でエラーが出れば、日本語の案内(`--think default`)で止まる
- **Trade-offs**: 思考ありの質の比較は利用者が明示的に選んだときだけになる

### Decision: 問い合わせは毎回独立、システム文は試合中固定
- **Context**: 1.1, 1.7。応答時間の安定と文脈長の制限
- **Selected Approach**: システム文(役割・ゲームの説明・ルールの値・出力の約束・形の例)はボットを作るときに1回だけ組み立て、試合中は同じ文字列を使う。ユーザー文に現在の観測・直近の出来事・前回の行動の結果・指示メモを毎回入れる。会話の履歴(以前の応答)は送らない
- **Rationale**: 固定の先頭部分は Ollama が前回の計算を再利用できるため、入力の処理時間が減る。履歴を送らないので試合が長くても文脈が溢れない
- **Trade-offs**: LLM は自分の過去の意図を覚えない(直近の出来事と前回の結果で補う)

### Decision: 戦略の例(few-shot)は入れず、形の例だけを入れる
- **Context**: 1.3。ルールの計算や戦略をボット側で与えない
- **Selected Approach**: システム文に、行動の種類ごとの JSON の形の例を1つずつ入れる。戦略の助言・有利不利の表は入れない
- **Rationale**: brief の境界(観測とカタログを渡すだけ)を守り、モデルの素の判断力を比べる

### Decision: 失敗の扱いは「待機」(既定)と「例外」(live-arena)の2通り
- **Context**: 2.3〜2.6, 7.4
- **Selected Approach**: ボットの `on_failure` を `"wait"`(待機を返し記録)と `"raise"`(記録したうえで日本語の理由を持つ `LlmDecisionError` を出す)から選ぶ。エンジン・runner・ベンチマークは `"wait"`、live-arena は `"raise"`
- **Rationale**: live-arena は例外を `error_wait` として理由つきで画面とログに出す既存の仕組みを持つ。待機を返すと操作者に失敗が見えない
- **Trade-offs**: 2つの動作のテストが要る

### Decision: タイムアウトの既定値
- **Context**: 3.1, 3.3, 8.7。専用 GPU なしで、4B〜9B の判断1回は数秒〜十数秒と見込む
- **Selected Approach**: 判断の問い合わせ 60 秒、事前の読み込みの問い合わせ 300 秒、モデル一覧などの短い問い合わせ 5 秒。`keep_alive` は `"10m"`
- **Rationale**: 初回の読み込み時間を判断の時間に混ぜない。判断の期限は live-arena の画面でも変えられる
- **Follow-up**: 実測後、既定値を見直す

### Decision: ベンチマークは runner の Wilson 区間と組み込みボットを再利用し、自前で試合を回す
- **Context**: 8.1〜8.2, 9.1。runner の `ArenaRunner` は `builtin`/`script` の版管理と保存を前提にしており、LLM のモデル名を版として扱えない
- **Alternatives Considered**:
  1. runner の総当たりに LLM ボットを `register_builtin` で登録して回す(版・保存先・評価の前提が合わない)
  2. ベンチマーク自身が本物のエンジンの対戦関数で試合を回し、集計の区間は `arena_runner.metrics.wilson`、相手は `arena_runner.builtin_bots.get_builtin` と各ゲームの `make_preset` を使う(採用)
- **Rationale**: 判断ごとの記録を直接集計でき、モデルを読み込んだまま順に回せる。区間の計算式を重複させない
- **Trade-offs**: runner の公開関数への依存が加わる(ベンチマークのパッケージだけ)

### Decision: ベンチマークは順に1試合ずつ、モデルごとにまとめて回す
- **Context**: 8.1, 8.7。LLM サーバーは1台、内蔵 GPU
- **Selected Approach**: モデルの順に、読み込みの問い合わせ → そのモデルの全試合。並行実行はしない
- **Rationale**: モデルの切り替え(読み込み直し)を最小にし、試合どうしで計算資源を奪い合わない(応答時間の比較を公平にする)

### Decision: live-arena の種類 `ollama`
- **Context**: 7.1〜7.5
- **Selected Approach**: `AGENT_KINDS` に `ollama` を加え、`AgentSpec` に `model` を加える(既定 None)。接続先は既存の `url` を使い、省略時は `http://127.0.0.1:11434`。期限は既存の `timeout_s`(省略時 60 秒)。`make_agent` が試合のゲームとシナリオのカタログで LLM ボットを作る。画面の種類の選択に「ローカルLLM(Ollama)」とモデル名の入力欄を足す
- **Rationale**: 既存の項目の意味を変えずに追加だけで済む。`to_dict`/`parse_match_config` の往復も保てる

## Synthesis

- **Generalization**: にゃんこ型とクラクラ型の違いは「行動の形」「観測の見せ方」「出来事の文」の3点だけ。ボット・接続・集計・ベンチマークはゲームに依存させず、ゲームごとの部分は行動の形(`schemas.py`)と問い合わせ・出来事の表(`prompts.py`・`digest.py`)の表引きに閉じ込める
- **Build vs. Adopt**: HTTP は urllib(標準ライブラリ。brief の制約)。公式の `ollama` Python パッケージは追加の依存になるため採らない。信頼区間は runner の `wilson` を採用。偽サーバーは `http.server`(agent_mock と同じ方式)
- **Simplification**: 再試行・会話の履歴・ストリーミング・並行実行・モデルの自動取得は入れない。ベンチマークのリプレイ保存も入れない(判断ごとの記録と試合ごとの結果で比較に足りる)

## Risks & Mitigations
- 成功時の応答の形を実測していない(モデル未取得)— 偽サーバーは公式文書の形で作り、実サーバーのテスト(モデルがあるときだけ動く)で確かめる。項目が欠けても判断は成功として扱い、計測値を「なし」にする
- `think: false` を受け付けないモデルがある可能性 — 読み込みの問い合わせでエラーを検出し、`think` を送らない設定の案内で止める
- 時間切れの後もサーバー側で生成が続き、次の問い合わせが待たされる可能性 — 判断の記録の応答時間で見えるようにする。ベンチマークは順に1件ずつ送る
- live-arena のリアルタイムモードでは、判断の間隔(既定の速さで約1秒)より LLM の応答が遅く、遅れた応答が捨てられる — 既存の規則(late_wait)のまま。同期モードか遅い速さを使う旨を README に書く
- 試合が長いとベンチマークが何時間もかかる — 試合数と時間の上限、最大tickの差し替えで抑える。計画の試合数を開始前に表示する

## References
- Ollama API 文書(`/api/chat`・`/api/tags`・構造化出力・思考モード)— 要求と応答の項目
- `arena-interface/CONTRACT.md`(版 0.3)— 観測・行動・イベントの形
- `runner/arena_runner/metrics.py` — Wilson 区間
- `.kiro/specs/local-llm-agent/brief.md` — 範囲と制約
