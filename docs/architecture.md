# アーキテクチャ(親子孫の階層)

```
AI_Bot_Arena/                      ← ルート(親)
├── arena-interface/               ← 子: 共通インターフェース(全ノードの契約)
├── game-battlecats/               ← 子: にゃんこ型エンジン
│   └── mock/                      ←   孫: ダミーエンジン
├── game-clash/                    ← 子: クラクラ型(タワーストラテジー)エンジン
│   └── mock/                      ←   孫: ダミーエンジン
├── agent-loop/                    ← 子: AI接続・自動改善ループ(spec: ai-agent-improvement-loop)
│   └── mock/                      ←   孫: ダミーエージェント
├── minecraft-world/               ← 子: Minecraft連携
│   └── mock/                      ←   孫: Minecraftなしの表示モック
├── runner/                        ← 子: 対戦実行基盤(sandbox・tournament・evaluator)
├── integration/                   ← 子: 結合・評価
├── tests/                         ← テスト(ノードごとに独立)
├── docs/                          ← 会話ログ・意思決定記録
└── .kiro/                         ← spec・roadmap
```

## 依存関係と着手順
| Wave | ノード | 依存 |
|---|---|---|
| 1 | arena-interface | なし |
| 2 | game-battlecats-mock, game-clash-mock, agent-loop-mock, minecraft-mock | arena-interface |
| 3 | runner, game-battlecats, minecraft-world | arena-interface と、必要なモック |
| 4 | ai-agent-improvement-loop, game-clash | ai-agent-improvement-loop は runner(サンドボックス)、game-clash は game-battlecats(戦闘エンジンを再利用) |
| 5 | integration | すべての本実装 |

## 原則
- ノード間の境界は `arena-interface` の形式だけ。内部実装に依存しない
- モックは、本物と同じインターフェースを返す最小の代替物。結合時に本物へ差し替える
- 戦闘計算・状態管理・検証はPython側のみ。Minecraft側は表示専用(二重計算しない)
- テストはノードごとに `tests/` で独立させる
- 各フォルダに `README.md` を置く
- 本ファイルは目標構成であり、実装済みという意味ではない。現状は骨組み(README・spec・roadmap)のみ
