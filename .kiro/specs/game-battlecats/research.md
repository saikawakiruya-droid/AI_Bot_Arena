# Research & Design Decisions

## Summary
- **Feature**: `game-battlecats`
- **Discovery Scope**: Extension(既存の契約・モック・利用者を前提にした拡張。外部ライブラリの追加なし → 軽量の調査)
- **Key Findings**:
  - 利用者(play-console・live-arena)はモックの公開窓口(`Match`・`run_match`・`catalog`・`SCENARIOS`・`Scenario`・`MatchResult.replay()`)とカタログの項目名に依存している。本物のエンジンがこの形をそのまま持てば、登録表(`games.py`)の切り替えだけで差し替えられる。
  - 契約は形式だけを検証し、追加のキーを許す(観測・状態・サマリー・イベント)。ただし無効な理由は語彙(`INVALID_REASONS`)が閉じており、召喚クールタイムの拒否には語彙の追加が要る。play-console のテストは `REASON_TEXT` と `INVALID_REASONS` の一致と README の網羅を確かめているため、語彙の追加は play-console の文言と同時に行う必要がある。
  - v0.1 は攻撃を「ユニットの処理順」に逐次適用しており(先に処理された陣営が有利)、乱数も未使用。既定のボットは同じ構成同士で膠着しやすい。同時解決・乱数の揺らぎ・ユニットの相性・召喚クールタイムの4点で、決着と多様性を作る。

## Research Log

### 利用者が依存している公開窓口
- **Context**: 本物のエンジンを、play-console と live-arena がモックと同じ方法で使えるようにする。
- **Sources Consulted**: `game-battlecats/mock/battlecats_mock/engine.py`、`play-console/play_console/games.py`・`session.py`・`messages.py`・`render.py`・`cli.py`、`live-arena/live_arena/games.py`・`config.py`・`runner.py`・`bootstrap.py`。
- **Findings**:
  - play-console は `GameSpec(run_match, scenarios, catalog_fn, policies)` を登録表で持ち、`dataclasses.replace(scenario, seed=, max_ticks=)` でシナリオを複製する(`Scenario` は dataclass である必要がある)。
  - live-arena は `Match(scenario, provenance=bool)` を試合ごとに作る(`_MATCH_CLASSES`)。試合の設定は `MatchConfig`(JSON から `parse_match_config`)。
  - カタログで使われる項目: `game`, `units.<種類>.cost`, `unit_limit`, `upgrade_income.{cost,step,cap}`, `income_every`, `money_cap`, `lane_length`, `base_attack_every`, `max_ticks`。`base_attack_every` は play-console のヘルプ文で「着いたら N tickごとに基地を攻撃」に使われる。
  - 両ノードの `bootstrap.NODE_DIRS` が `sys.path` に足すフォルダを決める。本物のエンジンのフォルダ(`game-battlecats/`)は未登録。
- **Implications**: 本物のエンジンは同じ名前・同じ使い方の窓口を持つ。カタログはモックの項目名を(本物のルールに当てはまる範囲で)同じ意味で出し、`base_attack_every` は本物では一律でないため出さず、ヘルプ文は攻撃間隔がカタログにあればそれを使うよう play-console 側で分岐する。選択はエンジン名(`mock` / `real`)を登録表の引数にする。

### 契約の拡張点
- **Context**: 召喚クールタイム・詳しいサマリーを契約に載せる。
- **Sources Consulted**: `arena-interface/arena_interface/validate.py`、live-arena spec の追加項目(`cause`・`operator_notes`)の前例。
- **Findings**: 前例は「省略可能な追加項目は、あるときだけ形を検証し、無いときの結果とスキーマの版を変えない」。`validate_summary` は必須項目だけを見ており、追加の指標は自由に足せる。
- **Implications**: `spawn_cooldown`(理由)を語彙に足し、観測の `spawn_cooldowns` とサマリーの追加指標を「あるときだけ検証」する。版は `0.1` のまま。

### v0.1 の戦闘と課題
- **Context**: v0.1 の戦闘をどこまで引き継ぐか。
- **Sources Consulted**: `game-battlecats/v0_1_import/AI_Bot_Arena_v0_1/arena/engine.py`、`docs/research/2026-10-15_v0_1_verification.md`。
- **Findings**: 射程・攻撃間隔・速さの考え方は使える。ただし逐次適用(先手有利の偏りの原因になりうる)、乱数未使用、召喚クールタイム無し、ユニットIDが無い、状態ログ無し。
- **Implications**: 射程・攻撃間隔・速さを引き継ぎ、同時解決・乱数・ID・クールタイム・状態ログを足して作り直す(v0.1 のコードは移植せず、基準として残す)。

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| モックを拡張して本物にする | `battlecats_mock` に戦闘を足す | コードが1つ | モックの役割(単純・既存の指紋の固定)が壊れ、live-arena の決定性テストが変わる | 不採用 |
| 本物を別パッケージで作る(採用) | `game-battlecats/battlecats_engine` に同じ窓口で作る | モック・既存テスト不変。差し替えは登録表だけ | 試合ループの規則が2か所になる | 両者の振る舞いをテストで比較して食い違いを防ぐ |
| 共通の試合ループを契約側に置く | `Match` の進行規則を arena-interface に移す | ループが1か所 | 契約が形式以外の振る舞いを持ち、境界の方針(契約は形式のみ)に反する | 不採用 |

