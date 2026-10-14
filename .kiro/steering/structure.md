# Project Structure

## Organization Philosophy

親(ルート)→子→孫の階層。機能・責務ごとのノードに分け、各ノードが独立した spec・README・テストを持つ。ノード間の結合は `arena-interface` を介する。階層図は `docs/architecture.md`。

## Directory Patterns

### 子ノード(責務の単位)
**Location**: `/<node>/`(`arena-interface`, `game-battlecats`, `game-clash`, `agent-loop`, `minecraft-world`, `runner`, `integration`)
**Purpose**: 1つの責務。`README.md` に役割・依存・Wave・テスト置き場を書く
**Example**: `game-battlecats/` はにゃんこ型エンジンとボット

### モック(孫)
**Location**: `/<node>/mock/`
**Purpose**: 本物と同じインターフェースを返す最小の代替物。結合前の単体検証用
**Example**: `agent-loop/mock/` はLLMを呼ばないダミーエージェント

### テスト
**Location**: `/tests/<node>/`
**Purpose**: プロジェクトから独立したテスト。サブフォルダにもREADME

### 記録
**Location**: `/docs/`(`conversation_log/`, `decisions.md`, `research/`, `references/`, `architecture.md`)
**Purpose**: 会話・意思決定・調査・参考資料。セッション開始時に確認する

### 仕様
**Location**: `/.kiro/specs/<spec名>/`, `/.kiro/steering/`
**Purpose**: ノードごとの spec と、全体の roadmap(依存順の Wave)

## Naming Conventions

- **フォルダ**: kebab-case(`game-battlecats`)。Pythonパッケージ内は snake_case
- **spec名**: ノード名と同じ。モックは `<ノード>-mock`(例外: 既存の `ai-agent-improvement-loop` は agent-loop の spec)
- **記録ファイル**: `YYYY-MM-DD` で日付を先頭か名前に入れる
- **ブランチ**: `feature/` `fix/` `test/` の後に英語スネークケース

## Code Organization Principles

- 依存は「契約(arena-interface)→モック→本実装→integration」の一方向
- 他ノードの内部実装を import しない。やり取りは契約のJSONのみ
- 取り込んだ外部成果物は `v0_1_import/` のように別ディレクトリに隔離し、検証してから本実装に移す

---
_Document patterns, not file trees. New files following patterns shouldn't require updates_
_updated_at: 2026-10-15_
