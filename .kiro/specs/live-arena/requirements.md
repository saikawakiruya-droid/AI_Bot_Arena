# Requirements Document

## Project Description (Input)
開発者(人間)は、エージェント(ボット)同士、または人間とエージェントの試合を、リアルタイムで見ながらログを追い、必要なときにエージェントの判断に介入したい。現状は `play-console` で人間がターミナルから遊べるが、試合は一気に進み、途中で止めたり速さを変えたりできず、ログも行動とその結果のつながりで追えない。ローカル(127.0.0.1 のみ)で動く Web サーバーと、ブラウザで開く1ページの観戦・操作画面を作り、にゃんこ型・クラクラ型の両方で、ゲームスピードの調整(一時停止・コマ送り・次の判断点まで)、判断モード(同期/リアルタイム)、行動→イベントの因果つきリアルタイムログ、陣営ごとの操作者(エージェント/人間/エージェント+承認)の切り替えと介入、エージェントへの指示メモを可能にする。将来の実LLMエージェントも同じ画面で監視・介入できる形にする(詳細は brief.md)。

## Introduction
Live Arena は、開発者が自分のPC上で、にゃんこ型・クラクラ型の試合を1tickずつ進めながらブラウザで観戦し、ログを「行動 → その行動によって起きたイベント」のつながりで追い、陣営ごとにエージェントの判断へ介入するための観戦・操作環境である。試合の結果(勝敗・状態)はエンジンだけが決め、Live Arena は試合の進め方(速さ・待ち方・誰が判断するか)と、見せ方・記録だけを担う。

## Boundary Context
- **In scope**: 試合の段階的な進行と速度・一時停止・コマ送り・次の判断点までの実行、判断モード(同期/リアルタイム)、陣営ごとの操作者(エージェント/人間/エージェント+承認)と試合中の切り替え、承認・差し替え・待機への変更、行動の予約、エージェントへの指示メモ、行動とイベントの因果つきリアルタイムログ(時系列表示と行動ごとの表示、絞り込み)、介入を含む試合ログとリプレイの保存、日本語の1ページの画面、にゃんこ型・クラクラ型の両対応。
- **Out of scope**: 実LLMの接続、試合後の自動分析・ボット修正(`ai-agent-improvement-loop` の範囲)、ネットワーク越しの公開・複数ユーザー・認証、本物のゲームエンジン・Minecraft、凝ったグラフィック。
- **Adjacent expectations**: ゲームのルール・行動の有効/無効・勝敗はモックエンジン(game-battlecats-mock / game-clash-mock)が判定する。観測・行動・イベント・リプレイの形式は arena-interface の契約に従う。ダミー方針は agent-loop-mock、外部エージェントは契約の HTTP 窓口を使う。日本語のメッセージ・操作一覧と入力の解釈・文字の盤面は play-console のものを使う。

## Requirements

### Requirement 1: 試合の準備と開始
**Objective:** As a 開発者, I want 画面からゲーム・シナリオ・各陣営の担当を選んで試合を始めたい, so that エージェント同士や人間とエージェントの試合をすぐに観戦・操作できる

#### Acceptance Criteria
1. The Live Arena shall にゃんこ型とクラクラ型のどちらの試合も、ゲーム・シナリオ・乱数シードを選んで開始できるようにする。
2. The Live Arena shall 陣営ごとに、エージェントの種類として「ダミー方針(agent-loop-mock の方針名)」または「外部エージェント(自分のPC上のURL)」を選べるようにする。
3. The Live Arena shall 陣営ごとに、操作者を「エージェント」「人間」「エージェント+承認」から選べるようにする。
4. If 自分のPC以外を指す外部エージェントのURLが指定された, then the Live Arena shall 試合を開始せず、日本語で理由を表示する。
5. If 存在しないゲーム・シナリオ・方針名が指定された, then the Live Arena shall 試合を開始せず、選べる値の一覧を日本語で表示する。
6. When 試合が開始された, the Live Arena shall 一時停止の状態で開始tick(tick 0)の盤面と状態を表示する。
7. While 試合が進行中, the Live Arena shall 新しい試合の開始を受け付けず、現在の試合を終了してから開始するよう日本語で案内する。

### Requirement 2: ゲームスピードと進行の操作
**Objective:** As a 開発者, I want 試合の速さを変えたり、止めたり、1tickずつ・次の判断点まで進めたりしたい, so that 見たい場面をじっくり観察できる

