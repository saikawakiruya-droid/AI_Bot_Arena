"""コンテナ内で動く受け渡しプログラム(BotHost)。

`python -I -u -c <このファイルのソース>` で起動される。標準ライブラリだけを使い、runner の他のモジュールを
import しない(コンテナにはこの1ファイルだけが渡る)。Python 3.10〜3.14 で動く。

受け渡し(1行1 JSON、UTF-8):
- 受信1行目: {"type": "load", "source": str} → 送信 {"type": "ready"} または {"type": "load_error", "error": str}
- 受信: {"type": "decide", "seq": int, "obs": object}
  → 送信 {"type": "action", "seq": int, "action": object} または {"type": "error", "seq": int, "error": str}
- 受信: {"type": "close"} または入力の終わりで終了する
ボットの print は標準エラーへ逸らし、プロトコルの出力は元の標準出力だけを使う。
"""
import io
import json
import sys
import types

MAX_ERROR_CHARS = 200


class LoadError(Exception):
    pass


def _short(e):
    return f"{type(e).__name__}: {e}"[:MAX_ERROR_CHARS]


def _write(out, obj):
    out.write(json.dumps(obj, ensure_ascii=False) + "\n")
    out.flush()


def load_bot(source):
    """ソースを読み込み、decide(obs) を呼べる関数を返す。Bot クラス(decide メソッド)を優先する。"""
    module = types.ModuleType("bot")
    exec(compile(source, "bot.py", "exec"), module.__dict__)
    cls = module.__dict__.get("Bot")
    if isinstance(cls, type) and callable(getattr(cls, "decide", None)):
        return cls().decide
    fn = module.__dict__.get("decide")
    if callable(fn):
        return fn
    raise LoadError("decide(obs) 関数も、decide メソッドを持つ Bot クラスもありません")


def _parse(line):
    try:
        msg = json.loads(line)
    except ValueError:
        return None
    return msg if isinstance(msg, dict) else None


def _loop(inp, out):
    first = inp.readline()
    if not first:
        return 0
    msg = _parse(first)
    if msg is None or msg.get("type") != "load" or not isinstance(msg.get("source"), str):
        _write(out, {"type": "load_error", "error": "最初の行が load の指示ではありません"})
        return 1
    try:
        decide = load_bot(msg["source"])
    except BaseException as e:  # noqa: B036  (sys.exit を含め、読み込みの失敗はすべて報告する)
        _write(out, {"type": "load_error", "error": _short(e)})
        return 1
    _write(out, {"type": "ready"})
    while True:
        line = inp.readline()
        if not line:
            return 0
        msg = _parse(line)
        if msg is None:
            continue
        kind = msg.get("type")
        if kind == "close":
            return 0
        if kind != "decide":
            continue
        seq = msg.get("seq")
        try:
            action = decide(msg.get("obs"))
            text = json.dumps({"type": "action", "seq": seq, "action": action}, ensure_ascii=False)
        except BaseException as e:  # noqa: B036  (ボットの例外・sys.exit は判断の失敗として報告する)
            _write(out, {"type": "error", "seq": seq, "error": _short(e)})
            continue
        out.write(text + "\n")
        out.flush()


def serve(inp, out, err=None):
    """inp から指示を読み、out に応答を書く。ボットの print は err へ、ボットの標準入力は空にする。"""
    saved_out, saved_in = sys.stdout, sys.stdin
    sys.stdout = err if err is not None else sys.stderr
    sys.stdin = io.StringIO("")
    try:
        return _loop(inp, out)
    finally:
        sys.stdout, sys.stdin = saved_out, saved_in


def main():
    inp = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n", write_through=True)
    return serve(inp, out, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
