# Implementation Plan

## 進め方(並行実装の単位)
- テストを先に書き、失敗を確かめてから実装する(各タスク共通)。完了は記載のテストコマンドの成功で判断する。テストコマンドはリポジトリのルートで実行する。
- **Wave A(並行可)**: 1.1 と 1.2(触るノードが重ならない)。
- **Wave B(並行可)**: 2.1 / 2.2 / 2.3 / 3.1 / 3.2(別ファイル・別の責務)。2.2 と 2.3 は 1.2 の契約の追加を使う。
- **Wave C**: エンジン側 2.4 → 2.5 → 2.6 と、ボット側 3.3 ∥ 3.4 は同時に進められる。
- **Wave D(順に)**: 4.1 → 4.2 → 5.1 → 5.2 → 6。
- 製品コードはモック(`battlecats_mock`)を import しない。テストは比較・相手のために import してよい。

- [x] 1. 土台: テストの置き場・ルールの値・契約の追加
- [x] 1.1 (P) テストの置き場とパッケージの骨組みを作り、ルールの値とカタログを用意する
  - `tests/game-battlecats/` に README(置き場・実行方法・各テストファイルの対象)と、契約・本物のエンジン・モック・ダミーエージェントのフォルダを読み込めるようにする補助(手回しの試合・指紋・呼び出しを記録するボット)を置く
  - エンジンとボットの2つのパッケージを、空の公開名の一覧で作る
  - テストを先に書く: ユニット3種の性能(費用・HP・攻撃力・射程・攻撃間隔・速さ・召喚クールタイム)と経済・レーン・乱数の幅・シナリオ(basic / short / decisive、モックと同じ項目名で複製できる)がカタログに出る、カタログの値が判定に使う定数と一致する、モックのカタログの項目名のうち本物に当てはまるものが同じ名前で出る、無いシナリオ名は選べる名前つきの日本語のエラー、カタログの戻り値を変えても定数が変わらない
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_rules.py"` が成功する
  - _Requirements: 7.1, 7.2, 7.3_
  - _Boundary: Rules_

- [x] 1.2 (P) 契約に省略可能な追加(召喚クールタイムの理由・観測の残りtick・サマリーの追加指標)を足し、play-console の文言を追従させる
  - テストを先に書く: 無効な理由の語彙に召喚クールタイムがある、観測の残りtick(ユニット種類ごとの0以上の整数)の正常・異常、サマリーの追加指標(陣営ごとの2要素、資源効率の数値、理由別の件数、ユニット種類ごとの戦績、終わり方の語彙)の正常・異常、追加項目が無い観測・サマリー・同梱サンプルの結果が変わらない、スキーマの版が変わらない
  - 契約の README に追加項目と「省略可能・後方互換」を追記する
  - 語彙の追加で play-console の網羅テストが落ちないよう、同じタスクで play-console の無効理由の文(「召喚の待ち時間(クールタイム)中です」)と補足(観測から分かるときの残りtick)、README の理由の説明を足す(契約と文言の明示的な統合タスク)
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_*.py"` と `python -m unittest discover -s tests/play-console -p "test_*.py"` がどちらも成功する
  - _Requirements: 12.1, 12.2, 12.3, 12.4, 13.6_
  - _Boundary: ContractExtensions, PlayConsoleEngineSelect_

- [x] 2. エンジンの本体
- [x] 2.1 (P) 1tick の戦闘の計算を作る
  - テストを先に書く: 射程外は速さだけ前進し敵ユニットを追い越さない、射程内に敵がいれば止まり攻撃間隔ごとに最も近い敵(同距離はIDの小さい方)を攻撃する、敵ユニットがおらず基地が射程内なら基地を攻撃する、同じ tick の攻撃は開始時の状態で同時に解決され相打ちが起きる(陣営の順の有利が無い)、実ダメージは残りHPを超えない、撃破者が記録される、基地HPは0未満にならない、ダメージが攻撃力の±2割(最小1)に収まる、同じ乱数の状態から同じ結果と同じ乱数の消費
  - 資金・行動・ログの書式は扱わず、戦闘の記録の素だけを返す
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_combat.py"` が成功する
  - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 6.2, 6.5_
  - _Boundary: Combat_
  - _Depends: 1.1_

- [x] 2.2 (P) サマリーの追加指標の集計を作る
  - テストを先に書く: 収入・召喚・収入アップ・攻撃・撃破・無効な行動を通知すると、基地とユニットへの与ダメージ、得た資金・使った資金、資源効率(使った資金が0なら0)、召喚数・失った数・撃破数、理由別の件数、ユニット種類ごとの戦績(3種すべてのキー)、終わり方が出る
  - 出した指標が契約のサマリー指標の検証を通る
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_metrics.py"` が成功する
  - _Requirements: 2.9, 6.4, 6.5_
  - _Boundary: Metrics_
  - _Depends: 1.1, 1.2_

