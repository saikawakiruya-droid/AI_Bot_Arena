# Research & Design Decisions

## Summary
- **Feature**: `arena-interface`
- **Discovery Scope**: Extension(既存の暫定実装 v0.1 の明文化と補強。light discovery)
- **Key Findings**:
  - 契約の実体は `arena-interface/arena_interface/`(`validate.py`・`replay.py`・`http_client.py`・`__init__.py` の `SCHEMA_VERSION = "0.1"`)にあり、モック2種・agent-loop モック・minecraft-world モック・play-console・live-arena が import している。公開名を変えると6ノードが壊れる
  - 名前の統一(`tick`・`position`・`enemy_units`)は v0.1 取り込み時に済んでいる。状態ログ(`state` 行)と、サマリーの `damage_dealt`・`money` も契約にすでにある
  - 検証の抜け: `schema_version` の値を確かめるのはリプレイの `header` だけ(完全一致)。サマリーとルールボットは値を見ない。状態の `tick` とユニットの位置、サマリーの数値項目の型、リプレイ本体の `tick` の順序・`header`/`summary` の重複は確かめていない。`tests/arena-interface/README.md` が無い。契約の文書が無い(README に追加項目の節があるだけ)

## Research Log

### 既存の利用者と公開名
- **Context**: 破壊的な変更を避けるため、何が使われているかを確認した
- **Sources Consulted**: リポジトリ内の import(grep `arena_interface`)
- **Findings**:
  - `validate`: `validate_action`(モック・live-arena・play-console)、`validate_observation`(agent-loop モックのサーバー、live-arena テスト)、`validate_rule_bot`・`RULE_OPS`・`assert_valid`(agent-loop モック)、`validate_replay`(minecraft-world モック)、定数カタログ(play-console の表示文言)
  - `replay`: `build_replay`(両モック)、`write_jsonl`(play-console・live-arena)、`read_jsonl`(minecraft-world モック)
  - `http_client`: `HttpBot`・`MAX_BODY`・`AgentHttpError`(agent-loop モック、live-arena)
  - `SCHEMA_VERSION`: 両モックのサマリー、live-arena のログのヘッダー
- **Implications**: 公開名・引数は固定(Requirement 12.4)。補強は既存関数の内部と、新しい関数の追加で行う

### 既存の生成データの形
- **Context**: 型の検証を足しても既存データが不適合にならないことを確かめるため
- **Sources Consulted**: `game-battlecats/mock/battlecats_mock/engine.py`(`snapshot`・`summary`)、`game-clash/mock/clash_mock/engine.py`、`arena-interface/samples/*`
- **Findings**:
  - 状態: にゃんこ型のユニットは `id`・`owner`・`type`・`position`・`hp`、クラクラ型は `id`・`owner`・`type`・`x`・`y`・`hp`。`tick` は0以上の整数。状態は `state_interval` ごと(最初と最後を含む)にエンジンが出す
  - サマリー: `ticks`・`seed`・`action_count`・`invalid_actions` は整数、`invalid_action_rate` は0〜1の小数(`round(bad/n, 4)`、行動0件なら 0.0)、`damage_dealt`・`money`・`base_hp`・`destruction_pct` は整数2要素
  - `match_end` には `base_hp` / `destruction_pct` と、中断時の `aborted: true` が追加で載る。リプレイの `header` には `scenario`・`map` が追加で載る
  - リプレイは `build_replay` が `tick` 順・同 tick は state 先に並べる
- **Implications**: 計画した型・順序の検証はすべて既存データに適合する。最終確認として各ノードのテストを回す(タスク 6.1)

### v0.1 検証記録の差分の帰属
- **Context**: `docs/research/2026-10-15_v0_1_verification.md` の課題のうち、契約に属するものを切り分けた
- **Findings**:
  - 5(観測の名前の不一致): 解消済み(`tick`・`position`・`enemy_units`、`available_actions` は契約の必須項目)
  - 4(状態ログが無い): 契約に `state` 行として定義済み。間隔はエンジンの責務。形の検証の抜け(tick・位置)を補う
  - 4(サマリーの指標不足): `damage_dealt`・`money` は定義済み。資源利用効率・ユニットごとの戦績は本仕様では加えない(イベントと `cause` から導けるため。将来は省略可能な追加項目として足す)
  - 6(スキル発動): 契約外(行動の追加は MINOR を上げる変更として将来扱う)
  - 1・2・3・7・8: エンジン・runner・agent-loop の責務
