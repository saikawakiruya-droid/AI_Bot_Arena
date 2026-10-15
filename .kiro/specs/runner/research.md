# Research & Design Decisions

## Summary
- **Feature**: `runner`
- **Discovery Scope**: New Feature(セキュリティに関わるため full discovery)
- **Key Findings**:
  - 両エンジンのモックは同じ公開API(`run_match(bots, scenario)`・`Match`・`SCENARIOS`・`Scenario`(dataclass、`seed` を持つ)・`catalog(scenario)`)を持つ。`run_match` はボットの `decide` の例外を `bot_error` として記録し待機に置き換えるため、サンドボックスの異常は「例外を投げる」だけでエンジンの既存の経路に乗る
  - 試合のサマリーの `invalid_action_rate` と `action_count` は両陣営の合計で、陣営ごとの値は無い。陣営ごとの無効行動率と使った資金は、`run_match` のフック `on_action_result`(`valid`・`money_before`・`money_after` を含む)で集める必要がある
  - Docker の基本的な硬化(`--network none`・`--read-only`+`--tmpfs`・`--cap-drop ALL`・`no-new-privileges`・`--pids-limit`・`--memory`・`--cpus`・非root)は定番の組み合わせだが、ホストのカーネルを共有するため完全な隔離ではない(より強い隔離は gVisor・VM)

## Research Log

### エンジンの公開APIと評価に使える値
- **Context**: runner はエンジンの内部に依存せず、モック→本物の差し替えに耐える必要がある
- **Sources Consulted**: `game-battlecats/mock/battlecats_mock/engine.py`、`game-clash/mock/clash_mock/engine.py`、`arena-interface/arena_interface/{validate,replay}.py`
- **Findings**:
  - `run_match(bots, scenario)` は `scenario` に名前か `Scenario` を受け取る。シードの差し替えは `dataclasses.replace(SCENARIOS[name], seed=s)` で、他の値を変えずにできる
  - `MatchResult.summary` は `winner`(None/0/1)・`damage_dealt`(2要素)・`ticks`・`seed` を持つ。`MatchResult.replay()` は arena-interface の検証済みリプレイ行を返す
  - フック: `on_action_result(result)`(tick, player, action, valid, reason, money_before, money_after, events, action_seq)。陣営ごとの行動数・無効数・使った資金(`money_before - money_after` の正の部分)を正確に数えられる
  - `catalog(scenario)` はルールの値の辞書を返す。これを正規化 JSON にしてハッシュを取れば「ルールの値の指紋」になる
- **Implications**: runner はボットを包む記録係(SeatRecorder)を `run_match` に渡し、エンジンの変更を要さない。`Match` は v1 では使わない(`run_match` で足りる。打ち切りは試合の外で行う)

### コンテナ隔離の方式
- **Context**: ユーザーの決定で AI生成スクリプトは Docker で隔離する。現PCは Docker 未導入(Windows。WSL の Ubuntu は外付けドライブ上で未接続)
- **Sources Consulted**: Docker の硬化の解説(下記 References)、Docker CLI の `run` のオプション
- **Findings**:
  - `docker run --rm -i --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=16m --memory 256m --memory-swap 256m --cpus 1 --pids-limit 64 --cap-drop ALL --security-opt no-new-privileges --user 65534:65534` が定番の組み合わせ
  - カーネル共有のため、カーネルの脆弱性による脱出は防げない。Windows の Docker Desktop は WSL2 の軽量VMの中でコンテナを動かすため、ホストの Windows からはさらに1層離れる
  - Windows ではバインドマウントのパス変換・共有設定が問題になりやすい。マウントを使わずに、受け渡しプログラムを `python -c` の引数で、ボットのソースを標準入力の最初の行で渡せば、PC上のファイルを1つもコンテナに見せずに済む
- **Implications**: コンテナは「1試合の1陣営ごと」、やり取りは標準入出力の JSON 行、マウントなし、と決めた(Design Decisions)

