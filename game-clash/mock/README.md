# クラクラ型(タワーストラテジー)エンジンのモック

- 階層: 孫(ルート `AI_Bot_Arena` の配下)
- フォルダ: `game-clash/mock/`
- spec名: `game-clash-mock`(`.kiro/specs/game-clash-mock/`)
- 親: `game-clash/`
- 依存: `arena-interface`
- 着手順(Wave): 2
- テスト置き場: `tests/game-clash_mock/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
2次元グリッド・建築・防衛タワーを固定シナリオで返すダミーエンジン。インターフェースの2次元拡張(座標・建物)を早期に検証する

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
