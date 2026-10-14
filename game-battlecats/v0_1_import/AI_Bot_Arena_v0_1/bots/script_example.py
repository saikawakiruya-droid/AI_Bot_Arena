def decide(observation):
    money=observation['money']
    if len(observation['enemies'])>=2 and money>=150:
        return {'action':'spawn','unit':'archer'}
    if money>=100: return {'action':'spawn','unit':'shield'}
    if money>=50: return {'action':'spawn','unit':'swordsman'}
    return {'action':'wait'}
