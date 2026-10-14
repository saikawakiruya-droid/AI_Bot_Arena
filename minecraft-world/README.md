# Minecraft連携

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `minecraft-world/`
- spec名: `minecraft-world`(`.kiro/specs/minecraft-world/`)
- 子(孫): `minecraft-world/mock/`
- 依存: `arena-interface`, `minecraft-mock`
- 着手順(Wave): 3
- テスト置き場: `tests/minecraft-world/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
ワールド、データパック、Fabric Mod によるPython側状態の表示(Phase 6)。戦闘計算はPython側のみで二重計算しない

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
