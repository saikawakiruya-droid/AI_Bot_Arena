# Requirements Document

## Project Description (Input)
AI Bot Arena の全ノード(ゲームエンジン、エージェント、表示、対戦実行基盤、人間用コンソール、観戦サーバー)は、観測・行動・イベントログ・状態ログ・サマリー・リプレイ・ボット定義(ルールJSON)・外部エージェントとのHTTPのやり取りを介してのみ結合する。現在は暫定の契約 v0.1(`arena-interface/` の検証関数・サンプル・HTTPクライアント)があり、モック・play-console・live-arena がすでに使っているが、契約の文書・バージョン方針・互換性の規則が無く、検証の抜け(状態ログ・サマリーの型、リプレイの順序、ルールボットのバージョン確認など)が残っている。各ノードの開発者とAIエージェントが、他ノードの内部を見ずに同じ形式でデータをやり取りし、契約の変更が既存の利用者を壊さないようにしたい。

## Introduction
本書は、共通の契約 `arena-interface` の要件を定める。既存の暫定実装 v0.1 の形式を「現にある契約」として明文化し、バージョンと互換性の方針を定め、v0.1 の検証記録(`docs/research/2026-10-15_v0_1_verification.md`)のうち契約に属する差分を解消する。既存の項目を壊す変更(項目の削除・改名・型の変更・意味の変更)は行わない。

主語の「Arena Interface」は、契約(形式の定義・検証・サンプル・参照HTTPクライアント)を指す。

## Boundary Context
- **In scope**: 観測・行動・イベント・状態・サマリー・リプレイ(JSONL)・ルールボット定義・HTTP `/decide` の形式、省略可能な追加項目、形式の検証(形のみ)、スキーマのバージョンと互換性の方針、契約の文書とサンプル
- **Out of scope**: 行動の有効/無効の判定(資金・上限・配置などのゲーム状態に依存する判定)、戦闘計算、状態ログの出力間隔の決定、乱数の扱い、ボットの戦略、HTTPサーバー側の実装、live-arena 独自のログ形式(`log_version`)、サマリーへの新しい指標(資源利用効率・ユニットごとの戦績)の追加
- **Adjacent expectations**: ゲームエンジン(モック・本実装)は契約に適合するデータを出し、行動の有効性を自ら判定する。利用者(エージェント・表示・コンソール・観戦サーバー)は、知らない追加項目を無視する。契約は他ノードの内部に依存しない

## Requirements

### Requirement 1: 観測の形式
**Objective:** As a ボット・エージェントの開発者, I want ゲームごとに決まった形の観測を受け取ること, so that ゲームエンジンの内部を知らずに判断できる

#### Acceptance Criteria
1. The Arena Interface shall 観測の必須項目を、両ゲーム共通で `tick`・`player`・`money`・`income`・`my_base_hp`・`enemy_base_hp`・`my_units`・`enemy_units`・`available_actions` と定める
2. The Arena Interface shall 時刻を `tick`(0以上の整数)、陣営を `player`(0 または 1)、敵ユニットの一覧を `enemy_units` という名前に統一する
3. When にゃんこ型の観測を検証するとき, the Arena Interface shall 各ユニットに整数の `id`・`hp`、ゲームに定義された `type`、数値の `position` を求める
4. When クラクラ型の観測を検証するとき, the Arena Interface shall 各ユニットに整数の `x`・`y` を求め、さらに `map`(整数の `width`・`height`)・`my_buildings`・`enemy_buildings`・`trained` を求める
5. If 観測の `game` が検証対象のゲームと異なる, the Arena Interface shall 不適合として理由を返す
6. If `available_actions` にゲームに定義されていない行動が含まれる, the Arena Interface shall 不適合として理由を返す

### Requirement 2: 行動の形式
**Objective:** As a ボット・エージェントの開発者, I want 定義済みの行動だけを決まった形で返すこと, so that エンジンが行動を一意に解釈できる

