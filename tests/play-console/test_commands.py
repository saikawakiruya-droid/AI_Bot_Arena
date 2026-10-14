import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import commands as c
from play_console import messages as m
from play_console.games import get_game

from arena_interface.validate import validate_action


def _spec(game):
    g = get_game(game)
    sc = g.make_scenario(g.default_scenario)
    return g, sc, g.catalog(sc)


def battlecats_obs(available=("spawn", "upgrade_income", "wait")):
    return {"game": "battlecats", "tick": 0, "player": 0, "money": 120, "income": 10,
            "my_base_hp": 500, "enemy_base_hp": 500, "my_units": [], "enemy_units": [],
            "available_actions": list(available)}


def clash_obs(player=0, trained=2, available=("build", "upgrade", "train", "deploy", "wait")):
    return {"game": "clash", "tick": 0, "player": player, "money": 200, "income": 10,
            "my_base_hp": 400, "enemy_base_hp": 400, "my_units": [], "enemy_units": [],
            "available_actions": list(available), "map": {"width": 20, "height": 12},
            "my_buildings": [{"id": 1, "type": "town_hall", "x": 1, "y": 6, "hp": 400, "level": 1},
                             {"id": 4, "type": "mine", "x": 2, "y": 1, "hp": 100, "level": 2}],
            "enemy_buildings": [{"id": 2, "type": "town_hall", "x": 18, "y": 6, "hp": 400, "level": 1}],
            "trained": trained}


class _Base(unittest.TestCase):
    game = "battlecats"

    def setUp(self):
        self.g, self.sc, self.cat = _spec(self.game)
        self.obs = battlecats_obs() if self.game == "battlecats" else clash_obs()
        self.menu = c.build_menu(self.game, self.obs, self.cat)

    def parse(self, line, obs=None):
        obs = obs or self.obs
        return c.parse_line(self.game, line, c.build_menu(self.game, obs, self.cat), obs, self.cat)

    def assertAction(self, outcome, expected):
        self.assertIsInstance(outcome, dict)
        self.assertEqual(outcome, expected)
        self.assertEqual(validate_action(outcome, self.game), [])


class BattlecatsMenuTests(_Base):
    """操作一覧(3.1)。"""

    def test_fixed_numbers_labels_costs_commands(self):
        rows = [(i.number, i.action, i.fixed, i.args, i.command) for i in self.menu]
        self.assertEqual(rows, [
            (1, "spawn", {"unit": "swordsman"}, (), "spawn swordsman"),
            (2, "spawn", {"unit": "shield"}, (), "spawn shield"),
            (3, "spawn", {"unit": "archer"}, (), "spawn archer"),
            (4, "upgrade_income", {}, (), "upgrade"),
            (5, "wait", {}, (), "wait"),
        ])
        labels = [i.label for i in self.menu]
        units = self.cat["units"]
        self.assertEqual(labels[0], f"剣士を召喚({units['swordsman']['cost']}円)")
        self.assertIn(f"{units['shield']['cost']}円", labels[1])
        up = self.cat["upgrade_income"]
        self.assertIn("収入アップ", labels[3])
        self.assertIn(f"{up['cost']}円", labels[3])
        self.assertIn(f"+{up['step']}", labels[3])
        self.assertIn(f"上限 {up['cap']}", labels[3])
        self.assertEqual(labels[4], "待機")

    def test_only_available_actions_keep_fixed_numbers(self):
        menu = c.build_menu("battlecats", battlecats_obs(("upgrade_income", "wait")), self.cat)
        self.assertEqual([(i.number, i.action) for i in menu], [(4, "upgrade_income"), (5, "wait")])

    def test_menu_commands_are_in_help_text(self):
        help_ = m.help_text("battlecats", self.cat, self.obs)
        for item in self.menu:
            self.assertIn(f"  {item.command} ", help_)


