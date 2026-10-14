"""HumanBot: 実際のモックエンジンに差し込み、表示・入力ループ・フックの受け取りを確かめる。"""
import io
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import human, inputs, messages
from play_console.console_io import Screen
from play_console.games import get_game

from agent_mock import AgentMock, FixedPolicy
from arena_interface.validate import validate_action

WAIT = {"action": "wait"}


class RawInput:
    """対話入力の代わり: 空行もそのまま返す(取り消しの確認用)。尽きたら InputEnded。"""

    def __init__(self, lines):
        self.lines = list(lines)

    def read(self, prompt, ctx, screen):
        if not self.lines:
            raise inputs.InputEnded()
        text = self.lines.pop(0)
        screen.write(f"{prompt}{text}\n")
        return text


def _play(game_name, lines, scenario="short", me=0, opponent=WAIT, fallback=True, **sc_kw):
    """スクリプト入力の人間ボット(陣営 me)と、固定方針の相手で1試合を行う。"""
    game = get_game(game_name)
    sc = game.make_scenario(scenario, **sc_kw)
    cat = game.catalog(sc)
    out = io.StringIO()
    screen = Screen(out)
    src = RawInput(lines)
    if fallback:
        src = inputs.ChainedInput([src, inputs.AutopilotInput(lambda obs: WAIT, "wait")],
                                  [inputs.script_end_notice("wait")])
    bot = human.HumanBot(game, cat, me, src, screen)
    bots = [None, None]
    bots[me] = bot
    bots[1 - me] = AgentMock(FixedPolicy(opponent))
    result = game.run_match(bots, sc)
    return result, out.getvalue(), bot


def _mine(result, me=0):
    return [a for a in result.actions if a["player"] == me]


class DecideDisplayTests(unittest.TestCase):
    def test_each_decision_shows_summary_board_status_and_menu(self):
        result, out, _ = _play("battlecats", [])
        decisions = len(_mine(result))
        self.assertGreater(decisions, 1)
        for heading in ("[前回からの出来事]", "==== tick", "[盤面]", "[状態]", "[操作]"):
            self.assertEqual(out.count(heading), decisions, heading)
        self.assertIn("1) 剣士を召喚(50円)  spawn swordsman", out)
        self.assertIn("help=ヘルプ status=再表示 quit=投了", out)

    def test_clash_board_and_menu_are_shown(self):
        _, out, _ = _play("clash", [])
        self.assertIn("[建物]", out)
        self.assertIn("1) 防衛塔を建設", out)
        self.assertIn("build tower <x> <y>", out)


class NonConsumingInputTests(unittest.TestCase):
    def test_help_status_errors_and_cancel_do_not_consume_a_decision(self):
        lines = ["help", "status", "dance", "99", "spawn", "", "spawn swordsman"]
        result, out, _ = _play("battlecats", lines)
        mine = _mine(result)
        # 判断の機会は tick 0, 5, 10, 15 の4回。最初の判断で確定したのは召喚1つだけ
        self.assertEqual([a["tick"] for a in mine], [0, 5, 10, 15])
        self.assertEqual(mine[0]["action"], {"action": "spawn", "unit": "swordsman"})
        self.assertTrue(all(a["action"] == WAIT for a in mine[1:]))
        game = get_game("battlecats")
        self.assertIn(messages.help_text("battlecats", game.catalog(game.make_scenario("short"))), out)
        first_turn = out.split("> 番号かコマンドを入力: spawn swordsman")[0]
        self.assertEqual(first_turn.count("==== tick 0 "), 2)  # status で再表示
        self.assertIn("入力エラー: 「dance」は知らないコマンドです", out)
        self.assertIn("入力エラー: 番号 99 の操作はありません", out)
        self.assertIn("ユニットの種類(候補: ", out)
        self.assertIn("入力エラー: 取り消しました", out)

    def test_args_are_prompted_one_by_one_and_action_passes_validation(self):
        result, out, _ = _play("clash", ["1", "abc", "1", "", "build tower", "3", "4"])
        mine = _mine(result)
        self.assertEqual(mine[0]["action"], {"action": "build", "building": "tower", "x": 3, "y": 4})
        self.assertEqual(mine[0]["tick"], 0)
        self.assertEqual(len([a for a in mine if a["tick"] == 0]), 1)
        self.assertIn("x座標(建設できるのは 0〜9)> abc", out)
        self.assertIn("入力エラー: x座標は整数で入力してください", out)
        self.assertIn("y座標(0〜11)> 4", out)
        for a in mine:
            self.assertEqual(validate_action(a["action"], "clash"), [])

    def test_second_side_is_played_by_human(self):
        result, _, _ = _play("battlecats", ["upgrade"], me=1)
        self.assertEqual(_mine(result, 1)[0]["action"], {"action": "upgrade_income"})
        self.assertTrue(all(a["action"] == WAIT for a in _mine(result, 0)))


