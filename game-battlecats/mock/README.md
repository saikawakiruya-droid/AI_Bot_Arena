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