class BattlecatsParseTests(_Base):
    """番号・コマンド・メタコマンド(3.2, 3.3, 3.5, 3.6)。"""

    def test_number_and_command_select_same_action(self):
        for item in self.menu:
            expected = {"action": item.action, **item.fixed}
            self.assertAction(self.parse(str(item.number)), expected)
            self.assertAction(self.parse(item.command), expected)

    def test_japanese_unit_names_and_aliases(self):
        self.assertAction(self.parse("spawn 盾兵"), {"action": "spawn", "unit": "shield"})
        self.assertAction(self.parse("  SPAWN   Archer "), {"action": "spawn", "unit": "archer"})
        self.assertAction(self.parse("召喚 剣士"), {"action": "spawn", "unit": "swordsman"})
        self.assertAction(self.parse("upgrade_income"), {"action": "upgrade_income"})
        self.assertAction(self.parse("待機"), {"action": "wait"})

    def test_meta_commands(self):
        for line, meta in (("help", c.Meta.HELP), ("h", c.Meta.HELP), ("?", c.Meta.HELP),
                           ("status", c.Meta.STATUS), ("S", c.Meta.STATUS),
                           ("quit", c.Meta.QUIT), ("q", c.Meta.QUIT)):
            self.assertIs(self.parse(line), meta, line)

    def test_errors_have_japanese_reasons(self):
        cases = {
            "": "入力",
            "dance": "dance",
            "9": "9",
            "spawn dragon": "dragon",
            "wait now": "now",
            "upgrade 3": "3",
        }
        for line, fragment in cases.items():
            with self.assertRaises(c.ParseError, msg=line) as cm:
                self.parse(line)
            self.assertIsInstance(cm.exception, ValueError)
            self.assertIn(fragment, str(cm.exception), line)

    def test_spawn_without_unit_prompts_candidates(self):
        req = self.parse("spawn")
        self.assertIsInstance(req, c.ArgRequest)
        self.assertEqual(req.name, "unit")
        for u in ("swordsman", "shield", "archer", "剣士"):
            self.assertIn(u, req.prompt)
        self.assertAction(c.fill_arg(req, "盾兵", self.obs, self.cat), {"action": "spawn", "unit": "shield"})
        with self.assertRaises(c.ParseError) as cm:
            c.fill_arg(req, "dragon", self.obs, self.cat)
        self.assertIn("dragon", str(cm.exception))

    def test_unavailable_action_is_error(self):
        obs = battlecats_obs(("wait",))
        with self.assertRaises(c.ParseError):
            self.parse("spawn swordsman", obs)
        with self.assertRaises(c.ParseError):
            self.parse("1", obs)

    def test_no_game_state_judgement(self):
        poor = dict(battlecats_obs(), money=0, income=30)
        self.assertAction(self.parse("spawn archer", poor), {"action": "spawn", "unit": "archer"})
        self.assertAction(self.parse("upgrade", poor), {"action": "upgrade_income"})


class ClashMenuTests(_Base):
    game = "clash"

    def test_fixed_numbers_labels_costs_commands_args(self):
        rows = [(i.number, i.action, i.fixed, i.args, i.command) for i in self.menu]
        self.assertEqual(rows, [
            (1, "build", {"building": "tower"}, ("x", "y"), "build tower <x> <y>"),
            (2, "build", {"building": "mine"}, ("x", "y"), "build mine <x> <y>"),
            (3, "build", {"building": "wall"}, ("x", "y"), "build wall <x> <y>"),
            (4, "upgrade", {}, ("building_id",), "upgrade <建物ID>"),
            (5, "train", {"unit": "soldier"}, (), "train soldier"),
            (6, "train", {"unit": "archer"}, (), "train archer"),
            (7, "deploy", {"unit": "soldier"}, ("x", "y"), "deploy soldier <x> <y>"),
            (8, "deploy", {"unit": "archer"}, ("x", "y"), "deploy archer <x> <y>"),
            (9, "wait", {}, (), "wait"),
        ])
        labels = {i.number: i.label for i in self.menu}
        self.assertEqual(labels[1], f"防衛塔を建設({self.cat['buildings']['tower']['cost']}円)")
        self.assertIn(f"{self.cat['upgrade']['cost_per_level']}円×現在のレベル", labels[4])
        self.assertIn(f"{self.cat['units']['soldier']['train_cost']}円", labels[5])
        self.assertIn("訓練済み 2 体", labels[7])
        self.assertEqual(labels[9], "待機")

    def test_only_available_actions(self):
        menu = c.build_menu("clash", clash_obs(available=("train", "wait")), self.cat)
        self.assertEqual([i.number for i in menu], [5, 6, 9])

    def test_menu_commands_are_in_help_text(self):
        help_ = m.help_text("clash", self.cat, self.obs)
        for item in self.menu:
            self.assertIn(f"  {item.command} ", help_)


