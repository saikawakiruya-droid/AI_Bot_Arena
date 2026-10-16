# 意思決定記録

形式: 日付・決定内容・理由・検討した代替案。新しいものを下に追記する。

## D-001 (2026-10-15) spec の名前とスコープ
- **決定:** フィーチャー名は `ai-agent-improvement-loop`。スコープは「実AI接続 → 試合中の判断 → 試合後のログ分析・ボット修正 → 再対戦評価」(ロードマップの Phase 2〜3 相当)
- **理由:** 引き継ぎ資料の「次の優先タスク」がこのループ全体を指しているため
- **除外:** 可視化(Phase 4)、クラクラ型(Phase 5)、Minecraft統合(Phase 6)は別の spec とする
- **代替案:** プロジェクト全体を1つの spec にする案。範囲が広すぎるため見送り

## D-002 (2026-10-15) spec の置き場所
- **決定:** `AI_Bot_Arena/.kiro/` に置く。`cc_space/.kiro/settings/` のテンプレート一式をコピーし、作成済みの spec を `cc_space/.kiro/specs/` から `AI_Bot_Arena/.kiro/specs/ai-agent-improvement-loop/` へ移動した
- **理由:** ユーザーの指示(このディレクトリから `.kiro` を見たい)。当初は `AI_Bot_Arena/` に `.kiro` が無く、`cc_space` 直下に暫定で作成していた
- **代替案:** `cc_space` 直下のまま使う案。プロジェクト単位で完結させたいため見送り
- **注意:** `cc_space/.kiro/settings/` のテンプレートは残してあり、二重管理になる。テンプレートを更新する場合は両方を確認する

## D-003 (2026-10-15) 会話ログ・意思決定の記録を cc_space 共通ルールにする
- **決定:** `cc_space/CLAUDE.md` に共通ルールを追加する
  - セッション開始時に会話ログと `decisions.md` を確認する
  - ログは `<プロジェクト>/docs/conversation_log/YYYY-MM-DD.md`(1日1ファイル)
  - 意思決定は `docs/decisions.md`、調査記録は `docs/research/`
  - 記録は要点中心。生ログが必要なプロジェクト(`characer` など)は固有ルールに従う
- **理由:** 既存のルールが `works/cordection`・`works/fly_in`・`docs/` 配下の vault などプロジェクト単位でしか無く、新規プロジェクト(AI_Bot_Arena)に適用されなかったため。`~/.claude/projects/` の履歴や Discord 転送はプロジェクトフォルダ外にある
- **代替案:** AI_Bot_Arena だけに `CLAUDE.md` を作る案。他のプロジェクトでも再発するため見送り

## D-004 (2026-10-15) プロジェクトの親子孫構造
- **決定:** ルート `AI_Bot_Arena` の下に6つの子(arena-interface, game-battlecats, game-clash, agent-loop, minecraft-world, integration)を置き、game-battlecats / game-clash / agent-loop / minecraft-world にはそれぞれ孫として `mock/` を置く。各ノードを独立した spec とし、`.kiro/steering/roadmap.md` に依存順(Wave 1〜5)で記載した
- **理由:** ゲーム構築・Minecraftワールド・AIプレイを独立して進め、結合前にモックで単体検証できるようにするため。クラクラ型(タワーストラテジー)は独立した子としたが、戦闘エンジンの再利用のため game-battlecats に依存させた
- **補足:** 既存の spec `ai-agent-improvement-loop` は名前を変えず agent-loop ノードの spec として使う。`arena-interface` は、全ノードの境界を固定する契約として最初に作る。`integration` は本実装の後
- **代替案:** 3分割(ゲーム/Minecraft/AI)のみで、クラクラ型を game の中に含める案。ゲームの種類ごとに進行が異なるため、分離を選んだ
- **状況:** 骨組み(README・brief・roadmap)のみ。コードと spec の本文は未作成

## D-005 (2026-10-15) 外部プロジェクトの記録を参考資料にする
- **決定:** `works/gamebot_hakkason_arvines`(AI bot対戦ハッカソンの参加記録)を、`docs/references/gamebot_hakkason_arvines.md` に要約し、元資料へは cc_space からの相対パスで案内する。元資料はコピーしない
- **理由:** ボット作成→対戦→ログ分析→改善を実際に回した実績があり、改善サイクル・評価条件・ルールのずれなどの知見が使える。コピーすると二重管理になり、資格情報(APIキー)が混入する恐れがある
- **代替案:** 元資料を `AI_Bot_Arena/docs/` にコピーする案。上記の理由で見送り

