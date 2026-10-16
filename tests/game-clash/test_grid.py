"""マップの範囲・地形・左右反転・同点の鍵のテスト(要件 2.1〜2.4, 6.5、設計 Grid)。"""
import collections
import dataclasses
import unittest

import helpers  # sys.path の設定

from clash_engine import grid, rules  # noqa: E402


def _cells_in_x_range(sc, x_range):
    x0, x1 = x_range
    return {(x, y) for x in range(x0, x1 + 1) for y in range(sc.height)}


class TestRanges(unittest.TestCase):
    def test_build_range_is_two_fifths_from_own_edge(self):
        self.assertEqual(grid.build_x_range(20, 0), (0, 7))
        self.assertEqual(grid.build_x_range(20, 1), (12, 19))
        self.assertEqual(grid.build_x_range(30, 0), (0, 11))
        self.assertEqual(grid.build_x_range(30, 1), (18, 29))

    def test_deploy_range_is_own_half(self):
        self.assertEqual(grid.deploy_x_range(20, 0), (0, 9))
        self.assertEqual(grid.deploy_x_range(20, 1), (10, 19))

    def test_deploy_range_is_wider_than_build_range(self):
        for w in (8, 20, 30):
            for p in (0, 1):
                b0, b1 = grid.build_x_range(w, p)
                d0, d1 = grid.deploy_x_range(w, p)
                self.assertLessEqual(d0, b0)
                self.assertGreaterEqual(d1, b1)
                self.assertGreater(d1 - d0, b1 - b0)

    def test_ranges_are_mirrored_between_players(self):
        for w in (8, 20, 30):
            for fn in (grid.build_x_range, grid.deploy_x_range):
                a0, a1 = fn(w, 0)
                b0, b1 = fn(w, 1)
                self.assertEqual((grid.mirror_x(w, a1), grid.mirror_x(w, a0)), (b0, b1))

    def test_ranges_match_catalog(self):
        for name in rules.SCENARIOS:
            cat = rules.catalog(name)
            w = cat["map"]["width"]
            self.assertEqual([list(grid.build_x_range(w, p)) for p in (0, 1)], cat["build_x_range"])
            self.assertEqual([list(grid.deploy_x_range(w, p)) for p in (0, 1)], cat["deploy_x_range"])

    def test_in_zone_checks_board_and_range(self):
        sc = rules.SCENARIOS["basic"]
        self.assertTrue(grid.in_build_zone(sc, 0, (7, 0)))
        self.assertFalse(grid.in_build_zone(sc, 0, (8, 0)))
        self.assertTrue(grid.in_build_zone(sc, 1, (12, 11)))
        self.assertFalse(grid.in_build_zone(sc, 1, (11, 5)))
        self.assertFalse(grid.in_build_zone(sc, 0, (0, 12)))
        self.assertFalse(grid.in_build_zone(sc, 0, (-1, 0)))
        self.assertFalse(grid.in_build_zone(sc, 0, (0, -1)))
        self.assertTrue(grid.in_deploy_zone(sc, 0, (9, 11)))
        self.assertFalse(grid.in_deploy_zone(sc, 0, (10, 0)))
        self.assertTrue(grid.in_deploy_zone(sc, 1, (10, 0)))
        self.assertFalse(grid.in_deploy_zone(sc, 1, (20, 0)))
        self.assertFalse(grid.in_deploy_zone(sc, 1, (19, 12)))

    def test_zone_membership_is_mirrored(self):
        sc = rules.SCENARIOS["basic"]
        for x in range(-1, sc.width + 1):
            for y in range(-1, sc.height + 1):
                mx = sc.width - 1 - x
                self.assertEqual(grid.in_build_zone(sc, 0, (x, y)), grid.in_build_zone(sc, 1, (mx, y)))
                self.assertEqual(grid.in_deploy_zone(sc, 0, (x, y)), grid.in_deploy_zone(sc, 1, (mx, y)))


