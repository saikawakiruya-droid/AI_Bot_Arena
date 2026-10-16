# 対戦実行基盤(runner)

- 階層: 子(ルート `AI_Bot_Arena` の配下)
- フォルダ: `runner/`
- spec名: `runner`(`.kiro/specs/runner/`)
- 依存: `arena-interface`, `game-battlecats-mock`(と `game-clash` のモック。本物のクラクラ型のエンジン `clash_engine`・既定ボット `clash_bots` は選ばれたときだけ読み込む)
- 着手順(Wave): 3
- テスト置き場: `tests/runner/`(プロジェクトから独立。READMEを置く)
- 状態: 実装済み(Docker の実地テストは Docker の導入後に確かめる)。パッケージ `runner/arena_runner/`、入口 `python runner/run.py`、保存先 `runner/data/` は git 管理外

## 役割
対戦実行基盤。(1) sandbox: AI生成のスクリプト型ボットを Docker のコンテナの中だけで安全に実行 (2) tournament: 複数ボットを複数の相手・シナリオ・乱数シード・両陣営の位置で対戦 (3) evaluator: 勝率(95%区間つき)・与ダメージ・資源の効率・無効行動率・異常の率を集計し、修正前後のボットを同じ条件で比べて採用/却下を判定。ゲームエンジンとはエンジンの公開API(`run_match`・`Scenario`・`SCENARIOS`・`catalog`)と arena-interface の形式だけでやり取りする。

## ボットの種類と実行場所
| 種類 | 表記 | 実行場所 |
|---|---|---|
| 組み込みボット(リポジトリ内の信頼できるコード) | `builtin:rush@1` | runner と同じプロセス。Docker は不要 |
| AI生成スクリプトボット(版として保存した Python のソース) | `script:my_bot@3` | Docker のコンテナの中だけ。Docker が使えなければ1試合も始めずに拒否する |

AI生成スクリプトを同じプロセスで動かす設定・引数・切り替えはない。ソースは `decide(obs)` 関数か、`decide` を持つ `Bot` クラスを定義する。

