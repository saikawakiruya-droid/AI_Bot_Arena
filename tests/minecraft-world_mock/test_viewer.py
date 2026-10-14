import io
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-battlecats/mock", "game-clash/mock", "agent-loop/mock", "minecraft-world/mock"):
    sys.path.insert(0, str(ROOT / p))

import battlecats_mock  # noqa: E402
import clash_mock  # noqa: E402
from agent_mock import AgentMock, ClashScriptPolicy, ThresholdPolicy  # noqa: E402
from replay_viewer_mock import load_replay, play, render_ascii, to_display_commands  # noqa: E402


def bc_replay():
    return battlecats_mock.run_match([AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())], "decisive").replay()


def clash_replay():
    return clash_mock.run_match([AgentMock(ClashScriptPolicy()), AgentMock(ClashScriptPolicy())], "basic").replay()


class ViewerTests(unittest.TestCase):
    def test_commands_for_battlecats(self):
        cmds = to_display_commands(bc_replay())
        kinds = {c["cmd"] for c in cmds}
        self.assertEqual(cmds[0]["cmd"], "init_field")
        self.assertEqual(cmds[-1]["cmd"], "show_result")
        self.assertTrue({"spawn_entity", "move_entity", "set_base_hp"} <= kinds, kinds)
        # 出現していない entity を動かさない / 同じ entity を二重に出現させない
        alive = set()
        for c in cmds:
            if c["cmd"] == "spawn_entity":
                self.assertNotIn(c["id"], alive)
                alive.add(c["id"])
            elif c["cmd"] == "move_entity":
                self.assertIn(c["id"], alive)
            elif c["cmd"] == "remove_entity":
                alive.discard(c["id"])

    def test_commands_for_clash(self):
        cmds = to_display_commands(clash_replay())
        kinds = {c["cmd"] for c in cmds}
        self.assertIn("set_building", kinds)
        self.assertEqual(cmds[0]["width"], 20)

    def test_does_not_recompute_battle(self):
        # 表示側は state をそのまま写す。HPは state の値と一致する
        rp = bc_replay()
        last_state = [ln for ln in rp if ln["type"] == "state"][-1]
        last_hp = [c for c in to_display_commands(rp) if c["cmd"] == "set_base_hp"][-1]["hp"]
        self.assertEqual(last_hp, last_state["base_hp"])

    def test_rejects_non_conforming_replay(self):
        with self.assertRaises(ValueError):
            load_replay([{"type": "event", "tick": 0, "event": "spawn"}])
        broken = bc_replay()
        del broken[0]
        with self.assertRaises(ValueError):
            to_display_commands(broken)

    def test_ascii_render_and_play(self):
        for rp in (bc_replay(), clash_replay()):
            out = io.StringIO()
            frames = play(rp, out, every=3)
            self.assertGreater(frames, 0)
            self.assertIn("result:", out.getvalue())
        st = [ln for ln in clash_replay() if ln["type"] == "state"][0]
        txt = render_ascii({k: v for k, v in st.items() if k != "type"}, "clash", {"map": {"width": 20, "height": 12}})
        self.assertEqual(len(txt.splitlines()), 13)
        self.assertIn("H", txt)


if __name__ == "__main__":
    unittest.main()
