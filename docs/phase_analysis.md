# 自動開発のためのフェーズ分析

作成: 2026-10-15。対象: AI Bot Arena の親子孫構成(`docs/architecture.md`)を、`/kiro-*` スキルと私(Claude)で自動的に進めるときの工程分析。
ここでの「フェーズ」は開発工程で、引き継ぎ資料のゲーム機能ロードマップ(Phase 1〜6)とは別。対応は末尾の表を参照。

## 1. 全体像

| フェーズ | 内容 | Wave | 自動化度 | 人間のゲート |
|---|---|---|---|---|
| P0 | 基盤整備と前提の確定 | - | 低 | 多い |
| P1 | 契約の固定(arena-interface) | 1 | 中 | 承認必須 |
| P2 | モック4種(並列) | 2 | 高 | 承認は軽め |
| P3 | 本実装3系統(並列): runner / game-battlecats / minecraft-world | 3 | 中 | 設計承認、未決定事項 |
| P4 | ai-agent-improvement-loop と クラクラ型エンジン | 4 | 中 | 設計承認 |
| P5 | 結合・評価 | 5 | 中 | 結果確認 |
| P6 | 自動改善サイクルの運用 | - | 高(ただし安全装置付き) | 修正の採用権限 |

クリティカルパスは `arena-interface → game-battlecats → game-clash → integration`。
`runner` と `minecraft-world` は、モックがあれば `game-battlecats` を待たずに進められる。`agent-loop` の本実装は `runner` を待つ(Wave 4)。

## 2. フェーズ別の分析

### P0 基盤整備と前提の確定
- **目的:** 自動で進めても手戻りしない土台を作る
- **作業:**
  - `git init`、ブランチ(`develop` と `feature/xxx`)、作者情報(noreply)の設定
  - `/kiro-steering` で `.kiro/steering/` を作り、技術スタックと構成の共通前提を固定
  - v0.1 プロトタイプの ZIP を `game-battlecats/` 側へ入手し、内容と動作を検証(引き継ぎ資料の指示)
  - 各 brief(下書き)の確認
- **完了条件:** git 管理下、steering がある、v0.1 の検証結果が `decisions.md` にある
- **自動化できない点:** ZIP の提供、`develop` へのマージ許可、認証情報の用意
- **リスク:** ZIP が見つからないと P3 の `game-battlecats` が詰まる。その場合は P2〜の準備を先に進める

### P1 契約の固定(arena-interface)
- **目的:** 全ノードの境界を決める。ここが揺れると全体が手戻りする
- **決めること:** 観測・行動・イベントログ・状態ログ・リプレイの JSON 形式、ボット定義(ルール型の命令・条件の語彙)、バージョン方針、無効行動・タイムアウトの扱い(元資料ではドキュメントと実挙動がずれた)、2次元(クラクラ型)への拡張余地
- **手順:** `/kiro-spec-init` → requirements → design → tasks を**1つずつ手動承認**で進める。バッチの自動承認は使わない
- **完了条件:** スキーマとサンプルJSONがあり、サンプルがスキーマに通る検証がある。承認済み
- **リスク:** 1次元(にゃんこ型)に寄せすぎて、クラクラ型で作り直しになる。P2 の `game-clash-mock` で早期に検証する

### P2 モック4種(並列)
- **対象:** game-battlecats-mock、game-clash-mock、agent-loop-mock、minecraft-mock
- **手順:** `/kiro-spec-batch` で並列に spec を作り、実装し、`/kiro-review` で確認
- **完了条件:** 各モックがインターフェースの検証を通る。テストが `tests/` に独立してある
- **自動化度が高い理由:** 契約が固定済みで、判断が少ない
- **リスク:** モックが実際より単純すぎて、P5 の結合で問題が出る。固定シナリオに「無効行動・タイムアウト・遅延」を含めておく

### P3 本実装(runner / game-battlecats / minecraft-world)
- **並列にできる理由:** 互いにモックを使って開発できる
- **各ノードの要点:**
  - `game-battlecats`: v0.1 の検証結果をもとに拡張。ゲームバランスの確定が必要
  - `runner`: サンドボックス・トーナメント・評価。agent-loop が AI 生成コードを動かす前に必要なので、P4 より前に完成させる
  - (P4 へ移動)`ai-agent-improvement-loop`: 実LLMの接続、判断頻度、タイムアウト、修正権限、評価基準の確定が前提。サンドボックスは**AI生成コードを動かす前に**必要
  - `minecraft-world`: Minecraft の導入とバージョン決定が前提。それまでは `minecraft-mock` で進める