## D-006 (2026-10-15) 子プロジェクト runner を追加
- **決定:** 対戦実行基盤(sandbox・tournament・evaluator)を子 `runner` として追加する。モック(孫)は置かない。依存は arena-interface と game-battlecats-mock。Wave 3
- **連動して変更:** ai-agent-improvement-loop が runner に依存するため Wave 3 → 4 に移動。integration も runner に依存
- **理由:** サンドボックスは script bot の実行と agent-loop の双方に必要で、agent-loop 内に置くと依存の向きが歪むため。引き継ぎ資料の構成案(`runner/`)にも沿う
- **代替案:** agent-loop にサンドボックスと評価、integration にトーナメントを入れる案(見送り)

## D-007 (2026-10-15) P0 の実施内容
- **v0.1:** ZIP を `game-battlecats/v0_1_import/` に展開し、基準として保持(変更しない)。検証結果は `docs/research/2026-10-15_v0_1_verification.md`。ログは生成物のため `.gitignore` に追加
- **steering:** `.kiro/steering/` に product.md / tech.md / structure.md を作成(`roadmap.md` は既存)
- **git:** `AI_Bot_Arena/` で `git init -b main` し、ローカルの `user.name` を GitHub のユーザー名に設定。`user.email`(noreply)はGitHubのユーザーIDが必要なため**未設定**。初回コミットと `develop` ブランチ作成は、設定後に行う
- **理由:** 作者情報はリポジトリ単位でnoreplyに設定する方針(`CLAUDE.md`)。IDを推測で入れない

