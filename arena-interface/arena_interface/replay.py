"""リプレイ(JSONL)の組み立てと読み込み。"""
import json
from . import SCHEMA_VERSION
from .validate import validate_replay, assert_valid


def build_replay(game, seed, events, states, summary, extra_header=None):
    """header → (tick順に state, event) → summary。同tickは state を先に置く。"""
    header = {"type": "header", "schema_version": SCHEMA_VERSION, "game": game, "seed": seed}
    header.update(extra_header or {})
    body = [(s["tick"], 0, {"type": "state", **s}) for s in states]
    body += [(e["tick"], 1, {"type": "event", **e}) for e in events]
    body.sort(key=lambda t: (t[0], t[1]))
    lines = [header] + [b[2] for b in body] + [{"type": "summary", **summary}]
    assert_valid(validate_replay(lines))
    return lines


def write_jsonl(path, lines):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for ln in lines:
            f.write(json.dumps(ln, ensure_ascii=False) + "\n")


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]
