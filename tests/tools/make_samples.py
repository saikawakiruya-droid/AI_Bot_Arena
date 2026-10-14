"""arena-interface/samples/ の観測・リプレイのサンプルを、モックから作り直す。

契約(arena-interface)がモックに依存しないよう、生成スクリプトはテスト側に置く。
使い方: python tests/tools/make_samples.py
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-battlecats/mock", "game-clash/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

import battlecats_mock  # noqa: E402
import clash_mock  # noqa: E402
from agent_mock import AgentMock, ClashScriptPolicy, ThresholdPolicy  # noqa: E402
from arena_interface.replay import write_jsonl  # noqa: E402

OUT = ROOT / "arena-interface" / "samples"


def main():
    bc = battlecats_mock.run_match([AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())], "decisive")
    cl = clash_mock.run_match([AgentMock(ClashScriptPolicy()), AgentMock(ClashScriptPolicy())], "short")
    write_jsonl(OUT / "replay_battlecats.jsonl", bc.replay())
    write_jsonl(OUT / "replay_clash.jsonl", cl.replay())
    a = battlecats_mock.MockArena(battlecats_mock.SCENARIOS["basic"])
    a.act(0, {"action": "spawn", "unit": "swordsman"})
    a.act(1, {"action": "spawn", "unit": "archer"})
    for _ in range(3):
        a.step()
    c = clash_mock.ClashArena(clash_mock.SCENARIOS["basic"])
    c.act(0, {"action": "build", "building": "tower", "x": 3, "y": 6})
    for name, obs in (("battlecats", a.observe(0)), ("clash", c.observe(0))):
        (OUT / f"observation_{name}.json").write_text(json.dumps(obs, ensure_ascii=False, indent=2) + "\n",
                                                      encoding="utf-8", newline="\n")
    print("samples written to", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
