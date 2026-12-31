#!/usr/bin/env python3
"""CodeRabbit の指摘と印が、全部確かめられているかを調べる。

使い方（CI からは ci_review_checks_template.yml が呼ぶ）:
  python3 -I scripts/review_checks.py --pr pr.json --reviews reviews.json --comments comments.json \\
      --threads threads.json --commits commits.json --checks checks.json --pulls pulls.json --permissions permissions.json \\
      --report report.md --status status.json

渡すのは GitHub の API の応答。reviews・comments・commits・pulls（開いているプルリク）は `gh api --paginate --slurp` の形（ページの配列）、
threads は GraphQL の reviewThreads を同じ形で取ったもの、checks は先頭のコミットの check-runs、
permissions は記録を書いた人ごとの権限（{"名前": "write"} の形）。

見る場所:
  1. 行の指摘（スレッド）。解決済みになっているか。1つのスレッドに指摘が2つ以上ある時と、こちらの返信に
     CodeRabbit が返事をしていて、直ったという印（✅）が返事と同時に付いていない時は、確認の記録も要る
  2. レビュー本文だけにある指摘（Architecture Findings、Outside diff、Nitpick、Additional comments）
  3. まとめ欄の印（Merge Risk、Security / Architecture risk）と、落ちた Pre-merge checks。印の理由の全文は
     リンク先の画面にしか無く、機械では読めないので、読んだ理由の件数と、1つずつの答えを記録に求める
  4. 最新のコミットを CodeRabbit が見たか（無料枠の上限、見送り、失敗）
2と3には GitHub の「解決済み」が無いので、プルリクのコメント「## CodeRabbit の確認」に、番号ごとの答えを書く。

答えが正しいかは見ない。依存は標準ライブラリと、同じフォルダの pr_checks.py。
終了コード: 0=調べられた（結果は status.json）、2=入力を読めなかった。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pr_checks import AUTOMATED_AUTHORS, MARK_ONLY, MIN_ANSWER, normalize  # noqa: E402

BOT = "coderabbitai"  # REST の login は「coderabbitai[bot]」、GraphQL と check-run では「coderabbitai」
RECORD = "CodeRabbit の確認"
# 公開リポジトリでは誰でもコメントできるので、書き込める人の記録だけを数える。コメントに付く区分（MEMBER など）は、読めるだけの人も含むので使わない
CAN_WRITE = ("admin", "write")
LEVELS = {"1": "Minimal", "2": "Low", "3": "Moderate", "4": "High", "5": "Critical"}

SUMMARY = "summarize by coderabbit.ai"
LAYOUT = "<!-- actionable-findings-layout:v1 -->"
SECTIONS = {"Inline Comments", "Architecture Findings"}
GROUPS = {"Critical", "Major", "Minor", "Trivial", "Additional comments", "Nitpick", "Outside diff", "Architecture context"}
FENCED = re.compile(r"^(`{3,}|~{3,})[^\n]*\n.*?^\1[ \t]*$", re.S | re.M)
ROW = re.compile(r"<!-- actionable-architecture-row:start -->(.*?)<!-- actionable-architecture-row:end -->", re.S)
MARKER = re.compile(r"<!-- cr-comment:v1:([0-9a-f]+) -->")
INLINE = re.compile(r"<!-- actionable-inline:[0-9a-f]+ -->")
ANY_GROUP = re.compile(r'<summary>(?:(?!</summary>).)*alt="([^"]+)"(?:(?!</summary>).)*?·\s*\d+\s*</summary>', re.S)
GROUP = re.compile(r'<summary>(?:(?!</summary>).)*alt="(Additional comments|Nitpick|Outside diff)"(?:(?!</summary>).)*?·\s*(\d+)\s*</summary>', re.S)
COVERAGE = re.compile(r"<!-- final_review_risk_coverage:(\{.*?\}) -->")
MERGE_RISK = re.compile(r"\*\*Merge Risk:\*\*\s*\*\*([^*\n]+)\*\*")
MERGE_BADGE = re.compile(r"(?<![\w-])(?:merge-pair|merge-risk|risk)-v\d+/(\d)")
SECURITY_RISK = re.compile(r"\*\*(?:Security architecture|Architecture) risk:\*\*\s*\*\*([^*\n]+)\*\*")
SECURITY_BADGE = re.compile(r"security-risk-v\d+/(\d)")
FINDING = re.compile(r"^- \*\*(\w+) · [^*\n]*\*\*(.*)$", re.M)
PREMERGE = re.compile(r"^\|\s*!\[(?!Passed\])(\w+)\]\([^)]*\)(?:&nbsp;)?\s*([^|]*?)\s*\|(.*)\|\s*$", re.M)
LINK = re.compile(r"https://app\.coderabbit\.ai/change-stack/[\w./-]+(?:\?[\w.=&;%-]*)?")
REASONS = re.compile(r"\s*理由\s*(\d{1,3})\s*件\s*[:：]")
NTH = re.compile(r"(\d+)つ目")
# 扱いの書き出し（「1つ目は」「1つ目と2つ目は」）。「1つ目と同じ」「1つ目の直しで」のように、ほかの番号に触れただけの所は数えない
HEADS = re.compile(r"(?:^|(?<=[\s、。，,;；・）)*「]))((?:\d+つ目(?:と|も|や|、|・))*\d+つ目)(?:の(?:指摘|理由|弱点)(?=[はも*:：]|については))?(?!の|と同)(?:については|[はもがと*:：])*")
SETTLED = re.compile(r"^✅ (?:Addressed|Confirmed as addressed)", re.M)  # CodeRabbit が、直ったと認めた時に指摘へ書き足す
SAME_TIME = 5  # 秒。返事と一緒に付いた印とみなす差
ANSWER = re.compile(r"^\s*[-*]\s+`([0-9a-f]{8})`(?:\s*（[^）]*）)?\s*[:：]\s*(.*)$")


def plain(text: str) -> str:
    """見出しや記号の飾り、リンク先、コメントを外した文。同じ指摘が別の場所にあるとき、同じ文になる。"""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\]\(<?[^)>\s]*>?\)", "]", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip()


def make_id(*parts: str) -> str:
    return hashlib.sha256(normalize(" ".join(parts)).encode()).hexdigest()[:8]


def snippet(text: str, size: int = 90) -> str:
    """報告に載せる短い文。CI への命令や表の崩れになる文字は落とす。"""
    text = re.sub(r":{2,}", ":", re.sub(r"\s+", " ", re.sub(r"[<>|`\[\]*\\]", "", text)))
    return text[:size] + ("…" if len(text) > size else "")


RISK = "まとめ欄・印・"


def level_of(text: str) -> str:
    words = re.findall(r"[A-Za-z]+", text)
    return words[-1].capitalize() if words else "不明"


def by_bot(entry: dict) -> bool:
    return (entry["user"] or {}).get("login") == f"{BOT}[bot]"


def body_items(review: dict) -> dict[str, str]:
    """レビュー本文だけにある指摘。読み方が分からない本文は、丸ごと1件として返す（見落としにしない）。"""
    body = FENCED.sub("", (review["body"] or "").replace("\r\n", "\n"))
    if not body.strip():
        return {}
    found: dict[str, str] = {}
    rows = ROW.findall(body)
    for row in rows:
        severity = re.search(r"<!-- severity:(\w+) -->", row)
        found[make_id(plain(row))] = f"レビュー本文・Architecture・{severity[1].capitalize() if severity else '不明'}: {plain(row)}"
    groups = list(GROUP.finditer(body))
    markers = list(MARKER.finditer(body))
    start = 0
    for marker in markers:
        head = [g for g in groups if g.end() <= marker.start()]
        begin = max(start, head[-1].end() if head else 0)
        found[marker[1][:8]] = f"レビュー本文・{head[-1][1] if head else '不明'}: {plain(body[begin:marker.start()])}"
        start = marker.end()
    known = (LAYOUT in body and set(re.findall(r"^#### +(?!Actionable comments posted: )(.+?)\s*$", body, re.M)) <= SECTIONS
             and set(ANY_GROUP.findall(body)) <= GROUPS
             and sum(int(g[2]) for g in groups) == len(markers)
             and (rows or "#### Architecture Findings" not in body))
    if not known:
        found[make_id("review", str(review["id"]))] = f"レビュー本文の全体（自動では分けられない形。{review['html_url']} を開いて全部読む）"
    return found


def risk_item(name: str, focus: str, level: str, text: str, body: str, seen: str, home: str) -> dict[str, str]:
    """危険度の印。seen は、見直しのたびに答え直してもらうために番号へ混ぜる、見たコミットと見直しの回。"""
    if level == "Minimal":
        return {}
    links = [link.replace("&amp;", "&") for link in LINK.findall(body) if home.lower() in link.lower()]
    best = max(links, key=lambda link: (f"cs_focus={focus}" in link, "/overview" in link), default="（リンクなし）")
    return {make_id(name, level, text, seen): f"{RISK}{name}: {level}。理由の全文 {best} 。{text}"}


def covered_commit(body: str) -> str:
    """CodeRabbit が最後に見たコミット。分からなければ空。"""
    match = COVERAGE.search(body)
    data = json.loads(match[1]) if match else {}
    return data.get("coveredCommitId") or "" if data.get("kind") == "reviewed" else ""


def between(body: str, name: str) -> str:
    """<!-- name_start --> から <!-- name_end --> までの文。無ければ空。"""
    match = re.search(rf"<!-- {name}_start -->(.*?)<!-- {name}_end -->", body, re.S)
    return match[1] if match else ""


def summary_items(body: str, home: str, run: str) -> dict[str, str]:
    found: dict[str, str] = {}
    covered = covered_commit(body)
    seen = f"{covered} {run}"
    merge = MERGE_RISK.search(body)
    badge = MERGE_BADGE.search(body)
    if merge or badge:
        lines = [line for line in re.sub(r"<!--.*?-->", "", between(body, "final_review_risk"), flags=re.S).splitlines() if "View Merge Risk details" not in line]
        found.update(risk_item("Merge Risk", "merge-risk", level_of(merge[1]) if merge else LEVELS.get(badge[1], "不明"), plain("\n".join(lines)), body, seen, home))
    findings = [(severity, plain(re.sub(r"\[Earlier review\]\([^)]*\)", "", text)).removeprefix("[").removesuffix("]")) for severity, text in FINDING.findall(body)]
    security = SECURITY_RISK.search(body)
    badge = SECURITY_BADGE.search(body)
    if security or badge:
        found.update(risk_item("Security / Architecture risk", "security-architecture", level_of(security[1]) if security else LEVELS.get(badge[1], "不明"),
                               plain(between(body, "architecture_review")), body, seen, home))
    elif covered:
        # 画面には Moderate や High が出ているのに、まとめ欄には印が無いことがある（loupedeck-standalone の70・71・101番）
        found.update(risk_item("Security / Architecture risk", "security-architecture", "まとめ欄に表示なし",
                               "画面にだけ出ることがあるので、画面の「Security architecture review」の欄を確かめる", body, seen, home))
    for severity, text in findings:
        found[make_id(text)] = f"まとめ欄・Architecture・{severity}: {text}"
    for kind, name, text in PREMERGE.findall(body):
        found[make_id("pre-merge", name, plain(text), seen)] = f"まとめ欄・Pre-merge checks・{kind}: {plain(name)}。{plain(text)}"
    return found


def unseen_reason(body: str, checks: list[dict]) -> tuple[str, str, str]:
    """最新のコミットを見ていない時の (state, 短い理由, 次にすること)。"""
    check = checks[0] if checks else None
    title = snippet(plain(((check or {}).get("output") or {}).get("title") or ""), 60)
    if check and check["status"] != "completed":
        return "pending", "CodeRabbit が最新の変更を見ているところ", "終わるころに、この検査がもう一度動くことが多い。10分ほど待っても変わらない時は、プルリクに何かコメントを書くか、この検査を手で動かす"
    if "rate limited" in title.lower() or "## Review limit reached" in body:
        wait = re.search(r"Next included review available in ([^.*\n]{1,40})", body)
        when = f"（まとめ欄の表示では、あと {snippet(wait[1], 40)}）" if wait else ""
        return ("failure", "無料枠の上限で、CodeRabbit が最新の変更を見ていない",
                f"マージせずに持ち主へ知らせる。枠が空いたら{when}、プルリクに「@coderabbitai review」とコメントする")
    if "Too many files" in body:
        return "failure", "ファイルが多すぎて、CodeRabbit が見ていない", "プルリクを分ける。分けられない時は、持ち主に進め方を聞く"
    if check:
        return "failure", f"CodeRabbit が最新の変更を見ていない（{title or '理由の表示なし'}）", "プルリクに「@coderabbitai review」とコメントする。それでも見ない時は、持ち主に進め方を聞く"
    return "pending", "CodeRabbit がまだ見ていない", "しばらく待っても始まらない時は、プルリクに「@coderabbitai review」とコメントする"


def answers(comments: list[dict], permissions: dict[str, str]) -> dict[str, str]:
    """「## CodeRabbit の確認」のコメントにある、番号ごとの答え。同じ項目の、字下げした続きの行も含める。"""
    result: dict[str, str] = {}
    for comment in comments:
        writer = comment["user"] or {}
        if writer.get("type") != "User" or permissions.get(writer["login"]) not in CAN_WRITE:
            continue
        body = FENCED.sub("", (comment["body"] or "").replace("\r\n", "\n"))
        if not re.search(rf"^#+ *{RECORD}", body, re.M):
            continue
        key = ""
        for line in body.splitlines():
            match = ANSWER.match(line)
            if match:
                key = match[1]
                result[key] = match[2]
            elif key and re.match(r"[ \t]+\S", line):
                result[key] += " " + line.strip()
            elif line.strip():
                key = ""
    return result


