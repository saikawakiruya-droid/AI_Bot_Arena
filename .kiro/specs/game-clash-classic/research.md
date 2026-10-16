# Research & Design Decisions

## Summary
- **Feature**: `game-clash-classic`
- **Discovery Scope**: Extension(既存の契約・モック・利用者・にゃんこ型の本実装を前提にした拡張。外部ライブラリの追加なし → 軽量の調査。ただし契約のマイナー版の変更を含むため、利用者への波及を個別に確認した)
- **Key Findings**:
  - 利用者(play-console・live-arena・runner)はモックの公開窓口(`Match(scenario, provenance=False)`・`run_match`・`SCENARIOS`・`Scenario`・`catalog`・`MatchResult.replay()`)だけに依存している。にゃんこ型の本実装と同じく、同じ形の窓口を持てば登録表(play-console の `ENGINES`/`get_game`、live-arena の `_MATCH_CLASSES`、runner の `engines` 設定)の追加だけで差し替えられる。
  - 契約(0.2)の建物の語彙は閉じており(`BUILDINGS`・`BUILDABLE` に兵舎が無い)、無効理由にも「兵舎が無い」「建物数の上限」に当たる語が無い。兵舎を入れるには選べる値の追加=マイナー版(0.3)が要る。play-console のテストは `BUILDING_NAMES` と `BUILDINGS`、`REASON_TEXT` と `INVALID_REASONS` の一致、ヘルプが `BUILDABLE` を網羅することを確かめているため、契約の変更は play-console の文言と同時に行う必要がある。
  - クラクラ型のモックは `validate_action` が通った建物を自分の表(`BUILD`)で引くため、契約に兵舎が入ると兵舎の建設で `KeyError` になる。契約の変更と同時に、モックが未知の建物を `unknown_building` として記録する最小の修正が要る。
  - にゃんこ型の本実装の、同時解決・シードの乱数1本・`cause`・`MetricsRecorder`・試合ループ(`Match`)・日本語ルール文の変換の形は、そのまま2次元に持ち込める。ただし2次元では「同距離の候補をIDで選ぶ」と、先手のほうがIDが小さくなりやすく左右の対称性が崩れる。左右反転した座標で同点を決める必要がある。

## Research Log

### 利用者が依存している公開窓口とエンジン選択の場所
- **Context**: 本物のエンジンを play-console・live-arena・runner がモックと同じ方法で使えるようにする。
- **Sources Consulted**: `game-clash/mock/clash_mock/engine.py`、`play-console/play_console/games.py`・`messages.py`・`render.py`・`bootstrap.py`、`live-arena/live_arena/games.py`・`texts.py`・`bootstrap.py`、`runner/arena_runner/games.py`・`settings.py`・`paths.py`・`builtin_bots.py`。
- **Findings**:
  - play-console: `ENGINES = {"battlecats": ("mock", "real"), "clash": ("mock",)}`、`get_game(name, engine)`、本物は `_REAL_GAMES` に遅延で作る(`_real_battlecats`)。`GameSpec.make_scenario` は `dataclasses.replace(scenario, seed=, max_ticks=)` を使う(`Scenario` は dataclass)。
  - play-console のクラクラ型のヘルプ(`_clash_help`)は `buildings.<b>.cost`・`upgrade.cost_per_level/max_level/hp_gain`・`units.<u>.train_cost`・`map`・`build_x_range`・`income_every`・`money_cap`・`mine_income`・`tower.range/every` を読み、「ユニット同士は戦いません」の固定文を含む。盤面(`_clash_board`)は `build_x_range` と建物・ユニットの記号表を使う。
  - live-arena: `_MATCH_CLASSES` に `(ゲーム, エンジン) → Match` を持ち、定義は play-console の `get_game` をそのまま使う。盤面と文言は play-console の `render_board`・`BUILDING_NAMES`・`REASON_TEXT` を使う。開始画面はエンジンが2つ以上のゲームでだけ選択肢を出す(にゃんこ型で実装済み)。
  - runner: `engines` 設定(`runner/config.json`)でゲームごとのエンジンのモジュール名を差し替えられる(`ENGINE_NAMES` = `run_match`・`Scenario`・`SCENARIOS`・`catalog` を確かめる)。`paths.NODE_DIRS` が `sys.path` を決め、`game-clash/` は未登録。組み込みボットは `BUILTIN[game][name] = BuiltinEntry(version, factory(seed, seat))`。クラクラ型には `idle`・`turtle`・`raider`(版1、モックの値を前提)がある。
