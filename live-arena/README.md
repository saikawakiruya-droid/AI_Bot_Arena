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
| `live_arena/config.py` | 試合設定の型(MatchConfig など)・速度表・JSON からの検証(日本語のエラー) |
| `live_arena/clock.py` | 時刻と待機の差し替え口(RealClock / テスト用 FakeClock) |
| `live_arena/games.py` | ゲームごとの部品の束(play-console のゲーム定義 + エンジンの `Match`) |
| `live_arena/texts.py` | 観戦者視点(先手/後手)の日本語の文言・盤面・状態の行 |
| `live_arena/causality.py` | イベントの由来(行動番号)→ 判断の ID の結び付け |
| `live_arena/logbook.py` | ログ帳(連番・履歴・購読者) |
| `live_arena/agents.py` | エージェントの非同期呼び出し(陣営ごとのスレッド)と設定からの組み立て |
| `live_arena/decisions.py` | 判断の確定手続き(同期・リアルタイム、エージェント・人間・承認、予約、指示メモ) |
| `live_arena/session.py` | 1試合の判断・適用・記録・介入の束ね(ArenaSession)。判断の記録と由来つきのイベントを発生と同時にログへ書く |
| `live_arena/broker.py` | リアルタイム配信の中継(SSE の接続ごとの送信・再送・状態フレームのまとめ) |

## テスト

テスト置き場は `tests/live-arena/`(説明は `tests/live-arena/README.md`)。リポジトリのルートで:

```
python -m unittest discover -s tests/live-arena -p "test_*.py"
```
