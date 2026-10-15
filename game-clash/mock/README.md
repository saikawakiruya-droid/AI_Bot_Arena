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

## 段階実行の試合(`Match`)
- `Match(scenario, provenance=False)`: 判断1回・1tickずつ進められる試合。試合ループの規則はここだけに置き、`run_match` はこれを回すだけ(結果は従来と同じ)
- 回し方: `finished()` が偽の間、`at_decision_point()` なら `observe(0)`, `observe(1)` → 陣営ごとに `open_decision(p)` →(decide。例外なら `record_bot_error(p, e)`)→ `apply(p, action)`。続いて `advance()`。最後に `finish()`(冪等)
- `stop(player)`: 打ち切り。`player` が陣営なら `match_end.stopped_by`、`None`(外部からの打ち切り)なら `match_end.aborted=True`
- 由来(`provenance=True`、既定はオフ): 各イベントに `cause = {"action_seq": int | None, "unit_id"?: int, "building_id"?: int}` を付ける。`action_seq` は `actions` の添字、`None` は行動に由来しない(試合終了など)
  - 判断中のイベント(build, upgrade, train, deploy, invalid_action, bot_error)はその判断の行動の添字。建設・強化は `building_id`、出撃は `unit_id` を付ける
  - ユニットの `hit` / `destroyed` は攻撃したユニット、塔の `hit` は塔(建てた行動)、`death` は倒れたユニット自身(出撃した行動)に結ぶ。初期のタウンホールは由来なし
  - `cause` を除いた出力は由来オフと同じ(状態・乱数の消費は変えない)