- **手順:** ノードごとに spec 4段階 → 実装 → `/kiro-review` → `/kiro-validate-impl` → `/kiro-verify-completion`
- **完了条件:** 各ノードのテストが通り、インターフェース検証も通る
- **リスク:** 未決定事項を自動承認で私の仮定が埋めてしまう。P3 の前に決める(下の表)

### P4 ai-agent-improvement-loop と game-clash
- **ai-agent-improvement-loop:** P3 の runner(サンドボックス)が完成してから着手。要点は P3 の未決定事項の欄を参照

#### game-clash
- **前提:** `game-battlecats` の戦闘エンジンの再利用。2次元移動、経路探索、建築システムを追加
- **完了条件:** `game-clash-mock` と同じインターフェース検証を通る。既存のにゃんこ型の試験を壊さない
- **リスク:** 再利用元の変更が混ざる。再利用は読み取りで、変更が必要なら `game-battlecats` 側のタスクに戻す

### P5 結合・評価(integration)
- **作業:** モックを本物に差し替える。対戦、ログ、リプレイ、表示、リーグ戦までの通し動作の検証
- **完了条件:** にゃんこ型でスクリプト型とルール型が対戦し、ログ→分析→再対戦まで通る
- **リスク:** モックと本物のずれ。差分は `decisions.md` に記録し、モックを直す

### P6 自動改善サイクルの運用
- **作業:** 試合→ログ分析→ボット修正→再対戦→採用/却下を繰り返す
- **安全装置:** サンドボックス実行、修正の権限範囲、採用判定の基準(複数の相手・マップ・シード、未使用条件)、バージョン保存と巻き戻し
- **参考:** `docs/references/gamebot_hakkason_arvines.md`(ローカルの相手と実戦の相手の差で評価がだまされた例)
- **リスク:** 過学習、APIコストの暴走。回数・費用・時間の上限を設ける

## 3. 未決定事項を決める時期

| 未決定事項 | 決める時期 | 影響するノード |
|---|---|---|
| 自然言語ルールの命令・条件の語彙 | P1(契約に入るため最優先) | arena-interface、game-battlecats |
| 試合中の判断頻度とタイムアウト | P1〜P3 | arena-interface、agent-loop |
| 使用LLM(複数接続できる構成) | P3 の前 | agent-loop |
| ボット修正の権限と安全対策 | P3 の前 | agent-loop |
| ゲームバランス・詳細ルール | P3 | game-battlecats |
| 改善評価基準 | P3〜P6 | agent-loop、integration |
| Minecraft の対象バージョン | P3(minecraft-world の前) | minecraft-world |
| 画面仕様 | P5 | integration |

## 4. 構成の抜け(対応済み)
引き継ぎ資料の構成案にある `runner/`(sandbox、tournament、evaluator)が階層になかったため、2026-10-15 に子として `runner` を追加した(`decisions.md` D-006)。

## 5. 自動開発の運用ルール
- **ゲート:** P1 の承認、P3 の設計承認、`develop` へのマージは必ず人間の許可を得る(CLAUDE.md の方針)
- **自動承認(`/kiro-spec-batch`)は P2 のみ:** 判断が少なく、手戻りが小さいため
- **証拠で完了とする:** `/kiro-verify-completion` を通す。テスト結果や実行結果の提示なしに完了としない
- **コミット:** 1変更=1コミット、`feature/xxx` ブランチ。個人情報・パス・認証情報を含めない
- **記録:** 区切りごとに `docs/conversation_log/` と `docs/decisions.md` を更新。セッション開始時に確認
- **中断条件:** 同じ失敗が繰り返される場合は `/kiro-debug`、収束しなければ人間に確認
- **費用:** P6 の実LLM呼び出しは、上限を決めてから始める

## 6. 引き継ぎ資料のロードマップとの対応
| ロードマップ | 本分析のフェーズ |
|---|---|
| Phase 1 基本対戦環境 | P0(検証)、P1、P2、P3 の game-battlecats |
| Phase 2 リアルタイムAI接続 | P3 の ai-agent-improvement-loop |
| Phase 3 自動改善サイクル | P3 と P6 |
| Phase 4 可視化・評価 | P5 |
| Phase 5 クラクラ型 | P4 |
| Phase 6 Minecraft統合 | P3 の minecraft-world、P5 |
