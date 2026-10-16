"""経路探索(A*)。ルールを知らない純粋な関数(rules も import しない)。

- 移動は4方向。マスに入るときの長さは step_cost(cell)(None は通れない)。
- ゴールは、通れるマスのうち target とのマンハッタン距離が reach 以下のもの(target のマス自身は除く)。
- 同点処理は決定的: ヒープの鍵は (f, h, 挿入順)、隣のマスは neighbor_order の順に展開する。
  陣営ごとに x を反転した順を渡すと、左右反転した盤面で左右反転した経路になる。
"""
import heapq


def find_path(width, height, start, target, reach, step_cost, neighbor_order):
    """start から目標の射程に入るまでの、通過の長さの合計が最小の経路。

    start を含まないマス (x, y) の並びを返す。start がゴールなら []、経路が無ければ None。
    """
    tx, ty = target

    def is_goal(cell):
        x, y = cell
        return cell != target and abs(x - tx) + abs(y - ty) <= reach

    def h(cell):
        x, y = cell
        return max(0, abs(x - tx) + abs(y - ty) - reach)

    start = tuple(start)
    if is_goal(start):
        return []
    best = {start: 0}
    parent = {}
    closed = set()
    counter = 0
    heap = [(h(start), h(start), counter, start)]
    while heap:
        _, _, _, cell = heapq.heappop(heap)
        if cell in closed:
            continue
        if is_goal(cell):
            path = []
            while cell != start:
                path.append(cell)
                cell = parent[cell]
            path.reverse()
            return path
        closed.add(cell)
        g = best[cell]
        x, y = cell
        for dx, dy in neighbor_order:
            nxt = (x + dx, y + dy)
            if not (0 <= nxt[0] < width and 0 <= nxt[1] < height) or nxt in closed:
                continue
            cost = step_cost(nxt)
            if cost is None:
                continue
            ng = g + cost
            if ng < best.get(nxt, ng + 1):
                best[nxt] = ng
                parent[nxt] = cell
                counter += 1
                hn = h(nxt)
                heapq.heappush(heap, (ng + hn, hn, counter, nxt))
    return None
