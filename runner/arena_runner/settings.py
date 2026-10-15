"""実行の上限(RunLimits)、サンドボックスの設定(SandboxSettings)、エンジンの割り当て(Settings)。"""
from __future__ import annotations

import dataclasses
import json
import math
import pathlib
from dataclasses import dataclass, field

from .errors import ConfigError

# runner が定める絶対の上限(設定でもこれを超えられない)
ABSOLUTE_LIMITS: dict[str, float] = {
    "max_matches": 10000,
    "max_wall_seconds": 21600,
    "parallelism": 8,
    "decision_timeout_s": 10.0,
    "match_think_budget_s": 600.0,
    "startup_timeout_s": 120.0,
}
_INTEGER_FIELDS = ("max_matches", "parallelism")

DEFAULT_ENGINE_MODULES: dict[str, str] = {"battlecats": "battlecats_mock", "clash": "clash_mock"}
DEFAULT_CONFIG_PATH = pathlib.Path(__file__).resolve().parents[1] / "config.json"


@dataclass(frozen=True)
class RunLimits:
    max_matches: int = 500               # 1回の実行あたりの最大試合数
    max_wall_seconds: float = 1800       # 1回の実行の最大の時間(秒)
    parallelism: int = 1                 # 同時に進める試合の数
    decision_timeout_s: float = 1.0      # コンテナ内のボットの判断ごとの制限時間
    match_think_budget_s: float = 30.0   # 1試合の考える時間の合計
    startup_timeout_s: float = 30.0      # コンテナの起動(準備完了)の待ち時間

    def validate(self) -> None:
        """正の数でない・絶対の上限を超える値があれば ConfigError。"""
        for f in dataclasses.fields(self):
            name = f.name
            value = getattr(self, name)
            cap = ABSOLUTE_LIMITS[name]
            is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
            if not is_number or not math.isfinite(value) or value <= 0:
                raise ConfigError(f"上限の設定 {name} の値 {value!r} が正の数ではありません。",
                                  f"{name} には 0 より大きく {cap} 以下の数を指定してください。")
            if name in _INTEGER_FIELDS and value != int(value):
                raise ConfigError(f"上限の設定 {name} の値 {value!r} が整数ではありません。",
                                  f"{name} には 1 以上 {cap} 以下の整数を指定してください。")
            if value > cap:
                raise ConfigError(f"上限の設定 {name} の値 {value!r} が絶対の上限 {cap} を超えています。",
                                  f"{name} を {cap} 以下にしてください。")


@dataclass(frozen=True)
class SandboxSettings:
    image: str = "python:3.12-slim"
    memory: str = "256m"
    cpus: str = "1.0"
    pids_limit: int = 64
    tmpfs_size: str = "16m"
    max_line_bytes: int = 65536          # 受け渡しの1行の大きさの上限
    max_source_bytes: int = 262144       # ボットのソースの大きさの上限
    user: str = "65534:65534"            # 非rootの利用者(nobody)


@dataclass(frozen=True)
class Settings:
    """ゲーム名→エンジンのモジュール名。本物のエンジンへの差し替えは config.json の engines で行う。"""

    engine_modules: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ENGINE_MODULES))


def load_settings(path: pathlib.Path | None = None) -> Settings:
    """任意の設定ファイル(既定は runner/config.json)を読む。無ければ既定値。

    形式: {"engines": {"<ゲーム名>": "<モジュール名>", ...}}。書いたゲームだけ既定値を上書き・追加する。
    """
    path = DEFAULT_CONFIG_PATH if path is None else pathlib.Path(path)
    if not path.exists():
        return Settings()
    hint = '{"engines": {"battlecats": "battlecats_mock"}} の形に直すか、ファイルを消して既定値を使ってください。'
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ConfigError(f"設定ファイル {path.name} を読めません({e})。", hint) from e
    if not isinstance(data, dict):
        raise ConfigError(f"設定ファイル {path.name} の中身が JSON のオブジェクトではありません。", hint)
    engines = data.get("engines", {})
    if not isinstance(engines, dict):
        raise ConfigError(f"設定ファイル {path.name} の engines がオブジェクトではありません。", hint)
    modules = dict(DEFAULT_ENGINE_MODULES)
    for game, module in engines.items():
        if not isinstance(module, str) or not module.strip():
            raise ConfigError(f"設定ファイル {path.name} の engines.{game} がモジュール名(空でない文字列)ではありません。",
                              hint)
        modules[str(game)] = module
    return Settings(engine_modules=modules)
