"""ベンチマーク(計画 plan → 実行 run → 集計と保存 report)。

`llm_agent` の中でここだけが本物のエンジン・既定のボット・runner を読み込む。
読み込みの時点で契約・エンジン・runner のフォルダを sys.path に足す(エンジン本体は使う関数の中で読み込む)。
"""
from .. import bootstrap

bootstrap.add_paths()
