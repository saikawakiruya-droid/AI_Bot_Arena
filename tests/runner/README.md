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
| `test_games.py` | エンジンの窓口: 両エンジンのモックのシナリオの一覧、シードだけの差し替え、未知のゲーム・シナリオの日本語エラー(選べる値つき)、ルールの値の指紋の安定と違い、公開名だけでの利用と別モジュールへの差し替え |
| `test_builtin_bots.py` | 組み込みボットの登録表: にゃんこ型・クラクラ型の各ボットが両陣営で最後まで対戦できる、固定の版、乱数ボットの再現性、未登録の名前・版の日本語エラー(選べる名前つき)、実行時の追加登録 |
