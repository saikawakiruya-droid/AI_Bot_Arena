# tests/live-arena

`live-arena` ノードのテスト。プロジェクトから独立して分離できるよう、テストはこのフォルダに置く。

## 実行方法

リポジトリのルートで:

```
python -m unittest discover -s tests/live-arena -p "test_*.py"
```

ファイルを絞るときは `-p "test_bootstrap*.py"` のように指定する。

## 共通部品(`helpers.py`)

- 読み込みパスの設定: `live-arena`・`play-console`・契約・両モック・ダミーエージェントのフォルダを `sys.path` に足す。各テストは最初に `import helpers` する。
- `GatedAgent`: テストが応答のタイミングを決められるテスト用エージェント。`decide(obs)` は `release(action)` されるまで戻らない(`release(error=...)` で例外)。`wait_called(n)` で n 回目の呼び出しを待てる。

## 範囲

| ファイル | 確かめること |
|---|---|
| `test_bootstrap.py` | パッケージの import で play-console・両エンジン・ダミーエージェントを読み込める、起動スクリプト、`.gitignore`、README、`GatedAgent` |
