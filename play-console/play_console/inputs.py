"""入力源: 対話(ConsoleInput)・スクリプト(ScriptInput)・自動操縦(AutopilotInput)・連結(ChainedInput)。

どの入力源も read(prompt, ctx, screen) でプロンプトの表示と入力のエコーまで担い、
画面とプレイ記録には対話モードで端末に見える形(プロンプト+入力+改行)を残す(8.3)。
"""
import sys
from dataclasses import dataclass
from typing import Optional, Protocol

from .commands import format_command
from .console_io import Screen


class InputEnded(Exception):
    """入力の終端。"""


@dataclass(frozen=True)
class InputContext:
    game: str
    obs: dict
    stage: str                        # "menu" | "arg" | "confirm" | "replay"


class InputSource(Protocol):
    def read(self, prompt: str, ctx: InputContext, screen: Screen) -> str: ...


def script_end_notice(autopilot_name):
    """入力スクリプトが尽きて自動操縦に切り替えるときの通知(8.4)。"""
    return f"(入力スクリプトが終わりました。以降は自動操縦({autopilot_name})で進めます)"


DEFAULT_NOTICE = "(入力が終わりました。次の入力源に切り替えます)"


class ConsoleInput:
    """標準入力から1行読む。端末が表示済みの入力はプレイ記録だけに写す。EOF で InputEnded。"""

    def __init__(self, stream=None):
        self.stream = stream

    def read(self, prompt, ctx, screen):
        screen.write(prompt)
        line = (self.stream or sys.stdin).readline()
        if line == "":
            screen.line()  # 終端では入力の改行が無いので、表示をここで改行する
            raise InputEnded()
        text = line.rstrip("\r\n")
        screen.record_only(text + "\n")
        return text


class ScriptInput:
    """行のリストを順に入力として返す。空白行と「#」で始まる行は読み飛ばす。尽きたら InputEnded。"""

    def __init__(self, lines):
        self._lines = list(lines)
        self._pos = 0

    @classmethod
    def from_file(cls, path):
        """UTF-8(BOM 付きも可)のテキストファイルから作る。"""
        with open(path, encoding="utf-8-sig") as f:
            return cls(f.read().splitlines())

    def read(self, prompt, ctx, screen):
        while self._pos < len(self._lines):
            text = self._lines[self._pos].strip()
            self._pos += 1
            if not text or text.startswith("#"):
                continue
            screen.write(f"{prompt}{text}\n")
            return text
        raise InputEnded()


class AutopilotInput:
    """方針(observation -> action)の行動をコマンド文字列で返す。尽きない。

    操作の選択(stage "menu")では方針の行動を format_command で変換し、変換できなければ "wait"。
    確認の問いには "n"、それ以外(引数の促し・保存先など)には空欄で答える。
    """

    def __init__(self, policy, name="wait"):
        self.policy, self.name = policy, name

    def read(self, prompt, ctx, screen):
        if ctx.stage == "menu":
            text = format_command(ctx.game, self.policy(ctx.obs)) or "wait"
        elif ctx.stage == "confirm":
            text = "n"
        else:
            text = ""
        screen.write(f"{prompt}{text}\n")
        return text


class ChainedInput:
    """先頭の入力源が尽きたら通知を1行表示して次の入力源へ切り替える。最後が尽きたら InputEnded。

    notices[k] は k 番目の入力源から次へ切り替えるときの通知(無ければ DEFAULT_NOTICE)。
    """

    def __init__(self, sources, notices: Optional[list] = None):
        self.sources = list(sources)
        self.notices = list(notices or [])
        self._index = 0

    def read(self, prompt, ctx, screen):
        while True:
            try:
                return self.sources[self._index].read(prompt, ctx, screen)
            except InputEnded:
                if self._index + 1 >= len(self.sources):
                    raise
                notice = self.notices[self._index] if self._index < len(self.notices) else DEFAULT_NOTICE
                screen.line(notice)
                self._index += 1
