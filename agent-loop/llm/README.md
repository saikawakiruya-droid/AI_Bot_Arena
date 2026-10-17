# ローカル LLM(Ollama)の LLM ボット

- 階層: 孫(`agent-loop/` の子)
- フォルダ: `agent-loop/llm/`
- spec名: `local-llm-agent`(`.kiro/specs/local-llm-agent/`)
- 依存: `arena-interface`(契約)。ベンチマーク(`llm_agent.bench`)だけが本物のエンジン2種(`game-battlecats`・`game-clash`)と `runner` を使う
- テスト置き場: [`tests/local-llm-agent/`](../../tests/local-llm-agent/README.md)
- 追加の部品: なし(Python の標準ライブラリだけ。LLM は別に起動した Ollama のサーバーに HTTP で問い合わせる)

## 役割

このPCで動くローカル LLM(Ollama)が、試合中の判断(観測 → 行動)をするボット `LlmBot` と、モデルを本物のエンジンの試合で比べるベンチマークのコマンド。

- 観測とルールの値(カタログ)から日本語の問い合わせを作り、応答の形を JSON スキーマで指定して Ollama に送り、応答を契約の行動にして返す
- 行動の有効・無効(資金・範囲・クールタイム)は判断しない。エンジンが判定する
- 接続先はこのPC(`http://127.0.0.1` または `http://localhost`)だけ。観測を外部に送らない

## ファイル

| ファイル | 内容 |
|---|---|
| `llm_agent/__init__.py` | 公開名(`LlmBot`・`LlmSettings`・`LlmConfigError`・`LlmDecisionError`・`DecisionRecord`・`OllamaClient`・`OllamaError`・`summarize_decisions`)。runner とエンジンは読み込まない |
| `llm_agent/settings.py` | 判断の設定 `LlmSettings`(既定値と検証) |
| `llm_agent/ollama_client.py` | Ollama への接続(`/api/chat`・`/api/tags`・`/api/version`)と失敗の種類 |
| `llm_agent/schemas.py` | ゲームごとの応答の JSON スキーマと、応答から契約の行動への整形 |
| `llm_agent/prompts.py` / `digest.py` | 問い合わせ(システム文・ユーザー文)の組み立てと、契約のイベントの日本語の要約 |
| `llm_agent/bot.py` / `stats.py` | LLM ボットと判断の記録、記録の集計 |
| `llm_agent/bench/` / `cli.py` | ベンチマークの計画・実行・集計と保存、コマンド |
| `llm_agent/bootstrap.py` | リポジトリのルートを探して契約・エンジン・runner のフォルダを読み込みパスに足す |
| `benchmark.py` | ベンチマークの起動スクリプト |
| `results/` | ベンチマークの既定の保存先(Git の対象外) |

## Ollama の準備(このプロジェクトの方針)

インストーラーは使わず、ポータブル版(zip)を開発用ドライブに展開して使う。モデルも同じドライブに置く。

1. Ollama の Windows 用 zip を公式のリリースから取得し、開発用ドライブのフォルダ(例: `D:\ollama`)に展開する
2. 環境変数を設定してサーバーを起動する(PowerShell の例)

   ```powershell
   $env:OLLAMA_MODELS = "D:\ollama\models"   # モデルの置き場
   $env:OLLAMA_VULKAN = "1"                  # Vulkan で GPU を使う
   $env:OLLAMA_IGPU_ENABLE = "1"             # 内蔵 GPU を使う
   $env:OLLAMA_HOST = "127.0.0.1:11434"      # このPCだけで待ち受ける(既定と同じ)
   D:\ollama\ollama.exe serve
   ```

3. 別の端末でモデルを取得する(同じ `OLLAMA_MODELS` を設定しておく)

   ```powershell
   D:\ollama\ollama.exe pull qwen3.5:4b
   D:\ollama\ollama.exe pull qwen3.5:9b    # 任意
   D:\ollama\ollama.exe pull gemma4:e4b    # 任意
   ```