- **Implications**: 本物のクラクラ型のパッケージ `clash_engine`・`clash_bots` を `game-clash/` 直下に置き、各ノードの `NODE_DIRS` に `game-clash` を足す。play-console は `ENGINES["clash"]` に `real` を足して `_real_clash()` を作り、ヘルプ・盤面はカタログの項目の有無で本物の説明に分岐する(モックの出力は不変)。runner は既存の名前を変えず `classic_` で始まる名前で登録する。

### 契約の拡張点と版
- **Context**: 兵舎・新しい無効理由・訓練の内訳・地形を契約に載せる。
- **Sources Consulted**: `arena-interface/CONTRACT.md`(1. 版と互換性の方針、12. 省略可能な追加項目)、`arena_interface/validate.py`、`tests/arena-interface/test_contract_doc.py`、`docs/decisions.md` D-011。
- **Findings**: 列挙値の追加はマイナー版を上げる。省略可能な項目の追加と「あるときだけ形を確かめる」検証の追加は版を変えない。前例: 0.2 で `spawn_cooldown`・`END_REASONS` を足し、`spawn_cooldowns`・サマリー指標を「あるときだけ検証」にした。`test_contract_doc.py` は文書と定数(`BUILDINGS`・`BUILDABLE`・`INVALID_REASONS`・追加項目の名前)の食い違いを検出する。
- **Implications**: 0.3 で `barracks`(`BUILDINGS`・`BUILDABLE`)、`no_barracks`・`building_limit`(`INVALID_REASONS`)を足す。観測の `trained_units`・`training`・`map.obstacles`、サマリーの `buildings_destroyed` は省略可能・あるときだけ検証。文書・定数・文書テストを同時に直す。

### 2次元の経路探索と壁
- **Context**: 壁や地形を考慮した移動、壁を壊すかの判断(brief)。
- **Sources Consulted**: A* の一般的な定式化(格子・マンハッタン距離の許容的なヒューリスティック)、Clash of Clans 型ゲームの一般的な挙動(地上ユニットは壁で塞がれると壁を壊す/回り込む)。外部ライブラリは使わない(標準ライブラリの `heapq` で足りる)。
- **Findings**:
  - 「壁は通れない」とすると、壁で囲まれた拠点に入れず膠着する。「壁は無視」はモックと同じで戦略性が無い。壁(と敵の建物)を「壊せば通れるが、手間の分だけ移動の長さが増えるマス」とすると、回り道と破壊のどちらが早いかを1回の探索で決められる。
  - 目標の建物のマスそのものは通れない(攻撃は射程から行う)ため、ゴールは「目標まで射程以内の通れるマス」の集合。ヒューリスティックは max(0, マンハッタン距離 − 射程)で許容的。
  - 現在のHPを経路の長さに使うと、攻撃のたびに経路が変わり計算が増える。レベルで決まる最大HPを使えば、建物の建設・破壊・強化のときだけ経路を作り直せばよい。
- **Implications**: 4方向の移動、地形は通れない、味方の建物は通れる、敵の建物は「1 + ceil(最大HP / BREAK_HP_PER_STEP)」の長さで通れる。次のマスが敵の建物ならその建物を攻撃する。マップの版(建物の建設・破壊・強化で増える番号)が変わったか目標が変わったときだけ経路を作り直す。

