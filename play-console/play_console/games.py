"""ゲーム定義の登録表: エンジン・シナリオ・カタログ・相手(自動操縦)の方針をゲームごとにまとめる。"""
import dataclasses
from dataclasses import dataclass
from typing import Any, Callable

import battlecats_mock
import clash_mock
from agent_mock import ClashScriptPolicy, FixedPolicy, RandomPolicy, ThresholdPolicy

WAIT = {"action": "wait"}


def _choices_error(kind, name, choices):
    return ValueError(f"{kind}「{name}」はありません。選べる値: {', '.join(choices)}")


@dataclass(frozen=True)
class GameSpec:
    name: str                       # "battlecats" | "clash"
    title: str                      # "にゃんこ型" | "クラクラ型"
    run_match: Callable[..., Any]   # エンジンの対戦関数 run_match(bots, scenario)
    scenarios: dict                 # エンジンの SCENARIOS
    default_scenario: str
    policies: dict                  # 方針名 -> (scenario, player) -> observation->action の関数
    default_opponent: str
    catalog_fn: Callable[[Any], dict]
    engine: str = "mock"            # "mock" | "real"

    def make_scenario(self, name, seed=None, max_ticks=None):
        """シナリオ名のシナリオに、指定された乱数シード・最大tickを反映した複製を返す。"""
        if name not in self.scenarios:
            raise _choices_error("シナリオ", name, self.scenarios)
        changes = {k: val for k, val in (("seed", seed), ("max_ticks", max_ticks)) if val is not None}
        return dataclasses.replace(self.scenarios[name], **changes)

    def make_policy(self, name, scenario, player):
        """方針名の方針(observation -> action)を、シナリオと陣営に合わせて作る。"""
        if name not in self.policies:
            raise _choices_error("方針", name, self.policies)
        return self.policies[name](scenario, player)

    def catalog(self, scenario):
        """エンジンが公開するルールの値。"""
        return self.catalog_fn(scenario)


GAMES = {
    "battlecats": GameSpec(
        name="battlecats", title="にゃんこ型",
        run_match=battlecats_mock.run_match, scenarios=battlecats_mock.SCENARIOS,
        default_scenario="basic",
        policies={
            "threshold": lambda sc, p: ThresholdPolicy(),
            "random": lambda sc, p: RandomPolicy("battlecats", seed=sc.seed + p),
            "spawn": lambda sc, p: FixedPolicy({"action": "spawn", "unit": "swordsman"}),
            "wait": lambda sc, p: FixedPolicy(WAIT),
        },
        default_opponent="threshold", catalog_fn=battlecats_mock.catalog),
    "clash": GameSpec(
        name="clash", title="クラクラ型",
        run_match=clash_mock.run_match, scenarios=clash_mock.SCENARIOS,
        default_scenario="basic",
        policies={
            "script": lambda sc, p: ClashScriptPolicy(),
            "random": lambda sc, p: RandomPolicy("clash", seed=sc.seed + p, width=sc.width, height=sc.height),
            "wait": lambda sc, p: FixedPolicy(WAIT),
        },
        default_opponent="script", catalog_fn=clash_mock.catalog),
}


# ゲームごとに選べるエンジン(先頭が既定)
ENGINES = {"battlecats": ("mock", "real"), "clash": ("mock", "real")}
ENGINE_TITLES = {"mock": "モック", "real": "本物"}

_REAL_GAMES = {}


def _preset_policy(name):
    def make(sc, p):
        from battlecats_bots import make_preset
        import battlecats_engine
        return make_preset(name, battlecats_engine.catalog(sc)).decide
    return make


def _clash_preset_policy(name):
    def make(sc, p):
        from clash_bots import make_preset
        import clash_engine
        return make_preset(name, clash_engine.catalog(sc)).decide
    return make


def _real_battlecats():
    """本物のにゃんこ型の定義。モックと同じ方針+既定のボット、既定の相手は counter。

    本物のエンジンは選ばれたときだけ読み込む(モックだけを使う側は game-battlecats が無くても動く)。
    """
    import battlecats_engine
    from battlecats_bots import PRESETS
    mock = GAMES["battlecats"]
    policies = dict(mock.policies)
    policies.update({name: _preset_policy(name) for name in PRESETS})
    return dataclasses.replace(
        mock, run_match=battlecats_engine.run_match, scenarios=battlecats_engine.SCENARIOS,
        policies=policies, default_opponent="counter", catalog_fn=battlecats_engine.catalog, engine="real")


def _real_clash():
    """本物のクラクラ型の定義。モックと同じ方針+既定のボット、既定の相手は balanced。

    本物のエンジンは選ばれたときだけ読み込む(モックだけを使う側は game-clash の本物が無くても動く)。
    """
    import clash_engine
    from clash_bots import PRESETS
    mock = GAMES["clash"]
    policies = dict(mock.policies)
    policies.update({name: _clash_preset_policy(name) for name in PRESETS})
    return dataclasses.replace(
        mock, run_match=clash_engine.run_match, scenarios=clash_engine.SCENARIOS,
        policies=policies, default_opponent="balanced", catalog_fn=clash_engine.catalog, engine="real")


_REAL_FACTORIES = {"battlecats": _real_battlecats, "clash": _real_clash}


def get_game(name, engine="mock"):
    """ゲーム名とエンジン名(既定はモック)の定義を返す。無ければ選べる値の一覧つきの ValueError。"""
    if name not in GAMES:
        raise _choices_error("ゲーム", name, GAMES)
    engines = ENGINES[name]
    if engine not in engines:
        raise ValueError(f"エンジン「{engine}」は {GAMES[name].title} にはありません。選べる値: {', '.join(engines)}")
    if engine == "mock":
        return GAMES[name]
    if name not in _REAL_GAMES:
        _REAL_GAMES[name] = _REAL_FACTORIES[name]()
    return _REAL_GAMES[name]
