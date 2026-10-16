"""経路探索(A*)のテスト(要件 5.3, 5.6, 6.5、設計 Pathfinding)。"""
import unittest

import helpers  # sys.path の設定

from clash_engine import pathfinding  # noqa: E402

# 陣営から見た 前・上・下・後
ORDER0 = ((1, 0), (0, -1), (0, 1), (-1, 0))
ORDER1 = ((-1, 0), (0, -1), (0, 1), (1, 0))


def costs(blocked=(), extra=None, target=None):
    """通れないマスと、通過の長さを変えたマスからの step_cost。target のマスは通れない(建物)。"""
    extra = extra or {}
    blocked = set(blocked)

    def step_cost(cell):
        if cell in blocked or cell == target:
            return None
        return extra.get(cell, 1)
    return step_cost


def total_cost(path, step_cost):
    return sum(step_cost(c) for c in path)


def assert_connected(tc, start, path):
    prev = start
    for c in path:
        tc.assertEqual(abs(c[0] - prev[0]) + abs(c[1] - prev[1]), 1)
        prev = c


class TestFindPath(unittest.TestCase):
    def test_shortest_on_empty_board(self):
        target = (7, 5)
        path = pathfinding.find_path(10, 8, (1, 2), target, 1, costs(target=target), ORDER0)
        self.assertEqual(len(path), 6 + 3 - 1)
        assert_connected(self, (1, 2), path)
        self.assertEqual(abs(path[-1][0] - 7) + abs(path[-1][1] - 5), 1)
        self.assertNotIn((1, 2), path)

    def test_goes_around_terrain(self):
        # x=4 の列を y=0..5 で塞ぐ(y=6 だけ空く)
        wall = [(4, y) for y in range(6)]
        target = (8, 1)
        path = pathfinding.find_path(10, 7, (1, 1), target, 1, costs(blocked=wall, target=target), ORDER0)
        self.assertIsNotNone(path)
        assert_connected(self, (1, 1), path)
        self.assertIn((4, 6), path)
        self.assertFalse(set(wall) & set(path))
        # 回り込み: 下へ5、右へ6、上へ5
        self.assertEqual(len(path), 5 + 6 + 5)

    def test_thin_wall_is_broken_through(self):
        # x=4 の列が全部敵の壁(通過の長さ 3)。回り道が無いので通る
        walls = {(4, y): 3 for y in range(5)}
        target = (8, 2)
        sc = costs(extra=walls, target=target)
        path = pathfinding.find_path(10, 5, (1, 2), target, 1, sc, ORDER0)
        self.assertIn((4, 2), path)
        self.assertEqual(len(path), 6)

    def test_cheap_wall_preferred_over_long_detour(self):
        # 壁の列(通過の長さ 2)に1マスの隙間 (4,0)。隙間への回り道(+4)より壁を壊す方が短い
        walls = {(4, y): 2 for y in range(1, 9)}
        target = (8, 8)
        sc = costs(extra=walls, target=target)
        path = pathfinding.find_path(10, 9, (1, 8), target, 1, sc, ORDER0)
        self.assertTrue(set(walls) & set(path))
        self.assertEqual(total_cost(path, sc), 6 + 1)

    def test_thick_wall_is_bypassed(self):
        # 同じ配置で通過の長さが大きい(厚い壁)なら、隙間へ回り込む
        walls = {(4, y): 20 for y in range(1, 9)}
        target = (8, 8)
        sc = costs(extra=walls, target=target)
        path = pathfinding.find_path(10, 9, (1, 8), target, 1, sc, ORDER0)
        self.assertFalse(set(walls) & set(path))
        self.assertIn((4, 0), path)
        self.assertEqual(total_cost(path, sc), 6 + 8 + 8)

    def test_stops_within_reach(self):
        target = (9, 3)
        path = pathfinding.find_path(12, 7, (1, 3), target, 3, costs(target=target), ORDER0)
        self.assertEqual(path[-1], (6, 3))
        self.assertEqual(len(path), 5)

    def test_does_not_enter_target_even_if_passable(self):
        target = (5, 3)
        path = pathfinding.find_path(10, 7, (1, 3), target, 1, costs(), ORDER0)
        self.assertNotIn(target, path)
        self.assertEqual(path[-1], (4, 3))

    def test_reach_zero_has_no_goal(self):
        target = (5, 3)
        self.assertIsNone(pathfinding.find_path(10, 7, (1, 3), target, 0, costs(), ORDER0))

    def test_empty_path_when_at_goal(self):
        target = (5, 3)
        self.assertEqual(pathfinding.find_path(10, 7, (4, 3), target, 1, costs(target=target), ORDER0), [])
        self.assertEqual(pathfinding.find_path(10, 7, (2, 3), target, 3, costs(target=target), ORDER0), [])

    def test_none_when_no_path(self):
        wall = [(4, y) for y in range(7)]
        target = (8, 3)
        self.assertIsNone(pathfinding.find_path(10, 7, (1, 3), target, 1,
                                                costs(blocked=wall, target=target), ORDER0))

    def test_none_when_all_goal_cells_blocked(self):
        target = (5, 3)
        ring = [(4, 3), (6, 3), (5, 2), (5, 4)]
        self.assertIsNone(pathfinding.find_path(10, 7, (1, 3), target, 1,
                                                costs(blocked=ring, target=target), ORDER0))

    def test_stays_inside_board(self):
        target = (0, 0)
        path = pathfinding.find_path(3, 3, (2, 2), target, 1, costs(target=target), ORDER0)
        for x, y in path:
            self.assertTrue(0 <= x < 3 and 0 <= y < 3)

    def test_neighbor_order_breaks_ties(self):
        # 同じ長さの経路が複数ある: 前(+x)を先に展開する順なら先に x を進める
        target = (5, 5)
        p0 = pathfinding.find_path(10, 10, (1, 1), target, 1, costs(target=target), ORDER0)
        self.assertEqual(p0[0], (2, 1))
        down_first = ((0, 1), (1, 0), (0, -1), (-1, 0))
        p1 = pathfinding.find_path(10, 10, (1, 1), target, 1, costs(target=target), down_first)
        self.assertEqual(p1[0], (1, 2))

    def test_mirrored_board_gives_mirrored_path(self):
        w, h = 12, 9
        mx = lambda c: (w - 1 - c[0], c[1])  # noqa: E731
        cases = [
            ((1, 4), (9, 1), 1, [(5, y) for y in range(0, 6)], {(7, 7): 4, (7, 8): 4}),
            ((0, 0), (10, 8), 3, [(4, 3), (4, 4), (6, 5)], {}),
            ((2, 2), (8, 6), 1, [], {(5, y): 2 for y in range(9)}),
        ]
        for start, target, reach, blocked, extra in cases:
            sc0 = costs(blocked=blocked, extra=extra, target=target)
            sc1 = costs(blocked=[mx(c) for c in blocked], extra={mx(c): v for c, v in extra.items()},
                        target=mx(target))
            p0 = pathfinding.find_path(w, h, start, target, reach, sc0, ORDER0)
            p1 = pathfinding.find_path(w, h, mx(start), mx(target), reach, sc1, ORDER1)
            self.assertIsNotNone(p0)
            self.assertEqual(p1, [mx(c) for c in p0])

    def test_same_input_same_path(self):
        target = (9, 6)
        sc = costs(blocked=[(4, 2), (4, 3), (6, 6)], extra={(7, 5): 3}, target=target)
        first = pathfinding.find_path(12, 9, (1, 1), target, 1, sc, ORDER0)
        for _ in range(5):
            self.assertEqual(pathfinding.find_path(12, 9, (1, 1), target, 1, sc, ORDER0), first)

    def test_returns_new_list_of_tuples(self):
        target = (5, 3)
        path = pathfinding.find_path(10, 7, (1, 3), target, 1, costs(target=target), ORDER0)
        self.assertIsInstance(path, list)
        self.assertTrue(all(isinstance(c, tuple) for c in path))


if __name__ == "__main__":
    unittest.main()
