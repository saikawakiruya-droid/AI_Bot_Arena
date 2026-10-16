"""マップの範囲(建設・出撃)、地形の展開(左右反転)、陣営から見た座標、同点の鍵。

マスは (x, y) のタプル。範囲は両端を含む (x0, x1)。
先手の範囲・タウンホール・地形を mirror_x で写したものが後手のものになる。
"""
from . import rules


def mirror_x(width, x):
    """左右反転した x(W - 1 - x)。"""
    return width - 1 - x


def build_x_range(width, player):
    """建設範囲 (x0, x1)。自陣側の端から幅 floor(W*2/5)。"""
    return tuple(rules._build_x_range(width, player))


def deploy_x_range(width, player):
    """出撃範囲 (x0, x1)。自陣側の半分。"""
    return tuple(rules._deploy_x_range(width, player))


def town_hall_position(scenario, player):
    """タウンホールのマス。先手 (1, floor(H/2))、後手はその左右反転。"""
    return tuple(rules._town_hall_position(rules.resolve_scenario(scenario), player))


def all_obstacles(scenario):
    """両陣営の地形のマス(先手側の定義 + 左右反転した後手側)。"""
    sc = rules.resolve_scenario(scenario)
    return frozenset((x, y) for x, y in sc.obstacles) | frozenset(
        (mirror_x(sc.width, x), y) for x, y in sc.obstacles)


def _in_zone(sc, x_range, cell):
    x, y = cell
    x0, x1 = x_range
    return x0 <= x <= x1 and 0 <= y < sc.height


def in_build_zone(scenario, player, cell):
    """盤面の中で、その陣営の建設範囲にあるか。"""
    sc = rules.resolve_scenario(scenario)
    return _in_zone(sc, build_x_range(sc.width, player), cell)


def in_deploy_zone(scenario, player, cell):
    """盤面の中で、その陣営の出撃範囲にあるか。"""
    sc = rules.resolve_scenario(scenario)
    return _in_zone(sc, deploy_x_range(sc.width, player), cell)


def tie_key(width, owner, cell):
    """同点の鍵 (y, 陣営から見た x)。後手は x を左右反転して比べるので、選択が左右対称になる。"""
    x, y = cell
    return (y, x if owner == 0 else mirror_x(width, x))
