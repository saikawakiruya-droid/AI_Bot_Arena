"""Ollama の HTTP API(/api/chat・/api/tags・/api/version)への接続。

- 接続先はこのPC(127.0.0.1 または localhost)の http だけ。それ以外は接続を始める前に ValueError。
- 応答の本文は MAX_RESPONSE_BYTES までだけ読み、超えたら不正な応答。期限(timeout_s)は送信から受信完了までの全体にかかる。
- 失敗は OllamaError(kind で種類、str(e) で日本語の理由)で知らせる。
- 標準ライブラリ(urllib)だけを使い、環境変数のプロキシは使わない。
- 転送(3xx の Location)には従わない(このPC以外への転送で loopback のみの規則を破らないため)。server_error にする。
"""
import http.client
import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Optional

from .settings import DEFAULT_BASE_URL, local_url_problem

MAX_RESPONSE_BYTES = 1_048_576
SHORT_TIMEOUT_S = 5.0
DETAIL_MAX = 200
_NS_PER_MS = 1_000_000



class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """転送に従わず、3xx をそのまま HTTPError にする。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


class OllamaError(RuntimeError):
    """Ollama との通信の失敗。

    kind: "unavailable"(通信不能)/ "timeout"(時間切れ)/ "server_error"(サーバーのエラー)/
          "model_not_found"(モデル無し)/ "bad_response"(不正な応答)
    status: HTTP の状態コード(あれば)。detail: サーバーの error 文など(200文字まで)。
    """

    def __init__(self, kind: str, message: str, *, status: Optional[int] = None, detail: str = ""):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.detail = (detail or "")[:DETAIL_MAX]


@dataclass(frozen=True)
class ChatResult:
    content: str
    thinking_chars: int
    wall_ms: int                       # 送信から受信完了まで
    prompt_tokens: Optional[int]       # prompt_eval_count
    eval_tokens: Optional[int]         # eval_count
    prompt_eval_ms: Optional[float]    # prompt_eval_duration / 1e6
    eval_ms: Optional[float]           # eval_duration / 1e6
    load_ms: Optional[float]           # load_duration / 1e6
    done_reason: Optional[str]


def _count(v) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def _ns_to_ms(v) -> Optional[float]:
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
        return v / _NS_PER_MS
    return None


def _is_timeout(exc) -> bool:
    return isinstance(exc, (socket.timeout, TimeoutError))


class OllamaClient:
    """このPCの Ollama サーバーへの接続。"""

    def __init__(self, base_url: str = DEFAULT_BASE_URL) -> None:
        problem = local_url_problem(base_url)
        if problem:
            raise ValueError(f"ローカルLLMのサーバーに接続できません。{problem}")
        self.base_url = base_url.rstrip("/")

    # 失敗の文
    def _unavailable(self, why: str) -> OllamaError:
        return OllamaError("unavailable",
                           f"ローカルLLMのサーバー({self.base_url})に接続できません。ollama serve で起動してください"
                           f"(詳細: {why})", detail=why)

    # 共通の送受信
    def _request(self, method: str, path: str, body: Optional[dict], timeout_s: float, *, model: str = ""):
        """(解釈した JSON, 経過ミリ秒) を返す。失敗は OllamaError。"""
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        start = time.monotonic()
        try:
            with _OPENER.open(req, timeout=timeout_s) as resp:
                raw = self._read_body(resp, start + timeout_s)
        except urllib.error.HTTPError as e:
            raise self._http_error(e, path, model) from None
        except urllib.error.URLError as e:
            if _is_timeout(e.reason):
                raise self._timeout(timeout_s) from None
            raise self._unavailable(str(e.reason)) from None
        except Exception as e:  # noqa: BLE001  通信の途中の失敗はすべて種類に分ける
            if _is_timeout(e):
                raise self._timeout(timeout_s) from None
            if isinstance(e, (OSError, http.client.HTTPException)):
                raise self._unavailable(f"{type(e).__name__}: {e}") from None
            raise
        wall_ms = int((time.monotonic() - start) * 1000)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise OllamaError("bad_response", f"ローカルLLMの応答が大きすぎます({MAX_RESPONSE_BYTES} バイトを超えました)")
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as e:
            raise OllamaError("bad_response", f"ローカルLLMの応答を JSON として解釈できません: {e}",
                              detail=raw[:DETAIL_MAX].decode("utf-8", "replace")) from None
        if not isinstance(parsed, dict):
            raise OllamaError("bad_response", "ローカルLLMの応答が JSON のオブジェクトではありません")
        return parsed, wall_ms

    @staticmethod
    def _read_body(resp, deadline: float) -> bytes:
        """本文を少しずつ読み、全体の期限(deadline、time.monotonic の値)を守る。

        ソケットの期限は1回の受信ごとなので、少しずつ送り続けるサーバーでも全体で期限を超えないように、
        受信のたびに残り時間をソケットの期限にし、期限を過ぎたら socket.timeout にする。
        MAX_RESPONSE_BYTES + 1 バイトまでしか読まない(超えたかどうかは呼び出し側で判定する)。
        """
        sock = getattr(getattr(resp, "fp", None), "raw", None)
        sock = getattr(sock, "_sock", None)
        chunks, size = [], 0
        while size <= MAX_RESPONSE_BYTES and not resp.isclosed():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise socket.timeout("応答の全体の期限を過ぎました")
            if sock is not None and sock.fileno() != -1:
                sock.settimeout(remaining)
            chunk = resp.read1(min(65536, MAX_RESPONSE_BYTES + 1 - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        if time.monotonic() > deadline:
            raise socket.timeout("応答の全体の期限を過ぎました")
        return b"".join(chunks)

    def _timeout(self, timeout_s: float) -> OllamaError:
        return OllamaError("timeout", f"ローカルLLMの応答が期限({timeout_s} 秒)までに届きませんでした")

    def _http_error(self, e: urllib.error.HTTPError, path: str, model: str) -> OllamaError:
        try:
            raw = e.read(MAX_RESPONSE_BYTES + 1)
        except Exception:  # noqa: BLE001
            raw = b""
        finally:
            e.close()
        detail = raw[:DETAIL_MAX * 4].decode("utf-8", "replace")
        try:
            parsed = json.loads(raw.decode("utf-8"))
            if isinstance(parsed, dict) and isinstance(parsed.get("error"), str):
                detail = parsed["error"]
        except (UnicodeDecodeError, ValueError):
            pass
        detail = detail[:DETAIL_MAX]
        if 300 <= e.code < 400:
            location = str((e.headers or {}).get("Location") or "")[:DETAIL_MAX]
            return OllamaError("server_error",
                               f"ローカルLLMのサーバーが別の場所への転送(状態 {e.code}、転送先 {location or '不明'})を"
                               "返しました。転送には従いません。接続先を確かめてください",
                               status=e.code, detail=location)
        if e.code == 404 and path == "/api/chat":
            return OllamaError("model_not_found",
                               f"モデル {model} がありません。ollama pull {model} で取得してください(詳細: {detail})",
                               status=404, detail=detail)
        return OllamaError("server_error", f"ローカルLLMのサーバーがエラーを返しました(状態 {e.code}: {detail})",
                           status=e.code, detail=detail)

    # 公開の操作
    def version(self) -> str:
        """サーバーの版(GET /api/version)。"""
        data, _ = self._request("GET", "/api/version", None, SHORT_TIMEOUT_S)
        v = data.get("version")
        if not isinstance(v, str):
            raise OllamaError("bad_response", "ローカルLLMのサーバーの版の応答に version がありません")
        return v

    def list_models(self) -> list:
        """サーバーにあるモデルの名前の一覧(GET /api/tags)。"""
        data, _ = self._request("GET", "/api/tags", None, SHORT_TIMEOUT_S)
        models = data.get("models")
        if not isinstance(models, list):
            raise OllamaError("bad_response", "ローカルLLMのサーバーのモデル一覧の応答に models がありません")
        return [m["name"] for m in models if isinstance(m, dict) and isinstance(m.get("name"), str)]

    def chat(self, model: str, messages: list, schema: dict, *, think: Optional[bool],
             options: dict, keep_alive: str, timeout_s: float) -> ChatResult:
        """POST /api/chat(ストリーミングなし、応答の形を schema で指定)。think が None なら思考の指定を送らない。"""
        body = {"model": model, "messages": messages, "stream": False, "format": schema,
                "options": dict(options), "keep_alive": keep_alive}
        if think is not None:
            body["think"] = bool(think)
        data, wall_ms = self._request("POST", "/api/chat", body, timeout_s, model=model)
        message = data.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise OllamaError("bad_response", "ローカルLLMの応答に文字列の message.content がありません")
        thinking = message.get("thinking")
        done_reason = data.get("done_reason")
        return ChatResult(
            content=content,
            thinking_chars=len(thinking) if isinstance(thinking, str) else 0,
            wall_ms=wall_ms,
            prompt_tokens=_count(data.get("prompt_eval_count")),
            eval_tokens=_count(data.get("eval_count")),
            prompt_eval_ms=_ns_to_ms(data.get("prompt_eval_duration")),
            eval_ms=_ns_to_ms(data.get("eval_duration")),
            load_ms=_ns_to_ms(data.get("load_duration")),
            done_reason=done_reason if isinstance(done_reason, str) else None,
        )

    def ensure_ready(self, models: list) -> str:
        """サーバーがあり、models がすべてあることを確かめて版を返す。

        サーバー無し→unavailable(起動の案内)、無いモデル→model_not_found(サーバーにあるモデルの一覧と取得の案内)。
        """
        ver = self.version()
        available = self.list_models()
        missing = [m for m in models if m not in available]
        if missing:
            listed = ", ".join(available) if available else "(なし)"
            pulls = "、".join(f"ollama pull {m}" for m in missing)
            raise OllamaError("model_not_found",
                              f"モデル {', '.join(missing)} がありません。サーバーにあるモデル: {listed}。"
                              f"{pulls} で取得してください", detail=", ".join(missing))
        return ver
