"""出力先と文字コードの設定: 画面とプレイ記録への同時出力、標準出力の UTF-8 設定。

このモジュールはパッケージ内の他のモジュールに依存しない。
"""
import sys
from typing import Optional, TextIO


def configure_stdio() -> None:
    """標準出力と標準エラーを UTF-8・置換モードにする(9.2, 9.3)。

    reconfigure を持たない出力先(差し替えられた StringIO など)は何もしない。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


class Screen:
    """画面とプレイ記録の両方に同じ内容を書く(8.5)。

    プレイ記録のファイルは呼び出し側が UTF-8・改行 LF で開いて record に渡す。
    """

    def __init__(self, out: TextIO, record: Optional[TextIO] = None) -> None:
        self.out = out
        self.record = record

    def write(self, text: str) -> None:
        """画面とプレイ記録の両方へ書く。"""
        self.out.write(text)
        self.out.flush()
        if self.record is not None:
            self.record.write(text)

    def line(self, text: str = "") -> None:
        """1行(末尾に改行)を書く。"""
        self.write(text + "\n")

    def record_only(self, text: str) -> None:
        """プレイ記録だけへ書く(端末が表示済みの対話入力の写し)。"""
        if self.record is not None:
            self.record.write(text)
