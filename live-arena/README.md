# live-arena

開発者が自分のPC上で、にゃんこ型・クラクラ型の試合を1tickずつ進めながらブラウザで観戦し、ログを「行動 → その行動によって起きたイベント」のつながりで追い、陣営ごとにエージェントの判断へ介入するための観戦・操作環境。

- 仕様: `.kiro/specs/live-arena/`(requirements.md / design.md / tasks.md)
- 試合の結果(勝敗・状態・行動の有効/無効)はエンジンだけが決める。Live Arena は進め方(速さ・待ち方・誰が判断するか)と、見せ方・記録だけを担う。

## ローカル専用・認証なし

- **認証はありません。** 127.0.0.1(このPC)でだけ待ち受け、それ以外のアドレスからの接続は受け付けない。
- ネットワーク越しに公開しないこと。外部エージェントの URL も 127.0.0.1 / localhost だけを指定できる。

## 依存

- Python 3.10+ の標準ライブラリのみ
- `arena-interface`(契約の検証・リプレイ・HTTP エージェント)
- `game-battlecats/mock`、`game-clash/mock`(エンジン)
- `game-battlecats`(にゃんこ型の本物のエンジン `battlecats_engine` と既定のボット `battlecats_bots`。エンジンの選択で使う)
- `game-clash`(クラクラ型の本物のエンジン `clash_engine` と既定のボット `clash_bots`。エンジンの選択で使う)
- `agent-loop/mock`(ダミー方針・ダミーエージェント)
- `agent-loop/llm`(ローカル LLM(Ollama)の LLM ボット `llm_agent`。エージェントの種類 `ollama` を選んだときだけ読み込む。接続先は 127.0.0.1 / localhost だけ)
- `play-console` の公開部品(ゲーム定義、日本語のメッセージ、操作一覧と入力の解釈、文字の盤面)。play-console のコードは変更しない
- 依存の向き: 契約 → エンジン → play-console → live-arena(逆向きの import はしない)

`live_arena` パッケージを import すると、`live_arena/bootstrap.py` がリポジトリのルートを探し、上のフォルダを `sys.path` に足す。

## 起動方法

リポジトリのルートで:

```
python live-arena/live.py [--port 8780] [--out <保存先>]
```

または `live-arena/` で `python -m live_arena`。起動後に表示されるアドレス(`http://127.0.0.1:<port>/`)をブラウザで開く。止めるには Ctrl+C。

- `--port`: 待ち受けポート(既定 8780、`0` で空きポート)。使用中なら日本語の理由を表示して終了コード 2 で終わる。
- `--out`: 試合ログ・リプレイの保存先。
- 待ち受けは 127.0.0.1 だけ。認証はないので、ネットワーク越しに公開しないこと。

試合ログとリプレイの既定の保存先は `live-arena/runs/`(git 管理外)。

保存されるもの(1試合ごとに `<日時>_<ゲーム>_<シナリオ>_s<シード>/`):

- `match_log.jsonl`: 1行目が見出し(`type: header`、設定を含む)、続いてログの全記録(`type: entry`、判断・イベント・介入・エージェント・system)、最終行が締め(`type: footer`、サマリー・打ち切りか・判断の数と人間が関与した判断の数)。判断の記録は `data.decided_by` と `data.human_involved` で誰が決めたかが分かり、イベントの記録は `decision_id` に由来する判断の ID(行動に由来しなければ `null`)を持つ。ローカルの絶対パスは書かない。
- `replay.jsonl`: 契約(arena-interface)のリプレイ。イベントは由来(`cause`)を含む。

## エンジンの選択

にゃんこ型・クラクラ型とも、モック(`mock`、既定)と本物のエンジン(`real`。にゃんこ型は `battlecats_engine`、クラクラ型は `clash_engine`)を選べる。

