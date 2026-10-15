"""サンドボックス: AI生成ボットを Docker のコンテナの中だけで動かす部品。"""
import logging

# ライブラリとしての既定: 利用者(CLI など)がログの出し先を決めるまで何も出さない
logging.getLogger("arena_runner").addHandler(logging.NullHandler())