### Docker の有無の判定
- **Findings**: 未導入は `docker` コマンドが PATH に無いこと、エンジン停止は `docker version --format {{.Server.Version}}` の失敗、イメージ未取得は `docker image inspect <image>` の失敗で区別できる。いずれも外部通信なし。イメージの自動取得(pull)はネットワークを使い時間も読めないため行わず、取得コマンドを案内する
- **Implications**: 判定は外部コマンドの実行部品を差し替え可能にし、Docker の無いPCでも全分岐をテストする

### 統計(信頼区間と採用判定)
- **Findings**:
  - 割合の95%信頼区間は、試合数が少なくても範囲外にならない Wilson のスコア区間が適する。引き分けを0.5とする得点率には、成功数を「勝ち+0.5×引き分け」とした近似で同じ式を使う(近似であることを明記)
  - 改善前後の比較は、同じ条件(相手の版・シナリオ・シード・陣営の位置)ごとの得点の差を取る対応のある比較にすると、条件のばらつきが打ち消され少ない試合数で判定できる。差の平均の95%区間は正規近似(平均 ± 1.96 × 標準偏差 / √n)
  - ハッカソンの記録: ローカルの相手に90%でも実戦の強い相手には0%。相手の母集団の固定と未使用条件が必要
- **Implications**: 採用は「未使用条件の差の下限 > 0」を必須とし、開発用だけの改善は「過学習の疑い」として却下する

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| 層状(型→設定→アダプタ→実行→集計→窓口→CLI) | 依存を一方向にし、コンテナ実行を差し替え可能な部品にする | 偽の部品でテストしやすい。エンジン差し替えが局所 | 層が増える | 採用 |
| エンジンごとに runner を分ける | ゲームごとに対戦・評価を持つ | 単純 | 重複。brief の問題そのもの | 不採用 |
| agent-loop にサンドボックスを置く | 改善ループの内部で実行 | 部品が少ない | D-006 で却下済み(依存の向きが歪む) | 不採用 |

## Design Decisions

### Decision: コンテナの単位は「1試合の1陣営ごと」
- **Alternatives Considered**:
  1. 判断ごとに新しいコンテナ — 起動に1秒前後かかり、1試合で数十回の判断があるため遅すぎる
  2. 1試合に1つ(両陣営を同じコンテナ) — 両ボットが同じプロセス空間・一時領域を共有し、相手の妨害や盗み見ができる
  3. 評価全体で1つを使い回す — 一時領域を通じて試合間で情報を持ち越せる(過学習・不正の温床)
- **Selected Approach**: 1試合の1陣営ごとに `docker run --rm -i` で起動し、試合の終わりに必ず止めて削除する
- **Rationale**: 隔離と性能の釣り合い。試合ごとに状態が初期化されるため、決定的なボットの再現性も保てる
- **Trade-offs**: 1試合あたり2回のコンテナ起動(数秒)。評価の試合数の上限で総時間を抑える

### Decision: やり取りは標準入出力の JSON 行(マウントなし)
- **Alternatives Considered**:
  1. ソケットのマウント(Unix ドメインソケット) — Windows のホストと WSL2 内のコンテナの間で共有しにくい。マウントが必要
  2. HTTP(POST /decide) — コンテナにネットワークが必要になり `--network none` と矛盾
  3. 共有ディレクトリにファイルを置いて受け渡す — 書き込み可能なマウントが必要
- **Selected Approach**: 受け渡しプログラム(runner 同梱、標準ライブラリのみ)を `python -I -u -c <source>` で起動。最初の行でボットのソースを受け取り、準備完了を返し、以後1行1メッセージで観測と行動をやり取りする。ボットの `print` は標準エラーに逸らす
- **Rationale**: ネットワークもマウントも不要。プロセスの終了がそのまま異常の検出になる
- **Trade-offs**: 1行の大きさに上限が必要(64 KiB。arena-interface の `MAX_BODY` に合わせる)

