# Product Overview

AI Bot Arena は、AIエージェントが戦略ゲーム用のボットを作成・操作・改善し、ボット同士を対戦させる実験プラットフォーム。AIの戦略立案・プログラミング・ログ分析・継続改善の能力を検証する環境を目指す。最終ターゲットは Minecraft Java Edition だが、まず Minecraft に依存しない Python 対戦エンジンを作る。

## Core Capabilities

- 2種類のゲーム: にゃんこ型(1次元レーンの自動戦闘)を先に、クラクラ型(2次元の建築・防衛・出撃)を後に
- 2種類のボット: スクリプト型(Python)と自然言語ルール型(構造化JSONへ変換、定義済み命令のみ)。同じ観測・行動API・ルールで比較できる
- 試合中のAI判断: エンジンが一定間隔で観測を生成し、外部AIがHTTPで行動を返す(AI呼び出し間隔はtickと独立)
- 改善サイクル: 試合ログをAIが分析 → ボット修正 → 同条件で再対戦 → 採用/却下

## Target Use Cases

- AIエージェントの能力検証(戦略・コーディング・ログ分析・自己改善)
- スクリプト型と自然言語型の戦略性能の比較
- 複数のLLMを接続した対戦・リーグ戦

## Value Proposition

- 詳細なイベントログ・状態ログ・サマリーにより、AIが原因を特定して改善できる
- 過学習を防ぐ評価(複数の相手・マップ・乱数シード、未使用条件)を前提にしている
- 戦闘計算はPython側のみ。Minecraftは表示専用で二重計算しない

---
_Focus on patterns and purpose, not exhaustive feature lists_
_updated_at: 2026-10-15_