- 選べるエンジンとエンジンごとのゲーム定義(シナリオ・方針・既定の相手)は play-console のもの(`play_console.games` の `ENGINES`・`get_game(name, engine)`)をそのまま使う。live-arena はエンジンごとの `Match` を組にするだけ
- 試合の設定(`POST /api/match` の config)の `engine` で指定する。省略(または `null`)はモックで、これまでの設定・結果は変わらない。
- にゃんこ型の本物のエンジンの方針は、モックと同じ名前(`threshold`・`random`・`spawn`・`wait`)に既定のボット(`rush`・`tank`・`eco`・`counter`・`rule_sample`)を足したもの。既定の相手は `counter`。
- クラクラ型の本物のエンジンの方針は、モックと同じ名前(`script`・`random`・`wait`)に既定のボット(`rush`・`turtle`・`eco`・`balanced`・`rule_sample`)を足したもの。既定の相手は `balanced`。
- 既定のボットはモックでは選べない。無いエンジン名は、試合を始めずに日本語の理由と選べる値を返す(400)。
- `GET /api/options` のゲームごとの項目に `engines`(選べるエンジンの並び)・`default_engine`・`policies_by_engine`(エンジン → 方針の並び)・`default_policy_by_engine` が付く。`policies`・`default_policy` はモックのもの。
- 開始画面は、選んだゲームにエンジンが2つ以上あるときだけ「エンジン」の選択を表示し、エンジンに応じて方針の選択肢を切り替える。画面用の状態(`/api/state`)の `engine` と、試合の見出し(「にゃんこ型(本物のエンジン)」)でエンジンが分かる。保存される試合ログの見出しの設定にも `engine` が入る。
- 本物のエンジンのユニット同士の攻撃(`hit`)は攻撃者と対象の ID を持ち、ダメージページの「攻撃したユニット」「対象」に種類と ID が出る。
- クラクラ型の本物のエンジンの `hit` は `attacker`・`target` が種類(`unit` / `building`)。ダメージページは攻撃者(ユニットか防衛塔)と対象(ユニットか建物。兵舎を含む)の名前と ID を出す。最初からある建物(タウンホール)の名前は画面用の状態の観測から覚える。
- クラクラ型の本物のエンジンでは、盤面に地形 `#` と兵舎 `B`/`b` が描かれ、凡例にも載る(凡例の兵舎・地形はカタログにあるときだけ。モックの凡例は変わらない)。

## 構成

