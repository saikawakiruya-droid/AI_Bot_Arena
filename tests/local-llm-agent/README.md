# local-llm-agent のテスト

対象: `agent-loop/llm/`(ローカル LLM(Ollama)の LLM ボット・ベンチマーク)と、live-arena の種類「ローカル LLM」の追加分。
spec: `.kiro/specs/local-llm-agent/`。

プロジェクトから独立したテストで、`agent-loop/llm/` のコードを書き換えずに実行できる。

## 実行方法(リポジトリのルートで)

```bash
python -m unittest discover -s tests/local-llm-agent -p "test_*.py"
# 1ファイルだけ
python -m unittest discover -s tests/local-llm-agent -p "test_bootstrap.py"
```

追加の部品は不要(Python の標準ライブラリだけ)。

## LLM サーバーとの関係

- 通常のテストは、テストの中でスレッドとして起動する**偽の Ollama サーバー**(`fake_ollama.py`)だけを使う。実際の LLM サーバー・モデル・ネットワークには依存しない
- 実サーバーを使うテストは `test_live_ollama.py` だけ。`127.0.0.1:11434` の Ollama に接続できない、または対象のモデルが無いときは、理由を示して自動で飛ばされる
  - 対象のモデルは環境変数 `LLM_AGENT_TEST_MODEL` で指定する。無ければ候補のモデル(`qwen3.5:4b`・`qwen3.5:9b`・`gemma4:e4b` の順)のうちサーバーにある最初のものを使う
  - 接続先は環境変数 `LLM_AGENT_TEST_BASE_URL` で変えられる(このPCの `http://127.0.0.1` か `http://localhost` のみ)
  - 確かめる内容: にゃんこ型の観測1件で契約に適合する行動と計測値(生成トークン数・時間)が返る、`short` シナリオ(20 tick)の1試合が最後まで進む
  - 所要時間の上限: 最初の判断はモデルの読み込みを含めて 300 秒、試合中の判断は1回 60 秒(超えたら試合では待機になる)
  - 飛ばされた理由は `-v` をつけて実行すると表示される

```bash
# 実サーバーのテストだけ(モデルを指定する例)
LLM_AGENT_TEST_MODEL=qwen3.5:4b python -m unittest discover -s tests/local-llm-agent -p "test_live_ollama.py" -v
```

## ファイル

| ファイル | 対象 |
|---|---|
| `helpers.py` | 共通部品。読み込みパスの設定(LLM エージェント・契約・本物のエンジン2種・runner・live-arena)、小さなにゃんこ型・クラクラ型の観測とカタログ |
| `fake_ollama.py` | 偽の Ollama サーバー(台本どおりの応答・思考・計測値・遅延・状態コード・切断・巨大な本文、要求の本文の記録、モデル一覧と版) |
| `test_bootstrap.py` | 読み込みの仕組み(ルートを探してフォルダを1回だけ足す)、パッケージの読み込みで runner とエンジンが読み込まれない、保存先が Git の対象外、共通部品 |
| `test_fake_ollama.py` | 偽の Ollama サーバー自体 |
| `test_settings.py` | 判断の設定の既定値と検証 |
| `test_ollama_client.py` | Ollama への接続(要求の本文・計測値・失敗の種類・loopback のみ) |
| `test_schemas.py` | ゲームごとの応答の形と、応答から契約の行動への整形 |
| `test_digest.py` | 契約のイベントの日本語の要約 |
| `test_prompts.py` | 問い合わせ(システム文・ユーザー文)の組み立て |
| `test_bot.py` | LLM ボットの判断と判断の記録 |
| `test_bot_hooks.py` | ボットのフック・例外で知らせる動作・runner 向けの作り方 |
| `test_stats.py` | 判断の記録の集計 |
| `test_engines.py` | 本物のエンジン2種と runner の実行時登録での試合 |
| `test_bench_plan.py` / `test_bench_run.py` / `test_bench_report.py` / `test_cli.py` | ベンチマークの計画・実行・集計と保存・コマンド |
| `test_live_arena.py` / `test_live_arena_page.py` | live-arena の種類「ローカル LLM」(設定・組み立て・試合・画面) |
| `test_live_ollama.py` | 実サーバー(無ければ自動で飛ばす) |