- [x] 2.3 (P) 試合の状態・観測・行動の判定を作る
  - テストを先に書く: 有効な召喚で費用が引かれ自陣の端の近く(ずれ0〜2)に出てクールタイムが始まる、クールタイム中の召喚は召喚クールタイムの理由で拒否され残りtickが記録される、資金不足・ユニット数の上限・収入の上限・形式の誤り(モックと同じ理由の規則)の拒否、収入の加算と資金の上限、観測が契約の検証を通り各種類の残りtickを含む、両陣営の観測が同じ時点の状態に基づく
  - 乱数はシナリオのシードから作る1本だけを使う。由来オンのとき召喚・収入アップ・無効な行動のイベントに行動番号を付ける
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_actions.py"` と `python -m unittest discover -s tests/game-battlecats -p "test_observation_state.py"` が成功する
  - _Requirements: 3.1, 4.1, 4.2, 4.3, 4.4, 4.6, 5.1, 5.2, 5.5_
  - _Boundary: Arena_
  - _Depends: 1.1, 1.2_

- [x] 2.4 tick の進行・状態ログ・勝敗・サマリーをつなぐ
  - 1tick の処理(収入 → クールタイム → 戦闘 → 撃破 → 移動)で、戦闘の記録を契約のイベント(攻撃・基地への攻撃・撃破に攻撃者と対象のID、由来オンなら攻撃者の生成元の行動番号)と指標に変換する
  - テストを先に書く: 基地HPが0以下で終了し相手が勝つ、両基地が同じ tick に0以下なら引き分け、最大tickでは基地HPの多い方が勝ち同じなら引き分け、終わり方がサマリーに残る、状態ログが開始・間隔ごと・終了に並び各記録が契約の検証を通る(資金・収入・基地HP・全ユニット)、サマリーの与ダメージ・撃破数がイベントの合計と一致し、必須項目と追加指標が契約の検証を通る
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_observation_state.py"` と `python -m unittest discover -s tests/game-battlecats -p "test_metrics.py"` と `python -m unittest discover -s tests/game-battlecats -p "test_combat.py"` が成功する
  - _Requirements: 1.7, 2.5, 2.6, 2.7, 2.8, 2.9, 5.3, 5.4, 6.1, 6.2, 6.3, 6.4_
  - _Depends: 2.1, 2.2, 2.3_

- [x] 2.5 段階実行の試合・対戦関数・試合結果を作り、公開名をそろえる
  - モックと同じ名前・使い方の試合オブジェクト(判断点・判断の区切り・ボットのエラーの記録・行動の適用と行動結果・1tick の進行・打ち切り・冪等な終了処理)と対戦関数(イベント通知・行動結果通知・打ち切り要求のフック)、試合結果とリプレイを用意し、パッケージの公開名に載せる
  - テストを先に書く: 手で回した結果と対戦関数の結果が一致する、判断点はシナリオの間隔だけで決まり先手・後手の順に適用される、判断点外や同じ陣営の2回目の適用は誤用として拒否される、投了と外部からの打ち切りが試合終了の記録と終わり方に残る、終了処理を2回呼んでも同じ結果、ボットの例外は待機とエラーの記録になる、行動結果に行動前後の資金とその判断で起きたイベントが入る、由来オンの全イベントが由来を持ち由来を除くと由来オフと同一、リプレイが契約の検証を通る
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_match.py"` が成功する
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 4.5, 4.7, 6.6_
  - _Boundary: MatchModule_

- [x] 2.6 モックとの一致・決定性・性能を確かめる
  - テストを先に書く: 公開名・シナリオの項目・行動結果のキー・フックの呼び順・判断点の tick 列がモックと一致する(待機と agent-loop-mock のしきい値方針で両方を回す)、同じシードとボットで2回回すと指紋(イベント・状態・サマリー・行動)が一致する、シードだけ変えるとイベントが異なる試合がある、基本シナリオの1試合が1秒以内
  - 食い違いが見つかれば 2.5 までの実装を直す(テストはモックの振る舞いを基準にする)
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_parity.py"` と `python -m unittest discover -s tests/game-battlecats -p "test_determinism.py"` が成功する
  - _Requirements: 1.1, 1.4, 3.2, 3.3, 3.4, 11.8_

