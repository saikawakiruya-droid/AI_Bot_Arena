# Brief: local-llm-agent

(階層: 子 agent-loop の一部 / フォルダ: `agent-loop/llm/`。管理エージェントが作成した brief)

## Problem
ユーザーは、実 LLM の接続を、まずローカル LLM でどこまでできるか試したい(2026-10-16 承認)。現在の外部エージェントはモック(LLM を呼ばない)だけで、LLM に試合中の判断をさせる仕組みと、モデルを比べる手段がない。

## 環境(確認済み)
- PC: Ryzen 7 PRO 6850U、内蔵 GPU Radeon 680M(Vulkan、共有メモリ約17GB)、RAM 約29GB。専用 GPU なし
- ランタイム: Ollama v0.35.1 を D: に展開して利用(`OLLAMA_MODELS=D:\ollama\models`、`OLLAMA_VULKAN=1`、`OLLAMA_IGPU_ENABLE=1`、`127.0.0.1:11434`)。API は `/api/chat`(JSON スキーマを `format` に渡す構造化出力)、OpenAI 互換の `/v1` もある
- 候補モデル: `qwen3.5:4b`、`qwen3.5:9b`、`gemma4:e4b`

## Approach / Scope
1. **LLM ボット(試合中の判断):** 観測(契約の形)とカタログ(ルールの値)から日本語のプロンプトを作り、Ollama に問い合わせ、契約の行動 JSON を受け取る。`decide(obs)` を持つボットとして、エンジン・play-console・live-arena・runner にそのまま差し込める
   - 構造化出力: ゲームごとの行動の JSON スキーマ(`battlecats` / `clash`)を `format` に渡す。返ってきた行動は `validate_action` で確認し、不正・タイムアウト・通信エラーは待機にして理由を記録する
   - 思考モード(thinking)の有無、温度、最大トークン、タイムアウト、直近の出来事の要約の長さを設定できる
   - 応答時間・トークン数・不正な応答の数を記録する
   - live-arena から選べる外部エージェントの種類として `ollama`(モデル名を指定)を加える。localhost のみ
2. **ベンチマーク:** 指定したモデルの一覧で、同じ条件(ゲーム・シナリオ・シード・両陣営・相手の組み込みボット)の試合を回し、応答時間(平均・中央値・最大)、行動の不正率・待機率、勝率(信頼区間)、1試合の所要時間を表にして JSON と Markdown で保存する。試合数・時間の上限を設ける
3. まずはにゃんこ型(本物のエンジン)で評価し、クラクラ型にも同じ仕組みで使えるようにする

## Boundary Constraints
- 標準ライブラリのみ(urllib で HTTP)。Ollama が起動していないときは、日本語のエラーで止まり、テストは自動で飛ばす。通常のテストは偽の Ollama サーバー(テスト内の http.server)で行う
- エンジンのルールを LLM 側で計算しない(判断材料として観測とカタログを渡すだけ)。行動の有効・無効はエンジンが判定する
- 試合後のログ分析・ボットの自動修正は次の段階(ai-agent-improvement-loop)。今回は試合中の判断とモデル比較まで
- テストは `tests/local-llm-agent/`

## Dependencies
- arena-interface、game-battlecats(本物のエンジン)、game-clash(本物のエンジン)、agent-loop-mock、play-console、live-arena、runner
