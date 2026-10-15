# tests/runner

`runner` ノード(対戦実行基盤)のテスト。プロジェクトから独立して分離できるよう、テストはこのフォルダに置く。

## 実行方法

リポジトリのルートで:

```
python -m unittest discover -s tests/runner -p "test_*.py"
```

ファイルを絞るときは `-p "test_bootstrap.py"` のように指定する。

## Docker が必要なテスト

- Docker が無いPCでも、ほぼすべてのテストが動く。コンテナは偽の部品(`fakes.py`)で代替する。
  - `FakeContainerBackend`・`FakeContainerSession`: 応答・遅延・異常終了・大きすぎる応答をテストが決める。起動の設定と閉じた回数を記録する。`FakeClock` で遅延を実際に待たずに進める。
  - `FakeCommandRunner`: 外部コマンド(`docker ...`)の結果を登録し、呼ばれた引数と制限時間を記録する。
- Docker の実地テスト(`test_docker_live.py`)だけは本物の Docker を使う。Docker が使えない(未導入・停止中・イメージ未取得)ときは `unittest.skipUnless` で理由つきで自動的にスキップされ、その他のテストは実行される。
- 実地テストを動かすには、Docker Desktop を起動し `docker pull python:3.12-slim` を済ませておく。

## 共通部品(`helpers.py`)

- 読み込みパスの設定: `runner`・契約(`arena-interface`)・両エンジンのモックのフォルダを `sys.path` に足す。各テストは最初に `import helpers` する。
- `temp_dir(test)`: テストの終わりに自動で消える一時保存先(`pathlib.Path`)。SQLite やリプレイの保存先に使う。

## 範囲

| ファイル | 確かめること |
|---|---|
| `test_bootstrap.py` | パッケージ・下位フォルダの import、契約と両エンジンのモックの読み込み、エンジンの公開名(`run_match`・`Scenario`・`SCENARIOS`・`catalog`)、ルート探索と sys.path の重複なし、CLI の入口と起動スクリプト、保存先が git 管理外、README |
| `test_settings.py` | 上限の既定値と絶対の上限・正の数でない/上限超過の日本語エラー、サンドボックスの設定の既定値、エンジンの割り当てと設定ファイルでの上書き・壊れた設定ファイルのエラー、版の表記(`builtin:rush@1` / `script:my_bot@3`)の読み書きと不正な表記のエラー、共有の値の型、エラーの文字列が原因と次の操作を含む |
| `test_sandbox_protocol.py` | コンテナ実行の契約(`ContainerBackend`・`ContainerSession`・`CommandRunner`)の操作、偽の部品(`fakes.py`)が契約のすべての操作を満たすこと、本体のパッケージから偽の部品を import できないこと |
| `test_docker_status.py` | Docker の判定の4状態(未導入・停止中・イメージ未取得・使用可能)と日本語の説明・次の操作、各コマンドの制限時間の合計が10秒以内、イメージの取得や外部への通信をしないこと、この PC の実際の状態を例外なく返すこと(Docker が無ければ未導入) |
| `test_docker_args.py` | 起動引数の隔離(ネットワークなし・読み取り専用・容量つきの一時領域・メモリ/CPU/プロセス数の上限・権限の削除・追加権限の禁止・非root・ラベル)とマウント・ポート・特権が無いこと、標準入出力の受け渡し(テストが書いたエコーのプログラムを Python で直接起動: 1行の送受信・制限時間超過・大きすぎる行・相手の終了・標準エラーの末尾・何度でも安全な停止と削除)、ラベルつきの残骸の掃除 |
| `test_bot_host.py` | コンテナ内の受け渡しプログラムを文字列のストリームで動かす: ソースの読み込みと準備完了、`decide` 関数と `Bot` クラスの両方の形、決め方の無いソース・構文エラーの読み込みエラー、連番つきの応答、ボットの例外の報告(200文字に切る)、print が応答の行を壊さない、終了の指示と入力の終わりで止まる、標準ライブラリだけを使うこと、`python -I -u -c` での単独の起動 |