- [x] 3. ボット
- [x] 3.1 (P) スクリプト型ボットの窓口と、行動の実行可否の判定を作る
  - テストを先に書く: 観測を受けて行動を返す関数がそのまま試合に参加できるボットになり名前を持つ、関数の例外はそのまま伝わる(エンジンが記録する)、実行可否の判定が待機は常に可・召喚は資金と上限と残りtick・収入アップは資金と収入の上限で決まり、形式の誤りは不可、カタログに値が無い項目は止めない
  - ボットはコードの読み込み・隔離・時間制限を持たない
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_script_bot.py"` が成功する
  - _Requirements: 8.1, 8.2, 8.3, 9.4, 11.2_
  - _Boundary: ScriptBot, Feasibility_
  - _Depends: 1.1_

- [x] 3.2 (P) 日本語ルール文と契約のルールJSONの変換を作る
  - テストを先に書く: 語彙表のすべての変数・比較・行動と別名が正しい契約の値になる、「かつ」で複数の条件をつなげる、「常に」、数の後の「体」「円」、全角数字、空行と「#」の行の無視、出力が契約のルール型ボットの検証を通る、定義外の語・数でない値・「なら」の無い行は JSON を出さずに全問題を行番号・問題の語・使える語の一覧つきの日本語で返す、JSON → ルール文 → JSON の往復で元と同じになる
  - 語彙表を唯一の出どころにし、評価(式の実行)を使わない
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_rule_ja.py"` が成功する
  - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6_
  - _Boundary: RuleJa_
  - _Depends: 1.1_

- [x] 3.3 (P) 契約のルールJSONで動くルール型ボットを作る
  - テストを先に書く: ルールを上から評価し条件をすべて満たす最初のルールの行動を返す、どれも選ばれなければ待機、条件の変数が観測の値(自分のユニット数・敵の数は並びの長さ)に対応する、カタログを渡すと資金不足・クールタイム中・収入上限のルールを飛ばし渡さなければ飛ばさない、不適合なJSON(ゲーム違いを含む)は日本語の理由つきで作れない、ルール文から直接作れる、同じ観測に常に同じ行動を返す
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_rule_bot.py"` が成功する
  - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5_
  - _Boundary: RuleBot_
  - _Depends: 3.1, 3.2_

- [x] 3.4 (P) ルール文のファイルを JSON に変換するコマンドを作る
  - テストを先に書く: 正しいルール文のファイルから整形した JSON が出力先(省略時は標準出力)に出て終了コード 0、拒否時は日本語の問題一覧が標準エラーに出て出力ファイルが作られず終了コード 1、読めないファイルは終了コード 2、BOM つきの UTF-8 を読める
  - リポジトリのどこから実行しても契約のパッケージを読み込めるようにする
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_cli.py"` が成功し、`python game-battlecats/rules_to_json.py game-battlecats/battlecats_bots/samples/rule_sample_ja.txt` が JSON を表示する(サンプルは 4.1 で正式化するため、このタスクでは仮のサンプルを置いてよい)
  - _Requirements: 10.7_
  - _Boundary: ConvertCli_
  - _Depends: 3.2_

- [ ] 4. 既定のボットとバランス
- [x] 4.1 既定のボット(スクリプト型4種とルール型1種)を作る
  - スクリプト型の rush(剣士の連続召喚)・tank(盾兵と弓兵の比を保つ)・eco(収入を上げてから盾兵と弓兵、近くに来た敵には剣士)・counter(敵の構成に合わせる)と、日本語ルール文のサンプルから作るルール型 rule_sample を、名前 → (カタログ) → ボットの登録表にまとめる
  - テストを先に書く: 登録表に5種があり無い名前は選べる名前つきの日本語のエラー、各既定ボットを本物のエンジンで複数シード・両配置で回すと資金不足とクールタイム中の無効な行動が0件、ルール型のサンプルが変換コマンドでも同じ JSON になる
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_presets.py"` が成功する
  - _Requirements: 11.1, 11.2_
  - _Depends: 2.6, 3.3, 3.4_

- [ ] 4.2 バランステストを書き、ルールの値と既定ボットの閾値を調整する
  - テストを先に書く: 異なる既定ボットの組 × シード 1〜10 × 両配置で各組の引き分けが2割以下、総当たりで全既定ボットに勝ちと負けが1つ以上、同じボット同士 × シード 1〜20 で勝敗が付いた試合が半数以上かつその中の先手の勝ちが3〜7割、待機だけのボットには全シード・両配置で勝つ、rule_sample 対各スクリプト型 × シード 1〜10 の8割以上が決着
  - 失敗時は組・シード・配置ごとの勝敗表をメッセージに出す
  - 調整はルールの値の定義と既定ボットの閾値だけで行う(design.md の表は初期値。調整後の値は 6 で README に記す)
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_balance.py"` が成功し、続けて `python -m unittest discover -s tests/game-battlecats -p "test_*.py"` がすべて成功する
  - _Requirements: 11.3, 11.4, 11.5, 11.6, 11.7_