- **Implications**: 本仕様のタスクは検証の補強・版の方針・文書とサンプルに絞る

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| 現行の手書き検証を補強 | `validate.py` の関数に型・順序の確認を足す | 標準ライブラリのみ、既存の公開名・エラー文字列の形を保てる | 文書と実装の二重管理 | 文書とのずれはテストで検出する |
| JSON Schema ファイルを正にする | `schemas/*.json` を正とし検証器で検証 | 言語非依存 | 標準ライブラリに検証器が無い(`jsonschema` は外部)。既存エラー文字列が変わる | steering の「標準ライブラリ中心」に反するため見送り |

## Design Decisions

### Decision: 版の互換性の判定
- **Context**: `header` だけが完全一致で確かめ、サマリー・ルールボットは値を見ていない
- **Alternatives Considered**:
  1. 完全一致のまま3か所に広げる — MINOR を上げるたびに古いリプレイが読めなくなる
  2. MAJOR 一致かつ MINOR が現行以下を受け入れる — 古いデータは読め、新しい未知の列挙値を含むデータは明示的に拒否できる
- **Selected Approach**: 2。判定は新しいモジュール `version.py` の1か所に置き、`header`・`summary`・ルールボットの3か所で使う
- **Rationale**: 追加は MINOR、破壊は MAJOR という方針と一致し、読み手が知らない版を黙って誤解釈しない
- **Trade-offs**: MINOR が新しいデータは、未知の値を使っていなくても拒否される(安全側)
- **Follow-up**: `"0.0"` は受け入れられるが、現存しないため影響なし

### Decision: 未知の項目は無視(寛容な読み手)
- **Context**: 省略可能な追加項目を版を変えずに足すには、読み手が未知の項目で失敗しない必要がある
- **Selected Approach**: 検証は未知の項目を拒否しない(現行の挙動を規則として明文化し、テストで固定する)
- **Rationale**: 既存の `cause`・`operator_notes`・`aborted` の導入がこの前提で行われている

### Decision: 検証の補強は版を変えない
- **Context**: 型・順序の確認の追加は、厳密には受け入れる範囲を狭める
- **Selected Approach**: 契約が元から定めていた形(エンジンがすでに守っている形)を確かめるだけなので、版を変えない。既存サンプルと各ノードのテストが通ることを条件にする
- **Trade-offs**: 未知の外部生成物が不適合になる可能性はあるが、現時点で外部の生成者はいない

### Decision: 文書とのずれをテストで検出
- **Context**: 契約文書(`arena-interface/CONTRACT.md`)と検証の定数が食い違うおそれ
- **Selected Approach**: 定数カタログ(行動・ユニット・建物・イベント・無効理由・ルール変数・演算子・版・追加項目名)がすべて文書に現れることを確かめるテストを置く
- **Rationale**: 生成ではなく照合にすると、文書を人が読みやすい形のまま保てる

### Synthesis
- **Generalization**: 版の確認3か所を1つの関数にまとめる。追加項目の検証(`validate_cause`・`validate_operator_notes`)は既存の「あるときだけ形を確かめる」パターンをそのまま規則にする
- **Build vs Adopt**: JSON Schema・pydantic は外部依存のため不採用。標準ライブラリの手書き検証を継続
- **Simplification**: 新しいモジュールは `version.py` のみ。HTTPクライアントは変更せず、契約テストで挙動を固定する。イベントの必須項目の型検証(`damage` が整数か等)は今回は加えない(利用者のデータの幅が未確認のため。将来の補強候補)

## Risks & Mitigations
- 型検証の追加で既存の利用者のデータが不適合になる — 全ノードのテストとサンプル再生成で確認(タスク 6.1)
- 版の判定変更で live-arena のログ(`header` に `schema_version` を持つ別形式)が影響を受ける — live-arena のログは `validate_replay` の対象外(独自の `log_version`)。テストで確認
- 文書が古くなる — ずれ検出テスト

## References
- `docs/research/2026-10-15_v0_1_verification.md` — v0.1 の検証記録
- `arena-interface/README.md` — 省略可能な追加項目の既存の記述
- `.kiro/specs/live-arena/design.md` — `cause`・`operator_notes` の導入経緯
