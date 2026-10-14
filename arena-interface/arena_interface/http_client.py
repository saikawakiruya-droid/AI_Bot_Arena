"""外部エージェント(HTTP POST /decide)の参照クライアント。既定は loopback のみ。"""
import json
import urllib.error
import urllib.request
from urllib.parse import urlparse

MAX_BODY = 65536


class HttpBot:
    def __init__(self, url, timeout=2.0, allow_remote=False):
        host = urlparse(url).hostname
        if not allow_remote and host not in ("127.0.0.1", "localhost"):
            raise ValueError("only loopback agent URLs are allowed")
        self.url, self.timeout = url, timeout

    def decide(self, observation):
        data = json.dumps(observation).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read(MAX_BODY))
        except urllib.error.HTTPError as e:
            e.close()
            raise AgentHttpError(e.code) from None


class AgentHttpError(RuntimeError):
    """エージェントがHTTPエラー(4xx/5xx)を返した。"""

    def __init__(self, code):
        super().__init__(f"agent returned HTTP {code}")
        self.code = code
