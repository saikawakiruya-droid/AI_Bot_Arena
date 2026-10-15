"""スキーマの版("MAJOR.MINOR")の解析と、現行の版との互換判定。

現行の版は arena_interface.SCHEMA_VERSION だけを正とする。
受け入れ: MAJOR が現行と同じで、MINOR が現行以下。
"""
import re

from . import SCHEMA_VERSION

_PATTERN = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")  # 先頭の 0 は "0" そのものだけ許す


def parse_version(value):
    """"0.1" -> (0, 1)。str でない、または "数字.数字" の形でない(空白・符号・先頭の 0・"1"・"0.1.0" など)なら None。"""
    if not isinstance(value, str):
        return None
    m = _PATTERN.fullmatch(value)
    if m is None:
        return None
    return int(m.group(1)), int(m.group(2))


def is_compatible(value, current=SCHEMA_VERSION):
    """value が current と同じ MAJOR で、MINOR が current 以下なら True。例外は出さない。"""
    got, cur = parse_version(value), parse_version(current)
    return got is not None and cur is not None and got[0] == cur[0] and got[1] <= cur[1]


def check_schema_version(value, where):
    """適合なら []。不適合なら、受け取った値と対応する範囲を含む理由の1件。"""
    if is_compatible(value):
        return []
    major = parse_version(SCHEMA_VERSION)[0]
    return [f"{where}: schema_version {value!r} is not supported (supported: {major}.0-{SCHEMA_VERSION})"]
