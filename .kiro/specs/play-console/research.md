# Research & Design Decisions

## Summary
- **Feature**: `play-console`
- **Discovery Scope**: Extension(既存のモックエンジン・契約・ダミーエージェントの上に、人間用コンソールを足す。外部ライブラリなし)。`design-discovery-light.md` に従い、統合点・既存パターン・互換性を中心に調査した
- **Key Findings**:
  - 両モックの `run_match(bots, scenario)` は `bots[p].decide(obs)` を呼ぶだけで、行動結果やイベントをボットへ返す経路がない。`MockArena.act` / `ClashArena.act` は `self.actions` に `valid` / `reason` を、`self.events` にイベントを積むので、`run_match` のループに「任意メソッドがあれば呼ぶ」形のフックを足せば、既存ボットには影響しない
  - `test_unit_limit` の失敗は、資金上限(1000)による切り詰めだけでは説明しきれない。切り詰めを直しても、基地HP 1000 のままだと tick 115 で後手基地が破壊されて試合が終わり、召喚は23体にとどまる(下記の実測)。モックとテストの両方を直す必要がある
  - ルールの値(コスト、上限など)はエンジン内に定数またはリテラル(`200`、`50 * level` など)として散在している。コンソールで「二重計算しない」ためには、エンジン側に値の公開窓口(catalog)を作り、エンジン自身もその定数を使う形に寄せる必要がある

## Research Log

### 行動結果・イベントをボットへ返す統合点
- **Context**: 要件 4(操作結果)・5(イベント要約)・6.2(投了)を、ルールを再実装せずに満たす方法
- **Sources Consulted**: `game-battlecats/mock/battlecats_mock/engine.py`、`game-clash/mock/clash_mock/engine.py`、`agent-loop/mock/agent_mock/agent.py`
- **Findings**:
  - `run_match` は判断tickごとに両陣営の観測を先に作り、p=0, 1 の順に `decide` → `act` を行う。`act` の直後に `self.actions[-1]` が確定する。資金は `a.money[p]` で act の前後を取れる
  - `act` が出すイベントは `len(a.events)` の前後差で切り出せる。`step()` のイベント(攻撃・撃破)は次の判断までに積まれる
  - `decide` の例外は `bot_error` として待機に置き換えられる(BaseException 以外)。投了を例外で表すと、この処理に吸収されるか、`run_match` 自体が中断して結果が失われる
  - `AgentMock` は `decide` しか持たない
- **Implications**: 任意メソッド(`on_events`、`on_action_result`、`stop_requested`)を `getattr` で探して呼ぶフックにする。持たないボットには何も起きないので、既存の試合結果・イベント・状態は変わらない(要件 10.4)。投了はフラグ(`stop_requested`)で表し、`run_match` が正常に集計して `MatchResult` を返す

### test_unit_limit の失敗原因(実測)
- **Context**: brief の項目4。原因の切り分け
- **Sources Consulted**: `tests/game-battlecats_mock/test_mock.py`、エンジンの `step()`、スクラッチでのシミュレーション(リポジトリは変更せず、サブクラスで収入処理を差し替えて実行)
- **Findings**:
  - 現状: tick 5 の収入加算で `min(1000, 2960)` となり資金が1000に減る。以後、50円の召喚を毎判断続けると資金が尽き、上限30体に届かない
  - 資金の切り詰めだけを直した場合(基地HP 1000): tick 115 で後手基地HPが0になり試合終了。召喚23体、`unit_limit` は出ない
  - 切り詰めを直し、基地HPを十分大きく(1,000,000)した場合: 召喚ちょうど30体、tick 150 から `unit_limit` の無効行動が出る
  - 基地HPだけ大きくした場合(切り詰めは残す): 召喚30体には届くが、最初の無効理由が `insufficient_money` で、テストの意図(上限で弾かれる)が資金の都合に左右される
  - 既存シナリオ(basic/short/decisive)で `ThresholdPolicy` を使った試合の資金の最大値は 520 / 190 / 330 で、1000 を超えない。切り詰めの修正は既存シナリオの結果を変えない
- **Implications**: モック(収入加算は上限未満のときだけ、上限まで加える。上限を超えている資金は減らさない)とテスト(基地HPを十分大きくして、試合が上限到達より前に終わらないようにする)の両方を直す