## Docker の準備(AI生成スクリプトボットを動かすとき)
1. Docker Desktop を導入する(https://www.docker.com/products/docker-desktop/ 。Windows では WSL2 バックエンドを使う設定にする)
2. Docker Desktop を起動し、起動が終わるまで待つ
3. 実行用イメージを取得する: `docker pull python:3.12-slim`(runner はイメージを自動で取得しない)
4. `python runner/run.py check` で「使用可能」と表示されることを確かめる

`check` は「Docker 未導入」「Docker は導入済みだがエンジンが動いていない」「実行用イメージが未取得」「使用可能」のどれかと次の操作を表示する(外部への通信をせず、10秒以内に終わる)。組み込みボットだけの対戦は Docker が無くても実行できる。

## コマンド(リポジトリのルートで実行)
| コマンド | 内容 |
|---|---|
| `python runner/run.py check` | Docker の状態と次の操作 |
| `python runner/run.py register <bot> <file.py> [--parent N] [--note TEXT]` | AI生成スクリプトのソースを版として登録(同じ内容なら既存の版を返す) |
| `python runner/run.py versions <bot>` | 版の一覧・採用中の版・評価と判定の履歴 |
| `python runner/run.py tournament --game G --bots REF... [--scenarios ...] [--seeds ...]` | 総当たり(すべての組 × シナリオ × シード × 両陣営)。既定はそのゲームの全シナリオ、シード 1 2 3 |
| `python runner/run.py evaluate --game G --after REF [--before REF] [--conditions PATH]` | 修正前後の評価と採用判定。`--before` を省くと採用中の版。条件の組の既定は `runner/conditions/<game>.json` |
| `python runner/run.py adopt <decision_id>` | 採用と判定された版を採用中の版にする |

共通のオプション `--data-dir DIR` で保存先(SQLite とリプレイ、既定 `runner/data/`)を変えられる。成功は要点を日本語で表示して終了コード0、引数の誤りや拒否は原因と次の操作を表示して2、想定外の問題は1で終わる。

例:
```
python runner/run.py tournament --game battlecats --bots builtin:rush@1 builtin:eco@1 --scenarios basic --seeds 1 2
python runner/run.py register my_bot my_bot.py --note "最初の版"
python runner/run.py evaluate --game battlecats --after script:my_bot@2 --before script:my_bot@1
```

## 組み込みボットとエンジンの割り当て
組み込みボットは `builtin:<名前>@<版>` で指定する。動作を変えたら版を上げる。

| ゲーム | 名前(版) | 内容 |
|---|---|---|
| battlecats | `idle`・`rush`・`eco`・`random`(1) | モック向けの基準ボット |
| clash | `idle`・`turtle`・`raider`(1) | モック向けの基準ボット |
| clash | `classic_rush`・`classic_turtle`・`classic_eco`・`classic_balanced`・`classic_rule`(1) | 本物のクラクラ型の既定ボット(`clash_bots` の `rush`・`turtle`・`eco`・`balanced`・`rule_sample`)。選ばれたときだけ読み込む。本物のエンジン向け |

使うエンジンは任意の `runner/config.json` で割り当てる(既定はモック)。本物のクラクラ型のエンジンで `classic_*` を対戦させる例:
```
{"engines": {"clash": "clash_engine"}}
```
```
python runner/run.py tournament --game clash --bots builtin:classic_rush@1 builtin:classic_turtle@1 --scenarios basic --seeds 1 2
```
割り当てたモジュールが公開名(`run_match`・`Scenario`・`SCENARIOS`・`catalog`)を持たなければ、試合を始めずに拒否する。条件の組(`runner/conditions/clash.json`)の相手はモック向けの基準ボットなので、本物のエンジンで評価するときは `classic_*` を相手にした条件の組を `--conditions` で渡す。

## 評価条件と判定
- 条件の組(`runner/conditions/<game>.json`)は開発用と未使用条件(評価専用)を分け、相手は固定の版で書く。シードの重なり・空の一覧・名前だけの相手は読み込まない
- 未使用条件の試合は、リプレイもイベントも保存せず、集計の数値だけを返す。同じ未使用条件を使った評価が決めた回数を超えると、入れ替えを勧める警告を出す
- 採用: 未使用条件の得点の差(修正後 − 修正前)の95%区間の下限が0より大きく、無効行動率と異常の率が許容内。満たさなければ却下(理由をすべて表示。開発用だけの改善は「過学習の疑い」)。打ち切り・対の不足・ルールの値の指紋の不一致は判定不能
- 上限(既定): 1回あたり最大500試合・1800秒・並行数1、コンテナ内のボットの判断ごとの制限時間1秒・1試合の考える時間の合計30秒・起動30秒

## 隔離の内容
AI生成スクリプトボットは1試合の1陣営ごとに新しいコンテナで動かし、次の引数で起動する。
- `--network none`(ネットワークなし)
- `--read-only` と容量つきの一時領域 `--tmpfs /tmp`(書き込みは一時領域だけ)
- `--memory` / `--memory-swap` / `--cpus` / `--pids-limit`(メモリ・CPU・プロセス数の上限)
- `--cap-drop ALL`、`--security-opt no-new-privileges`、`--user 65534:65534`(管理者でない利用者、追加の権限の取得の禁止)
- マウント・ポート・特権は使わない。コンテナに渡すのは受け渡しプログラム(`harness/bot_host.py`)とボットのソース(標準入力)だけ
- コンテナには実行ごとの ID と起動の時刻のラベルを付け、試合の終わりと実行の終わりにその実行のものを停止・削除する
- 実行の開始時の残骸の掃除は、同時に動いている別の実行のコンテナを消さないよう、終了済みのものと、起動の時刻がどの実行の最大の長さ(実行時間の絶対の上限 + 起動 + 考える時間、さらに1時間の余裕)より古いものだけを消す
- コンテナが要求されていない行を出し続けた(受け渡しのキュー64行・1回の判断で16行を超えた)ときは、出力の氾濫として止める

## 隔離の限界
- コンテナはホストのカーネルを共有する(Docker Desktop では WSL2 の仮想マシンのカーネル)。カーネルの脆弱性を突く攻撃は防げない。より強い隔離(gVisor・仮想マシンごとの実行など)は将来の選択肢とする
- 資源の上限はコンテナ単位で、Docker Desktop の仮想マシン全体の資源は Docker Desktop の設定に従う
- 行動の形の検証はエンジンが行う。runner はボットの応答の大きさ・時間・連番だけを確かめる

## 位置づけ
- game-battlecats / game-clash / agent-loop が共有する部品。エンジンや agent-loop の内部には依存しない
- agent-loop は、AI生成コードを実行する前に runner の窓口(`arena_runner.ArenaRunner`)を使う
- モック(孫)は置かない。開発は両ゲームのモックを相手に行う。使うエンジンは任意の `runner/config.json`(`{"engines": {"battlecats": "<モジュール名>"}}`)で本物に差し替えられる

## ルール
- 他ノードとのやり取りは `arena-interface` の形式だけを使う
- 作業の会話ログは `docs/conversation_log/`、意思決定は `docs/decisions.md`(ルート)に残す
