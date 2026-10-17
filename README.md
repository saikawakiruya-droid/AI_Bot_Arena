# AI Bot Arena

AIエージェントが戦略ゲーム用のボットを作成・操作・改善し、ボット同士を対戦させる実験プラットフォーム。最終ターゲットは Minecraft Java Edition。まず Minecraft に依存しない Python 対戦エンジンを作る。

## 構成(親子孫)
階層図・依存関係・原則は [docs/architecture.md](docs/architecture.md)。

| ノード | 階層 | 役割 |
|---|---|---|
| [arena-interface](arena-interface/README.md) | 子 | 共通インターフェース(契約) |
| [game-battlecats](game-battlecats/README.md) / [mock](game-battlecats/mock/README.md) | 子/孫 | にゃんこ型エンジン(本物のエンジン・既定のボット・ルール文の変換。play-console・live-arena でモックと切り替え) |
| [game-clash](game-clash/README.md) / [mock](game-clash/mock/README.md) | 子/孫 | クラクラ型(タワーストラテジー。本物のエンジン・既定のボット・ルール文の変換。play-console・live-arena でモックと切り替え、runner の組み込みボット `classic_*`) |
| [agent-loop](agent-loop/README.md) / [mock](agent-loop/mock/README.md) / [llm](agent-loop/llm/README.md) | 子/孫 | AI接続・自動改善ループ(`llm/` はローカル LLM(Ollama)の LLM ボットとベンチマーク `python agent-loop/llm/benchmark.py --models qwen3.5:4b`。live-arena の種類「ローカルLLM(Ollama)」でも使う) |
| [minecraft-world](minecraft-world/README.md) / [mock](minecraft-world/mock/README.md) | 子/孫 | Minecraft連携 |
| [runner](runner/README.md) | 子 | 対戦実行基盤(サンドボックス・トーナメント・評価) |
| [play-console](play-console/README.md) | 子 | 人間が各ゲームを遊ぶコンソール(疑似プレイ・操作ガイド) |
| [live-arena](live-arena/README.md) | 子 | ローカルサーバーでのリアルタイム観戦・介入(`python live-arena/live.py` → http://127.0.0.1:8780/) |
| [integration](integration/README.md) | 子 | 結合・評価 |

## 参考資料
- [ハッカソン gamebot_hakkason_arvines(AI bot対戦の参加記録)](docs/references/gamebot_hakkason_arvines.md)

## 開発管理
- spec と roadmap: `.kiro/`(`.kiro/steering/roadmap.md`)
- 会話ログ: `docs/conversation_log/`、意思決定: `docs/decisions.md`
- テスト: `tests/`

## 状態
骨組みのみ。v0.1 プロトタイプのZIPは未配置。
