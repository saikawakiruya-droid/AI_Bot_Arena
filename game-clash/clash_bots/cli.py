"""クラクラ型のルール文のファイルを契約のルールJSONに変換するコマンドの本体。

    python game-clash/rules_to_json.py <入力.txt> [-o <出力.json>]

- 入力は UTF-8(BOM 可)。-o が無ければ標準出力に出す
- 成功: 整形した JSON(UTF-8、ensure_ascii=False)、終了コード 0
- 拒否: 日本語の問題一覧を標準エラーに出し、出力ファイルを作らず、終了コード 1
- 読めないファイル: 終了コード 2
"""
import argparse
import json
import sys

from .rule_ja import RuleTextError, parse_rules_ja

EXIT_OK, EXIT_REJECTED, EXIT_UNREADABLE = 0, 1, 2


def _utf8(stream):
    try:
        stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


def main(argv=None):
    _utf8(sys.stdout)
    _utf8(sys.stderr)
    parser = argparse.ArgumentParser(
        prog="rules_to_json.py", description="クラクラ型の日本語のルール文を、契約のルール型ボットの JSON に変換する")
    parser.add_argument("input", help="ルール文のファイル(UTF-8、BOM 可)")
    parser.add_argument("-o", "--output", help="出力する JSON ファイル(省略時は標準出力)")
    args = parser.parse_args(argv)

    try:
        with open(args.input, encoding="utf-8-sig") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"ルール文のファイルを読めません: {args.input}({type(e).__name__})", file=sys.stderr)
        return EXIT_UNREADABLE

    try:
        doc = parse_rules_ja(text)
    except RuleTextError as e:
        print(f"ルール文を変換できません({len(e.issues)}件の問題):", file=sys.stderr)
        for issue in e.issues:
            print("  " + issue.message(), file=sys.stderr)
        return EXIT_REJECTED

    out = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    if args.output is None:
        sys.stdout.write(out)
    else:
        try:
            with open(args.output, "w", encoding="utf-8", newline="\n") as f:
                f.write(out)
        except OSError as e:
            print(f"JSON のファイルを書けません: {args.output}({type(e).__name__})", file=sys.stderr)
            return EXIT_UNREADABLE
    return EXIT_OK