class ClashParseTests(_Base):
    game = "clash"

    def test_full_commands(self):
        self.assertAction(self.parse("build tower 3 4"), {"action": "build", "building": "tower", "x": 3, "y": 4})
        self.assertAction(self.parse("build 鉱山 2 1"), {"action": "build", "building": "mine", "x": 2, "y": 1})
        self.assertAction(self.parse("upgrade 4"), {"action": "upgrade", "building_id": 4})
        self.assertAction(self.parse("train 弓兵"), {"action": "train", "unit": "archer"})
        self.assertAction(self.parse("deploy soldier 15 5"), {"action": "deploy", "unit": "soldier", "x": 15, "y": 5})
        self.assertAction(self.parse("1 3 4"), {"action": "build", "building": "tower", "x": 3, "y": 4})
        self.assertAction(self.parse("6"), {"action": "train", "unit": "archer"})
        self.assertAction(self.parse("wait"), {"action": "wait"})

    def test_number_and_command_select_same_item(self):
        for item in self.menu:
            args = " ".join("4" for _ in item.args)
            by_number = self.parse(f"{item.number} {args}".strip())
            by_command = self.parse(item.command.split(" <")[0] + (" " + args if args else ""))
            self.assertAction(by_number, by_command)
            self.assertEqual(by_number["action"], item.action)

    def test_build_prompts_x_then_y_with_ranges(self):
        req = self.parse("build tower")
        self.assertIsInstance(req, c.ArgRequest)
        self.assertEqual(req.name, "x")
        self.assertEqual(req.item.fixed, {"building": "tower"})
        x0, x1 = self.cat["build_x_range"][0]
        self.assertIn(f"{x0}〜{x1}", req.prompt)
        req = c.fill_arg(req, "3", self.obs, self.cat)
        self.assertIsInstance(req, c.ArgRequest)
        self.assertEqual((req.name, req.filled), ("y", {"x": 3}))
        self.assertIn(f"0〜{self.obs['map']['height'] - 1}", req.prompt)
        self.assertAction(c.fill_arg(req, " 4 ", self.obs, self.cat),
                          {"action": "build", "building": "tower", "x": 3, "y": 4})

    def test_build_range_follows_player(self):
        obs = clash_obs(player=1)
        req = c.parse_line("clash", "1", c.build_menu("clash", obs, self.cat), obs, self.cat)
        x0, x1 = self.cat["build_x_range"][1]
        self.assertIn(f"{x0}〜{x1}", req.prompt)

    def test_deploy_prompts_whole_board(self):
        req = self.parse("8")
        self.assertEqual(req.name, "x")
        self.assertIn(f"0〜{self.obs['map']['width'] - 1}", req.prompt)
        req = self.parse("deploy archer 12")
        self.assertEqual((req.name, req.filled), ("y", {"x": 12}))

    def test_upgrade_prompts_building_id_with_candidates(self):
        req = self.parse("upgrade")
        self.assertEqual(req.name, "building_id")
        for b in self.obs["my_buildings"]:
            self.assertIn(str(b["id"]), req.prompt)
        self.assertIn("鉱山", req.prompt)
        self.assertIn("タウンホール", req.prompt)
        self.assertAction(c.fill_arg(req, "4", self.obs, self.cat), {"action": "upgrade", "building_id": 4})

    def test_missing_kind_prompts_candidates(self):
        req = self.parse("build")
        self.assertIsInstance(req, c.ArgRequest)
        self.assertEqual(req.name, "building")
        for b in ("tower", "mine", "wall"):
            self.assertIn(b, req.prompt)
        req = c.fill_arg(req, "壁", self.obs, self.cat)
        self.assertEqual((req.name, req.item.fixed), ("x", {"building": "wall"}))
        req = self.parse("train")
        self.assertEqual(req.name, "unit")
        self.assertIn("soldier", req.prompt)
        self.assertAction(c.fill_arg(req, "soldier", self.obs, self.cat), {"action": "train", "unit": "soldier"})

    def test_blank_line_cancels(self):
        req = self.parse("build tower")
        with self.assertRaises(c.ParseError) as cm:
            c.fill_arg(req, "   ", self.obs, self.cat)
        self.assertIn("取り消しました", str(cm.exception))

    def test_non_integer_args_are_errors(self):
        for line in ("build tower a 4", "build tower 1.5 4", "upgrade x", "deploy soldier 3 y"):
            with self.assertRaises(c.ParseError, msg=line) as cm:
                self.parse(line)
            self.assertIn("整数", str(cm.exception), line)
        req = self.parse("build tower")
        with self.assertRaises(c.ParseError) as cm:
            c.fill_arg(req, "abc", self.obs, self.cat)
        self.assertIn("整数", str(cm.exception))
        self.assertIn("abc", str(cm.exception))

    def test_other_errors(self):
        for line in ("build castle 1 1", "build town_hall 1 1", "train dragon", "build tower 1 2 3", "10"):
            with self.assertRaises(c.ParseError, msg=line):
                self.parse(line)

    def test_no_game_state_judgement(self):
        poor = dict(clash_obs(trained=0), money=0)
        self.assertAction(self.parse("build tower 19 11", poor),
                          {"action": "build", "building": "tower", "x": 19, "y": 11})
        self.assertAction(self.parse("deploy soldier -1 99", poor),
                          {"action": "deploy", "unit": "soldier", "x": -1, "y": 99})
        self.assertAction(self.parse("upgrade 999", poor), {"action": "upgrade", "building_id": 999})

    def test_meta_commands(self):
        self.assertIs(self.parse("?"), c.Meta.HELP)
        self.assertIs(self.parse("status"), c.Meta.STATUS)
        self.assertIs(self.parse("Q"), c.Meta.QUIT)


