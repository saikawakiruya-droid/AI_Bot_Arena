# Brief: game-clash-classic

(階層: 子 game-clash の本実装 / フォルダ: `game-clash/`。管理エージェントが作成した brief)

## 位置づけ
ユーザーの決定(2026-10-16): クラクラ型は「従来のクラクラ型」(引き継ぎ資料の対戦型2次元マップ)として本実装する。別セッションで設計中の `stronghold`(施設建設・育成・資源管理で、ゲームが襲撃を起こす新しいゲーム)とは別物で、そちらの spec(`.kiro/specs/game-clash/` を書き換えたもの)とは独立させる。既存のゲームID `clash` の契約上の意味(2人対戦、拠点の破壊状況で勝敗)を保つ。

## Problem
現在の `clash` はモック(`game-clash/mock/clash_mock`)だけで、経路探索なし・壁を無視・配置場所の制限なし・ユニット同士は戦わない、など戦略性に欠ける。AI エージェントが戦略を立て、ログから改善できる本物のエンジンが必要。

## Approach / Scope(引き継ぎ資料の仕様)
- グリッド式の2次元マップ。各陣営に自陣(建設可能範囲)と拠点(タウンホール)
- 資源の生産と管理(鉱山などの生産施設、資金の上限)
- 建物の建築・強化(タウンホール、防衛タワー、壁、鉱山、兵舎など)
- 防衛タワーによる自動攻撃(射程・攻撃間隔・ダメージ)
- ユニットの訓練(兵舎・時間・費用)と配置(出撃可能な場所の制限)
- ユニットの自動索敵・経路探索(壁や障害物を考慮。A* を基本に、壁を壊す判断も設計で決める)・施設攻撃
- 拠点の破壊状況による勝敗判定(タウンホール破壊で勝ち、時間切れは破壊率)
- AI の行動: build / upgrade / train / deploy / wait(契約の `clash` の行動)
- にゃんこ型の本実装(`game-battlecats/battlecats_engine`)の戦闘の考え方(tick 開始時の状態から同時解決、シードで固定した乱数、イベントの由来 `cause`)を再利用する
- 既定のボット(スクリプト型数種+日本語ルール文のボット)とバランス報告(先手後手の偏りなし、支配的な戦略がない)
- play-console と live-arena で本物とモックを選べる(既定はモック)。モックの公開 API(`Match`、`run_match`、`SCENARIOS`、`catalog`、フック)と同じ API

## Boundary Constraints
- 契約(`arena-interface/CONTRACT.md`、版 0.2)の方針に従う。選べる値の追加はマイナー版、既存の項目の意味は変えない
- 戦闘計算はエンジンのみ。コンソール・画面は表示だけ
- Python 標準ライブラリのみ。テストは `tests/game-clash/`
- 別セッションの stronghold の spec・ブランチ(`feature/game_system_design`)には触れない

## Out of Scope
- stronghold(別のゲーム)、プレイヤー同士のワールド内戦争、Minecraft、実 LLM

## Dependencies
- arena-interface、game-clash-mock、game-battlecats(戦闘の部品の再利用)、agent-loop-mock、play-console、live-arena、runner(組み込みボットの登録)
