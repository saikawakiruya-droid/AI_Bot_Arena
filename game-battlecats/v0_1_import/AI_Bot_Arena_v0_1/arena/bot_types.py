import json, urllib.request

class ScriptBot:
    def __init__(self,decider): self.decider=decider
    def decide(self,observation): return self.decider(observation)

class RuleBot:
    # Supported Japanese grammar, parsed once before matches.
    UNIT_MAP={'剣士':'swordsman','盾兵':'shield','弓兵':'archer'}
    def __init__(self,lines):
        self.rules=[]
        for line in lines:
            line=line.strip()
            if not line or line.startswith('#'): continue
            if 'なら' not in line: raise ValueError('ルール形式: 条件なら行動: '+line)
            cond,act=line.split('なら',1); cond=cond.strip(); act=act.strip()
            if cond=='常に': test=lambda o: True
            elif cond.startswith('資金が') and cond.endswith('以上'):
                threshold=int(cond[3:-2]); test=lambda o,n=threshold:o['money']>=n
            elif cond.startswith('敵が') and cond.endswith('体以上'):
                threshold=int(cond[2:-3]); test=lambda o,n=threshold:len(o['enemies'])>=n
            else: raise ValueError('未対応の条件: '+cond)
            if act=='待機': action={'action':'wait'}
            elif act=='資金強化': action={'action':'upgrade_income'}
            elif act.endswith('を召喚') and act[:-3] in self.UNIT_MAP:
                action={'action':'spawn','unit':self.UNIT_MAP[act[:-3]]}
            else: raise ValueError('未対応の行動: '+act)
            self.rules.append((test,action))
    def decide(self,observation):
        for test,action in self.rules:
            if test(observation): return dict(action)
        return {'action':'wait'}

class HttpAgentBot:
    def __init__(self,url,timeout=2.0):
        if not url.startswith('http://127.0.0.1:') and not url.startswith('http://localhost:'):
            raise ValueError('v0.1 only permits loopback HTTP agent URLs')
        self.url=url; self.timeout=timeout
    def decide(self,observation):
        data=json.dumps(observation).encode('utf-8')
        req=urllib.request.Request(self.url,data=data,headers={'Content-Type':'application/json'},method='POST')
        with urllib.request.urlopen(req,timeout=self.timeout) as resp:
            return json.loads(resp.read(65536))