class _Recorder:
    """方針を包み、受け取った観測と返した行動を記録するボット。"""

    def __init__(self, policy):
        self.policy, self.seen = policy, []

    def decide(self, obs):
        action = self.policy(obs)
        self.seen.append((obs, action))
        return action


class FormatCommandTests(unittest.TestCase):
    """自動操縦用: 行動 → コマンド文字列 → 解釈で元の行動に戻る(8.2)。"""

    def _round_trip(self, game, obs, action, cat):
        cmd = c.format_command(game, action)
        self.assertIsInstance(cmd, str, action)
        menu = c.build_menu(game, obs, cat)
        self.assertEqual(c.parse_line(game, cmd, menu, obs, cat), action, cmd)

    def test_all_policies_round_trip(self):
        for game in ("battlecats", "clash"):
            g, sc, cat = _spec(game)
            sc = g.make_scenario(g.default_scenario, max_ticks=150)
            for name in g.policies:
                bots = [_Recorder(g.make_policy(name, sc, p)) for p in (0, 1)]
                g.run_match(bots, sc)
                for bot in bots:
                    self.assertTrue(bot.seen, (game, name))
                    for obs, action in bot.seen:
                        self._round_trip(game, obs, action, cat)

    def test_every_action_kind_round_trips(self):
        g, sc, cat = _spec("battlecats")
        obs = battlecats_obs()
        for a in ({"action": "spawn", "unit": "swordsman"}, {"action": "spawn", "unit": "shield"},
                  {"action": "spawn", "unit": "archer"}, {"action": "upgrade_income"}, {"action": "wait"}):
            self._round_trip("battlecats", obs, a, cat)
        g, sc, cat = _spec("clash")
        obs = clash_obs()
        for a in ({"action": "build", "building": "wall", "x": 0, "y": 11},
                  {"action": "upgrade", "building_id": 0},
                  {"action": "train", "unit": "archer"},
                  {"action": "deploy", "unit": "soldier", "x": 19, "y": 0},
                  {"action": "wait"}):
            self._round_trip("clash", obs, a, cat)

    def test_expected_strings(self):
        self.assertEqual(c.format_command("battlecats", {"action": "spawn", "unit": "shield"}), "spawn shield")
        self.assertEqual(c.format_command("battlecats", {"action": "upgrade_income"}), "upgrade")
        self.assertEqual(c.format_command("clash", {"action": "build", "building": "mine", "x": 2, "y": 1}),
                         "build mine 2 1")
        self.assertEqual(c.format_command("clash", {"action": "upgrade", "building_id": 4}), "upgrade 4")
        self.assertEqual(c.format_command("clash", {"action": "wait"}), "wait")

    def test_unconvertible_values(self):
        for game, value in (("battlecats", "not-an-action"), ("battlecats", None), ("battlecats", 3),
                            ("battlecats", {"action": "dragon_breath"}), ("battlecats", {"action": "spawn"}),
                            ("battlecats", {"action": "spawn", "unit": "soldier"}),
                            ("clash", {"action": "build", "building": "tower", "x": "1", "y": 2}),
                            ("clash", {"action": "deploy", "unit": "soldier", "x": True, "y": 2}),
                            ("clash", {"action": "upgrade_income"}), ("clash", [])):
            self.assertIsNone(c.format_command(game, value), value)


if __name__ == "__main__":
    unittest.main()