#### Acceptance Criteria
1. The Arena Interface shall にゃんこ型の行動を `spawn`(`unit` 付き)・`upgrade_income`・`wait` と定める
2. The Arena Interface shall クラクラ型の行動を `build`(建設可能な `building` と整数の `x`・`y`)・`upgrade`(整数の `building_id`)・`train`(`unit`)・`deploy`(`unit` と整数の `x`・`y`)・`wait` と定める
3. If 行動がゲームに定義されていない、または必要な引数が欠ける・型が違う, the Arena Interface shall 不適合として、許される値を含む理由を返す
4. The Arena Interface shall 行動の検証を形のみとし、資金・上限・配置などゲーム状態に依存する有効性の判定を行わない

### Requirement 3: イベントの形式
**Objective:** As a ログを分析するAIエージェント, I want 試合中の出来事をゲームごとに決まった種類と項目で受け取ること, so that 原因の特定と改善ができる

#### Acceptance Criteria
1. The Arena Interface shall すべてのイベントに整数の `tick` と種類 `event` を求める
2. The Arena Interface shall にゃんこ型のイベントの種類と必須項目を `spawn`・`upgrade_income`・`hit`・`base_hit`・`death` について定める
3. The Arena Interface shall クラクラ型のイベントの種類と必須項目を `build`・`upgrade`・`train`・`deploy`・`hit`・`destroyed`・`death` について定める
4. The Arena Interface shall 両ゲーム共通のイベント `invalid_action`(`player`・`reason`)・`bot_error`(`player`・`error`)・`match_end`(`winner`・`ticks`)を定める
5. If `invalid_action` の `reason` が定義済みの無効理由の一覧に無い, the Arena Interface shall 不適合として理由を返す
6. If イベントの種類が定義されていない, the Arena Interface shall 不適合として理由を返す

### Requirement 4: 状態ログの形式
**Objective:** As a ログを分析するAIエージェント, I want 一定間隔の資金・基地HP・ユニットの位置とHPを受け取ること, so that 試合の経過を再現して分析できる

#### Acceptance Criteria
1. The Arena Interface shall 状態の必須項目を `tick`・`money`(陣営0・1の整数2要素)・`base_hp`(整数2要素)・`units` と定める
2. If 状態の `tick` が0以上の整数でない, the Arena Interface shall 不適合として理由を返す
3. When にゃんこ型の状態を検証するとき, the Arena Interface shall 各ユニットに `owner`(0 または 1)・整数の `id`・`hp`・定義された `type`・数値の `position` を求める
4. When クラクラ型の状態を検証するとき, the Arena Interface shall 各ユニットに整数の `x`・`y` を求め、さらに `buildings`(各建物に `owner`・`type`・整数の `id`・`x`・`y`・`hp`・`level`)を求める
5. The Arena Interface shall 状態を出す間隔をゲームエンジンが決めるものとし、契約では間隔を固定しない

### Requirement 5: サマリーの形式
**Objective:** As a 評価・改善ループの利用者, I want 試合結果と指標を決まった型で受け取ること, so that 試合同士を比較できる

#### Acceptance Criteria
1. The Arena Interface shall サマリーの必須項目を `schema_version`・`game`・`winner`・`ticks`・`seed`・`action_count`・`invalid_actions`・`invalid_action_rate`・`damage_dealt`・`money` と、にゃんこ型は `base_hp`、クラクラ型は `destruction_pct` と定める
2. If `winner` が null・0・1 のいずれでもない, the Arena Interface shall 不適合として理由を返す
3. If `ticks`・`action_count`・`invalid_actions` が0以上の整数でない、または `seed` が整数でない(負のシードは許す), the Arena Interface shall 不適合として理由を返す
4. If `invalid_action_rate` が0以上1以下の数でない, the Arena Interface shall 不適合として理由を返す
5. If `damage_dealt`・`money`・`base_hp`・`destruction_pct` が数値2要素の配列でない, the Arena Interface shall 不適合として理由を返す
6. The Arena Interface shall 資源利用効率やユニットごとの戦績をサマリーの必須項目に含めず、将来加える場合は省略可能な追加項目として加える