## D-008 (2026-10-15) 人間プレイ用コンソール play-console と開発の進め方
- **決定:** ゴール「各ゲームを疑似的に遊んで、ユーザー操作の内容がわかる状態」に向け、子 `play-console` を追加する(依存: arena-interface と4つのモック)。人間もボットの一種(`decide`)として差し込み、表示は観測・イベント・行動結果から作る。ゲームルールはコンソールで再計算しない
- **進め方:** 管理エージェント(メイン)はサブエージェントの管理に専念し、spec 作成と実装は kiro 系スキル(spec-init/requirements/design/tasks、kiro-impl、kiro-review)の手順に沿ってサブエージェントに任せる。タスクは4グループに分け、GitHub Issue(#1〜#4)、作業ブランチ `feature/play_console_g<N>`、worktree(`cc_space/AI_Bot_Arena_worktrees/g<N>`)をグループごとに使う。各グループは実装 → 独立レビュー → `feature/playable_games` へマージ。`develop` へのマージはユーザーの許可を得てから
- **GitHub:** `saikawakiruya-droid/AI_Bot_Arena` を private で作成(ユーザー承認済み)。作者情報はリポジトリ単位で noreply に設定
- **補足:** ユーザーから示された別名 `arai-0763` は GitHub 上で見つからなかった(ユーザー本人のものとのこと)。現時点では設定に使わない

## D-009 (2026-10-15) 子プロジェクト live-arena(ローカルサーバーでの観戦・介入)
- **決定:** 子 `live-arena` を追加する。127.0.0.1 だけで待ち受ける標準ライブラリの Web サーバーと、1ページの観戦・操作画面。試合はサーバー内の1本のスレッドで壁時計に合わせて進める(1倍 = 5 tick/秒、0.5〜4倍と最速、一時停止・コマ送り・次の判断点まで)。速さは見せ方だけを変え、結果は変えない
- **判断の待ち方:** 同期(全員の応答を待つ)とリアルタイム(次の判断点までに届かなければ待機。遅れた応答は遅延つきでログに残して捨てる)
- **介入:** 陣営ごとに操作者を「エージェント / 人間 / エージェント+承認」から選び、試合中に切り替えられる。承認は「承認 / 差し替え / 待機に変更」、期限切れ時の扱いは設定可。行動の予約、エージェントへの指示メモ(観測の `operator_notes`)
- **ログ(ユーザー要望):** イベントに由来(`cause`: 原因となった行動の番号とユニット・建物ID)を持たせ、イベントが起きた時点で、元の行動(誰が決めたか)の下に表示する。行動に由来しないイベントは区別する。時系列と行動ごとの表示を切り替える
- **エンジン:** 両モックに段階実行の試合オブジェクト `Match` を用意し、`run_match` はその利用者にした(試合のループは1か所)。既存の結果・指紋は不変
- **進め方:** play-console と同じく、Issue(#5〜#8)・worktree・kiro 手順のサブエージェント・独立レビュー。Wave A/B/C の各レビューの指摘は修正済み。機能全体の検証は GO
- **代替案:** ターミナル版の拡張(リアルタイム表示と介入が難しい)、外部ライブラリ(FastAPI など)の導入(標準ライブラリのみの方針のため見送り)

## D-010 (2026-10-15) AI生成スクリプトの隔離に Docker を使う
- **決定:** runner のサンドボックスは Docker で隔離する(ユーザー決定)。Docker が無い環境では AI 生成コードを実行しない。組み込みの信頼できるボットはプロセス内で動かしてよい。Docker が必要なテストは、Docker が無いと自動で飛ばす
- **現状:** この PC では Windows 側に Docker が無く、WSL(Ubuntu)の仮想ディスクがある D: ドライブも未接続のため、Docker を使った実行の確認はまだできない
- **代替案:** 別プロセス+資源制限(手軽だが隔離が弱い)。ユーザーが Docker を選択
- **同時に着手:** game-battlecats の本実装(#12)、arena-interface の正式な spec 化(#11)、runner(#13)、live-arena の最終レビュー提案への対応(#14)
- **補足:** マージ済みの作業ブランチは削除した(ユーザー許可)。`develop` へのマージは引き続き許可待ち

## D-011 (2026-10-16) にゃんこ型の本実装・契約 0.2・runner の完了
- **契約:** arena-interface を正式化し、版の方針を定めた(省略可能な項目の追加は版を変えない/選べる値の追加はマイナー/既存項目の変更・削除はメジャー)。にゃんこ型の本実装で無効理由 `spawn_cooldown` などを足したため 0.1 → 0.2。読み手は 0.0〜0.2 を受け付ける
- **にゃんこ型の本実装:** 戦闘は tick 開始時の状態から同時に解決(先手・後手の有利なし)、シードで固定した乱数、ユニット種類ごとの召喚クールタイム。バランスはルールの値(レーン 100→40、剣士・盾兵の攻撃力)の調整だけで、引き分け 0%・全ボットに勝ちと負けがある状態にした。play-console と live-arena で本物とモックを選べる(既定はモック)。スキル発動は契約の変更が必要なため対象外
- **runner:** Docker で隔離する(D-010)。Docker が無いと AI 生成コードは実行しない。総当たり・評価(未使用条件での改善の 95% 信頼区間が 0 超で採用)・SQLite の版管理・CLI。Docker の実地テストは導入後
- **進め方:** これまでと同じく Issue(#11〜#14)・worktree・kiro 手順のサブエージェント・独立レビュー。各レビューの指摘は修正済み

## D-012 (2026-10-16) 従来のクラクラ型を本実装する(game-clash-classic)
- **決定(ユーザー):** クラクラ型は、別セッションで設計中の stronghold ではなく、従来の対戦型2次元マップとして本実装する。にゃんこ型の本実装(対戦型)はそのまま残す
- **spec 名:** 別セッションが `.kiro/specs/game-clash/` を stronghold 用に書き換えているため、衝突を避けて `game-clash-classic` とした。既存のゲームID `clash` の意味は保つ
- **主な設計:** 左右対称の岩があるグリッド、4方向の A*(壁は壊す費用で比較して迂回か突破)、tick 開始時の状態からの同時解決と左右反転した同点の扱い、タウンホールのレベルで収入・軍・建物の上限、兵舎のレベルの合計で同時訓練数、時間切れは壁を除く破壊率。既定のボット rush・turtle・eco・balanced・ルール文。バランスはボットのしきい値の調整だけで達成
- **契約:** 兵舎 `barracks`、理由 `no_barracks`・`building_limit` などを足して 0.2 → 0.3(マイナー)。別セッションの stronghold も版を上げる場合、後から統合する側が 0.4 になる
- **調査で分かったこと:** 後手有利に見えた結果(100試合で後手63勝)はエンジンの偏りではなく、古いしきい値とシードの偶然(現設定で 1000シード 480/519)。ルール文ボットが広いマップの後手で動かない不具合は修正した
- **補足:** 改行コードを LF にそろえ、`.gitattributes` にフォルダごとの規則を足した
- **関連:** Issue #15、作業ブランチ `feature/game_clash_classic`(統合済み)