| ファイル | 役割 |
|---|---|
| `live.py` | 起動スクリプト |
| `live_arena/__init__.py` | パッケージの入口(`main` を公開) |
| `live_arena/__main__.py` | `python -m live_arena` の入口 |
| `live_arena/bootstrap.py` | リポジトリのルートを探して play-console と各ノードを読み込めるようにする |
| `live_arena/cli.py` | 引数の解釈(`--port`・`--out`)、サーバーの起動と日本語の起動表示(アドレス、認証なし・このPCの中だけ)、ポート使用中は終了コード 2 |
| `live_arena/config.py` | 試合設定の型(MatchConfig など)・速度表・JSON からの検証(日本語のエラー) |
| `live_arena/clock.py` | 時刻と待機の差し替え口(RealClock / テスト用 FakeClock) |
| `live_arena/games.py` | ゲームごとの部品の束(play-console のゲーム定義 + エンジンの `Match`)。エンジン(`mock` / `real`)ごとの登録表と選択肢の一覧 |
| `live_arena/texts.py` | 観戦者視点(先手/後手)の日本語の文言・盤面・状態の行 |
| `live_arena/causality.py` | イベントの由来(行動番号)→ 判断の ID の結び付け |
| `live_arena/logbook.py` | ログ帳(連番・履歴・購読者) |
| `live_arena/agents.py` | エージェントの非同期呼び出し(陣営ごとのスレッド)と設定からの組み立て |
| `live_arena/decisions.py` | 判断の確定手続き(同期・リアルタイム、エージェント・人間・承認、予約、指示メモ) |
| `live_arena/session.py` | 1試合の判断・適用・記録・介入の束ね(ArenaSession)。判断の記録と由来つきのイベントを発生と同時にログへ書く |
| `live_arena/store.py` | 試合ログ(`match_log.jsonl`: 見出し・全記録・締め)とリプレイ(`replay.jsonl`、契約の検証つき)の保存 |
| `live_arena/runner.py` | 試合スレッド(MatchRunner): 受信箱で命令とエージェントの応答を受け、速さ(0.5x/1x/2x/4x/最速、1x=5tick/秒)・一時停止・コマ送り・次の判断点までに合わせて試合を進める。承認の提案で自動一時停止し選択で元の再生状態へ戻す、試合の終わりに一度だけ保存して保存先(または失敗の理由)を画面とログに出す、予期しない例外は内部エラーとして打ち切る |
| `live_arena/broker.py` | リアルタイム配信の中継(SSE の接続ごとの送信・再送・状態フレームのまとめ) |
| `live_arena/server.py` | Web サーバー(LiveServer): 127.0.0.1 だけで待ち受け、画面(`/` と `/damage`)・選択肢・状態・操作一覧(play-console と同じ)・配信(SSE)を返す。Host ヘッダが違えば 403、JSON でない・64KB を超える POST は 400、CORS ヘッダは返さない。操作の窓口(試合の開始・進行操作・速度・判断モード・操作者・予約と取り消し・承認・指示メモ)は試合スレッドへの命令に変換し、コマンド行は play-console と同じ規則で解釈する(入力の誤りは 400、状態の競合は 409、理由は日本語) |
| `live_arena/static/index.html` | 1ページの観戦・操作画面(CSS/JS 内包、外部の資源なし)。盤面・状態・進行操作・陣営ごとの操作者/エージェントの種類(方針(内蔵)・外部のエージェント(URL)・ローカルLLM(Ollama)とモデル名)/予約/指示メモ・承認パネル・ログ(時系列 ⇔ 行動ごと、陣営・種類の絞り込み)。ダメージ(攻撃のヒット `hit`・`base_hit`)は1行ずつ出さず、行動ごとの表示で判断ごとに「攻撃 n回・合計 x ダメージ(最新 tick t)」の集計とし、LIVE STORY の見出しの「ダメージ n件」から専用ページへ移れる |
| `live_arena/static/damage.html` | ダメージの専用ページ(`/damage`)。同じ配信(`/api/stream`)からダメージだけを表で表示し(tick・攻撃側・攻撃したユニット・対象・ダメージ・残りHP・由来の判断)、陣営・由来の判断で絞り込める(`?decision=<判断の ID>` で初期の絞り込み)。陣営ごと・判断ごとの合計を上に出す |

## 判断の確定(`decisions.py`)

- 判断の ID は `t{実行する tick}p{陣営}`。エージェントへの依頼の ID(`request_id`)は、観測を作った判断点の判断の ID。
- 同期モードでは、依頼の ID と判断の ID は同じ。
- リアルタイムモードでは、判断点 D_k で送った依頼(ID `t{D_k}p{陣営}`)への応答を次の判断点 D_{k+1} で実行する。そのため、エージェントのログ(`kind: agent`)の `decision_id`・`data.request_id`、応答が届いた時点で出る承認待ち(自動一時停止の要求・画面の承認待ち)の ID は `t{D_k}p{陣営}` で、実際に実行される判断の ID は `t{D_{k+1}}p{陣営}` になる。判断の記録の `obs_tick` が D_k、`exec_tick` が D_{k+1}。
- エージェントのログの `data.type`: `request`(依頼)、`reply`(応答)、`error`(例外)、`late_reply`(期限後に届き破棄した応答)、`discarded_proposal`(人間が判断点の前に決めた提案を、予約の優先や操作者の変更で使わずに破棄)。
- 判断モードを変えたときは、送信中の依頼は次の判断点で期限切れになり、その応答は `late_reply` として破棄する。
- リアルタイムモードで速さが「最速」のときは、各判断点を開く前に、前の判断点で送った依頼の応答を壁時計で最大 0.2 秒(`runner.MAX_SPEED_REPLY_WAIT_S`)だけ待つ。応答が届けばすぐ進む。待たないと試合がエージェントの処理より先に進み、応答がすべて遅延の待機(`late_wait`)になるため。0.2 秒以内に応答しないエージェントは、最速でも遅延の待機になる。

## テスト

テスト置き場は `tests/live-arena/`(説明は `tests/live-arena/README.md`)。リポジトリのルートで:

```
python -m unittest discover -s tests/live-arena -p "test_*.py"
```