### Requirement 6: リプレイの形式
**Objective:** As a 表示・分析の利用者, I want 1試合を1つのJSONLファイルとして順に読めること, so that 試合をあとから再生・分析できる

#### Acceptance Criteria
1. The Arena Interface shall リプレイを、1行目が `header`(`schema_version`・`game`・`seed`)、最終行が `summary`、その間が `state` と `event` の行であるJSONLと定める
2. When リプレイを組み立てるとき, the Arena Interface shall 本体の行を `tick` 順に並べ、同じ `tick` では `state` を `event` より先に置く
3. If 本体の行の `tick` が前の行より小さい, the Arena Interface shall 不適合として行番号を含む理由を返す
4. If `header` または `summary` が2行以上ある、または先頭・末尾以外にある, the Arena Interface shall 不適合として行番号を含む理由を返す
5. When リプレイの各行を検証するとき, the Arena Interface shall `header` の `game` を以降の行の検証に使い、行番号を含む理由を返す
6. The Arena Interface shall リプレイをUTF-8・1行1JSONで読み書きし、空行を読み飛ばす

### Requirement 7: ルールボット定義の形式
**Objective:** As a 自然言語ルールを構造化するエージェント, I want 定義済みの変数・比較・行動だけで書かれたルールJSONを使うこと, so that 任意コードを実行せずにボットを動かせる

#### Acceptance Criteria
1. The Arena Interface shall ルールボット定義の必須項目を `schema_version`・`game`・`rules` とし、各ルールに `when` と `do` を求める
2. The Arena Interface shall `when` を `"always"` または、定義済みの変数・比較演算子・数値の条件を1つ以上並べた `{"all": [...]}` と定める
3. The Arena Interface shall `do` を、そのゲームの行動の形式(Requirement 2)に従うものと定める
4. If 未定義の変数・演算子・行動が使われる, the Arena Interface shall 不適合として、許される値を含む理由を返す
5. Where ルールに `source`(元の自然言語文)や定義に `name` がある, the Arena Interface shall それらを検証の対象外の説明用の項目として受け入れる

### Requirement 8: 外部エージェントとのHTTPのやり取り
**Objective:** As a 外部AIエージェントの開発者, I want 観測を受け取り行動を返すHTTPの約束が決まっていること, so that どの言語・環境でもエージェントを接続できる

#### Acceptance Criteria
1. The Arena Interface shall エージェントの呼び出しを、観測のJSONを本文とする `POST /decide` と、行動のJSONを本文とする応答と定める
2. The Arena Interface shall 参照クライアントの接続先を、既定で loopback(`127.0.0.1`・`localhost`)に限る
3. If 接続先が loopback でなく、明示的な許可も無い, the Arena Interface shall 接続を始める前に拒否する
4. If エージェントがHTTPのエラー状態(4xx・5xx)を返す, the Arena Interface shall 状態コードを含むエラーとして呼び出し側に知らせる
5. The Arena Interface shall 応答本文の読み取りを上限サイズまでとし、既定のタイムアウトを2秒とする
6. The Arena Interface shall 応答の行動を適用するかどうかの判断を呼び出し側(エンジン・観戦サーバー)に委ね、応答の検証には行動の検証(Requirement 2)を使えるようにする

### Requirement 9: 省略可能な追加項目
**Objective:** As a 機能を足すノードの開発者, I want 既存の利用者を壊さずに項目を足せること, so that 契約を止めずに拡張できる

