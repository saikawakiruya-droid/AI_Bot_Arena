"""試合ログ(match_log.jsonl)とリプレイ(replay.jsonl)の保存(Store)。

- 試合ログ: 1行目に見出し(header)、続いてログの全記録(entry、seq 順)、最終行に締め(footer)。
  判断の記録は data.decided_by と data.human_involved で「誰が決めたか」と人間の関与が読める(9.3)。
  イベントの記録は decision_id に由来する判断の ID(行動に由来しなければ null)を持つ(9.4)。
- リプレイ: エンジンの MatchResult.replay()(契約の検証を通したもの)をそのまま書く(9.2)。
- ログにはローカルの絶対パスを書かない(保存先は呼び出し側が display_path で表示用にして画面に出す)。
- 書けない保存先では OSError、契約に合わないリプレイは ValueError を送出する。
"""
import json
from dataclasses import dataclass
from pathlib import Path

from arena_interface import SCHEMA_VERSION
from arena_interface.replay import write_jsonl

LOG_VERSION = 1
LOG_NAME = "match_log.jsonl"
REPLAY_NAME = "replay.jsonl"


@dataclass(frozen=True)
class SavedPaths:
    folder: Path
    log: Path
    replay: Path


def display_path(path, root) -> str:
    """画面・ログに出す保存先の表示: root(プロジェクト)の中なら root からの相対パス(/ 区切り)、
    外ならフォルダ・ファイルの名前だけ(ローカルの絶対パスを出さない)。"""
    p = Path(path).resolve()
    try:
        return p.relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return p.name


def _lines(export):
    config = export.config
    result = export.result
    header = {"type": "header", "kind": "live_arena_log", "log_version": LOG_VERSION,
              "schema_version": SCHEMA_VERSION, "game": config.game, "scenario": result.scenario.name,
              "seed": result.scenario.seed, "config": config.to_dict()}
    entries = [dict({"type": "entry"}, **e.to_dict()) for e in export.entries]
    decisions = [e for e in export.entries if e.kind == "decision"]
    footer = {"type": "footer", "summary": result.summary, "aborted": bool(export.aborted),
              "decisions": {"total": len(decisions),
                            "human_involved": sum(1 for d in decisions if d.data.get("human_involved"))}}
    return [header, *entries, footer]


def _new_folder(out_dir, name):
    out_dir.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        folder = out_dir / (name if n == 1 else f"{name}_{n}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue
    raise OSError(f"保存先のフォルダ名「{name}」が使い切られています")


def save_match(out_dir, export, now_label) -> SavedPaths:
    """out_dir/<now_label>_<game>_<scenario>_s<seed>/ に試合ログとリプレイを書く。

    同じ名前のフォルダがあれば末尾に _2, _3 ... を付けた新しいフォルダに書く(上書きしない)。
    """
    replay = export.result.replay()      # 契約の検証を通す(合わなければ ValueError)
    lines = _lines(export)
    sc = export.result.scenario
    folder = _new_folder(Path(out_dir), f"{now_label}_{export.config.game}_{sc.name}_s{sc.seed}")
    log_path, replay_path = folder / LOG_NAME, folder / REPLAY_NAME
    with open(log_path, "w", encoding="utf-8", newline="\n") as f:
        for ln in lines:
            f.write(json.dumps(ln, ensure_ascii=False, default=str) + "\n")
    write_jsonl(replay_path, replay)
    return SavedPaths(folder=folder, log=log_path, replay=replay_path)