#### Acceptance Criteria
1. While 試合が再生中, the Live Arena shall 選ばれた速さ(1秒あたりのtick数)に合わせて、1tickずつ試合を進める。
2. The Live Arena shall 速さの選択肢として 0.5x・1x・2x・4x と、待ち時間を入れない「最速」を用意し、1x を 1秒あたり5tick とし、初期値を 1x とする。
3. When 速さが変更された, the Live Arena shall 次のtickから新しい速さで進め、変更をログに残す。
4. When 一時停止が指示された, the Live Arena shall 進行中のtickの処理を終えた時点で試合を止め、再開が指示されるまでtickを進めない。
5. When 一時停止中にコマ送りが指示された, the Live Arena shall ちょうど1tickだけ進めて再び止まる。
6. When 「次の判断点まで進める」が指示された, the Live Arena shall 待ち時間を入れずに次の判断点まで進め、その判断点で各陣営の判断を確定する前に止まる。
7. When 試合の終了を指示された, the Live Arena shall その時点で試合を打ち切り、打ち切ったことを試合結果とログに残す。
8. When 試合が終わった, the Live Arena shall 進行を止め、勝敗と最終状態を日本語で表示する。

### Requirement 3: 判断モードと決定性
**Objective:** As a 開発者, I want 応答の遅いエージェントにも速いエージェントにも合った判断の待ち方を選びたい, so that 将来のLLMエージェントでも試合を成立させつつ、結果を再現できる

#### Acceptance Criteria
1. The Live Arena shall 判断点の間隔(何tickごとに判断するか)としてシナリオの値を使い、速さや判断モードによって変えない。
2. Where 同期モードが選ばれている, the Live Arena shall 判断点で各陣営の判断が確定するまで試合を進めない。
3. Where リアルタイムモードが選ばれている, the Live Arena shall エージェントの応答を待たずに試合を進め、届いた応答をその後の最初の判断点で実行する。
4. If リアルタイムモードで、ある判断点に対する応答が次の判断点までに届かなかった, then the Live Arena shall その判断点の行動を待機として扱い、遅れた応答は実行せず、遅延(応答にかかった時間)とともにログに残す。
5. The Live Arena shall すべての判断について、エージェントの応答にかかった時間をログに残す。
6. While 同期モードで全陣営の操作者がエージェント, the Live Arena shall 速さの設定にかかわらず、同じゲーム・シナリオ・シード・エージェントの組み合わせに対して、操作のない通常の対戦と同じ試合結果(イベント・状態・サマリー)を出す。
7. The Live Arena shall 判断モードにかかわらず、実際に実行された行動の列が同じなら同じ試合結果になるようにし、実行された行動をログから確認できるようにする。
8. When 判断モードが試合中に変更された, the Live Arena shall 次の判断点から新しいモードを使い、変更をログに残す。
9. If エージェントが例外・通信エラー・形式の壊れた応答を返した, then the Live Arena shall 試合を止めずにその判断を待機として扱い、理由を日本語でログに残す。

### Requirement 4: 操作者の切り替えと承認
**Objective:** As a 開発者, I want 陣営ごとに誰が判断するかを試合中に切り替え、エージェントの提案を承認・修正・却下したい, so that 必要な場面だけ人間が判断に介入できる

#### Acceptance Criteria
1. When 試合中に操作者が切り替えられた, the Live Arena shall 次の判断点から新しい操作者で判断し、切り替えをログに残す。
2. Where 操作者が「エージェント+承認」, when エージェントの提案が届いた, the Live Arena shall 試合を自動で一時停止し、提案内容を日本語で表示して、人間に「承認」「別の行動に差し替え」「待機に変更」を選ばせる。
3. Where 承認の期限が設定されている, the Live Arena shall 試合を止めずに期限まで人間の選択を待つ。
4. If 承認の期限までに人間が選ばなかった, then the Live Arena shall 設定に従って提案どおり実行するか待機にし、期限切れであったことをログに残す。
5. When 人間が承認・差し替え・待機への変更を選んだ, the Live Arena shall その判断の行動を確定し、自動で一時停止していた場合は元の再生状態に戻す。
6. Where 操作者が「人間」, when 判断点に達し予約された行動がない, the Live Arena shall 同期モードでは人間の入力を待ち、リアルタイムモードでは待機として扱う。
7. If 承認待ちの提案が無い状態で承認・差し替えが送られた, then the Live Arena shall 何も実行せず、日本語で理由を表示する。