### 左右の対称性(先手・後手の偏り)
- **Context**: 要件 6.5・15.5(同じボット同士で先手の勝ちが3〜7割)。
- **Sources Consulted**: にゃんこ型の本実装の同時解決とバランステスト、クラクラ型のモック(同距離はIDの小さい方)。
- **Findings**: 同じ判断点で先手の行動が先に適用されるため、同時に建てた建物・出したユニットは先手のIDが小さい。IDで同点を決めると、同じ状況でも先手と後手で目標・経路が左右非対称になる。乱数をIDの順に引くことも非対称だが、ダメージの幅の揺らぎは平均で打ち消し合う。
- **Implications**: 同点の決め方を「距離 → y → 陣営から見た x(後手は W−1−x)→ ID」にし、経路の隣接マスの順も陣営から見た前方を先にする。乱数はID順のまま(決定的)。バランステストで先手の勝率を測る。

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| モックを拡張して本物にする | `clash_mock` に経路・戦闘を足す | コードが1つ | モックの役割(単純・既存の指紋)が壊れ、live-arena などの決定性テストが変わる | 不採用 |
| にゃんこ型のエンジンを import して部品を使う | `battlecats_engine` の `Match`・`MetricsRecorder` を使う | 重複が無い | 他ノードの内部実装への依存(structure.md の禁止事項)。にゃんこ型の変更がクラクラ型を壊す | 不採用 |
| 共通部品を新しいノードか契約に移す | 試合ループ・指標を共有パッケージにする | 重複が無い | 契約は形式のみの方針に反する/新ノードは今回の範囲を超え、にゃんこ型の変更を伴う | 将来の候補(3つ目のエンジンが出たとき) |
| 同じ形を `clash_engine` に作り直す(採用) | にゃんこ型の設計(同時解決・乱数・cause・指標・Match・ルール文)を写して2次元用に作る | ノードが独立。にゃんこ型とモックは不変 | 試合ループ・ルール文の変換が重複 | モックとの比較テストで試合ループの食い違いを防ぐ |

## Design Decisions

### Decision: 兵舎を契約のマイナー版で加える
- **Context**: brief は兵舎での訓練(時間・費用)を範囲に含める。契約 0.2 の建物の語彙に兵舎が無い。
- **Alternatives Considered**:
  1. 兵舎を作らず、タウンホールで訓練する — 契約は不変だが、brief の範囲を満たさず、訓練の拠点を壊す戦略が生まれない
  2. 兵舎を契約外の建物として観測にだけ出す — 契約の建物の検証(`type` が `BUILDINGS`)に不適合になる
  3. 契約 0.3 で `barracks` と理由2つを足す(採用)
- **Selected Approach**: 0.3 で `BUILDINGS`・`BUILDABLE` に `barracks`、`INVALID_REASONS` に `no_barracks`・`building_limit` を足す。同じタスクでモック(未知の建物を `unknown_building`)と play-console の文言・記号を追従させる。
- **Rationale**: 版の方針どおり。読み手は 0.0〜0.3 を受け付け、既存のデータの検証結果は変わらない。
- **Trade-offs**: 別セッションの stronghold も契約に値を足す可能性がある。版の番号がぶつかるため、先にマージした方が 0.3、後の方が 0.4 にする(マージ時に調整)。
- **Follow-up**: マージ順の調整をユーザーに確認する(Open Questions)。

### Decision: 訓練は「列+兵舎のレベルの合計の並行数」
- **Context**: 訓練に時間がかかり、兵舎の数と強化が意味を持つようにする。
- **Alternatives Considered**:
  1. 兵舎ごとに列を持つ — 行動に兵舎のIDが要り、契約の `train` の引数(`unit` のみ)と合わない
  2. 陣営で1つの列、並行数 = 残っている兵舎のレベルの合計(採用)
- **Selected Approach**: 陣営ごとの先入れ先出しの列。毎 tick、先頭から並行数の分だけ残り時間を1減らし、0 になったら訓練済みにする。兵舎がすべて壊れると止まる(進み具合は保つ)。
- **Rationale**: 契約の行動の形を変えずに、兵舎の数・強化・破壊が訓練の速さに効く。
- **Trade-offs**: どの兵舎で訓練しているかは区別しない(ログでも出さない)。

### Decision: ユニット同士も戦う
- **Context**: モックはユニット同士が戦わない。brief は戦闘の同時解決を求め、守りに出撃したユニットにも意味を持たせたい。
- **Selected Approach**: 射程内に敵ユニットがいれば最優先で攻撃する(追いかけない)。いなければ建物の目標へ。
- **Rationale**: 攻めのユニットを迎え撃つ守りの出撃が戦略になる。にゃんこ型の戦闘の考え方と同じ。
- **Trade-offs**: 中央でぶつかって膠着する可能性 → 防衛塔・弓兵の射程・兵士の防衛塔優先で崩れる。バランステストで確かめる。

### Decision: 破壊率は「壁を除く建物の最大HPの合計に対する失ったHP」
- **Context**: 時間切れの勝敗(要件 7.3)。モックは壁を含む建物の HP の割合を整数に丸めていた。
- **Alternatives Considered**:
  1. モックと同じ(壁を含む、整数) — 壁を大量に建てると割合が薄まり、壁が支配的な守りになる。整数の丸めで引き分けが増える
  2. 壊した建物の数の割合 — 小さな建物(壁)と拠点が同じ重さになる
  3. 壁を除く最大HPの割合、勝敗は丸める前の値で比べる(採用)
