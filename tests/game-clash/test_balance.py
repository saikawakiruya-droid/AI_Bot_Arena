"""バランスのテスト(要件 15.2〜15.7、設計 Balance Tests)。

既定のボット(スクリプト型4種とルール型1種)を本物のエンジンの基本シナリオで回す。
失敗時は組・シード・配置ごとの勝敗表をメッセージに出す(調整の根拠)。
試合の結果は1回だけ計算してテスト間で使い回す。
"""
import dataclasses
import itertools
import unittest

import helpers  # sys.path の設定

from clash_bots import PRESETS, make_preset  # noqa: E402
from clash_engine import SCENARIOS, catalog, run_match  # noqa: E402

NAMES = tuple(PRESETS)
SCRIPT_NAMES = tuple(n for n in NAMES if n != "rule_sample")
PAIR_SEEDS = range(1, 11)
MIRROR_SEEDS = range(1, 21)
# 15.2 の理由(資金不足・範囲外・使用中・建物数の上限・兵舎が無い・ユニット数の上限・訓練済みのユニットが無い)
FORBIDDEN = ("insufficient_money", "out_of_bounds", "occupied", "building_limit", "no_barracks", "unit_limit",
             "no_trained_unit")


class Waiter:
    name = "wait"

    def decide(self, obs):
        return {"action": "wait"}


def _bot(name, cat):
    return Waiter() if name == "wait" else make_preset(name, cat)


_CACHE = {}


def play(p0, p1, seed):
    """先手 p0・後手 p1 の試合結果(勝者: 0 / 1 / None、無効な行動の理由の一覧、tick)。"""
    key = (p0, p1, seed)
    if key not in _CACHE:
        cat = catalog()
        r = run_match([_bot(p0, cat), _bot(p1, cat)], dataclasses.replace(SCENARIOS["basic"], seed=seed))
        bad = [(a["player"], a["reason"]) for a in r.actions if a["reason"] in FORBIDDEN]
        _CACHE[key] = (r.summary["winner"], bad, r.summary["ticks"], r.summary["destruction_pct"])
    return _CACHE[key]


def _mark(w, seat):
    """配置 seat の側から見た結果: W / L / D。"""
    return "D" if w is None else ("W" if w == seat else "L")


def pair_table(a, b, seeds):
    """a から見た勝敗表(シードごとに 先手a / 後手a)。"""
    lines = [f"{a} 対 {b}(a から見た W/L/D、先手a|後手a、tick と破壊率 [陣営0, 陣営1])"]
    for s in seeds:
        w0, _, t0, hp0 = play(a, b, s)
        w1, _, t1, hp1 = play(b, a, s)
        lines.append(f"  seed={s:2d} 先手a={_mark(w0, 0)}({t0},{hp0}) 後手a={_mark(w1, 1)}({t1},{hp1})")
    return "\n".join(lines)


def pair_results(a, b, seeds):
    """a から見た結果の一覧(両配置)。"""
    out = []
    for s in seeds:
        out.append(_mark(play(a, b, s)[0], 0))
        out.append(_mark(play(b, a, s)[0], 1))
    return out


class TestBalance(unittest.TestCase):
    def test_pairs_draw_at_most_20_percent(self):
        """15.3: 異なる既定のボットの組 × シード 1〜10 × 両配置で、各組の引き分けが2割以下。"""
        failures = []
        for a, b in itertools.combinations(NAMES, 2):
            res = pair_results(a, b, PAIR_SEEDS)
            if res.count("D") > 0.2 * len(res):
                failures.append(pair_table(a, b, PAIR_SEEDS))
        self.assertEqual(failures, [], "\n" + "\n".join(failures))

    def test_every_preset_wins_and_loses(self):
        """15.4: 総当たりで全既定ボットに勝ちと負けが1つ以上、どのボットの勝率も8割以下。"""
        record = {n: {"W": 0, "L": 0, "D": 0} for n in NAMES}
        for a, b in itertools.permutations(NAMES, 2):
            for m in pair_results(a, b, PAIR_SEEDS):
                record[a][m] += 1
        lacking = [n for n in NAMES if record[n]["W"] == 0 or record[n]["L"] == 0]
        self.assertEqual(lacking, [], f"勝敗の集計: {record}")
        too_strong = [n for n in NAMES if record[n]["W"] > 0.8 * sum(record[n].values())]
        self.assertEqual(too_strong, [], f"勝率が8割を超える既定ボット(勝敗の集計: {record})")

    def test_mirror_matches_decided_and_fair(self):
        """15.5: 同じボット同士 × シード 1〜20 で、決着が半数以上・決着のうち先手の勝ちが3〜7割。"""
        failures = []
        for n in NAMES:
            winners = [play(n, n, s)[0] for s in MIRROR_SEEDS]
            decided = [w for w in winners if w is not None]
            p0 = sum(w == 0 for w in decided)
            ok = len(decided) * 2 >= len(winners) and decided and 0.3 <= p0 / len(decided) <= 0.7
            if not ok:
                detail = " ".join(f"{s}:{'D' if w is None else w}" for s, w in zip(MIRROR_SEEDS, winners))
                failures.append(f"{n} 同士: 決着 {len(decided)}/{len(winners)}、先手の勝ち {p0}  [{detail}]")
        self.assertEqual(failures, [], "\n" + "\n".join(failures))

    def test_presets_beat_waiting_bot(self):
        """15.6: 待機だけのボットには全シード・両配置で勝つ。"""
        failures = []
        for n in NAMES:
            res = pair_results(n, "wait", PAIR_SEEDS)
            if any(m != "W" for m in res):
                failures.append(pair_table(n, "wait", PAIR_SEEDS))
        self.assertEqual(failures, [], "\n" + "\n".join(failures))

    def test_rule_sample_vs_scripts_mostly_decided(self):
        """15.7: rule_sample 対 各スクリプト型 × シード 1〜10 の8割以上が決着。"""
        failures = []
        for b in SCRIPT_NAMES:
            res = pair_results("rule_sample", b, PAIR_SEEDS)
            if res.count("D") > 0.2 * len(res):
                failures.append(pair_table("rule_sample", b, PAIR_SEEDS))
        self.assertEqual(failures, [], "\n" + "\n".join(failures))

    def test_no_infeasible_actions(self):
        """15.2: 既定のボットの 15.2 の理由の無効な行動が0件(ここまでの全試合)。"""
        for a, b in itertools.product(NAMES, NAMES + ("wait",)):
            for s in PAIR_SEEDS:
                for p0, p1 in ((a, b), (b, a)):
                    _, bad, _, _ = play(p0, p1, s)
                    self.assertEqual(bad, [], f"{p0} 対 {p1} seed={s}")


if __name__ == "__main__":
    unittest.main()