### Requirement 5: 人間の行動の組み立てと予約
**Objective:** As a 開発者, I want play-console と同じ操作一覧と入力の規則で行動を組み立て、次の判断点に向けて予約したい, so that 慣れた操作で介入でき、行動の扱いがエンジンと食い違わない

#### Acceptance Criteria
1. The Live Arena shall 人間が組み立てる行動の選択肢と入力の解釈を、play-console の操作一覧と入力の解釈と同じ規則で提供する。
2. If 人間が入力した行動が契約の形式に合わない, then the Live Arena shall 行動を受け付けず、play-console と同じ日本語の理由を表示する。
3. The Live Arena shall 形式に合う行動の有効・無効(資金不足・範囲外など)を自分では判定せず、エンジンの判定結果をそのまま表示する。
4. When 人間が陣営の行動を予約した, the Live Arena shall その陣営の次の判断点でその行動を1回だけ実行し、予約と実行をログに残す。
5. When 予約が取り消された, the Live Arena shall その予約を実行せず、取り消しをログに残す。
6. While ある陣営に予約がある, the Live Arena shall 画面に予約中の行動を表示する。

### Requirement 6: エージェントへの指示メモ
**Objective:** As a 開発者, I want エージェントに自由文の指示メモを送りたい, so that 将来のLLMエージェントに方針を伝え、後でその影響を分析できる

#### Acceptance Criteria
1. When 人間が陣営あての指示メモを送った, the Live Arena shall そのメモを、その陣営のエージェントに次に渡す観測に付けて渡す。
2. The Live Arena shall 指示メモを送った時刻(tick)・あて先の陣営・本文をログに残す。
3. The Live Arena shall 指示メモを付けた観測も、契約(arena-interface)の観測の検証に適合させる。
4. Where エージェントが指示メモを理解しない(ダミー方針など), the Live Arena shall メモの有無によって試合の進行を変えない。

### Requirement 7: リアルタイムログと行動→イベントの因果
**Objective:** As a 開発者, I want イベントと判断の記録が発生と同時に、どの行動に由来するかと一緒に流れてきてほしい, so that ある行動が後で何を引き起こしたかを追える

#### Acceptance Criteria
1. When エンジンでイベント(召喚・攻撃・撃破・基地へのダメージ・無効な行動など)が発生した, the Live Arena shall 発生したtickの処理中に、そのイベントを画面のログへ届ける。
2. The Live Arena shall 各判断について、陣営・操作者・判断の対象となった観測のtick・提案された行動・最終的に実行された行動・誰が決めたか(エージェント/人間/承認/差し替え/待機への変更/期限切れ/遅延・エラーによる待機)・結果(有効/無効と理由)・応答時間を記録して画面へ届ける。
3. When 行動に由来するイベントが発生した, the Live Arena shall そのイベントに、由来する判断(誰が決めたかを含む)と、関係するユニット・建物の識別子を併せて表示する。
4. When 行動で生まれたユニット・建物が後のtickでイベントを起こした, the Live Arena shall そのイベントを、ユニット・建物を生んだ元の行動の判断に結び付けて表示する。
5. When 行動に由来しないイベント(試合終了、初期配置の建物の攻撃など)が発生した, the Live Arena shall そのイベントを「行動に由来しない」と区別して表示する。
6. The Live Arena shall 介入(操作者の切り替え・承認・差し替え・待機への変更・予約・指示メモ・速度・判断モード・一時停止/再開)も、発生と同時にログへ届ける。
7. When 画面を開き直した、または接続が途切れて再接続した, the Live Arena shall それまでのログを欠けや重複なく表示し直す。

### Requirement 8: ログの表示
**Objective:** As a 開発者, I want ログを時系列と行動ごとのまとまりで切り替えて見たり、絞り込んだりしたい, so that 知りたい因果をすばやく見つけられる