- **Selected Approach**: 陣営ごとに「壁を除く建物の、建設・強化で増えた最大HPの合計」と「そのうち失ったHP」を数える。サマリーの `destruction_pct` は小数第1位に丸めた百分率、勝者は分数のまま比べる。
- **Rationale**: 壁は守りの道具で、壊されても負けにつながりにくい(クラクラの考え方)。引き分けを減らす。
- **Trade-offs**: モックの `destruction_pct`(整数・壁を含む)と意味が少し違う。README に記す。

### Decision: ルール型ボットの座標は先手視点
- **Context**: 契約のルールの `do` は固定の行動で、座標も固定。左右の陣営で自陣の位置が違う。
- **Selected Approach**: ルール(JSON・ルール文)の座標は先手(左側)から見た座標とし、クラクラ型のルール型ボットが後手のときは x を W−1−x に反転した行動を返す(幅は観測の `map.width`)。
- **Rationale**: 1つのルール文で両陣営に使える。契約の形は変えない。
- **Trade-offs**: agent-loop-mock の参照実装(`RuleBotPolicy`)は反転しない(契約外の解釈の違い)。README に記す。

### Decision: 強化はルール文の語彙に入れない
- **Context**: 契約の `upgrade` は `building_id` を要るが、IDは試合中に決まる(タウンホールのIDも陣営で違う)。
- **Selected Approach**: 本 spec のルール文の語彙は建設・訓練・出撃・待機。強化はスクリプト型ボットで扱う。
- **Trade-offs**: ルール型ボットは強化できない。将来、契約にルールの行動の拡張(例: 自分のタウンホールの強化)を足すときに見直す(Open Questions)。

## Synthesis Outcomes
- **Generalization**: 建設・出撃の場所の判定(範囲・使用中・地形)は、エンジンの判定・ボットの実行可否の判定・盤面の表示で同じ考え方を使う。エンジンはルールの値(`rules`)と `grid` の関数を唯一の出どころにし、ボットはカタログと観測の辞書から同じ判定を写す(ボットはエンジンを import しない。にゃんこ型と同じ)。壁と他の敵の建物は「壊して通れるマス」として1つの規則にまとめる。
- **Build vs. Adopt**: 経路探索は標準ライブラリの `heapq` で A* を作る(外部ライブラリは方針で使わない)。乱数は `random.Random(seed)`。試合ループ・指標・ルール文の変換はにゃんこ型の形を写す(import しない)。
- **Simplification**: 兵舎ごとの列・ユニットの衝突回避・8方向の移動・飛行ユニット・修理・建物の移動・訓練完了のイベントは作らない。訓練の完了は観測と状態の `trained_units` で分かる。

## Risks & Mitigations
- 経路探索の計算量(ユニット数 × 経路の作り直し)— マップの版が変わったときと目標が変わったときだけ作り直す。基本シナリオ 1 試合 2 秒以内をテストで確かめる。
- バランスの調整が収束しない — 調整はルールの値(`rules.py`)と既定ボットの閾値(`presets.py`)だけで行い、失敗時は組・シード・配置ごとの勝敗表を出す。にゃんこ型でもマップ(レーン)の大きさの調整が効いた(D-011)。
- 契約の版の衝突(stronghold)— マージ時に版の番号を調整する。版を上げる箇所は `SCHEMA_VERSION` と文書の版の履歴だけ。
- 契約の変更による既存テストの破損 — 契約の変更タスクで arena-interface・play-console・live-arena・runner・両モック・agent-loop-mock・にゃんこ型のテストをすべて回す。

## References
- `arena-interface/CONTRACT.md` — 版の方針、`clash` の観測・行動・イベント
- `.kiro/specs/game-battlecats/design.md`・`tasks.md` — 同時解決・乱数・指標・試合ループ・ルール文・バランステストの前例
- `docs/decisions.md` D-011 — にゃんこ型の本実装と契約 0.2
- `docs/references/gamebot_hakkason_arvines.md` — 決定論的な相手・評価の母集団の固定(既定ボットの版を固定する根拠)