## Design Decisions

### Decision: 攻撃の同時解決
- **Context**: 先手・後手の処理順で結果が偏らないようにする(要件 2.4、11.5)。
- **Alternatives Considered**:
  1. 逐次適用(v0.1) — 単純だが処理順の偏りが出る
  2. 陣営を tick ごとに交互に先にする — 偏りは平均で消えるが、1試合の中で不公平
- **Selected Approach**: tick の開始時の状態で全ユニットの攻撃先とダメージを決め(乱数はユニットID順に引く)、まとめて適用し、その後に撃破・移動を行う。
- **Rationale**: 処理順に依存しない。乱数の引く順もIDで固定されるので決定的。
- **Trade-offs**: 同じ tick に倒される相手へ複数の攻撃が重なることがある(残りHPを超えた分は与ダメージに数えない)。
- **Follow-up**: 同じ構成同士の対戦で先手の勝率を測る(バランステスト)。

### Decision: 乱数の使いどころ
- **Context**: シードが結果に影響すること(要件 3.1、3.3)と、戦略の差が乱数に埋もれないこと。
- **Alternatives Considered**:
  1. 命中/外れの判定 — 揺らぎが大きく、戦略の差が見えにくい
  2. ダメージの幅と召喚位置のずれ(採用)
- **Selected Approach**: ダメージ = 攻撃力 ± 攻撃力の2割(整数、最小1)。召喚位置は自陣の端から 0〜2 だけ内側にずらす。乱数は試合ごとに `random.Random(seed)` 1本。
- **Rationale**: 揺らぎは小さいが、膠着した同じ構成同士の対戦の均衡を崩せる。
- **Trade-offs**: 1本の乱数の列を召喚と戦闘で共有するため、行動が1つ変わるとその後の乱数がずれる(再現性は保たれる)。

### Decision: 召喚クールタイムを無効な行動として扱う
- **Context**: クールタイム中の召喚をどう扱うか(要件 4.2、12.1)。
- **Alternatives Considered**:
  1. 予約して、明けたら召喚する — 行動の結果が遅れて分かり、行動結果の契約(その場で有効/無効)と合わない
  2. 既存の理由(`bad_params` など)を流用 — 原因が分からず改善に使えない
  3. 新しい理由 `spawn_cooldown` を契約に足す(採用)
- **Rationale**: 改善サイクルでは原因の特定が最重要。観測に残りtickを出すので、ボットは避けられる。
- **Trade-offs**: 契約と play-console の文言を同時に更新する必要がある。

### Decision: エンジンの選択はエンジン名の引数
- **Context**: play-console と live-arena で本物とモックを選ぶ(要件 13)。
- **Alternatives Considered**:
  1. ゲーム名を分ける(`battlecats_real`) — 観測の `game` や文言の表(ゲーム名がキー)と食い違う
  2. 環境変数 — テストや画面から見えにくい
  3. 登録表の関数にエンジン名(`mock` / `real`、既定 `mock`)を渡す(採用)。play-console は `--engine`、live-arena は試合の設定の `engine` と開始画面の選択肢
- **Rationale**: ゲーム名と文言の表をそのまま使える。既定がモックなので既存の結果・テストが変わらない。

### Decision: ルール型ボットの「実行できないルールを飛ばす」
- **Context**: v0.1 のルール型ボットは資金不足の行動を出していた(要件 9.4、11.2)。
- **Alternatives Considered**:
  1. ルール文の作者に資金条件を書かせる — 書き忘れで無効な行動が増える
  2. ボットがカタログを受け取り、実行できない行動のルールを飛ばす(採用。カタログを渡さなければ従来どおり)
- **Rationale**: 契約のルール形式(条件の変数の語彙)を変えずに解決できる。

### Generalization / Build vs Adopt / Simplification
- **Generalization**: ルール型ボットの実行可否の判定は「行動とカタログと観測から実行可能かを返す」1つの関数にし、既定のスクリプト型ボットでも使う。
- **Build vs Adopt**: 構文解析器のライブラリ(lark など)は、行の形が固定で語彙も小さいため採用しない(標準ライブラリ中心の方針)。乱数は標準の `random.Random`(シード固定で再現可能)。
- **Simplification**: スクリプトの読み込み・隔離・タイムアウトは runner に任せ、エンジンは `decide` を呼ぶだけにする。トーナメント・評価のコマンドは作らない(バランスはテストで確かめる)。

## Risks & Mitigations
- バランスの数値が要件の基準を満たさない — 値はすべて `rules.py` に集め、バランステストが表(組・シード・勝敗)を出すので、調整の根拠が分かる。調整は値の変更だけで行う。
- バランステストが遅い — 1試合1秒以内(要件 11.8)を性能テストで確かめ、総当たりのシード数は要件の下限(10)にする。
- 試合ループの規則がモックと食い違う — 同じボットとフックで両方を回し、フックの呼び順・行動結果の形・打ち切り・終了処理を比較するテストを置く。
- 契約の理由の追加で play-console のテストが落ちる — 契約の追加と play-console の文言・README の追記を1つの統合タスクで行う。

## References
- `docs/research/2026-10-15_v0_1_verification.md` — v0.1 の課題
- `.kiro/specs/live-arena/design.md` — 段階実行の `Match` と省略可能な追加項目の前例
- Python `random` モジュール(シード固定の擬似乱数は同じバージョンの Python で再現可能)
