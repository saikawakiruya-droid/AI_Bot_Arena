# Implementation Plan

> 進め方: 各サブタスクは「テストを先に書いて失敗を確認 → 実装 → 指定のコマンドで成功を確認」の順で行う。コマンドはリポジトリのルート(`AI_Bot_Arena/`)で実行する(`python` は `py -3` でもよい)。1サブタスク=1コミットを目安とする。既存の項目・公開名・引数は変えない(破壊的な変更は行わない)。既存のテスト `test_validate.py`・`test_extensions.py` は変更しない。

- [x] 1. 基盤: テスト置き場の整備
- [x] 1.1 テスト置き場の README と、補強前の基準の確認
  - テスト置き場に README を作り、対象(契約)、各テストファイルの役割、実行方法(全件と1ファイルずつ)、他ノードを import しない方針を書く
  - 補強前に、既存の契約テストが全件成功することを確かめ、件数を README に基準として書く
  - 完了条件: README があり、`python -m unittest discover -s tests/arena-interface -p "test_*.py"` が全件成功する(基準 23 件)
  - _Requirements: 12.2, 12.3_

- [ ] 2. 版と互換性の方針
- [ ] 2.1 版の解析と互換判定を1か所に用意する
  - 先に、`"0.1"`・`"0.0"` を適合、`"0.2"`・`"1.0"`・`"0.1.0"`・`"1"`・`"x"`・`" 0.1"`・数値の 0.1・null を不適合とし、不適合の理由に受け取った値と対応する範囲が入ることを確かめるテストを書く(現状は判定が無いため失敗する)
  - 現行の版を唯一の正として、`"MAJOR.MINOR"` の解析、MAJOR が同じで MINOR が現行以下なら適合とする判定、理由の文字列を返す確認を用意する
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_version.py"` が成功し、現行の版の値は `"0.1"` のまま
  - _Requirements: 10.1, 10.5, 10.6_

- [ ] 2.2 リプレイのヘッダー・サマリー・ルールボット定義の版を同じ規則で確かめる
  - 先に、3か所それぞれで `"0.2"`・`"1.0"`・形式違いが不適合になり、`"0.1"` が適合のままであることを確かめるテストを書く(サマリーとルールボットは現状は値を見ないため失敗する)
  - ヘッダーの完全一致の確認を新しい判定に置き換え、サマリーとルールボット定義にも同じ判定を加える
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_version.py"` と `python -m unittest discover -s tests/arena-interface -p "test_*.py"` が全件成功する
  - _Requirements: 5.1, 6.1, 7.1, 10.5, 10.6, 10.8_

- [ ] 3. 検証の抜けを補う(契約が元々定めていた形の確認)
- [ ] 3.1 状態ログの型を確かめる
  - 先に、負の tick・bool の tick・小数の tick、位置の無いにゃんこ型のユニット、x・y の無い(または小数の)クラクラ型のユニットを拒否し、同梱リプレイの状態行はすべて適合のままであることを確かめるテストを書く
  - 状態の検証に、tick が0以上の整数であることと、ゲームごとのユニットの位置の確認を加える
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_state_summary.py"` が成功し、全件の実行でも既存テストが成功する
  - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 10.8, 12.1_

- [ ] 3.2 サマリーの指標の型を確かめる
  - 先に、負の ticks・小数の seed・bool の action_count・負の invalid_actions・rate が 1.5 や文字列、money や damage_dealt が3要素や文字列入り、base_hp(にゃんこ型)/destruction_pct(クラクラ型)が2要素でない場合を拒否し、同梱リプレイのサマリーと、行動0件(rate 0.0)のサマリーが適合のままであることを確かめるテストを書く
  - サマリーの検証に、件数・tick・シードが0以上の整数、無効率が0以上1以下の数、陣営ごとの値が数値2要素であることの確認を加える。資源利用効率・ユニットごとの戦績は必須にしない
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_state_summary.py"` が成功し、全件の実行でも既存テストが成功する
  - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 10.8, 12.1_

- [ ] 3.3 リプレイの行の順序と重複を確かめる
  - 先に、本体の tick の逆行、ヘッダーの2重、途中にあるサマリー、サマリーの2重を行番号つきの理由で拒否し、同じ tick の state→event や、組み立て関数で作ったリプレイ・同梱リプレイが適合のままであることを確かめるテストを書く
  - リプレイ全体の検証に、ヘッダー・サマリーの位置と回数、本体の tick が減らないことの確認を加える
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_replay_order.py"` が成功し、全件の実行でも既存テストが成功する
  - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 10.8, 12.1_

