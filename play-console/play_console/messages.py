"""日本語のメッセージカタログと、行動結果・イベント・試合結果・ヘルプの文章化。

カタログのキーは契約(arena_interface.validate の UNITS・BUILDINGS・ACTIONS・INVALID_REASONS・
EVENTS・COMMON_EVENTS)の語彙と1対1に対応する(網羅はテストで確かめる)。
文章に埋め込む値は、エンジンが渡したもの(観測・行動結果・イベント・サマリー・カタログ)だけから得る。
"""

UNIT_NAMES = {
    "battlecats": {"swordsman": "剣士", "shield": "盾兵", "archer": "弓兵"},
    "clash": {"soldier": "兵士", "archer": "弓兵"},
}

BUILDING_NAMES = {"town_hall": "タウンホール", "tower": "防衛塔", "mine": "鉱山", "wall": "壁"}

ACTION_TEXT = {
    "battlecats": {"spawn": "召喚", "upgrade_income": "収入アップ", "wait": "待機"},
    "clash": {"build": "建設", "upgrade": "強化", "train": "訓練", "deploy": "出撃", "wait": "待機"},
}

# 無効理由の説明(値なしで使える文)
REASON_TEXT = {
    "unknown_action": "知らない行動です",
    "unknown_unit": "知らないユニットの種類です",
    "unknown_building": "建てられない建物の種類です",
    "bad_params": "行動の引数が正しくありません",
    "insufficient_money": "資金が足りません",
    "unit_limit": "ユニット数が上限に達しています",
    "income_cap": "収入が上限に達しています",
    "out_of_bounds": "範囲の外です",
    "occupied": "そのマスにはすでに建物があります",
    "max_level": "建物はすでに最大レベルです",
    "no_trained_unit": "訓練済みのユニットがありません",
    "not_found": "指定した建物が見つかりません(自分の建物のIDを指定してください)",
}

# 無効理由の補足(値が得られたときだけ REASON_TEXT の後ろに足す。str.format の名前つき引数)
REASON_DETAIL = {
    "insufficient_money": "(必要 {need}円、所持 {have}円)",
    "unit_limit": "(上限 {limit}体)",
    "income_cap": "(上限 {cap})",
    "out_of_bounds": "(建設できる範囲は x={x0}〜{x1}、y=0〜{ymax}。盤面は 幅{width}×高さ{height})",
    "max_level": "(最大レベル {max_level})",
}
# 出撃の範囲外(建設範囲は関係ない)で使う、盤面の大きさだけの補足
BOARD_DETAIL = "(盤面は 幅{width}×高さ{height}、x=0〜{xmax}、y=0〜{ymax})"

# イベントの要約表現(str.format の名前つき引数。イベントの項目と、要約で足す派生値を使う)
# hit / base_hit は件数(count)と合計ダメージ(damage)でまとめた形
_COMMON_EVENT_TEXT = {
    "invalid_action": "無効な行動をしました(理由: {reason_text})",
    "bot_error": "ボットの内部エラーで待機に置き換えられました({error})",
    "match_end": "試合が終わりました(tick {ticks}、{winner_text})",
}
EVENT_TEXT = {
    "battlecats": {
        "spawn": "{unit_name}を召喚しました(ID {id})",
        "upgrade_income": "収入を上げました(収入 {income})",
        "hit": "{target_side}のユニットを攻撃 {count}回、合計 {damage} ダメージ",
        "base_hit": "{target_side}の基地を攻撃 {count}回、合計 {damage} ダメージ({target_side}の基地HP {hp})",
        "death": "{unit_name}が倒されました",
        **_COMMON_EVENT_TEXT,
    },
    "clash": {
        "build": "{building_name}を建てました(ID {id}、座標 x={x}, y={y})",
        "upgrade": "{building_name}(ID {id})を強化しました(レベル {level})",
        "train": "{unit_name}を訓練しました",
        "deploy": "{unit_name}を出撃させました(ID {id}、座標 x={x}, y={y})",
        "hit": "{target_side}の建物・ユニットを攻撃 {count}回、合計 {damage} ダメージ",
        "destroyed": "{target_side}の{building_name}(ID {id})を破壊しました",
        "death": "{unit_name}が倒されました",
        **_COMMON_EVENT_TEXT,
    },
}


def side_label(player, me):
    """陣営の呼び名: 自分なら「あなた」、そうでなければ「相手」。"""
    return "あなた" if player == me else "相手"
