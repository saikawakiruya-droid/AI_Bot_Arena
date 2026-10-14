# クラクラ型(タワーストラテジー)エンジン

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `game-clash/`
- spec名: `game-clash`(`.kiro/specs/game-clash/`)
- 子(孫): `game-clash/mock/`
- 依存: `arena-interface`, `game-battlecats`, `game-clash-mock`
- 着手順(Wave): 4
- テスト置き場: `tests/game-clash/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
2次元マップ、建築、資源、防衛タワー、経路探索、拠点攻撃(Phase 5)。にゃんこ型の戦闘エンジンを再利用するため game-battlecats に依存する

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