- [ ] 5. play-console と live-arena で本物とモックを選べるようにする
- [ ] 5.1 play-console にエンジンの選択を足す
  - 起動時に読み込むフォルダに本物のエンジンのフォルダを足し、ゲームごとのエンジンの一覧と、エンジン名(既定はモック)を受けるゲーム定義の取得を用意する。本物のにゃんこ型は、本物のエンジンの対戦関数・シナリオ・カタログと、モックと同じ方針+既定ボット(既定の相手は counter)を持つ
  - コマンドの引数にエンジンの選択(既定はモック)を足し、セッションの設定から使う
  - にゃんこ型のヘルプ文を、カタログに攻撃間隔と射程があるときは本物のルールの説明に、無いときは従来の文にする
  - テストを先に書く: 選ばないときはモックで、既存の結果・画面出力が変わらない、本物を選ぶと本物のエンジンで試合が進みリプレイが契約の検証を通る、本物のルールの説明とクールタイムの理由が表示される、クラクラ型で本物を選ぶと選べる値つきの日本語のエラー、既定ボットの名前を相手に選べる
  - README にエンジンの選択を追記する
  - 完了条件: `python -m unittest discover -s tests/play-console -p "test_engine_select.py"` が成功し、続けて `python -m unittest discover -s tests/play-console -p "test_*.py"` がすべて成功する
  - _Requirements: 13.1, 13.3, 13.4, 13.5, 13.6_
  - _Depends: 1.2, 4.2_

- [ ] 5.2 live-arena にエンジンの選択を足す
  - 起動時に読み込むフォルダに本物のエンジンのフォルダを足し、試合の設定に省略可能なエンジン名(既定はモック)を足して、試合の開始で使う。画面の選択肢の一覧にゲームごとのエンジンとエンジンごとの方針を足す
  - 開始画面に、ゲームにエンジンが2つ以上あるときだけエンジンの選択を表示し、エンジンに応じて方針の選択肢を切り替える
  - テストを先に書く: エンジンを指定しない設定はモックで、既存の決定性(同期・全員エージェントで通常の対戦と同一)が変わらない、本物を指定するとその試合が本物のエンジンで進み、同期・全員エージェントで本物の対戦関数と同一の結果になる、無いエンジン名は日本語の理由と選べる値つきで拒否される、選択肢の一覧にエンジンと方針が出る
  - README にエンジンの選択を追記する
  - 完了条件: `python -m unittest discover -s tests/live-arena -p "test_engine_select.py"` が成功し、続けて `python -m unittest discover -s tests/live-arena -p "test_*.py"` がすべて成功する
  - _Requirements: 13.2, 13.3, 13.4, 13.5_

- [ ] 6. 全体の回帰確認とノードの README の更新
  - `game-battlecats/README.md` を、本物のエンジン・ボット・変換コマンド・エンジンの選択・サマリー指標(与ダメージの意味がモックと異なること)・調整後のルールの値で更新する
  - 完了条件: `python -m unittest discover -s tests/game-battlecats -p "test_*.py"`、`python -m unittest discover -s tests/arena-interface -p "test_*.py"`、`python -m unittest discover -s tests/game-battlecats_mock -p "test_*.py"`、`python -m unittest discover -s tests/game-clash_mock -p "test_*.py"`、`python -m unittest discover -s tests/agent-loop_mock -p "test_*.py"`、`python -m unittest discover -s tests/play-console -p "test_*.py"`、`python -m unittest discover -s tests/live-arena -p "test_*.py"` がすべて成功する
  - _Requirements: 6.6, 12.4, 13.1, 13.3_
  - _Depends: 5.1, 5.2_

## Implementation Notes
- 1.2: 正式化した契約の版の方針(列挙値の追加は MINOR を上げる)に従い、`SCHEMA_VERSION` を `0.2` にした(設計の「0.1 のまま」より方針を優先)。サマリーの追加指標は `0.2` 以降のサマリーでだけ検証し、`0.1` 以前のサマリーでは従来どおり未知の項目として無視する。モックの指紋・期待サマリーのテストは記録時の版 `0.1` に揃えて比べる。エンジンのサマリーは `arena_interface.SCHEMA_VERSION`(`0.2`)を使えば追加指標が検証される。