#### Acceptance Criteria
1. Where イベントに `cause` がある, the Arena Interface shall `action_seq`(0以上の整数または null)と、任意の整数 `unit_id`・`building_id` の形を確かめる
2. Where 観測に `operator_notes` がある, the Arena Interface shall 各要素に0以上の整数 `tick` と1〜1000文字の `text` を求める
3. When 追加項目の無いデータを検証するとき, the Arena Interface shall 追加項目を導入する前と同じ結果を返す
4. The Arena Interface shall 契約に定義の無い項目を検証で拒否せず、利用者にも無視することを求める
5. The Arena Interface shall 既知の追加項目(`cause`・`operator_notes`・`match_end` の `aborted`・`base_hp`・`destruction_pct`、`header` の `scenario`・`map`、ルールボットの `name`・`source`)を、意味と型とともに一覧にする

### Requirement 10: バージョンと互換性の方針
**Objective:** As a 契約を使うすべてのノードの開発者, I want 何が破壊的な変更で、版がどう変わるかが決まっていること, so that 契約の変更で突然壊れない

#### Acceptance Criteria
1. The Arena Interface shall スキーマの版を `"MAJOR.MINOR"`(整数2つ)の文字列とし、現行の版を `"0.1"` とする
2. The Arena Interface shall 既存の項目の削除・改名・型の変更・意味の変更、省略可能な項目の必須化、列挙値の削除、契約で適合と定めたデータの拒否を破壊的な変更とし、MAJOR を上げる場合に限って許す
3. The Arena Interface shall 新しいイベントの種類・行動・ユニット・建物・無効理由・ゲーム・ルール変数の追加を MINOR を上げる変更とする
4. The Arena Interface shall 省略可能な追加項目の追加を、版を変えない変更とする
5. When `header`・`summary`・ルールボット定義の `schema_version` を検証するとき, the Arena Interface shall MAJOR が同じで MINOR が現行以下の版を受け入れる
6. If `schema_version` が形式に合わない、MAJOR が異なる、または MINOR が現行より新しい, the Arena Interface shall 受け取った版と対応している版を含む理由を返す
7. The Arena Interface shall 本仕様の範囲で破壊的な変更を行わない
8. When 契約で定めた形を検証が確かめていなかった箇所(v0.1 の検証の抜け)を補うとき, the Arena Interface shall 既存の同梱サンプルと既存の利用者のデータが適合のままであることを確かめたうえで、版を変えずに補う

### Requirement 11: 契約の文書とサンプル
**Objective:** As a 新しく参加する開発者・AIエージェント, I want 契約を1つの文書と実例で確認できること, so that コードを読まずに正しいデータを作れる

#### Acceptance Criteria
1. The Arena Interface shall 観測・行動・イベント・状態・サマリー・リプレイ・ルールボット・HTTP・追加項目・バージョン方針を1つの契約文書にまとめる
2. The Arena Interface shall 契約文書に、定義済みの行動・ユニット・建物・イベントの種類・無効理由・ルール変数・比較演算子と現行の版をすべて載せる
3. If 契約文書と検証の定義が食い違う, the Arena Interface shall テストで食い違いを検出する
4. The Arena Interface shall 両ゲームの観測・リプレイ・ルールボット定義・行動の例をサンプルとして置き、すべて検証に適合させる

### Requirement 12: 既存の利用者との互換と検証の独立性
**Objective:** As a モック・play-console・live-arena の保守者, I want 契約の補強後も既存のデータと利用者がそのまま動くこと, so that 契約の整備で他ノードを直さずに済む

#### Acceptance Criteria
1. When 検証を補強したとき, the Arena Interface shall 既存の同梱サンプルと、既存の利用者が出すデータを引き続き適合と判定する
2. The Arena Interface shall 検証を形のみとし、ゲームエンジン・エージェント・表示などの他ノードを読み込まない
3. The Arena Interface shall 標準ライブラリだけで動き、テストをプロジェクトから独立したテスト置き場に置く
4. The Arena Interface shall 既存の公開名(検証関数、定数、リプレイの組み立て・読み書き、HTTPクライアントとそのエラー)の名前と引数を変えない
