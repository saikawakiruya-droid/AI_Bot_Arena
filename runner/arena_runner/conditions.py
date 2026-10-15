"""評価条件の組(ConditionSet)の読み込みと検証(6.1〜6.3)。

形式(runner/conditions/<game>.json):
    {"id": "battlecats-v1", "game": "battlecats",
     "dev":     {"opponents": ["builtin:idle@1", ...], "scenarios": ["basic"], "seeds": [101, ...]},
     "holdout": {"opponents": ["builtin:random@1", ...], "scenarios": ["basic"], "seeds": [9001, ...]},
     "holdout_reuse_warn": 20}

ゲームのシナリオ名と組み込みボットの版は呼び出し側から関数で受け取る(エンジンの窓口・登録表に直接依存しない)。
"""
from __future__ import annotations

import json
import pathlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from .errors import ConfigError
from .types import BotRef

CONDITIONS_DIR = pathlib.Path(__file__).resolve().parents[1] / "conditions"
DEFAULT_HOLDOUT_REUSE_WARN = 20
_SPLITS = ("dev", "holdout")
_SPLIT_JA = {"dev": "開発用の条件", "holdout": "未使用条件"}
_KEYS = ("opponents", "scenarios", "seeds")


@dataclass(frozen=True)
class ConditionSplit:
    opponents: tuple[BotRef, ...]
    scenarios: tuple[str, ...]
    seeds: tuple[int, ...]


@dataclass(frozen=True)
class ConditionSet:
    id: str
    game: str
    dev: ConditionSplit
    holdout: ConditionSplit
    holdout_reuse_warn: int = DEFAULT_HOLDOUT_REUSE_WARN

    def holdout_pairs(self) -> int:
        """未使用条件で比べられる対の数(相手 × シナリオ × シード × 陣営2)。"""
        h = self.holdout
        return len(h.opponents) * len(h.scenarios) * len(h.seeds) * 2


def default_condition_path(game: str) -> pathlib.Path:
    """同梱の条件ファイルの場所(runner/conditions/<game>.json)。"""
    return CONDITIONS_DIR / f"{game}.json"


class _Checker:
    def __init__(self, name: str) -> None:
        self.name = name

    def fail(self, message: str, hint: str) -> ConfigError:
        return ConfigError(f"条件の組 {self.name}: {message}", hint)


def load_condition_set(path: pathlib.Path, store, scenarios_of: Callable[[str], Iterable[str]],
                       builtins_of: Callable[[str], Mapping[str, int]]) -> ConditionSet:
    """条件の組を読み、検証して返す。誤りは重なった値・不足した項目を示す ConfigError。

    store: スクリプト型の相手の版の存在を確かめる(has_version を持つ)。
    scenarios_of(game): そのゲームのシナリオ名(未知のゲームは ConfigError を出してよい)。
    builtins_of(game): そのゲームの組み込みボットの 名前→版。
    """
    path = pathlib.Path(path)
    ck = _Checker(path.name)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ck.fail(f"ファイルを読めません({e})。", "ファイルの場所と JSON の書き方を確かめてください。") from e
    if not isinstance(data, dict):
        raise ck.fail("中身が JSON のオブジェクトではありません。", "id・game・dev・holdout を持つオブジェクトにしてください。")

    for key in ("id", "game"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ck.fail(f"項目 {key} がありません(空でない文字列が必要です)。", f"{key} を書き足してください。")
    game = data["game"]
    warn = data.get("holdout_reuse_warn", DEFAULT_HOLDOUT_REUSE_WARN)
    if isinstance(warn, bool) or not isinstance(warn, int) or warn <= 0:
        raise ck.fail(f"holdout_reuse_warn の値 {warn!r} が1以上の整数ではありません。",
                      "未使用条件の入れ替えを勧める評価の回数を1以上の整数で指定してください。")

    raw: dict[str, dict] = {}
    for split in _SPLITS:
        part = data.get(split)
        if not isinstance(part, dict):
            raise ck.fail(f"項目 {split}({_SPLIT_JA[split]})がありません。",
                          f'{split} に {{"opponents": [...], "scenarios": [...], "seeds": [...]}} を書いてください。')
        for key in _KEYS:
            value = part.get(key)
            if value is None:
                raise ck.fail(f"{split}.{key}({_SPLIT_JA[split]})がありません。", f"{split}.{key} を書き足してください。")
            if not isinstance(value, list):
                raise ck.fail(f"{split}.{key} が一覧(配列)ではありません。", f"{split}.{key} を [..] の形にしてください。")
            if not value:
                raise ck.fail(f"{split}.{key}({_SPLIT_JA[split]})が空です。",
                              f"{split}.{key} に1つ以上の値を書いてください。")
        for s in part["seeds"]:
            if isinstance(s, bool) or not isinstance(s, int):
                raise ck.fail(f"{split}.seeds に整数でない値 {s!r} があります。", "シードは整数で書いてください。")
        for key in ("opponents", "scenarios"):
            for v in part[key]:
                if not isinstance(v, str):
                    raise ck.fail(f"{split}.{key} に文字列でない値 {v!r} があります。", f"{split}.{key} は文字列で書いてください。")
        raw[split] = part

    overlap = sorted(set(raw["dev"]["seeds"]) & set(raw["holdout"]["seeds"]))
    if overlap:
        raise ck.fail(f"開発用と未使用条件のシードが重なっています: {', '.join(map(str, overlap))}。",
                      "未使用条件のシードを開発用と重ならない値にしてください。")

    known = list(scenarios_of(game))
    builtins = dict(builtins_of(game))
    splits = {}
    for split in _SPLITS:
        part = raw[split]
        refs = tuple(_parse_opponent(ck, split, text, game, store, builtins) for text in part["opponents"])
        for scen in part["scenarios"]:
            if scen not in known:
                raise ck.fail(f"{split}.scenarios のシナリオ {scen!r} はゲーム {game} にありません。",
                              f"選べるシナリオ: {', '.join(known)}。")
        splits[split] = ConditionSplit(refs, tuple(part["scenarios"]), tuple(part["seeds"]))
    return ConditionSet(data["id"], game, splits["dev"], splits["holdout"], warn)


def _parse_opponent(ck: _Checker, split: str, text: str, game: str, store, builtins: Mapping[str, int]) -> BotRef:
    if ":" not in text and "@" not in text:
        raise ck.fail(f"{split}.opponents の相手 {text!r} がボットの名前だけです。",
                      f"相手は評価のたびに変わらないよう、固定の版で指定してください(例: builtin:{text}@1、builtin:rush@1)。")
    try:
        ref = BotRef.parse(text)
    except ConfigError as e:
        raise ck.fail(f"{split}.opponents: {e.message_ja}", e.hint_ja or "") from e
    if ref.kind == "builtin":
        if builtins.get(ref.name) != ref.version:
            choices = ", ".join(f"builtin:{n}@{v}" for n, v in sorted(builtins.items())) or "(なし)"
            raise ck.fail(f"{split}.opponents の相手 {text} は存在しない版です。", f"選べる組み込みボット: {choices}。")
    elif not store.has_version(ref):
        raise ck.fail(f"{split}.opponents の相手 {text} は登録されていない版です。",
                      f"`versions {ref.name}` で登録済みの版を確かめてください。")
    return ref
