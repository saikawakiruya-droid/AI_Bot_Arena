"""ベンチマークの起動スクリプト: python agent-loop/llm/benchmark.py --models qwen3:4b [options]

読み込みパス(契約・本物のエンジン・runner)を足してから llm_agent.cli.main を呼ぶ。使い方は --help。
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from llm_agent import bootstrap  # noqa: E402

bootstrap.add_paths()

from llm_agent.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
