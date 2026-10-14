# Minecraftなしの表示モック

- 階層: 孫(ルート `AI_Bot_Arena` の配下)
- フォルダ: `minecraft-world/mock/`
- spec名: `minecraft-mock`(`.kiro/specs/minecraft-mock/`)
- 親: `minecraft-world/`
- 依存: `arena-interface`
- 着手順(Wave): 2
- テスト置き場: `tests/minecraft-world_mock/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
Minecraft未導入のため、リプレイ/イベントログを再生するビューア(Pygame等)で表示側のプロトコルを検証する

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