def enough(answer: str, risk: bool) -> bool:
    """中身のある答えか。

    印は、リンク先の理由を読んだことが分かるように、「理由3件: 」で始まり、その後に扱いが書いてあること。
    2件以上なら「1つ目は…、2つ目は…」と、書いた件数の分だけ扱いがあること。
    """
    if risk:
        head = REASONS.match(answer)
        if not head:
            return False
        answer, count = answer[head.end():], int(head[1])
        heads = list(HEADS.finditer(answer))
        ends = [head.start() for head in heads[1:]] + [len(answer)]
        if not all(MARK_ONLY.sub("", normalize(answer[head.end():end])) for head, end in zip(heads, ends)):
            return False  # 番号だけで、扱いが無い
        written = {int(n) for head in heads for n in NTH.findall(head[1])}
        if written != set(range(1, count + 1)) and (written or count > 1):
            return False  # 足りない番号か、件数より多い番号がある
    return len(MARK_ONLY.sub("", normalize(NTH.sub("", answer)))) >= MIN_ANSWER


def accepted(first: dict, last: dict) -> bool:
    """最後の返事まで含めて、CodeRabbit が直ったと認めているか。

    「✅ Addressed」は新しいコミットを見た時に、指摘と関わりの無い変更でも付く。「直っていない」という返事の前にも後にも
    付いた例があり、返事の文からは機械で決められない。そのため、返事と同時（1〜2秒差）に付いた印だけを認め、ほかは読むまで止める。
    """
    if not SETTLED.search(first["body"]) or not first["lastEditedAt"]:
        return False
    marked, replied = (datetime.datetime.fromisoformat(at.replace("Z", "+00:00")) for at in (first["lastEditedAt"], last["createdAt"]))
    return abs((replied - marked).total_seconds()) <= SAME_TIME


