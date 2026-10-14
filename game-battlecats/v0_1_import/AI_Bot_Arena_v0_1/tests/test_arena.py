import unittest
from arena.engine import Arena,run_match
from arena.bot_types import RuleBot,ScriptBot
class Tests(unittest.TestCase):
    def test_rules(self):
        bot=RuleBot(['資金が100以上なら盾兵を召喚','常になら 待機'])
        self.assertEqual(bot.decide({'money':120})['unit'],'shield')
        self.assertEqual(bot.decide({'money':10})['action'],'wait')
    def test_match(self):
        bot=ScriptBot(lambda obs:{'action':'spawn','unit':'swordsman'} if obs['money']>=50 else {'action':'wait'})
        arena,result=run_match([bot,bot],max_ticks=20)
        self.assertEqual(result['ticks'],20)
        self.assertGreater(len(arena.events),0)
    def test_invalid_action(self):
        a=Arena();a.act(0,{'action':'spawn','unit':'dragon'});self.assertFalse(a.actions[-1]['valid'])
if __name__=='__main__': unittest.main()