### 盤面描画の再利用(minecraft-mock の viewer)
- **Context**: brief は `replay_viewer_mock.render_ascii` の再利用を任意としている
- **Sources Consulted**: `minecraft-world/mock/replay_viewer_mock/viewer.py`
- **Findings**: `render_ascii` はリプレイの state(`owner` つき)を入力とし、観測(`my_units` / `enemy_units`)を入力にしない。にゃんこ型では swordsman と shield がどちらも `s` になり区別できない。座標の目盛りもない
- **Implications**: 再利用せず、観測から描く小さな描画部品をコンソール内に作る(依存を増やさない)。描画の方針(1レーン50列、先手=左、建物記号 H/T/M/W)は viewer にそろえる

### Windows コンソールの文字コード
- **Context**: 要件 9(文字化け対策)
- **Sources Consulted**: Python 標準ライブラリの `io.TextIOWrapper.reconfigure`、Windows でのコンソール入出力の挙動(Python 3.6 以降、対話コンソールへの出力は Unicode API を使う。リダイレクト時はロケールの文字コード(日本語環境では cp932)になる)。開発環境は Python 3.14
- **Findings**:
  - 対話コンソールでは日本語は通常そのまま出るが、出力をファイルやパイプに向けると cp932 になり、UTF-8 前提の PowerShell 設定や他ツールと食い違う
  - `reconfigure(encoding="utf-8", errors="replace")` で、出力先にかかわらず UTF-8 にそろえ、表現できない文字でも例外にならない
  - PowerShell でパイプした出力を読むには `[Console]::OutputEncoding` を UTF-8 にする必要がある
- **Implications**: 起動時に標準出力と標準エラーを UTF-8(errors=replace)に設定する。プレイ記録はコンソールを経由せず、コンソール自身が UTF-8 のファイルに書く(パイプの文字コードに依存しない)。README に PowerShell の設定を書く

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| A. 人間ボット+エンジンの任意フック | 人間を `decide` を持つボットとして差し込み、行動結果・イベント・投了は任意メソッドで受け渡す | 契約(ボットIF)どおり。エンジンの進行・集計をそのまま使う。既存ボットに影響なし | エンジン2つに同じフックを入れる必要がある | 採用 |
| B. コンソール側で試合ループを持つ | `MockArena` を直接操作し、`act` / `step` をコンソールが呼ぶ | エンジン変更が不要 | `run_match` の進行(判断間隔、状態ログ、終了処理)を二重に持つ。ルールの再実装に近い | 不採用(brief の二重計算禁止に反する) |
| C. 試合後にイベントから再構成 | 試合を最後まで回してから表示する | エンジン変更が不要 | 人間が途中で判断できない | 不採用 |

## Design Decisions

### Decision: 行動結果・イベント・投了の受け渡しは「任意メソッドのフック」
- **Context**: 要件 4, 5, 6.2, 10.1, 10.4
- **Alternatives Considered**:
  1. `run_match` にコールバック引数を追加する
  2. ボットの任意メソッド(`on_events`、`on_action_result`、`stop_requested`)を `getattr` で呼ぶ
- **Selected Approach**: 2。`run_match` の署名は変えない。判断の直前に `on_events(events)`、行動の直後に `on_action_result(result)`、`decide` の直後に `stop_requested()` を確認する
- **Rationale**: 人間を「ボットの一種」として差し込む brief の方針に合う。陣営ごとに通知先が自然に分かれる。既存の呼び出し側(テスト、runner 予定)の変更が不要
- **Trade-offs**: フックの例外はエンジンで握りつぶさない(コンソールの不具合を隠さないため)。そのため、フックを実装するのはコンソールのような信頼できる呼び出し側に限る
- **Follow-up**: 本実装のエンジン(game-battlecats、game-clash)に同じフックを入れるかは、それぞれの spec で判断する

### Decision: ルールの値はエンジンの `catalog(scenario)` から得る
- **Context**: 要件 3.1, 4.3, 10.3。コスト・上限・建設範囲を表示したいが、コンソールでルールを持ちたくない
- **Alternatives Considered**:
  1. コンソールにコスト表を持つ
  2. エンジンの定数を直接 import して読む
  3. エンジンに `catalog(scenario)` を足し、エンジン自身の判定もその定数を使う
