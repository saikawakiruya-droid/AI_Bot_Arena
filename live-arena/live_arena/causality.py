"""イベント → 判断の結び付け(CausalityIndex)。

エンジンのイベントの由来 `cause.action_seq`(同じ試合の行動の記録の添字)を、その行動を確定した
判断の ID(DecisionRecord.decision_id)に引き当てる。試合スレッドだけが使う。
"""


def _is_seq(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


class CausalityIndex:
    def __init__(self):
        self._by_seq = {}

    def register(self, action_seq, decision_id):
        """行動番号とそれを確定した判断の ID を結ぶ。同じ番号を別の判断へ結び直すことはできない。"""
        if not _is_seq(action_seq):
            raise ValueError(f"行動番号は0以上の整数で指定してください: {action_seq!r}")
        old = self._by_seq.get(action_seq)
        if old is not None and old != decision_id:
            raise ValueError(f"行動番号 {action_seq} はすでに判断 {old} に結び付いています")
        self._by_seq[action_seq] = decision_id

    def decision_for(self, action_seq):
        """行動番号の判断の ID。未登録・None なら None。"""
        return self._by_seq.get(action_seq) if _is_seq(action_seq) else None

    def attribute(self, event, current_decision_id):
        """イベントが由来する判断の ID。

        判断の処理中(current_decision_id が与えられた)のイベントはその判断へ。それ以外は
        cause.action_seq から引く。cause が無い・action_seq が None・未登録なら None(行動に由来しない)。
        """
        if current_decision_id is not None:
            return current_decision_id
        cause = event.get("cause") if isinstance(event, dict) else None
        if not isinstance(cause, dict):
            return None
        return self.decision_for(cause.get("action_seq"))
