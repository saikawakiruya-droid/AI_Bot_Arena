"""偽の Ollama サーバー(テスト用)。

テストの中でスレッドとして 127.0.0.1 の空きポートに起動し、台本(要求ごとの応答)を順に返す。
受け取った要求は requests に記録する。実際の LLM サーバー・モデル・ネットワークには依存しない。

使い方:
    server = FakeOllama(script=[reply('{"action": "wait"}')]).start()
    self.addCleanup(server.stop)
    OllamaClient(server.base_url) ...
    server.chat_bodies()   # 受け取った /api/chat の要求の本文(JSON を解釈した辞書)の列

対応するパス:
    POST /api/chat     台本の次の応答(台本が空なら default、それも無ければ 500 と error 文)
    GET  /api/tags     {"models": [{"name": ...}, ...]}
    GET  /api/version  {"version": ...}
"""
import http.server
import json
import socket
import threading

_MS_TO_NS = 1_000_000


def reply(content="", *, thinking=None, prompt_tokens=100, eval_tokens=20, prompt_eval_ms=50.0, eval_ms=200.0,
          load_ms=1.0, done_reason="stop", metrics=True, extra=None, delay=0.0, status=200, error=None,
          disconnect=False, huge=None, raw=None):
    """/api/chat への1回分の応答の台本を作る。

    - content / thinking: message.content と message.thinking(thinking が None なら項目なし)
    - prompt_tokens / eval_tokens / *_ms: 計測値。Ollama と同じくトークン数と時間(ナノ秒)の項目で返す。
      metrics=False なら計測値の項目をすべて省く
    - extra: 応答の最上位の項目に上書きで足す辞書(型違いの計測値などを試すため)
    - delay: 応答を返す前に待つ秒数
    - status / error: 状態コードと error 文。status が 200 以外なら本文は {"error": error}
    - disconnect: 応答を返さずに接続を切る
    - huge: 本文がこのバイト数以上になるように content を伸ばす(JSON としては正しい)
    - raw: 本文をこの bytes のまま返す(壊れた JSON などを試すため)
    """
    return {"content": content, "thinking": thinking, "prompt_tokens": prompt_tokens, "eval_tokens": eval_tokens,
            "prompt_eval_ms": prompt_eval_ms, "eval_ms": eval_ms, "load_ms": load_ms, "done_reason": done_reason,
            "metrics": metrics, "extra": dict(extra or {}), "delay": float(delay), "status": int(status),
            "error": error, "disconnect": bool(disconnect), "huge": huge, "raw": raw}


def _chat_body(step, model):
    """台本の1件から /api/chat の応答本文(bytes)を作る。"""
    if step["raw"] is not None:
        return step["raw"]
    if step["status"] != 200:
        return json.dumps({"error": step["error"] or "error"}).encode("utf-8")
    content = step["content"]
    if step["huge"]:
        content = content + "a" * int(step["huge"])
    message = {"role": "assistant", "content": content}
    if step["thinking"] is not None:
        message["thinking"] = step["thinking"]
    body = {"model": model, "created_at": "2026-01-01T00:00:00Z", "message": message, "done": True,
            "done_reason": step["done_reason"]}
    if step["metrics"]:
        body.update({
            "prompt_eval_count": step["prompt_tokens"],
            "eval_count": step["eval_tokens"],
            "prompt_eval_duration": int(step["prompt_eval_ms"] * _MS_TO_NS),
            "eval_duration": int(step["eval_ms"] * _MS_TO_NS),
            "load_duration": int(step["load_ms"] * _MS_TO_NS),
            "total_duration": int((step["prompt_eval_ms"] + step["eval_ms"] + step["load_ms"]) * _MS_TO_NS),
        })
    body.update(step["extra"])
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # テストの出力を汚さない
        pass

    def _read_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n > 0 else b""

    def _send(self, status, data, content_type="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def _send_json(self, status, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):
        fake = self.server.fake
        fake._record("GET", self.path, b"")
        if self.path == "/api/tags":
            self._send_json(200, {"models": [{"name": n, "model": n} for n in fake.models]})
        elif self.path == "/api/version":
            self._send_json(200, {"version": fake.version})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        fake = self.server.fake
        raw = self._read_body()
        body = fake._record("POST", self.path, raw)
        if self.path != "/api/chat":
            self._send_json(404, {"error": "not found"})
            return
        step = fake._next_step()
        if step is None:
            self._send_json(500, {"error": "fake_ollama: 台本の応答がありません"})
            return
        if step["delay"] > 0 and fake._stopping.wait(step["delay"]):
            return  # 停止中。応答せずに終える
        if step["disconnect"]:
            self.close_connection = True
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return
        model = body.get("model", "") if isinstance(body, dict) else ""
        try:
            self._send(step["status"], _chat_body(step, model))
        except OSError:
            pass  # 相手が先に切った(期限切れなど)


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False


class FakeOllama:
    """台本どおりに応答する偽の Ollama サーバー。start() で起動し、stop() で止めてポートを解放する。"""

    def __init__(self, script=None, *, default=None, models=("qwen3:4b",), version="0.35.1"):
        self.models = list(models)
        self.version = version
        self.default = default
        self.requests = []          # {"method", "path", "body"(JSON の解釈。できなければ None), "raw"(bytes)}
        self._script = list(script or [])
        self._lock = threading.Lock()
        self._stopping = threading.Event()
        self._httpd = None
        self._thread = None

    # 台本と記録
    def push(self, *steps):
        """台本の末尾に応答を足す。"""
        with self._lock:
            self._script.extend(steps)

    def pending(self):
        """まだ返していない台本の件数。"""
        with self._lock:
            return len(self._script)

    def chat_bodies(self):
        """受け取った /api/chat の要求の本文の列。"""
        with self._lock:
            return [r["body"] for r in self.requests if r["path"] == "/api/chat"]

    def _next_step(self):
        with self._lock:
            return self._script.pop(0) if self._script else self.default

    def _record(self, method, path, raw):
        try:
            body = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, ValueError):
            body = None
        with self._lock:
            self.requests.append({"method": method, "path": path, "body": body, "raw": raw})
        return body

    # 起動と停止
    @property
    def port(self):
        return self._httpd.server_address[1]

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.port}"

    def start(self):
        self._stopping.clear()
        self._httpd = _Server(("127.0.0.1", 0), _Handler)
        self._httpd.fake = self
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.05},
                                        name="fake-ollama", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        if self._httpd is None:
            return
        self._stopping.set()
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=5)
        self._httpd = None

    def __enter__(self):
        return self.start() if self._httpd is None else self

    def __exit__(self, *exc):
        self.stop()