class ResultAndEventTests(unittest.TestCase):
    def test_valid_result_shows_money_change_right_after_input(self):
        _, out, _ = _play("battlecats", ["spawn swordsman"])
        self.assertRegex(out, r"> 番号かコマンドを入力: spawn swordsman\n剣士を召喚しました\(ID \d+\)。資金 150→100\n")

    def test_invalid_result_shows_reason_with_needed_and_owned_money(self):
        _, out, _ = _play("battlecats", ["upgrade"])
        self.assertIn("> 番号かコマンドを入力: upgrade\n"
                      "収入アップできませんでした: 資金が足りません(必要 200円、所持 150円)\n", out)

    def test_wait_result_is_shown(self):
        _, out, _ = _play("battlecats", ["wait"])
        self.assertIn("> 番号かコマンドを入力: wait\n待機しました\n", out)

    def test_next_decision_summarizes_opponent_actions_and_attacks_without_own_duplicates(self):
        spawn = {"action": "spawn", "unit": "swordsman"}
        _, out, _ = _play("battlecats", ["spawn swordsman"] * 40, scenario="basic",
                          opponent=spawn, max_ticks=200)
        summaries = [part.split("==== tick")[0] for part in out.split("[前回からの出来事]\n")[1:]]
        self.assertIn("相手: 剣士を召喚しました", summaries[1])
        self.assertTrue(any("の基地を攻撃" in s or "のユニットを攻撃" in s for s in summaries))
        self.assertFalse(any("あなた: 剣士を召喚しました" in s for s in summaries))

    def test_delivered_counts_events_and_tail_is_available_after_match(self):
        result, _, bot = _play("battlecats", ["spawn swordsman", "upgrade"])
        self.assertEqual(bot.pending_events, [])  # 最後の判断で表示済み
        tail = bot.undelivered(result.events)
        self.assertEqual(tail, result.events[bot.delivered:])
        self.assertEqual(tail[-1]["event"], "match_end")
        self.assertGreater(bot.delivered, 0)


class ResignTests(unittest.TestCase):
    def test_quit_then_yes_stops_the_match(self):
        result, out, bot = _play("battlecats", ["spawn swordsman", "quit", "y"], scenario="basic")
        self.assertEqual(result.stopped_by, 0)
        self.assertEqual([a["tick"] for a in _mine(result)], [0])  # 投了の判断では行動を処理しない
        self.assertTrue(bot.stop_requested())
        self.assertIn("投了しますか? (y/n)> y\n投了します。\n", out)
        self.assertEqual(result.events[-1]["event"], "match_end")

    def test_quit_then_other_answer_returns_to_decision(self):
        result, out, bot = _play("battlecats", ["q", "n", "quit", "はい", "spawn swordsman"])
        self.assertIsNone(result.stopped_by)
        self.assertFalse(bot.stop_requested())
        self.assertEqual(out.count("投了を取り消しました。"), 2)
        self.assertEqual(_mine(result)[0]["action"], {"action": "spawn", "unit": "swordsman"})
        self.assertEqual(len(_mine(result)), 4)

    def test_quit_on_second_side(self):
        result, _, _ = _play("clash", ["quit", "Y"], me=1)
        self.assertEqual(result.stopped_by, 1)
        self.assertEqual(_mine(result, 1), [])

    def test_end_of_interactive_input_stops_the_match(self):
        for lines in ([], ["spawn swordsman"], ["spawn"], ["quit"]):
            with self.subTest(lines=lines):
                result, out, _ = _play("battlecats", lines, fallback=False)
                self.assertEqual(result.stopped_by, 0)
                self.assertIn("入力が終わったため、投了として試合を打ち切ります。", out)

    def test_end_of_interactive_input_with_console_input(self):
        game = get_game("battlecats")
        sc = game.make_scenario("short")
        out = io.StringIO()
        bot = human.HumanBot(game, game.catalog(sc), 0, inputs.ConsoleInput(io.StringIO("wait\n")), Screen(out))
        result = game.run_match([bot, AgentMock(FixedPolicy(WAIT))], sc)
        self.assertEqual(result.stopped_by, 0)
        self.assertEqual([a["tick"] for a in _mine(result)], [0])


if __name__ == "__main__":
    unittest.main()