def automated(pr: dict, commits: list[dict]) -> bool:
    """自動のプルリクで、人や AI がコードを足していないもの。人のマージが1つでもあれば数えない。
    GitHub の画面で競合を直すと新しい内容を書けるが、main を取り込んだだけのマージと、記録の上では見分けられない。

    手元で書き換えたコミットや手元のマージは、作者が bot のままでも committer が変わるので、待つほうに入れる。
    API はコミットを250個までしか返さないので、全部を見られなかった時も待つほうに入れる。
    """
    if len(commits) != pr["commits"]:
        return False
    names = [(c["author"] or {}).get("login") for c in commits]
    made_by = [(c["committer"] or {}).get("login") for c in commits]
    return (pr["user"]["login"] in AUTOMATED_AUTHORS and bool(names) and all(name in AUTOMATED_AUTHORS for name in names)
            and all(name in [*AUTOMATED_AUTHORS, "web-flow"] for name in made_by))


def evaluate(pr: dict, reviews: list[dict], comments: list[dict], threads: list[dict], commits: list[dict], checks: list[dict],
             pulls: list[dict], permissions: dict[str, str]) -> tuple[dict, str]:
    head = pr["head"]["sha"]
    home = f"/{pr['base']['repo']['full_name']}/pull/{pr['number']}/"
    # 印はコミットに付くので、先頭が同じプルリクがほかにもあると、片方の合格でもう片方まで通ってしまう
    twins = [str(other["number"]) for other in pulls if other["head"]["sha"] == head and other["number"] != pr["number"]]
    summary = next((c["body"].replace("\r\n", "\n") for c in reversed(comments) if by_bot(c) and SUMMARY in c["body"]), "")
    checks = [c for c in checks if c["app"]["slug"] == BOT]
    items: dict[str, str] = {}
    for review in reviews:
        if by_bot(review):
            items.update(body_items(review))
    run = " ".join(str(checks[0].get(key) or "") for key in ("id", "started_at")) if checks else ""
    for key, text in summary_items(summary, home, run).items():
        items.setdefault(key, text)
    posted = 0
    for thread in threads:
        first = thread["comments"]["nodes"][0]
        if first["author"] and first["author"]["login"] == BOT:
            ids = MARKER.findall(first["body"])
            posted += len(ids)
            if len(ids) > 1:
                items[make_id("thread", *ids)] = f"行の指摘・1つのスレッドに指摘が{len(ids)}件: {first['url']}"
            last = thread["last"]["nodes"][0]
            if thread["isResolved"] and last["url"] != first["url"] and (last["author"] or {}).get("login") == BOT and not accepted(first, last):
                items[make_id("reply", last["url"])] = f"行の指摘・CodeRabbit の返事: 直ったという印（✅）が、返事と同時には付いていない。返事を読み、直したコミットか、直さない理由か、することが無いことを書く {last['url']}"
    listed = sum(len(INLINE.findall(review["body"] or "")) for review in reviews if by_bot(review))
    if listed > posted:
        items[make_id("inline", str(listed), str(posted))] = f"行の指摘の数が合わない: レビュー本文には{listed}件、付いているスレッドには{posted}件。レビュー本文の一覧と見比べる"
    open_threads = [t for t in threads if not t["isResolved"]]
    done = answers(comments, permissions)
    left = {key: text for key, text in items.items() if not enough(done.get(key, ""), text.startswith(RISK))}

    total = len(threads) + len(items)
    remaining = len(open_threads) + len(left)
    counts = f"見つかった{total}件、対応{total - remaining}件、残り{remaining}件"
    running = any(c["status"] != "completed" for c in checks)
    covered = covered_commit(summary) == head
    seen = covered and bool(checks) and not running  # 同じコミットを見直している間は、前の結果で通さない
    # CodeRabbit は bot のプルリクを見ないので待たない。指摘があれば、ほかと同じく確かめる。
    # 頼まれて見た時は、ほかと同じくチェックも要る（無いと、見直しの回を区別できず、前の答えで通る）
    exempt = automated(pr, commits) and not running and not (covered and not checks)
    steps: list[str] = []
    if seen and not (MERGE_RISK.search(summary) or MERGE_BADGE.search(summary)):
        state, why = "failure", "まとめ欄の印を読めない（CodeRabbit の書き方が変わったおそれ）"
        steps.append("まとめ欄を開いて自分で読み、review_checks.py の読み方を直す")
    elif seen or exempt:
        state, why = ("success", "") if not remaining else ("failure", "")
    elif covered and not checks:
        state, why = "failure", "CodeRabbit のチェックが無く、見直しの途中かどうか分からない"
        steps.append("CodeRabbit の進み具合がチェックに出るようにしてから（設定 `reviews.review_progress` と、GitHub App のチェックへの書き込みの許可を見る）、プルリクに「@coderabbitai review」とコメントする")
    else:
        state, why, step = unseen_reason(summary, checks)
        steps.append(step)
    if twins and state == "success":
        state, why = "failure", f"先頭のコミットが同じプルリクがほかにもある（{'・'.join(twins)}番）"
        steps.append("片方を閉じてから、この検査を手で動かす（印はコミットに付くので、片方の合格でもう片方まで通ってしまう）")
    if open_threads:
        steps.append("行の指摘を直すか、直さない理由を返信して、スレッドを解決済みにする")
    if left:
        steps.append(f"下のひな形をプルリクのコメントに書き、番号ごとに、直したコミットか直さない理由を書く（見出しは「## {RECORD}」のまま）")
    if any(text.startswith(RISK) for text in left.values()):
        steps.append("危険度の印は、理由の全文のリンクをブラウザで開き、「Merge risk」と「Security architecture review」の「See details」を押して全部読む。答えは「理由2件: 1つ目は直した（コミット…）、2つ目は…」の形で、件数と同じ数だけ「○つ目は」で始めて扱いを書く（ほかの番号には触れない）。直していない弱点の中身は書かず、「持ち主に直接伝えた」とする。画面に理由が1つも無い時は「理由0件: 」の後に、画面に何が出ていたかを書く。開けない時は、マージせずに持ち主へ知らせる")
    if open_threads and not left:
        steps.append(f"解決済みにしただけでは検査が動かないので、「## {RECORD}」とだけ書いたコメントを足すか、この検査を手で動かす")
    if state == "failure" and pr["draft"]:
        state = "pending"  # 下書きはマージできないので、赤い印にしない

    report = [f"# CodeRabbit の確認: {'すべて済み' if state == 'success' else '確認が残っている'}", "",
              f"- 対象のコミット: {head}", f"- {counts}（行の指摘{len(threads)}件、本文とまとめ欄{len(items)}件）"]
    report += [f"- {why}"] if why else []
    report += ["- 自動のプルリクなので、CodeRabbit が見るのを待たない"] if exempt and not seen else []
    if steps:
        report += ["", "## 次にすること", "", *(f"{n}. {step}" for n, step in enumerate(steps, 1))]
    if open_threads:
        report += ["", "## 解決していない行の指摘", ""]
        for thread in open_threads:
            first = thread["comments"]["nodes"][0]
            title = re.search(r"^\*\*(?!<)([^*\n]+)\*\*\s*$", first["body"], re.M)
            report.append(f"- {snippet(thread['path'], 120)}: {snippet(title[1] if title else plain(first['body']))} {first['url']}")
    if left:
        report += ["", "## 答えがまだ無い指摘と印", "", *(f"- {key} {'（答えはあるが、短すぎるか形が違う）' if key in done else ''}{snippet(text, 420)}" for key, text in left.items()),
                   "", "## コメントのひな形", "", "```markdown", f"## {RECORD}", "",
                   *(f"- `{key}`（{snippet(text.split(':')[0], 60)}）: {'理由 件: ' if text.startswith(RISK) else ''}" for key, text in left.items()), "```"]
    description = f"{why}。{counts}" if why else counts
    return {"state": state, "description": description[:140], "sha": head}, "\n".join(report) + "\n"


