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
| `test_config.py` | 速度表(1x=5tick/秒、既定 1x)、試合設定の検証、存在しない名前・自分のPC以外の URL の日本語エラー |
| `test_clock.py` | テスト用時計(期限つきの待ちは時刻を進めて即座に戻る、期限なしは起こされるまで戻らない)と壁時計 |
| `test_texts.py` | 観戦者視点(先手/後手)の日本語: 全イベント種別・行動・判断(誰が決めたか)・介入・由来・結果、play-console と同じ名前・無効理由・盤面、状態の行 |
| `test_causality.py` | 判断の処理中のイベントはその判断へ、後の tick のイベントは由来の行動番号から判断へ、由来なし・未登録は「行動に由来しない」 |
| `test_logbook.py` | 連番(1から欠けなし)、指定番号より後の取り出し、購読者の呼び出し、別スレッドからの読み取りとの競合なし |