class TestTownHalls(unittest.TestCase):
    def test_positions(self):
        sc = rules.SCENARIOS["basic"]
        self.assertEqual(grid.town_hall_position(sc, 0), (1, 6))
        self.assertEqual(grid.town_hall_position(sc, 1), (18, 6))

    def test_positions_mirror_and_match_catalog(self):
        for name, sc in rules.SCENARIOS.items():
            x0, y0 = grid.town_hall_position(sc, 0)
            self.assertEqual(grid.town_hall_position(sc, 1), (grid.mirror_x(sc.width, x0), y0))
            self.assertEqual([list(grid.town_hall_position(sc, p)) for p in (0, 1)],
                             rules.catalog(name)["town_hall_positions"])

    def test_town_hall_inside_own_build_zone(self):
        for sc in rules.SCENARIOS.values():
            for p in (0, 1):
                self.assertTrue(grid.in_build_zone(sc, p, grid.town_hall_position(sc, p)))


class TestObstacles(unittest.TestCase):
    def test_mirror_x(self):
        self.assertEqual(grid.mirror_x(20, 0), 19)
        self.assertEqual(grid.mirror_x(20, 8), 11)
        self.assertEqual(grid.mirror_x(20, grid.mirror_x(20, 5)), 5)

    def test_second_player_side_is_added_by_mirroring(self):
        sc = rules.SCENARIOS["basic"]
        self.assertEqual(grid.all_obstacles(sc), frozenset({
            (8, 2), (8, 3), (8, 8), (8, 9), (11, 2), (11, 3), (11, 8), (11, 9)}))
        self.assertEqual(grid.all_obstacles(rules.SCENARIOS["short"]), frozenset())

    def test_obstacles_are_symmetric(self):
        for sc in rules.SCENARIOS.values():
            obs = grid.all_obstacles(sc)
            self.assertIsInstance(obs, frozenset)
            self.assertEqual({(grid.mirror_x(sc.width, x), y) for x, y in obs}, set(obs))

    def test_obstacles_match_catalog(self):
        for name, sc in rules.SCENARIOS.items():
            self.assertEqual({tuple(c) for c in rules.catalog(name)["obstacles"]}, set(grid.all_obstacles(sc)))

    def test_custom_scenario_obstacles_are_mirrored(self):
        sc = dataclasses.replace(rules.SCENARIOS["short"], width=8, height=5, obstacles=((3, 1),))
        self.assertEqual(grid.all_obstacles(sc), frozenset({(3, 1), (4, 1)}))

    def test_obstacles_inside_board(self):
        for sc in rules.SCENARIOS.values():
            for x, y in grid.all_obstacles(sc):
                self.assertTrue(0 <= x < sc.width and 0 <= y < sc.height)

    def test_obstacles_avoid_town_halls_and_build_zones(self):
        for sc in rules.SCENARIOS.values():
            obs = grid.all_obstacles(sc)
            for p in (0, 1):
                self.assertNotIn(grid.town_hall_position(sc, p), obs)
                self.assertFalse(obs & _cells_in_x_range(sc, grid.build_x_range(sc.width, p)))

    def test_town_halls_connected_ignoring_buildings(self):
        for name, sc in rules.SCENARIOS.items():
            obs = grid.all_obstacles(sc)
            start, goal = grid.town_hall_position(sc, 0), grid.town_hall_position(sc, 1)
            seen, queue = {start}, collections.deque([start])
            while queue:
                x, y = queue.popleft()
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    c = (x + dx, y + dy)
                    if 0 <= c[0] < sc.width and 0 <= c[1] < sc.height and c not in obs and c not in seen:
                        seen.add(c)
                        queue.append(c)
            self.assertIn(goal, seen, name)


class TestTieKey(unittest.TestCase):
    def test_key_is_y_then_x_seen_from_owner(self):
        self.assertEqual(grid.tie_key(20, 0, (3, 5)), (5, 3))
        self.assertEqual(grid.tie_key(20, 1, (3, 5)), (5, 16))

    def test_key_is_mirror_invariant(self):
        for x in range(20):
            for y in range(3):
                self.assertEqual(grid.tie_key(20, 0, (x, y)), grid.tie_key(20, 1, (19 - x, y)))

    def test_choice_by_key_is_mirrored(self):
        cands = [(5, 2), (7, 2), (6, 1), (6, 3)]
        pick0 = min(cands, key=lambda c: grid.tie_key(20, 0, c))
        mirrored = [(19 - x, y) for x, y in cands]
        pick1 = min(mirrored, key=lambda c: grid.tie_key(20, 1, c))
        self.assertEqual(pick1, (19 - pick0[0], pick0[1]))


if __name__ == "__main__":
    unittest.main()