### Decision: Docker の操作は CLI(subprocess)で行う
- **Alternatives Considered**: Docker SDK for Python(docker-py) — 追加の依存。steering は標準ライブラリ中心
- **Selected Approach**: `subprocess` で `docker` コマンドを呼ぶ。実行部品(CommandRunner)を差し替え可能にする
- **Trade-offs**: 出力の解釈を自前で行う(扱うのは終了コードと1行の版文字列だけなので小さい)

### Decision: 版と評価の保存は SQLite
- **Alternatives Considered**: JSON ファイル(版ごと・評価ごとのファイル) — 単純だが、連番の採番・重複の検出・採用中の版の切り替えを原子的に行うのに自前のロックが必要
- **Selected Approach**: 標準ライブラリの `sqlite3`。1つの操作を1トランザクションにする。保存先は `runner/data/`(git 管理外)
- **Rationale**: steering の技術候補(対戦履歴・ボット版管理に SQLite)と一致。途中で止まっても壊れた記録を残さない(10.5)
- **Trade-offs**: 中身を直接見るのにツールが要る → CLI の一覧コマンドで補う

### Decision: 未使用条件の詳細は保存しない
- **Selected Approach**: 未使用条件の試合はリプレイ・イベントを保存せず、陣営ごとの数値だけを記録する。評価の報告にも数値の集計だけを入れる。利用回数を数え、既定20回を超えたら入れ替えを勧める
- **Rationale**: 改善ループが未使用条件の中身を見られると、それに合わせた修正(未使用条件への過学習)が起こる

### Generalization / Build vs Adopt / Simplification(synthesis)
- **Generalization**: 「総当たり」「挑戦者×相手」「改善前後の比較」はすべて「対戦の組(2つの版)× シナリオ × シード × 陣営の位置」の展開で表せる。対戦計画は1つの形(MatchSpec の並び)に統一し、比較はその上の集計として作る
- **Build vs Adopt**: 隔離は Docker を採用(自作しない)。統計は式が短く依存を増やさないため自作(scipy などは入れない)。保存は sqlite3(標準)
- **Simplification**: ELO・トーナメント表(勝ち抜き)・試合中の外部打ち切り(`Match` の利用)・結果のキャッシュの再利用は入れない。偽のコンテナ部品は本体に置かずテスト側に置き、本番で選べないようにする

## Risks & Mitigations
- カーネル共有による脱出 — 非root・権限の削除・no-new-privileges・ネットワークなし・マウントなしで攻撃面を減らす。Docker Desktop の VM の層もある。より強い隔離(gVisor 等)は将来の選択肢として README に記す
- コンテナの取り残し — 起動時に識別用のラベルを付け、試合の終わりと runner の終了時に削除。実行の開始時にラベルつきの残骸を掃除する
- 未使用条件の漏れ(条件ファイルはリポジトリにある) — AI生成コードはコンテナ内でリポジトリを見られない。改善ループへの報告に未使用条件の内容を含めない
- 標準入出力の詰まり — 読み取り・標準エラーの吸い出しを別スレッドで行い、標準エラーは末尾 4 KiB だけ保持する
- Docker の無いPCでの品質 — 隔離以外のすべてを偽の部品でテストし、Docker の実地テストは Docker の導入後に実行する

## References
- [How to sandbox an MCP server with Docker: --network none](https://dev.to/edison_flores_6d2cd381b13/how-to-sandbox-an-mcp-server-with-docker-network-none-is-your-best-friend-3p97) — ネットワーク遮断と read-only + tmpfs の組み合わせ
- [Use Podman to sandbox untrusted code](https://oneuptime.com/blog/post/2026-03-18-use-podman-sandbox-untrusted-code/view) — pids-limit によるフォーク爆弾対策
- [Docker security best practices](https://oneuptime.com/blog/post/2026-02-02-docker-security-best-practices/view) — cap-drop ALL と no-new-privileges、既定の seccomp を維持
- `docs/references/gamebot_hakkason_arvines.md` — 評価条件と過学習の教訓
- `docs/decisions.md` D-006 — runner をノードとして置く理由
