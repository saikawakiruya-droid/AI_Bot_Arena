# にゃんこ型エンジンのモック

- 階層: 孫(ルート `AI_Bot_Arena` の配下)
- フォルダ: `game-battlecats/mock/`
- spec名: `game-battlecats-mock`(`.kiro/specs/game-battlecats-mock/`)
- 親: `game-battlecats/`
- 依存: `arena-interface`
- 着手順(Wave): 2
- テスト置き場: `tests/game-battlecats_mock/`(プロジェクトから独立。READMEを置く)
- 状態: 未着手(骨組みのみ)

## 役割
arena-interface に従う最小のダミーエンジン(固定シナリオ・簡易ルール)。agent-loop と minecraft の開発・テスト用。本物の戦闘計算は持たない

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う。他ノードの内部実装に依存しない
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す

## 段階実行の試合オブジェクト `Match`
`battlecats_mock.Match(scenario, provenance=False)` は、判断1回・1tickずつ進められる試合。試合ループの規則(判断点の判定・観測・bot_error の記録・行動の適用・進行・終了処理)は `Match` だけが持ち、`run_match` はフック(`on_events` / `on_action_result` / `stop_requested`)とカーソルの管理だけを行う。結果は従来の `run_match` と同一。

- `finished()` / `at_decision_point()`(判断点はシナリオの `interval` だけで決まる)/ `observe(player)`
- `open_decision(player)` → (例外なら `record_bot_error(player, error)`)→ `apply(player, action)`。`apply` は行動結果 `{tick, player, action, valid, reason, money_before, money_after, events, action_seq}` を返す(`action_seq` は `actions` の添字)
- `advance()`: 1tick 進め、この tick のイベントを返す
- `stop(player)`: 打ち切り。`player` が陣営なら投了(`match_end.stopped_by`)、`None` なら外部からの打ち切り(`match_end.aborted = True`)
- `finish()`: 冪等。`MatchResult` を返す

## イベントの由来 `cause`(既定はオフ)
`Match(scenario, provenance=True)` のとき、すべてのイベントに契約の省略可能項目 `cause = {"action_seq": int | None, "unit_id"?: int}` を付ける。`action_seq` は同じ試合の `actions` の添字、`None` は「行動に由来しない」。ゲーム状態・乱数の消費は変えず、`cause` を除いた出力は由来オフと同一。

- 判断中のイベント(`spawn`・`upgrade_income`・`invalid_action`・`bot_error`): その判断で追加される行動の添字。`spawn` は生まれたユニットの `unit_id` も持つ
- `base_hit`: 攻撃したユニットを召喚した行動の添字と、そのユニットの `unit_id`(ユニットは内部に生成元 `origin` を持つが、状態・観測には書き出さない)
- `match_end`: `{"action_seq": None}`