4. 確認: `http://127.0.0.1:11434/api/tags` にモデルの一覧が出る

サーバーが無い・モデルが無いときは、ボット・ベンチマーク・live-arena のいずれも日本語で理由(`ollama serve` で起動、`ollama pull <モデル>` で取得)を示す。

## 使い方

### ボット(Python から)

```python
from llm_agent import LlmBot, LlmSettings

settings = LlmSettings(model="qwen3.5:4b")            # 既定の接続先は http://127.0.0.1:11434
bot = LlmBot("battlecats", catalog, settings)          # catalog はエンジンの catalog(scenario)
action = bot.decide(observation)                       # 契約の行動(辞書)
print(bot.stats().to_dict())                           # 判断の記録の集計
```

- 読み込みパスに `agent-loop/llm` と `arena-interface` を足す(`from llm_agent import bootstrap; bootstrap.add_paths()` で契約・エンジン・runner のフォルダを足せる)
- 試合ごとに新しいボットを作る。runner の実行時登録には `LlmBot.factory(game, catalog, settings)` を使う
- エンジンのフック(`on_events`・`on_action_result`)があれば、直近の出来事と前回の行動の結果を問い合わせに入れる
- 失敗(時間切れ・通信不能・サーバーのエラー・不正な応答)は判断の記録に残し、既定では待機を返して試合を止めない。`on_failure="raise"` なら記録してから `LlmDecisionError`(日本語の理由)を出す

### live-arena

1. Ollama を起動し、モデルを取得しておく
2. `python live-arena/live.py` を起動し、http://127.0.0.1:8780/ を開く
3. 陣営のエージェントの種類で「ローカルLLM(Ollama)」を選び、モデル名(例: `qwen3.5:4b`)を入れて試合を始める

設定の JSON では `{"kind": "ollama", "model": "qwen3.5:4b", "url": "http://127.0.0.1:11434", "timeout_s": 60}`(`url`・`timeout_s` は省略可。期限の既定 60 秒、上限 600 秒)。判断の失敗は live-arena の既存の規則どおり、日本語の理由つきのエラーの待機(`error_wait`)になる。

- **リアルタイムモードでは、応答が判断の間隔より遅いと捨てられる**(遅延の待機 `late_wait`)。ローカル LLM の応答は1回あたり数秒かかることが多いため、**同期モード**か、遅い速さで使うことを勧める
- 最初の判断ではモデルの読み込みが入るため遅い。期限を超えたらエラーの待機になる(次の判断から速くなる)

### ベンチマーク

```bash
# リポジトリのルートで
python agent-loop/llm/benchmark.py --models qwen3.5:4b
python agent-loop/llm/benchmark.py --models qwen3.5:4b,qwen3.5:9b,gemma4:e4b --scenarios short --seeds 1,2,3
python agent-loop/llm/benchmark.py --models qwen3.5:4b --game clash --think on --timeout 120
python agent-loop/llm/benchmark.py --help
```

- 試合数 = モデル × シナリオ × シード × 相手 × 席(0 と 1 の両方)。既定はゲーム `battlecats`、シナリオ `basic`、シード `1,2`、相手は battlecats が `preset:counter`・clash が `preset:balanced`(`builtin:<名前>` で runner の組み込みボットも選べる)
- 上限: 試合数 `--max-matches`(既定 50。超える計画は始めない)、時間 `--max-minutes`(既定 120 分。超えたら残りを始めず「打ち切り」として保存)
- 判断の設定: `--think on|off|default`、`--temperature`、`--max-tokens`、`--timeout`、`--recent-events`、`--num-ctx`、`--with-reason`、接続先 `--ollama-url`(このPCのみ)
- 始める前にサーバーとモデルを確かめ、モデルが変わるたびに1回だけ読み込みの問い合わせ(期限 300 秒、集計に含めない)をする
- 各試合の後に進み具合を1行出す

