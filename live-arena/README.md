# live-arena

開発者が自分のPC上で、にゃんこ型・クラクラ型の試合を1tickずつ進めながらブラウザで観戦し、ログを「行動 → その行動によって起きたイベント」のつながりで追い、陣営ごとにエージェントの判断へ介入するための観戦・操作環境。

- 仕様: `.kiro/specs/live-arena/`(requirements.md / design.md / tasks.md)
- 試合の結果(勝敗・状態・行動の有効/無効)はエンジンだけが決める。Live Arena は進め方(速さ・待ち方・誰が判断するか)と、見せ方・記録だけを担う。

## ローカル専用・認証なし

- **認証はありません。** 127.0.0.1(このPC)でだけ待ち受け、それ以外のアドレスからの接続は受け付けない。
- ネットワーク越しに公開しないこと。外部エージェントの URL も 127.0.0.1 / localhost だけを指定できる。

## 依存

- Python 3.10+ の標準ライブラリのみ
- `arena-interface`(契約の検証・リプレイ・HTTP エージェント)
- `game-battlecats/mock`、`game-clash/mock`(エンジン)
- `agent-loop/mock`(ダミー方針・ダミーエージェント)
- `play-console` の公開部品(ゲーム定義、日本語のメッセージ、操作一覧と入力の解釈、文字の盤面)。play-console のコードは変更しない
- 依存の向き: 契約 → エンジン → play-console → live-arena(逆向きの import はしない)

`live_arena` パッケージを import すると、`live_arena/bootstrap.py` がリポジトリのルートを探し、上のフォルダを `sys.path` に足す。

## 起動方法

リポジトリのルートで:

```
python live-arena/live.py [--port 8780] [--out <保存先>]
```

または `live-arena/` で `python -m live_arena`。起動後に表示されるアドレス(`http://127.0.0.1:<port>/`)をブラウザで開く(サーバーと画面は実装中)。

試合ログとリプレイの既定の保存先は `live-arena/runs/`(git 管理外)。

## 構成

| ファイル | 役割 |
|---|---|
| `live.py` | 起動スクリプト |
| `live_arena/__init__.py` | パッケージの入口(`main` を公開) |
| `live_arena/__main__.py` | `python -m live_arena` の入口 |
| `live_arena/bootstrap.py` | リポジトリのルートを探して play-console と各ノードを読み込めるようにする |
| `live_arena/cli.py` | 引数の解釈と起動表示 |

## テスト

テスト置き場は `tests/live-arena/`(説明は `tests/live-arena/README.md`)。リポジトリのルートで:

```
python -m unittest discover -s tests/live-arena -p "test_*.py"
```