def pages(path: str) -> list[dict]:
    return [entry for page in json.loads(Path(path).read_text(encoding="utf-8")) for entry in page]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CodeRabbit の指摘と印が、全部確かめられているかを調べる")
    for name in ("pr", "reviews", "comments", "threads", "commits", "checks", "pulls", "permissions"):
        parser.add_argument(f"--{name}", required=True, help="GitHub の API の応答（JSON）")
    parser.add_argument("--report", required=True, help="人が読む結果の書き出し先（Markdown）")
    parser.add_argument("--status", required=True, help="コミットに付ける印の書き出し先（JSON）")
    args = parser.parse_args(argv)
    try:
        pr = json.loads(Path(args.pr).read_text(encoding="utf-8"))
        threads = [node for page in json.loads(Path(args.threads).read_text(encoding="utf-8"))
                   for node in page["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]]
        checks = json.loads(Path(args.checks).read_text(encoding="utf-8"))["check_runs"]
        permissions = json.loads(Path(args.permissions).read_text(encoding="utf-8"))
        status, report = evaluate(pr, pages(args.reviews), pages(args.comments), threads, pages(args.commits), checks, pages(args.pulls), permissions)
        Path(args.report).write_text(report, encoding="utf-8")
        Path(args.status).write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(f"::error::入力を読めませんでした（{type(error).__name__}）")
        return 2
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