#### Acceptance Criteria
1. The Live Arena shall ログを、発生順に並べる「時系列表示」と、判断(行動)ごとにその判断に由来するイベントをまとめる「行動ごとの表示」とで切り替えられるようにする。
2. While 行動ごとの表示, when 判断に由来するイベントが新たに発生した, the Live Arena shall そのイベントを由来する判断のまとまりの下に追記する。
3. While 行動ごとの表示, the Live Arena shall 行動に由来しないイベントを、判断のまとまりとは別のまとまりに表示する。
4. The Live Arena shall ログを陣営(先手/後手/陣営なし)と種類(判断・イベント・介入・遅延/エラー)で絞り込めるようにする。
5. The Live Arena shall ログの文言を日本語で表示し、ユニット・建物・行動・無効理由の名前は play-console と同じ日本語名を使う。

### Requirement 9: 試合ログとリプレイの保存
**Objective:** As a 開発者, I want 介入を含む試合の記録を後から分析できる形で保存したい, so that 人間が介入した判断とエージェントが決めた判断を区別して分析できる

#### Acceptance Criteria
1. When 試合が終わった(打ち切りを含む), the Live Arena shall 判断・イベント・介入・遅延の記録を1行1記録(JSONL)の試合ログとして保存する。
2. When 試合が終わった, the Live Arena shall 契約(arena-interface)のリプレイの検証に適合するリプレイを保存する。
3. The Live Arena shall 試合ログの各判断の記録に、誰が決めたかを機械的に読める値で残し、人間が介入した判断とエージェントが決めた判断を区別できるようにする。
4. The Live Arena shall 試合ログのイベントの記録に、由来する判断の識別子(行動に由来しない場合はそれと分かる値)を残す。
5. When 保存が完了した, the Live Arena shall 保存先を画面に日本語で表示する。
6. If 保存に失敗した, then the Live Arena shall 画面に日本語で理由を表示し、試合結果の表示は続ける。

### Requirement 10: 画面
**Objective:** As a 開発者, I want 1ページで盤面・状態・操作・ログ・介入をまとめて見たい, so that 画面を行き来せずに観戦と介入ができる

#### Acceptance Criteria
1. The Live Arena shall 1ページの画面に、盤面、状態(tick・資金・収入・基地HP・判断モード・速さ・再生状態)、操作者・判断モード・速さの操作、ログ、介入パネルを表示する。
2. While 試合が進行中, the Live Arena shall 盤面と状態を、tickの進行に合わせて更新する。
3. The Live Arena shall 盤面を play-console と同じ文字の盤面として表示する。
4. The Live Arena shall 画面の表示とメッセージを日本語にする。
5. The Live Arena shall 画面を、インターネット上の外部の資源(CDN・外部ライブラリ・外部フォント)を読み込まずに表示する。
6. While 承認待ちの提案がある, the Live Arena shall 介入パネルに提案・残り時間(期限がある場合)・選択肢を目立つ形で表示する。

### Requirement 11: ローカル専用での実行
**Objective:** As a 開発者, I want 自分のPCの中だけで安全に動かしたい, so that 認証なしでも他者から操作されない

#### Acceptance Criteria
1. The Live Arena shall 自分のPC(127.0.0.1)からの接続だけを受け付け、それ以外のアドレスで待ち受けない。
2. The Live Arena shall 認証を持たず、ローカル専用であることを起動時の表示と README に明記する。
3. When Live Arena を起動した, the Live Arena shall 画面を開くためのアドレスを日本語で表示する。
4. If 指定された待ち受けポートが使用中, then the Live Arena shall 起動せず、日本語で理由を表示する。

### Requirement 12: 既存のエンジン・契約との互換
**Objective:** As a 開発者, I want 段階実行と因果の情報を足しても既存の対戦・記録が変わらないでほしい, so that 既存のテスト・ツール・リプレイがそのまま使える

#### Acceptance Criteria
1. The Live Arena shall ゲームのルールを再実装せず、試合の進行・行動の判定・勝敗をエンジンに委ねる。
2. The Live Arena shall エンジンの既存の対戦(フックなしのボット同士の試合)の結果(イベント・状態・サマリー・行動の記録)を変えない。
3. The Live Arena shall イベントの由来の情報と観測の指示メモを、既存のイベント・観測の項目を変えない追加の項目として扱い、追加の項目のない既存のイベント・観測・リプレイも契約に適合したままにする。
4. The Live Arena shall にゃんこ型とクラクラ型で同じ画面・同じ操作の流れを提供する。