**出力**(既定 `agent-loop/llm/results/`、`--out` で変更。同名があれば `-2`, `-3` ... を付けて上書きしない):

| ファイル | 内容 |
|---|---|
| `bench_<日時>.json` | 設定・モデルごとの集計(勝敗・勝率と95%信頼区間・得点率・応答時間・失敗率・待機率・無効率・生成速度)・試合ごとの結果 |
| `bench_<日時>.md` | 同じ集計の表(人が読む用) |
| `bench_<日時>_decisions.jsonl` | 判断1回ごとの記録(1行1件) |

**終了コード**:

| コード | 意味 |
|---|---|
| 0 | 完了、または時間の上限での打ち切り(保存済み) |
| 2 | 指定の誤り(日本語のエラー。保存なし) |
| 3 | サーバーやモデルが使えない。事前の確認の失敗は保存なし。途中のモデルの読み込みの失敗は、そのモデルを飛ばして残りを続け、「一部のみ」として保存してから 3 |
| 4 | 結果を保存できない(`--out` の保存先に書けないなど。日本語のエラーを出す) |
| 130 | 中断(Ctrl+C。始まっていた分は保存してから) |

## 問い合わせと応答の動作

- **システム文**(試合中固定): ゲームの説明、ルールの値(カタログの JSON。陣営ごとの値は自陣の分だけ)、応答の形の説明
- **ユーザー文**(判断ごと): tick・資金・収入・基地HP・ユニット(と建物)の観測、直近の出来事の日本語の要約(既定 8 件)、前回の行動とその結果、操作者の指示メモ
- 実行できる行動の絞り込み・有利不利の計算・戦略の助言は加えない。判断ごとに独立した問い合わせで、以前の応答文は次に含めない
- **応答の形**: `/api/chat` の `format` に JSON スキーマ(全項目必須・余分な項目なし。`action` と各引数は契約の語彙の列挙)を渡す。`--with-reason` / `with_reason=True` なら先頭に短い理由の欄(80文字まで記録)を加える。形に合わない応答は `malformed` として待機
- **思考モード**: `think=False`(既定)は `think: false` を送る、`True` は `think: true`、`None` は指定を送らない(モデルの既定)。思考の文字数は記録する
- **期限**: 判断1回 `timeout_s`(既定 60 秒)。超えたら `timeout` として待機(live-arena ではエラーの待機)

### 既定値(`LlmSettings`)

| 項目 | 既定 | 範囲 |
|---|---|---|
| `think` | `False` | `True` / `False` / `None` |
| `temperature` | 0.2 | 0.0〜2.0 |
| `max_tokens` | 思考なし 256・思考あり 2048 | 1〜8192 |
| `timeout_s` | 60 | 0 より大きく 600 以下 |
| `load_timeout_s` | 300 | 0 より大きく 1800 以下 |
| `recent_events` | 8 | 0〜50 |
| `num_ctx` | 8192 | 512〜131072 |
| `keep_alive` | `"10m"` | — |
| `base_url` | `http://127.0.0.1:11434` | このPCの http のみ |

不正な値は項目名と範囲を含む日本語の `LlmConfigError` になる。

## 制限

- 応答の速さは PC とモデルの大きさに強く依存する。内蔵 GPU では 4B 級で1判断あたり数秒かかることがある
- 行動の良し悪しはモデル次第で、無効な行動(資金不足など)も多く出る。エンジンが無効にして試合は続く
- 1体のボットは1つのスレッドから順に呼ばれる前提(エンジン・live-arena はこれを満たす)
- 対応するゲームは battlecats と clash だけ

## テスト

```bash
python -m unittest discover -s tests/local-llm-agent -p "test_*.py"
```

通常のテストは偽の Ollama サーバーだけを使う。実サーバーのテスト(`test_live_ollama.py`)は、サーバーやモデルが無ければ理由を示して自動で飛ばす。詳しくは [`tests/local-llm-agent/README.md`](../../tests/local-llm-agent/README.md)。
