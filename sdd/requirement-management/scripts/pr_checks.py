#!/usr/bin/env python3
"""プルリク本文の「作業時チェック」に、10個の問いへの答えがそろっているかを確かめる。

使い方（CI からは ci_pr_checks_template.yml が呼ぶ）:
  python3 -I scripts/pr_checks.py answers --pr pr.json --files files.txt [--procedure GLOB] [--automated-author LOGIN]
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
# 人が答えを書けない、自動のプルリクだけを除く。すべての bot は除かない（AI が bot 名義で作ったものは確かめる）。
# github-actions[bot] には、GITHUB_TOKEN で動く release-please のほか、同じトークンで作る自前のワークフローも含まれる。
AUTOMATED_AUTHORS = ["dependabot[bot]", "github-actions[bot]", "renovate[bot]"]

# これらを変えたら、5（外の部品）を「該当なし」にできない
DEPENDENCY_FILES = [
    "Cargo.toml", "Cargo.lock", "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "pyproject.toml", "requirements*.txt", "uv.lock", "poetry.lock", "go.mod", "go.sum", "Gemfile", "Gemfile.lock",
    "pom.xml", "build.gradle*", "idf_component.yml", "dependencies.lock", "sdkconfig.defaults*", "platformio.ini",
    ".gitmodules", "Dockerfile*", "compose*.yml", "compose*.yaml", "docker-compose*.yml", "docker-compose*.yaml",
]
# これらを変えたら、10（手順・規則・CI・要求文）を「該当なし」にできない
PROCEDURE_FILES = [
    ".github/workflows/*", ".github/actions/*", "CLAUDE.md", "pr_checks.py", "review_checks.py", "PULL_REQUEST_TEMPLATE.md", "pull_request_template.md",
    "docs/requirements/*.yaml", "spec/*.cue",
]
# どんな変更でも確かめられるので、「該当なし」にできない
ALWAYS = (1, 2)

# 「該当なし」と同じ意味の書き出し。後ろが区切りのときだけ当てる（「関係ない箇所も含めて検索し…」は答えとして読む）
NOT_APPLICABLE = re.compile(
    r"^[\W_]*(?:(?:今回|本件)は|特に|とくに)?(?:該当(?:箇所)?(?:は|が|し)?(?:な(?:し|い)|(?:あり)?ません)|当てはま(?:らない|らず|りません)|対象外|"
    r"関係(?:は|が|し)?(?:な(?:し|い)|(?:あり)?ません)|n/a|na(?=\s*(?:[^\w\s]|$))|not applicable)(?=です|ので|のため|[\W_]|$)", re.I)
# 印を付けただけの書き出し。取り除いて残りが短ければ、何を確かめたかが分からないので答えとして数えない
MARK_ONLY = re.compile(
    r"^(?:はい|いいえ|ok|yes|no|done|x|済み?|確認(?:済み?|しました|した)?|対応(?:済み?|しました|した)?|問題(?:は)?な(?:し|い)|"
    r"問題(?:は)?ありません|大丈夫|でした|特に|なし|無し|同上|todo|tbd|未記入|未確認|です|ました)+")
MIN_ANSWER = 6
MIN_REASON = 4

ITEM = re.compile(r"^( {0,3})(?:[-*+]\s+)?(?:\*\*|__)?(\d{1,2})[.)．](?!\d)\s*(.*)$")  # 「3.5秒」で始まる続きの行は番号とみなさない
ATX = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^ {0,6}(`{3,}(?![^\n]*`)|~{3,})")  # 答えの中に入れ子にしたものも読む
RULE = re.compile(r"^([-*_])(?:[ \t]*\1){2,}[ \t]*$")  # 字下げした区切り線は、答えの続き
# 見出しの後ろに続けてよいのは括弧だけ。「作業時チェックを入れた理由」のような別の節と取り違えない
TITLE = re.compile(rf"^[\W_]*{HEADING}[\W_]*(?:$|\()")
# 先に当たったものを優先する。コードの中に書いた「<!--」は、コメントの始まりとみなさない
CODE_OR_COMMENT = re.compile(
    r"^ {0,6}(?P<f>`{3,}(?![^\n]*`)|~{3,})[^\n]*\n.*?(?:^ {0,6}(?P=f)[`~]*[ \t]*$|\Z)|(?<!`)(?P<c>`+)(?!`)[^\n]*?(?<!`)(?P=c)(?!`)|(?P<comment><!--.*?(?:-->|\Z))", re.S | re.M)


def normalize(text: str) -> str:
    """記号と空白を落とし、全角・半角と大文字・小文字の違いをなくす。"""
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(c for c in text if unicodedata.category(c)[0] in "LN")


def section(text: str) -> list[str] | None:
    """「作業時チェック」の見出しから、次の区切り線か、同じ深さ以上の見出しまでの行。見出しが無ければ None。

    コメントとコードブロックの中は、答えとして数えない。区切り線で終えるのは、後ろに付く署名を答えとみなさないため。
    """
    text = CODE_OR_COMMENT.sub(lambda m: "" if m["comment"] else m[0], text.replace("\r\n", "\n"))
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
            if found is None and TITLE.match(unicodedata.normalize("NFKC", head[2])):
                found, level = [], len(head[1])
            continue
        if found is not None:
            if RULE.match(line):
                break
            found.append(line)
    return found


def items(lines: list[str]) -> list[tuple[int, str]]:
    """番号の付いた行ごとに、続きの行も含めて (番号, 本文) にする。

    最初の番号と同じ字下げの行だけを問いとして読む（答えの中の、字下げした番号は続きの行）。
    空行の後の、字下げの無い行は、答えの続きとみなさない（後ろに書いた「Closes #1」などを答えにしない）。
    """
    result: list[tuple[int, str]] = []
    indent: str | None = None
    blank = False
    for line in lines:
        match = ITEM.match(line)
        if match and int(match[2]) in LABELS and indent in (None, match[1]):
            indent, blank = match[1], False
            result.append((int(match[2]), match[3]))
        elif not line.strip():
            blank = True
        elif result and (not blank or line[0] in " \t"):
            number, body = result[-1]
            result[-1] = (number, body + "\n" + line)
    return result


def split_label(number: int, body: str) -> tuple[bool, str]:
    """見出しと答えに分ける。見出しが違えば (False, 本文)。記号の違い（「待つ/ためる」など）は見ない。"""
    label = normalize(LABELS[number])
    for end in range(1, min(len(body), 60) + 1):  # 見出しは短いので、長い本文を何度も読まない
        head = normalize(body[:end])
        if head == label:
            return True, body[end:]
        if not label.startswith(head):
            break
    return False, body


def matches(path: str, patterns: list[str]) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path, p) or ("/" not in p and fnmatch.fnmatchcase(name, p)) for p in patterns)


def check_answers(body: str, files: list[str], procedure: list[str]) -> list[str]:
    lines = section(body)
    if lines is None:
        return [f"本文に「## {HEADING}」という見出しがありません（後ろに言葉を足した見出しは読みません）。CLAUDE.md の「{HEADING}」のとおり、10個の答えを書いてください"]
    found = items(lines)
    if not found:
        return [f"番号の付いた答えが1つもありません。「1. **{LABELS[1]}:** 答え」の形で、1行ずつ書いてください（表や見出しでは読めません）"]
    problems: list[str] = []
    answers: dict[int, str] = {}
    for number, text in found:
        if number in answers:
            problems.append(f"{number}. {LABELS[number]}: 同じ番号が2回あります。答えの中で番号を使うときは、字下げするか「-」にしてください")
            continue
        ok, answers[number] = split_label(number, text)
        if not ok:
            problems.append(f"{number}. 見出しが「{LABELS[number]}」ではありません。問いの番号と見出しをそろえてください（答えの中の番号なら、字下げするか「-」にしてください）")
    must = {
        5: ("依存の定義", any(matches(f, DEPENDENCY_FILES) for f in files)),
        10: ("ワークフロー・手順・要求文のどれか", any(matches(f, PROCEDURE_FILES + procedure) for f in files)),
    }
    for number, label in LABELS.items():
        if number not in answers:
            problems.append(f"{number}. {label}: 答えがありません")
            continue
        answer = unicodedata.normalize("NFKC", answers[number])
        excuse = NOT_APPLICABLE.match(answer)
        if excuse:
            if number in ALWAYS:
                problems.append(f"{number}. {label}: 「該当なし」にはできません。その言葉で始めず、検索した語と件数から書いてください")
            elif number in must and must[number][1]:
                problems.append(f"{number}. {label}: {must[number][0]}を変えているので「該当なし」にはできません。確かめたことを書いてください")
            elif len(MARK_ONLY.sub("", normalize(answer[excuse.end():]))) < MIN_REASON:
                problems.append(f"{number}. {label}: 「該当なし」の理由がありません")
        elif len(MARK_ONLY.sub("", normalize(answer))) < MIN_ANSWER:
            problems.append(f"{number}. {label}: 何を確かめたかが書かれていません。見出しと同じ行か、字下げした続きの行に書いてください（コードブロックの中は読みません）")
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
    if author in AUTOMATED_AUTHORS + args.automated_author:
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
    answers.add_argument("--automated-author", action="append", default=[], metavar="LOGIN",
                         help="確かめないプルリクの作者を足す（release-please を GitHub App や PAT で動かすときの、その名義など）。何度でも指定できる")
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
