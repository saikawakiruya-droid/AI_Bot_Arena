import json, random
from dataclasses import dataclass

STATS = {'swordsman':(50,90,14,1,1,2),'shield':(100,220,9,1,1,3),'archer':(150,65,18,5,2,3)}
@dataclass
class Unit:
    owner:int; kind:str; x:int; hp:int; cooldown:int=0

class Arena:
    def __init__(self, seed=1, max_ticks=400, decision_interval=5):
        self.rng=random.Random(seed); self.seed=seed; self.max_ticks=max_ticks; self.interval=decision_interval
        self.tick=0; self.money=[150,150]; self.income=[10,10]; self.base_hp=[1000,1000]; self.units=[]; self.events=[]; self.actions=[]
    def log(self, kind, **kw):
        self.events.append({'tick':self.tick,'event':kind,**kw})
    def observe(self, player):
        return {'tick':self.tick,'player':player,'money':self.money[player], 'income':self.income[player],
                'my_base_hp':self.base_hp[player], 'enemy_base_hp':self.base_hp[1-player],
                'my_units':[{'type':u.kind,'x':u.x,'hp':u.hp} for u in self.units if u.owner==player],
                'enemies':[{'type':u.kind,'x':u.x,'hp':u.hp} for u in self.units if u.owner!=player],
                'available_actions':['spawn','upgrade_income','wait']}
    def act(self, player, action):
        if not isinstance(action,dict): action={'action':'wait'}
        name=action.get('action','wait'); valid=True; reason='ok'
        if name=='spawn':
            kind=action.get('unit'); stats=STATS.get(kind)
            if stats is None: valid=False; reason='unknown_unit'
            elif self.money[player]<stats[0]: valid=False; reason='insufficient_money'
            elif sum(u.owner==player for u in self.units)>=30: valid=False; reason='unit_limit'
            else:
                self.money[player]-=stats[0]; self.units.append(Unit(player,kind,5 if player==0 else 95,stats[1])); self.log('spawn',player=player,unit=kind)
        elif name=='upgrade_income':
            if self.money[player]<200: valid=False; reason='insufficient_money'
            elif self.income[player]>=30: valid=False; reason='income_cap'
            else: self.money[player]-=200; self.income[player]+=5; self.log('upgrade_income',player=player,income=self.income[player])
        elif name!='wait': valid=False; reason='unknown_action'
        record={'tick':self.tick,'player':player,'action':action,'valid':valid,'reason':reason}
        self.actions.append(record)
        if not valid: self.log('invalid_action',player=player,reason=reason)
    def step(self):
        self.tick+=1
        if self.tick%5==0:
            for p in (0,1): self.money[p]=min(1000,self.money[p]+self.income[p])
        # Sequential deterministic combat; dead units are removed after each tick.
        for u in list(self.units):
            if u.hp<=0: continue
            cost,hp,damage,reach,delay,speed=STATS[u.kind]
            opponents=[v for v in self.units if v.owner!=u.owner and v.hp>0]
            in_range=[v for v in opponents if abs(v.x-u.x)<=reach]
            if u.cooldown>0: u.cooldown-=1
            if in_range:
                if u.cooldown==0:
                    target=min(in_range,key=lambda v:(abs(v.x-u.x),v.x))
                    target.hp-=damage; u.cooldown=delay
                    self.log('hit',player=u.owner,target_player=target.owner,unit=u.kind,target=target.kind,damage=damage)
            elif (u.owner==0 and u.x>=99-reach) or (u.owner==1 and u.x<=1+reach):
                if u.cooldown==0:
                    target=1-u.owner; self.base_hp[target]=max(0,self.base_hp[target]-damage); u.cooldown=delay
                    self.log('base_hit',player=u.owner,target_player=target,damage=damage,hp=self.base_hp[target])
            else:
                u.x=max(1,min(99,u.x+(speed if u.owner==0 else -speed)))
        for u in self.units:
            if u.hp<=0: self.log('death',player=u.owner,unit=u.kind)
        self.units=[u for u in self.units if u.hp>0]
    def finished(self):
        return self.tick>=self.max_ticks or min(self.base_hp)<=0
    def result(self):
        if self.base_hp[0]==self.base_hp[1]: winner=None
        else: winner=0 if self.base_hp[0]>self.base_hp[1] else 1
        return {'winner':winner,'ticks':self.tick,'base_hp':self.base_hp,'money':self.money,'seed':self.seed,'action_count':len(self.actions),'invalid_actions':sum(not x['valid'] for x in self.actions)}

def run_match(bots,seed=1,max_ticks=400,interval=5):
    arena=Arena(seed,max_ticks,interval)
    while not arena.finished():
        if arena.tick%interval==0:
            # Both players observe the same pre-action world state.
            observations=[arena.observe(p) for p in (0,1)]
            for p in (0,1):
                try: action=bots[p].decide(observations[p])
                except Exception as e:
                    arena.log('bot_error',player=p,error=str(e)[:250]); action={'action':'wait'}
                arena.act(p,action)
        arena.step()
    result=arena.result(); arena.log('match_end',**result)
    return arena,result