- **Selected Approach**: 3。リテラル(`200`、`+5`、`50 * level`、`+20`、鉱山の `+5`、`_own_half`)を名前つき定数・関数に置き換え、`act` と `catalog` の両方がそれを使う
- **Rationale**: 値の出どころが1か所になり、エンジンの値を変えると表示も自動で追従する
- **Trade-offs**: モックに小さなリファクタリングが入る。挙動は変えない(既存テストで確認)

### Decision: `test_unit_limit` はモックとテストの両方を直す
- **Context**: 要件 12
- **Selected Approach**: モック: 収入加算は「資金が上限未満のときだけ、上限まで加える」。テスト: シナリオの基地HPを十分大きく(例 1,000,000)して、上限到達前に試合が終わらないようにする
- **Rationale**: 実測(上記)で、どちらか片方の修正ではテストの意図(ユニット上限で弾かれる)が成立しない、または資金の都合に左右されることを確認した。切り詰めは「収入で資金が減る」という不自然な挙動で、修正しても既存シナリオの結果は変わらない
- **Follow-up**: クラクラ型モックにも同じ `min(1000, ...)` があるが、初期資金200の既存シナリオでは影響がないため本 spec では変えない(revalidation の対象として記録)

### Decision: 疑似プレイは「入力源」の差し替えで実現する
- **Context**: 要件 8。対話モードと同じ画面出力を出したい
- **Selected Approach**: 人間ボットは入力源(コンソール、スクリプト、自動操縦)から1行ずつ文字列を受け取るだけにし、解釈・表示は共通にする。スクリプトと自動操縦は、受け取った文字列をプロンプトの直後にエコーする。自動操縦は、ダミーエージェントの方針が返した行動を、対話モードで打てるコマンド文字列に変換して入力する
- **Rationale**: 対話と疑似プレイで同じ解釈・同じ表示経路を通るので、疑似プレイのテストが対話モードの確認にもなる
- **Trade-offs**: 自動操縦は方針が返す行動をコマンドに変換できる範囲に限られる(変換できなければ待機)

### Generalization / Build vs. Adopt / Simplification
- **Generalization**: 2つのゲームの違いは「ゲーム定義」(エンジン、カタログ、操作一覧、コマンドの解釈、描画、相手の方針)に閉じ込め、人間ボット・セッション・入力源・画面出力は共通にする
- **Build vs. Adopt**: 標準ライブラリのみの制約のため、TUI ライブラリ(curses、prompt_toolkit 等)は使わない。`argparse`、`io`、`json`、`dataclasses` で足りる。盤面描画は viewer を再利用しない(上記)
- **Simplification**: 画面の再描画や色付けはしない(追記型の出力にし、プレイ記録とそのまま一致させる)。行動の事前の有効判定(資金チェックなど)は持たない(エンジンに委ねる)

## Risks & Mitigations
- フックの追加で既存の試合結果が変わる — 任意メソッドがないボットでは何もしない実装にし、既存のモックのテスト全件と「フックなしボットの試合のイベント列が追加前と同一」のテストで確認する
- 対話入力のテストが難しい — 入力源を差し替え可能にし、テストはスクリプト入力と `io.StringIO` の出力で行う
- 実例のプレイ記録が実装の変更で古くなる — 実例を再生成して一致を確かめるテストを置く(要件 11.4)
- PowerShell のパイプで文字化けする — プレイ記録はファイルに直接 UTF-8 で書く。README にコンソールの文字コード設定を書く

## References
- `arena-interface/arena_interface/validate.py` — 行動・ユニット・建物・無効理由・イベントの契約
- `arena-interface/arena_interface/replay.py` — リプレイの組み立てと保存
- `game-battlecats/mock/battlecats_mock/engine.py`、`game-clash/mock/clash_mock/engine.py` — 統合先
- `agent-loop/mock/agent_mock/agent.py` — 相手・自動操縦に使う方針
- `minecraft-world/mock/replay_viewer_mock/viewer.py` — 盤面描画の参考(再利用はしない)
