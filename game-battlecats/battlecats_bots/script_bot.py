"""スクリプト型ボットの窓口: 観測を受けて行動を返す関数を、そのまま試合に参加できるボットにする。

コードの読み込み・隔離・時間制限は行わない(runner の責務)。関数の例外はそのまま伝え、
エンジンがボットのエラーとして記録する。
"""


class ScriptBot:
    def __init__(self, decide, name="script"):
        self._decide = decide
        self.name = name

    def decide(self, observation):
        """関数の戻り値をそのまま返す(検証・例外の変換はしない)。"""
        return self._decide(observation)

    def __repr__(self):
        return f"ScriptBot(name={self.name!r})"
