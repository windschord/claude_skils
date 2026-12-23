#!/usr/bin/env python3
"""プルリク本文の「作業時チェック」に、10個の問いへの答えがそろっているかを確かめる。

使い方（CI からは ci_pr_checks_template.yml が呼ぶ）:
  python3 -I scripts/pr_checks.py answers --pr pr.json --files files.txt [--procedure GLOB ...]
  python3 -I scripts/pr_checks.py labels CLAUDE.md .github/PULL_REQUEST_TEMPLATE.md

answers: pr.json は GitHub の API が返すプルリク1件の JSON、files.txt は変更したファイルの一覧（1行に1つ）。
labels:  渡した文書の「作業時チェック」に、10個の見出しが番号順にそろっているかを確かめる。

見るのは「答えが書いてあるか」まで。答えが正しいかは、レビューで確かめる。
依存は標準ライブラリのみ。終了コード: 0=問題なし（下書きの警告を含む）、1=不足あり、2=使い方や入力の誤り。
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
import unicodedata
from pathlib import Path

HEADING = "作業時チェック"
LABELS = {
    1: "同じ場所",
    2: "書いてあること",
    3: "失敗したとき",
    4: "壊して落ちるか",
    5: "外の部品",
    6: "値の端",
    7: "待つ・ためる",
    8: "認証・秘密・入力",
    9: "同時に触るデータ",
    10: "手順・規則・CI・要求文",
}
# 人が答えを書けない、自動のプルリクだけを除く（すべての bot を除くと、AI が bot 名義で作ったものまで素通りする）
AUTOMATED_AUTHORS = {"dependabot[bot]", "github-actions[bot]", "renovate[bot]"}

# これらを変えたら、5（外の部品）を「該当なし」にできない
DEPENDENCY_FILES = [
    "Cargo.toml", "package.json", "pyproject.toml", "requirements*.txt", "go.mod",
    "Gemfile", "pom.xml", "build.gradle*", "idf_component.yml", ".gitmodules", "Dockerfile*",
]
# これらを変えたら、10（手順・規則・CI・要求文）を「該当なし」にできない
PROCEDURE_FILES = [".github/workflows/*", ".github/actions/*", "CLAUDE.md", "*/CLAUDE.md"]

NOT_APPLICABLE = "該当なし"
# 印を付けただけの答え。何を確かめたかが分からないので、答えとして数えない
EMPTY_ANSWERS = {
    "", "はい", "いいえ", "ok", "yes", "no", "済", "済み", "確認", "確認済", "確認済み", "確認した", "確認しました",
    "対応済み", "問題なし", "問題ない", "なし", "無し", "特になし", "同上", "todo", "tbd", "na", "未記入", "未確認", "x",
}

ITEM = re.compile(r"^ {0,3}(?:[-*+]\s+)?(?:\*\*)?(\d{1,2})[.)．](?!\d)\s*(.*)$")  # 「3.5秒」で始まる続きの行は番号とみなさない
ATX = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def normalize(text: str) -> str:
    """記号と空白を落とし、全角・半角と大文字・小文字の違いをなくす。"""
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(c for c in text if unicodedata.category(c)[0] in "LN")


def section(text: str) -> list[str] | None:
    """「作業時チェック」の見出しから、同じ深さ以上の次の見出しまでの行。見出しが無ければ None。

    コメントとコードブロックの中は、画面で答えとして読めないので数えない。
    """
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", text, flags=re.S)
    found: list[str] | None = None
    level = 0
    fence = ""
    for line in text.splitlines():
        mark = FENCE.match(line)
        if fence:
            if mark and mark[1].startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
            continue
        if mark:
            fence = mark[1]
            continue
        head = ATX.match(line)
        if head:
            if found is not None and len(head[1]) <= level:
                break
            if found is None and normalize(head[2]) == normalize(HEADING):
                found, level = [], len(head[1])
            continue
        if found is not None:
            found.append(line)
    return found


def items(lines: list[str]) -> list[tuple[int, str]]:
    """番号の付いた行ごとに、続きの行も含めて (番号, 本文) にする。"""
    result: list[tuple[int, str]] = []
    for line in lines:
        match = ITEM.match(line)
        if match and int(match[1]) in LABELS:
            result.append((int(match[1]), match[2]))
        elif result:
            number, body = result[-1]
            result[-1] = (number, body + "\n" + line)
    return result


def split_label(number: int, body: str) -> tuple[bool, str]:
    """見出しと答えに分ける。見出しが違えば (False, 本文)。"""
    plain = body.replace("**", "").strip()
    label = LABELS[number]
    if not plain.startswith(label):
        return False, plain
    return True, plain[len(label):].lstrip(" 　:：")


def matches(path: str, patterns: list[str]) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path, p) or ("/" not in p and fnmatch.fnmatchcase(name, p)) for p in patterns)


def check_answers(body: str, files: list[str], procedure: list[str]) -> list[str]:
    lines = section(body)
    if lines is None:
        return [f"本文に「{HEADING}」の見出しがありません。CLAUDE.md の書き方のとおり、10個の答えを書いてください"]
    problems: list[str] = []
    answers: dict[int, str] = {}
    for number, text in items(lines):
        if number in answers:
            problems.append(f"{number}. {LABELS[number]}: 同じ番号が2回あります。1つにまとめてください")
            continue
        ok, answers[number] = split_label(number, text)
        if not ok:
            problems.append(f"{number}. 見出しが「{LABELS[number]}」ではありません。問いの番号と見出しをそろえてください")
    required = {
        5: ("依存の定義", [f for f in files if matches(f, DEPENDENCY_FILES)]),
        10: ("ワークフローか手順", [f for f in files if matches(f, PROCEDURE_FILES + procedure)]),
    }
    for number, label in LABELS.items():
        if number not in answers:
            problems.append(f"{number}. {label}: 答えがありません")
            continue
        answer = normalize(answers[number])
        if answer.startswith(NOT_APPLICABLE):
            if number in required and required[number][1]:
                problems.append(f"{number}. {label}: {required[number][0]}を変えているので「{NOT_APPLICABLE}」にはできません。確かめたことを書いてください")
            elif len(answer) - len(NOT_APPLICABLE) < 4:
                problems.append(f"{number}. {label}: 「{NOT_APPLICABLE}」の理由がありません")
        elif answer in EMPTY_ANSWERS:
            problems.append(f"{number}. {label}: 何を確かめたかが書かれていません")
    return problems


def check_labels(text: str) -> list[str]:
    lines = section(text)
    if lines is None:
        return [f"「{HEADING}」の見出しがありません"]
    found = items(lines)
    if [number for number, _ in found] != list(LABELS):
        return ["1〜10 の番号が順にそろっていません"]
    return [f"{n}. 見出しが「{LABELS[n]}」ではありません" for n, body in found if not split_label(n, body)[0]]


def run_answers(args: argparse.Namespace) -> int:
    pr = json.loads(Path(args.pr).read_text(encoding="utf-8"))
    files = [f for f in Path(args.files).read_text(encoding="utf-8").splitlines() if f]
    author, draft, body = pr["user"]["login"], pr["draft"], pr["body"] or ""
    if author in AUTOMATED_AUTHORS:
        print("自動のプルリクなので、作業時チェックは確かめません")
        return 0
    if not files:
        print("::error::変更したファイルの一覧が空です。一覧の取得に失敗していないか確かめてください")
        return 2
    problems = check_answers(body, files, args.procedure)
    # 本文の文字は出力しない（本文に書かれた文字列が、CI への命令として読まれるのを防ぐ）
    for problem in problems:
        print(f"::{'warning' if draft else 'error'}::{problem}")
    if not problems:
        print("作業時チェックの答えは10個そろっています")
        return 0
    if draft:
        print("下書きなので警告だけにします。レビューできる状態（Ready for review）にすると、不足があれば落ちます")
        return 0
    print("本文を直すと、この検査だけがもう一度動きます")
    return 1


def run_labels(args: argparse.Namespace) -> int:
    failed = False
    for name in args.documents:
        path = Path(name)
        problems = check_labels(path.read_text(encoding="utf-8")) if path.is_file() else ["ファイルがありません"]
        for problem in problems:
            print(f"::error::{name}: {problem}")
        failed = failed or bool(problems)
    if not failed:
        print("問いの見出しは、すべての文書でそろっています")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="プルリク本文の「作業時チェック」を確かめる")
    commands = parser.add_subparsers(dest="command", required=True)
    answers = commands.add_parser("answers", help="プルリク本文の答えを確かめる")
    answers.add_argument("--pr", required=True, help="プルリク1件の JSON（GitHub の API の応答）")
    answers.add_argument("--files", required=True, help="変更したファイルの一覧（1行に1つ）")
    answers.add_argument("--procedure", action="append", default=[], metavar="GLOB",
                         help="手順書とみなすファイル（変えたら10を「該当なし」にできない）。何度でも指定できる。* は / にも一致する")
    answers.set_defaults(run=run_answers)
    labels = commands.add_parser("labels", help="文書の問いの見出しがそろっているか確かめる")
    labels.add_argument("documents", nargs="+")
    labels.set_defaults(run=run_labels)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"::error::入力を読めませんでした（{type(error).__name__}）")
        return 2


if __name__ == "__main__":
    sys.exit(main())