- [ ] 3.4 未知の項目の無視と既知の追加項目を固定する
  - 先に、観測・行動・イベント・状態・サマリー・リプレイの各行・ルールボット定義に未知の項目を足しても検証結果が変わらないこと、既知の追加項目(試合終了の中断フラグと基地HP・破壊率、ヘッダーのシナリオとマップ、ルールの元の文と定義の名前、由来、指示メモ)を含むデータが適合することを確かめるテストを書く
  - テストが失敗した場合だけ、未知の項目を拒否している箇所を直す(現行の挙動を規則として固定するのが目的)
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_compat.py"` が成功する
  - 観測は、両ゲームの同梱サンプルに未知の項目を足しても適合のまま、`game` 違い・未定義の行動を含む `available_actions`・位置の無いユニット(にゃんこ型)・`map` の無い観測(クラクラ型)は追加項目の有無にかかわらず不適合のままであることも確かめる
  - _Requirements: 1.1, 1.3, 1.4, 1.5, 1.6, 3.4, 7.5, 9.1, 9.2, 9.3, 9.4, 9.5, 12.1_

- [ ] 4. サンプルとHTTPの約束
- [ ] 4.1 (P) ルールボットと行動のサンプルを足す
  - 先に、クラクラ型のルールボット定義のサンプルと、両ゲームの行動のサンプルが適合し、行動のサンプルがそのゲームの全行動を1つ以上ずつ含み、クラクラ型のルールボットが元の文(`source`)を持つことを確かめるテストを書く
  - クラクラ型のルールボット定義(建設・訓練・出撃・待機を使う)と、ゲームごとの行動の例をサンプル置き場に加える。既存のサンプルは変えない
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_samples.py"` が成功する
  - _Requirements: 2.1, 2.2, 2.3, 7.2, 7.3, 7.4, 7.5, 11.4_
  - _Boundary: Samples_

- [ ] 4.2 (P) HTTP の約束をテストで固定する
  - 先に、テスト内で loopback・ポート0の標準ライブラリのサーバーを起動し、次を確かめるテストを書く: 観測が `POST /decide` に JSON(`Content-Type: application/json`)で届き、応答の行動がそのまま返る/loopback でない URL は接続前に拒否され、明示的に許可すれば作れる/500 を返すと状態コード 500 を持つエラーになる/上限サイズは 65536 バイト、既定のタイムアウトは 2 秒
  - 参照クライアントは変更しない。テストが約束と食い違った場合だけ、約束に合わせて直す
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_http_client.py"` が成功し、テストが外部ネットワークに接続しない
  - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6_
  - _Boundary: HttpClient_

- [ ] 5. 契約文書
- [ ] 5.1 契約文書を作り、検証の定義との食い違いをテストで検出する
  - 先に、定数カタログ(ゲーム・ユニット・建物・建設可能な建物・行動・無効理由・イベントの種類と必須項目・共通イベント・ルール変数・比較演算子)の全値、現行の版、既知の追加項目名が契約文書に識別子として現れることを確かめるテストを書く(文書が無いため失敗する)
  - 契約文書に、版と互換性の方針(変更の種類ごとの版の扱い、受け入れ規則、読み手は未知の項目を無視)、共通の約束(bool を整数として扱わない)、観測・行動・イベント・状態・サマリー・リプレイ・ルールボット・HTTP の形式と例、追加項目の一覧(意味と型)、契約外(エンジンの責務、状態の間隔、新しい指標は将来の追加項目)をまとめる
  - ノードの README の状態を更新し、契約文書への案内を加える
  - 完了条件: `python -m unittest discover -s tests/arena-interface -p "test_contract_doc.py"` が成功し、定数を1つ文書から消すとテストが失敗することを手元で確かめてから戻す
  - _Depends: 2.2, 3.2, 3.3, 3.4, 4.1, 4.2_
  - _Requirements: 1.1, 1.2, 2.4, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 4.5, 5.6, 9.5, 10.1, 10.2, 10.3, 10.4, 10.7, 11.1, 11.2, 11.3_

- [ ] 6. 既存の利用者との互換の確認
- [ ] 6.1 全ノードのテストとサンプル再生成で、既存のデータと利用者が壊れていないことを確かめる
  - 契約のテスト全件と、次の各ノードのテストをリポジトリのルートで実行する: `python -m unittest discover -s tests/arena-interface -p "test_*.py"`、`python -m unittest discover -s tests/game-battlecats_mock -p "test_*.py"`、`python -m unittest discover -s tests/game-clash_mock -p "test_*.py"`、`python -m unittest discover -s tests/agent-loop_mock -p "test_*.py"`、`python -m unittest discover -s tests/minecraft-world_mock -p "test_*.py"`、`python -m unittest discover -s tests/play-console -p "test_*.py"`、`python -m unittest discover -s tests/live-arena -p "test_*.py"`
  - `python tests/tools/make_samples.py` でサンプルを作り直し、既存のリプレイ・観測のサンプルに差分が無いことを確かめる(`git diff --exit-code arena-interface/samples`)
  - 失敗した場合は、契約の補強側を直す(他ノードは直さない)。補強を緩める場合は該当の要件の受け入れ範囲の範囲内で行う
  - 公開名(検証関数、定数、リプレイの組み立て・読み書き、HTTPクライアントとそのエラー、上限サイズ、現行の版)が補強前と同じ名前・引数で import できることを確かめる
  - 完了条件: 上記7つのコマンドがすべて成功し、サンプルの差分が無く、現行の版が `"0.1"` のまま
  - _Requirements: 10.7, 10.8, 12.1, 12.2, 12.3, 12.4_
