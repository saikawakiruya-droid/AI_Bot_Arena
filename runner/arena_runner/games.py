"""GameAdapter: ゲーム名→エンジンの公開APIの窓口。

エンジンから取得する名前は ENGINE_NAMES(run_match・Scenario・SCENARIOS・catalog)だけ。
エンジンのモジュール名は Settings.engine_modules の割り当てから読み、本物のエンジンに差し替えられる。
"""
from __future__ import annotations

import dataclasses
import hashlib
import importlib
import json
from typing import Any

from .errors import ConfigError
from .settings import Settings

ENGINE_NAMES: tuple[str, ...] = ("run_match", "Scenario", "SCENARIOS", "catalog")


class GameAdapter:
    def __init__(self, game: str, module_name: str) -> None:
        try:
            module = importlib.import_module(module_name)
        except ImportError as e:
            raise ConfigError(f"ゲーム {game} のエンジンのモジュール {module_name} を読み込めません({e})。",
                              "runner/config.json の engines の割り当てを確かめてください。") from e
        missing = [n for n in ENGINE_NAMES if not hasattr(module, n)]
        if missing:
            raise ConfigError(
                f"ゲーム {game} のエンジンのモジュール {module_name} に公開名 {', '.join(missing)} がありません。",
                f"エンジンは {', '.join(ENGINE_NAMES)} を公開している必要があります。")
        self.game = game
        self.module_name = module_name
        self._run_match = module.run_match
        self._scenarios: dict[str, Any] = module.SCENARIOS
        self._catalog = module.catalog

    def scenario_names(self) -> list[str]:
        return sorted(self._scenarios)

    def _check_scenario(self, name: str) -> Any:
        if name not in self._scenarios:
            raise ConfigError(f"ゲーム {self.game} にシナリオ {name!r} はありません。",
                              f"選べるシナリオ: {', '.join(self.scenario_names())}")
        return self._scenarios[name]

    def scenario(self, name: str, seed: int) -> Any:
        """シナリオの他の値を変えず、乱数シードだけを差し替えた新しいシナリオを返す(5.4)。"""
        return dataclasses.replace(self._check_scenario(name), seed=seed)

    def run(self, bots: tuple[Any, Any], scenario: Any) -> Any:
        return self._run_match(bots, scenario)

    def rules_fingerprint(self, scenario_name: str) -> str:
        """カタログ(ルールの値)の正規化 JSON の sha256 の先頭16文字(6.6)。"""
        self._check_scenario(scenario_name)
        text = json.dumps(self._catalog(scenario_name), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def get_game(game: str, settings: Settings) -> GameAdapter:
    """ゲーム名から窓口を作る。未知のゲームは選べる値つきの ConfigError(5.5)。"""
    modules = settings.engine_modules
    if game not in modules:
        raise ConfigError(f"ゲーム {game!r} はありません。", f"選べるゲーム: {', '.join(sorted(modules))}")
    return GameAdapter(game, modules[game])
