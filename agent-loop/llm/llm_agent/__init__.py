"""ローカル LLM(Ollama)が試合中の判断をするボット。

このパッケージの読み込みでは runner とエンジンを読み込まない(ベンチマーク `bench` を除く)。
"""
from .bot import DecisionRecord, LlmBot, LlmDecisionError
from .ollama_client import OllamaClient, OllamaError
from .settings import LlmConfigError, LlmSettings

__all__ = ["LlmBot", "LlmSettings", "LlmConfigError", "LlmDecisionError", "DecisionRecord",
           "OllamaClient", "OllamaError"]
