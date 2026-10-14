# Roadmap

AI Bot Arena を親子孫の階層に分け、各ノードを独立した spec として進める。モック(孫)を先に作り、本実装と差し替えて `integration` で結合する。

## Overview
階層と方針は `docs/architecture.md` を参照。

## Approach Decision
- 共通の契約 `arena-interface` を最初に固定する
- 各子プロジェクトに、モック版(孫)を用意し、結合前に単体で検証できるようにする
- クラクラ型は `game-battlecats` の戦闘エンジンを再利用する

## Scope
- 対象: 上記ノードの骨組みと spec。コード実装は含まない
- 対象外: Minecraft本体の導入(バージョン未決定)

## Constraints
- Python標準ライブラリ中心。必要な段階でFastAPI/SQLite/Pygame等を追加
- AI生成コードは隔離環境で実行

## Specs (dependency order)
- [ ] arena-interface -- 共通インターフェース。Dependencies: none
- [ ] game-battlecats-mock -- にゃんこ型エンジンのモック。Dependencies: arena-interface
- [ ] game-clash-mock -- クラクラ型(タワーストラテジー)エンジンのモック。Dependencies: arena-interface
- [ ] agent-loop-mock -- AIエージェントのモック。Dependencies: arena-interface
- [ ] minecraft-mock -- Minecraftなしの表示モック。Dependencies: arena-interface
- [ ] runner -- 対戦実行基盤(サンドボックス・トーナメント・評価)。Dependencies: arena-interface, game-battlecats-mock
- [ ] game-battlecats -- にゃんこ型エンジン。Dependencies: arena-interface, game-battlecats-mock, agent-loop-mock
- [ ] ai-agent-improvement-loop -- AIエージェント接続・自動改善ループ。Dependencies: arena-interface, game-battlecats-mock, agent-loop-mock, runner
- [ ] minecraft-world -- Minecraft連携。Dependencies: arena-interface, minecraft-mock
- [ ] game-clash -- クラクラ型(タワーストラテジー)エンジン。Dependencies: arena-interface, game-battlecats, game-clash-mock
- [ ] integration -- 結合・評価。Dependencies: game-battlecats, ai-agent-improvement-loop, minecraft-world, game-clash, runner

## Existing Spec Updates
- ai-agent-improvement-loop: spec.json と requirements.md は作成済み(requirements本文は未生成)。依存に arena-interface などを追加して見直す

## Direct Implementation Candidates
- なし
