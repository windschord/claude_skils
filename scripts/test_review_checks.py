#!/usr/bin/env python3
"""requirement-management の review_checks.py の回帰テスト。`python3 scripts/test_review_checks.py` で実行する。

本文の形は、実際のプルリクで CodeRabbit が書いたもの（2026年12月）を短くしたもの。
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "sdd" / "requirement-management"
spec = importlib.util.spec_from_file_location("review_checks", SKILL / "scripts" / "review_checks.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)

HEAD = "a" * 40
OLD = "b" * 40
LIMIT = {"status": "completed", "conclusion": "neutral", "app": {"slug": "coderabbitai"}, "output": {"title": "Review rate limited"}}
DONE = {**LIMIT, "output": {"title": "Review completed"}}


HOME = "https://app.coderabbit.ai/change-stack/a/b/pull/1/commits/c/runs/d/overview"


def pull(draft=False, author="someone", number=1):
    return {"head": {"sha": HEAD}, "draft": draft, "user": {"login": author}, "number": number, "base": {"repo": {"full_name": "a/b"}}}


def comment(body, login="someone", kind="User"):
    return {"user": {"login": login, "type": kind}, "body": body}


SECURE = '\n<img src="https://x/security-risk-v1/1.svg">'


def summary(merge="Minimal", covered=HEAD, extra="", text="問題は残っていません。", security=SECURE):
    extra += "" if "security-risk-v" in extra or "rchitecture risk:" in extra else security
    risk = f"""<!-- final_review_risk_start -->
<!-- final_review_risk_label
**Merge Risk:** **{merge}** · up to `{covered}`
-->
<!-- final_review_risk_coverage:{{"sourceCommitId":"{covered}","coveredCommitId":"{covered}","kind":"reviewed"}} -->

{text}

[View Merge Risk details in Change Stack](https://app.coderabbit.ai/x)
<!-- final_review_risk_end -->""" if merge else f'<!-- final_review_risk_coverage:{{"coveredCommitId":"{covered}","kind":"reviewed"}} -->'
    return comment(f"<!-- This is an auto-generated comment: summarize by coderabbit.ai -->\n{risk}\n{extra}", "coderabbitai[bot]", "Bot")


def review(sections, login="coderabbitai[bot]", layout=True):
    body = (rc.LAYOUT if layout else "") + "\n\n## Review comments\n\n#### Actionable comments posted: [2](<https://example.com>)\n\n" + sections
    return {"id": 7, "html_url": "https://example.com/r7", "user": {"login": login}, "body": body}


def row(text, severity="major"):
    return f"<!-- actionable-architecture-row:start -->\n\n<!-- severity:{severity} -->\n\n<div>{text}</div>\n\n<!-- actionable-architecture-row:end -->"


def group(name, *texts):
    entries = "\n".join(f"<li><div><strong>{t}</strong></div>\n<!-- cr-comment:v1:{n:08x}{0:016x} --></li>" for n, t in enumerate(texts, 0xabcdef01))
    return f'<details>\n<summary>&nbsp;<sub><img alt="{name}" src="x" /></sub> · {len(texts)}</summary>\n<ol>\n{entries}\n</ol>\n</details>'


def thread(resolved, body="**直してください。**\n\n<!-- cr-comment:v1:aa -->", login="coderabbitai", last=None, after=1, url="last"):
    first = {"author": {"login": login}, "body": body, "url": "https://example.com/pull/1#t", "createdAt": "2026-12-31T01:00:00Z", "lastEditedAt": "2026-12-31T02:00:00Z"}
    last = {"author": {"login": last}, "url": f"https://example.com/pull/1#{url}", "createdAt": f"2026-12-31T02:{after // 60:02}:{after % 60:02}Z"} if last else first
    return {"isResolved": resolved, "path": "src/a.py", "comments": {"nodes": [first]}, "last": {"nodes": [last]}}


def commit(login, parents=1, committer="web-flow"):
    return {"author": login and {"login": login}, "committer": committer and {"login": committer}, "parents": [{}] * parents}


def evaluate(pr=None, reviews=(), comments=(), threads=(), commits=(), checks=(DONE,), pulls=(), permissions=None):
    pr = {"commits": len(commits), **(pr or pull())}
    return rc.evaluate(pr, list(reviews), list(comments), list(threads), list(commits), list(checks), list(pulls), permissions or {"someone": "write"})


def record(report, answer="直した（コミット abc1234）", reasons="理由1件: 直した（コミット abc1234）"):
    """報告のひな形を、そのまま埋めたもの。"""
    template = re.search(r"```markdown\n(.*?)```", report, re.S)[1]
    return template.replace("）: 理由 件: ", f"）: {reasons}").replace("）: \n", f"）: {answer}\n")


class Seen(unittest.TestCase):
    def test_clean_and_seen(self):
        self.assertEqual(evaluate(comments=[summary()])[0], {"state": "success", "description": "見つかった0件、対応0件、残り0件", "sha": HEAD})

    def test_latest_commit_not_seen(self):
        limit = "> ## Review limit reached\n> **Next included review available in 16 minutes.**"
        for comments, checks, word in (
                ([summary(covered=OLD)], [LIMIT], "上限"), ([summary(covered=OLD, extra=limit)], [], "16 minutes"),
                ([summary(covered=OLD)], [{**LIMIT, "output": {"title": "Review cancelled"}}], "Review cancelled"),
                ([summary(covered=OLD, extra="> Too many files!")], [{**LIMIT, "output": {"title": "Review skipped"}}], "分ける"),
                ([summary(covered=OLD)], [{**LIMIT, "output": None}], "表示なし")):
            status, report = evaluate(comments=comments, checks=checks)
            self.assertEqual(status["state"], "failure", word)
            self.assertIn(word, report)

    def test_not_started_or_running_waits(self):
        running = {**LIMIT, "status": "in_progress", "output": {"title": None}}
        for comments, checks in (([], []), ([summary(covered=OLD)], [running]), ([], [{**LIMIT, "app": {"slug": "other"}}])):
            self.assertEqual(evaluate(comments=comments, checks=checks)[0]["state"], "pending")

    def test_no_check_from_the_bot_is_not_success(self):
        """進み具合をチェックに出さない設定では、同じコミットを見直している途中かどうかが分からない。"""
        status, report = evaluate(comments=[summary()], checks=[])
        self.assertEqual(status["state"], "failure")
        self.assertIn("review_progress", report)

    def test_coverage_must_be_a_review_of_the_head(self):
        skipped = summary()
        skipped["body"] = skipped["body"].replace('"reviewed"', '"skipped"')
        self.assertNotEqual(evaluate(comments=[skipped])[0]["state"], "success")

    def test_unreadable_summary_is_not_success(self):
        status, report = evaluate(comments=[summary(merge=None)])
        self.assertEqual(status["state"], "failure")
        self.assertIn("印を読めない", report)

    def test_somebody_else_cannot_pose_as_the_bot(self):
        fake = {**summary(), "user": {"login": "coderabbitai", "type": "User"}}
        self.assertEqual(evaluate(comments=[fake], checks=[])[0]["state"], "pending")

    def test_automated_pull_does_not_wait_but_findings_count(self):
        bot, own, merge = pull(author="dependabot[bot]"), commit("dependabot[bot]"), commit("someone", 2)
        self.assertEqual(evaluate(bot, commits=[own], checks=[])[0]["state"], "success")
        # 頼まれて見た自動のプルリクでは、チェックが無いと、見直しの回を区別できない
        self.assertEqual(evaluate(bot, comments=[summary()], commits=[own], checks=[])[0]["state"], "failure")
        self.assertEqual(evaluate(bot, comments=[summary()], commits=[own])[0]["state"], "success")
        # 人のマージは、GitHub の画面で競合を直して新しい内容を書いたものかもしれない
        self.assertEqual(evaluate(bot, commits=[own, merge], checks=[])[0]["state"], "pending")
        self.assertEqual(evaluate(bot, commits=[own, commit("dependabot[bot]", 2)])[0]["state"], "success")
        self.assertEqual(evaluate(bot, commits=[own], threads=[thread(False)])[0]["state"], "failure")
        # oci-cache の55番と同じ形: 自動のプルリクに、AI がコードを足した
        for added in ([own, commit("claude")], [own, commit(None)], [],
                      [commit("dependabot[bot]", committer="claude")], [own, commit("claude", 2, "claude")], [commit("dependabot[bot]", committer=None)]):
            self.assertEqual(evaluate(bot, commits=added, checks=[])[0]["state"], "pending")
        self.assertEqual(evaluate(pull(author="claude[bot]"), commits=[own], checks=[])[0]["state"], "pending")

    def test_automated_pull_with_unlisted_commits_waits(self):
        """GitHub の API は、コミットを250個までしか返さない。"""
        own = [commit("dependabot[bot]")]
        self.assertEqual(evaluate({**pull(author="dependabot[bot]"), "commits": 1}, commits=own)[0]["state"], "success")
        self.assertEqual(evaluate({**pull(author="dependabot[bot]"), "commits": 2}, commits=own, checks=[])[0]["state"], "pending")

    def test_same_head_in_another_pull_is_not_success(self):
        """印はコミットに付くので、先頭が同じプルリクがあると、片方の合格でもう片方まで通る。"""
        other = pull(number=2)
        status, report = evaluate(comments=[summary()], pulls=[pull(), other])
        self.assertEqual(status["state"], "failure")
        self.assertIn("2番", report)
        self.assertEqual(evaluate(comments=[summary()], pulls=[pull(), {**other, "head": {"sha": OLD}}])[0]["state"], "success")

    def test_reviewing_the_same_commit_again_waits(self):
        running = {**LIMIT, "status": "in_progress", "output": {"title": None}}
        self.assertEqual(evaluate(comments=[summary()], checks=[running])[0]["state"], "pending")
        self.assertEqual(evaluate(pull(author="dependabot[bot]"), commits=[commit("dependabot[bot]")], checks=[running])[0]["state"], "pending")

    def test_draft_is_never_red(self):
        self.assertEqual(evaluate(pull(draft=True), comments=[summary("High")])[0]["state"], "pending")


class Findings(unittest.TestCase):
    def left(self, **kwargs):
        kwargs.setdefault("comments", [summary()])
        status, report = evaluate(**kwargs)
        return int(re.search(r"残り(\d+)件", status["description"])[1]), report

    def test_threads(self):
        self.assertEqual(self.left(threads=[thread(True), thread(False)])[0], 1)
        self.assertEqual(self.left(threads=[thread(False, login="someone")])[0], 1)
        two = "**一つ目**\n<!-- cr-comment:v1:aa -->\n**二つ目**\n<!-- cr-comment:v1:bb -->"
        count, report = self.left(threads=[thread(True, two)])
        self.assertEqual(count, 1)
        self.assertIn("https://example.com/pull/1#t", report)

    def test_reply_from_the_bot_after_ours(self):
        """claude_skils の155番: 返信して解決済みにした後に、CodeRabbit が「対応済みと判定しません」と返した。"""
        count, report = self.left(threads=[thread(True, last="coderabbitai")])
        self.assertEqual(count, 1)
        self.assertIn("https://example.com/pull/1#last", report)
        settled = "**直してください。**\n<!-- cr-comment:v1:aa -->\n\n✅ Confirmed as addressed by @someone"
        self.assertEqual(self.left(threads=[thread(True, settled, last="coderabbitai"), thread(True, last="someone")])[0], 0)
        # 新しいコミットを見て「✅ Addressed」を付けた51秒後に、「直っていない」と返した例（同じ155番）
        added = settled.replace("Confirmed as addressed by @someone", "Addressed in commits aaaaaaa to bbbbbbb")
        self.assertEqual(self.left(threads=[thread(True, added, last="coderabbitai", after=51)])[0], 1)
        self.assertEqual(self.left(threads=[thread(True, added, last="coderabbitai", after=0)])[0], 0)
        # 「解決扱いにしません」と返した翌日に、関わりの無いコミットで「✅ Addressed」が付いた例（loupedeck-standalone の18番）
        earlier = thread(True, added, last="coderabbitai")
        earlier["last"]["nodes"][0]["createdAt"] = "2026-12-30T02:00:00Z"
        self.assertEqual(self.left(threads=[earlier])[0], 1)
        unknown = thread(True, settled, last="coderabbitai")
        unknown["comments"]["nodes"][0]["lastEditedAt"] = None
        self.assertEqual(self.left(threads=[unknown])[0], 1)
        self.assertEqual(self.left(threads=[thread(False, last="coderabbitai")])[0], 1)  # 解決していない分だけ
        # 新しい返事には、前の答えを使い回せない
        answered = comment(record(report))
        self.assertEqual(self.left(threads=[thread(True, last="coderabbitai")], comments=[summary(), answered])[0], 0)
        self.assertEqual(self.left(threads=[thread(True, last="coderabbitai", url="next")], comments=[summary(), answered])[0], 1)
        self.assertEqual(self.left(threads=[thread(True, login="someone", last="coderabbitai")])[0], 0)

    def test_marks_in_summary(self):
        self.assertEqual(self.left(comments=[summary("🔵 Low")])[0], 1)
        # loupedeck-standalone の102番と同じ形: 画像の名前にしか印が無い
        count, report = self.left(comments=[summary("Moderate", extra='<img src="https://x/security-risk-v2/4.svg">', text="実機で確認してからマージするのが安全です。")])
        self.assertEqual(count, 2)
        self.assertIn("実機で確認してから", report)
        self.assertIn("risk: High", report)
        self.assertEqual(self.left(comments=[summary(extra='<img src="https://x/security-risk-v1/1.svg">')])[0], 0)
        self.assertEqual(self.left(comments=[summary(extra='<img src="https://x/security-risk-v2/9.svg">')])[0], 1)
        for name, count in (("merge-pair-v1/3", 1), ("badges-v1/risk-v1/3", 1), ("badges-v1/risk-v2/3", 1), ("risk-v1/1", 0)):
            self.assertEqual(self.left(comments=[summary(merge=None, extra=f'<img src="https://x/{name}.svg">')])[0], count, name)
        reason = "**Architecture risk:** **Low** · up to `x`\n<!-- architecture_review_start -->設計の心配の文<!-- architecture_review_end -->"
        self.assertIn("設計の心配の文", self.left(comments=[summary(extra=reason)])[1])

    def test_missing_security_mark_is_asked(self):
        """loupedeck-standalone の70・71・101番: 画面には Moderate の理由があるのに、まとめ欄には印が無かった。"""
        count, report = self.left(comments=[summary(security="")])
        self.assertEqual(count, 1)
        self.assertIn("まとめ欄に表示なし", report)

    def test_inline_findings_without_threads(self):
        listed = "#### Inline Comments\n" + "<li>a<!-- actionable-inline:0a --></li>" * 2
        self.assertEqual(self.left(reviews=[review(listed)], threads=[thread(True)])[0], 1)
        self.assertEqual(self.left(reviews=[review(listed)], threads=[thread(True)] * 2)[0], 0)
        both = thread(True, "<!-- cr-comment:v1:aa --><!-- cr-comment:v1:bb -->")
        self.assertEqual(self.left(reviews=[review(listed)], threads=[both])[0], 1)  # 1つのスレッドに2件ある分だけ

    def test_pre_merge_checks(self):
        rows = "| ![Passed](u)&nbsp;Title check | よい |\n| ![Warning](u)&nbsp;Docs | 足りない |\n| ![Error](u)&nbsp;Scope | 混ざっている |\n| ![Inconclusive](u)&nbsp;Issues | 分からない |"
        self.assertEqual(self.left(comments=[summary(extra=rows)])[0], 3)

    def test_findings_only_in_review_body(self):
        body = "#### Architecture Findings\n" + row("一つ目の設計の指摘") + row("二つ目の設計の指摘", "minor")
        for name in ("Additional comments", "Nitpick", "Outside diff"):
            count, report = self.left(reviews=[review(body + "\n\n#### Inline Comments\n" + group(name, "範囲の外の指摘", "その二"))])
            self.assertEqual(count, 4, name)
            self.assertIn(name, report)
            self.assertNotIn("自動では分けられない", report)

    def test_same_finding_in_two_places_is_one(self):
        text = "鍵の&#96;保存&#95;先&#96;が違います。直してください。"
        extra = f"**Security architecture risk:** **🟠 High** · up to `x`\n- **Major · security · inferred:** [{text}](<https://github.com/a/b/pull/1#r>)"
        self.assertEqual(self.left(comments=[summary(extra=extra)], reviews=[review("#### Architecture Findings\n" + row(text))] * 2)[0], 2)  # 印と指摘

    def test_unknown_layout_is_reported_as_a_whole(self):
        for one in (review("本文", layout=False), review("#### New Section\n- 指摘"), review(group("Nitpick", "a").replace("· 1", "· 2")), review(group("Failed to post", "a").replace("cr-comment", "other")), review("#### Architecture Findings\n- 別の書き方")):
            count, report = self.left(reviews=[one])
            self.assertGreaterEqual(count, 1)
            self.assertIn("全部読む", report)
            self.assertIn("https://example.com/r7", report)
        two = [{**review("本文", layout=False), "id": n} for n in (1, 2)]  # 1つの答えで、別のレビューまで済んだことにしない
        self.assertEqual(self.left(reviews=two)[0], 2)
        self.assertEqual(self.left(reviews=[review("```\n" + row("例として書かれた形") + "\n```")])[0], 0)
        self.assertEqual(self.left(reviews=[review("x", login="someone"), {**review(""), "body": ""}, {**review(""), "body": None}])[0], 0)


class Record(unittest.TestCase):
    def setUp(self):
        self.review = review("#### Architecture Findings\n" + row("設計の指摘"))
        self.report = evaluate(reviews=[self.review], comments=[summary("Moderate")])[1]

    def state(self, *records):
        return evaluate(reviews=[self.review], comments=[summary("Moderate"), *records])[0]["state"]

    def test_filled_template_passes(self):
        self.assertEqual(self.state(comment(record(self.report))), "success")
        self.assertEqual(self.state(comment(record(self.report).replace("\n", "\r\n"))), "success")

    def test_every_kind_of_template_line_can_be_filled(self):
        """ひな形の行を埋めても読み取れない形だと、いつまでも合格にならない。"""
        two = "<!-- cr-comment:v1:aa --><!-- cr-comment:v1:bb -->"
        case = {"reviews": [self.review, review("本文", layout=False), review(group("Nitpick", "その他"))],
                "threads": [thread(True, two, last="coderabbitai")]}
        body = summary("High", security="", extra="| ![Error](u)&nbsp;Scope | 混ざっている |\n- **Major · security · inferred:** 鍵の保存先")
        status, report = evaluate(comments=[body], **case)
        self.assertIn("残り9件", status["description"])
        self.assertEqual(evaluate(comments=[body, comment(record(report))], **case)[0]["state"], "success")

    def test_empty_or_vague_answers_do_not_count(self):
        for answer in ("", "確認済み", "対応しました", "OK", "はい、問題ありません"):
            self.assertEqual(self.state(comment(record(self.report, answer))), "failure", answer)

    def test_marks_need_the_reasons_behind_the_link(self):
        """loupedeck-standalone の102番: 印の理由はリンク先の画面にだけあり、GitHub には出ていなかった。"""
        for reasons in ("直した（コミット abc1234）", "理由 件: 直した（コミット abc1234）", "理由2件", "理由を読んだ: 問題は残っていない",
                        "理由3件: 確認済み", "理由3件: OK", "理由2件: 1つ目は直した（コミット abc1234）", "理由2件: どちらも直した（コミット abc1234）",
                        "理由2件: 1つ目は直した（コミット abc1234）、2つ目は",
                        "理由2件: 1つ目は、2つ目は直した（コミット abc1234）", "理由2件: 1つ目は直した（コミット abc1234）、2つ目は確認済み",
                        "理由3件: 1つ目は直した（コミット abc1234）、3つ目は起きない",
                        "理由2件: 1つ目は直した（コミット abc1234）、2つ目は直した（コミット abc1234）、3つ目は未対応",
                        "理由1件: 1つ目は直した（コミット abc1234）、2つ目は未対応", "理由2件: 1つ目は直した、2つ目と同じ理由で起きない",
                        "理由2件: 1つ目は、2つ目も1つ目の直しで解消した", "理由2件: 2つ目も1つ目の直しで解消した",
                        "理由2件: 2つ目は直した（コミット abc1234）、1つ目の理由で起きなくなった",
                        "理由2件: 1つ目は直した（コミット abc1234）、2つ目が", "理由2件: 1つ目は直した（コミット abc1234）、2つ目については", "理由2件: 1つ目は確認済み、2つ目も確認済み", "理由0件: なし", "直した。理由1件: 直した（コミット abc1234）"):
            self.assertEqual(self.state(comment(record(self.report, reasons=reasons))), "failure", reasons)
        self.assertEqual(self.state(comment(record(self.report, reasons="理由 2 件：1つ目は直した（コミット abc1234）、2つ目は起きない"))), "success")
        self.assertEqual(self.state(comment(record(self.report, reasons="理由2件:\n  - 1つ目は直した（コミット abc1234）\n  - 2つ目は起きない"))), "success")
        for reasons in ("理由3件: 1つ目と2つ目は直した（コミット abc1234）、3つ目は2つ目と同じ理由で起きない",
                        "理由2件: 1つ目は直した（コミット abc1234）、2つ目も1つ目の直しで解消した", "理由2件: 1つ目、2つ目は直した（コミット abc1234）",
                        "理由2件: 1つ目も2つ目も直した（コミット abc1234）",
                        "理由2件: 1つ目の指摘は直した（コミット abc1234）、2つ目の弱点については持ち主に直接伝えた", "理由2件: **1つ目:** 直した（コミット abc1234） **2つ目:** 起きない",
                        "理由1件: 1つ目は直した（コミット abc1234）", "理由1件: 直した（コミット abc1234）"):
            self.assertEqual(self.state(comment(record(self.report, reasons=reasons))), "success", reasons)
        self.assertIn("形が違う", evaluate(comments=[summary("Moderate"), comment(record(self.report, reasons="直した（コミット abc1234）"))])[1])

    def test_link_to_the_reasons(self):
        link = f"{HOME}?scope=x&amp;cs_focus="
        body = summary("Moderate", extra=f'<a href="{link}merge-risk"><a href="{link}security-architecture.e"><img src="https://x/security-risk-v1/4.svg">')
        report = evaluate(comments=[body])[1]
        self.assertIn(f"Merge Risk: Moderate。理由の全文 {HOME}?scope=x&cs_focus=merge-risk", report)
        self.assertIn(f"High。理由の全文 {HOME}?scope=x&cs_focus=security-architecture.e", report)
        self.assertIn("See details", report)
        other = summary("Moderate", extra=f'<a href="{HOME.replace("/a/b/", "/x/y/")}?cs_focus=merge-risk">')
        self.assertIn("リンクなし", evaluate(comments=[other])[1])

    def test_next_run_on_the_same_commit_needs_a_new_answer(self):
        body = summary("Moderate", extra="| ![Error](u)&nbsp;Scope | 混ざっている |")
        for before, after in (({"id": 1}, {"id": 2}), ({"started_at": "10:00"}, {"started_at": "11:00"})):
            before, after = ({**LIMIT, "output": None, **run} for run in (before, after))
            done = comment(record(evaluate(comments=[body], checks=[before])[1]))
            self.assertIn("残り0件", evaluate(comments=[body, done], checks=[before])[0]["description"])
            self.assertIn("残り2件", evaluate(comments=[body, done], checks=[after])[0]["description"])

    def test_every_number_needs_an_answer(self):
        lines = record(self.report).splitlines()
        self.assertEqual(self.state(comment("\n".join(lines[:-1]))), "failure")
        self.assertEqual(self.state(comment("\n".join(lines[:-1])), comment(lines[0] + "\n" + lines[-1])), "success")

    def test_only_trusted_people_can_record(self):
        for permission, state in (("admin", "success"), ("write", "success"), ("read", "failure"), ("none", "failure")):
            done = [summary("Moderate"), comment(record(self.report), "other")]
            self.assertEqual(evaluate(reviews=[self.review], comments=done, permissions={"other": permission})[0]["state"], state)
        self.assertEqual(self.state(comment(record(self.report), "unknown")), "failure")
        self.assertEqual(self.state(comment(record(self.report), kind="Bot")), "failure")
        self.assertEqual(self.state({"user": None, "body": record(self.report)}), "failure")

    def test_heading_is_required_and_code_is_ignored(self):
        text = record(self.report)
        for body in (text.replace("## ", ""), f"```\n{text}\n```"):
            self.assertEqual(self.state(comment(body)), "failure")

    def test_new_verdict_needs_a_new_answer(self):
        again = evaluate(reviews=[self.review], comments=[summary("Moderate", text="別の心配があります。"), comment(record(self.report))])
        self.assertIn("残り1件", again[0]["description"])

    def test_same_level_on_a_new_commit_needs_a_new_answer(self):
        badge = '<img src="https://x/security-risk-v1/4.svg">'
        before = evaluate(comments=[summary(covered=OLD, extra=badge)], checks=[LIMIT])[1]
        self.assertIn("残り1件", evaluate(comments=[summary(extra=badge), comment(record(before))])[0]["description"])
        failed = "| ![Error](u)&nbsp;Scope | 混ざっている |"
        before = evaluate(comments=[summary(covered=OLD, extra=failed)], checks=[LIMIT])[1]
        self.assertIn("残り1件", evaluate(comments=[summary(extra=failed), comment(record(before))])[0]["description"])


class Output(unittest.TestCase):
    def test_no_workflow_command_in_report(self):
        text = "::error::x :\u200b: ::: ##[error]y `code` | <b>".replace("\u200b", "<i></i>")
        report = evaluate(reviews=[review("#### Architecture Findings\n" + row(text))], comments=[summary("High", text=text)], threads=[thread(False, f"**{text}**")])[1]
        self.assertNotIn("::", report)
        self.assertNotIn("##[", report)

    def run_main(self, pr):
        with tempfile.TemporaryDirectory() as tmp:
            nodes = [{"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": [thread(False)]}}}}}] * 2
            data = {"pr": pr, "reviews": [[], [review("#### Architecture Findings\n" + row("設計"))]], "comments": [[summary()]], "threads": nodes, "commits": [[commit("someone")]],
                    "checks": {"check_runs": []}, "pulls": [[pull()], []], "permissions": {}}
            args = []
            for name, value in data.items():
                Path(tmp, name).write_text(json.dumps(value), encoding="utf-8")
                args += [f"--{name}", str(Path(tmp, name))]
            with contextlib.redirect_stdout(io.StringIO()):
                code = rc.main([*args, "--report", str(Path(tmp, "report")), "--status", str(Path(tmp, "status"))])
            return code, json.loads(Path(tmp, "status").read_text(encoding="utf-8")) if Path(tmp, "status").exists() else None

    def test_pages_are_joined(self):
        code, status = self.run_main({**pull(), "commits": 1})
        self.assertEqual((code, status["state"]), (0, "failure"))
        self.assertIn("残り3件", status["description"])
        self.assertLessEqual(len(status["description"]), 140)

    def test_broken_input_is_an_error(self):
        self.assertEqual(self.run_main({"message": "Not Found"}), (2, None))


class Copies(unittest.TestCase):
    WORKFLOW = (ROOT / ".github/workflows/review-checks.yml").read_text(encoding="utf-8")

    def evaluate(self, expression, github, number=None):
        """GitHub の式を Python の式に直して計算する（この2つの式で使っている書き方だけ）。"""
        def look(path):
            value = {"github": github, "inputs": {"pr": number}}
            for key in path.split("."):
                value = value.get(key) if isinstance(value, dict) else None
            return value
        code = re.sub(r"('[^']*')|\b((?:github|inputs)[.\w]+)", lambda m: m[1] or f"look('{m[2]}')", " ".join(expression.split()))
        code = re.sub(r"!(?!=)", " not ", code.replace("&&", " and ").replace("||", " or "))
        return eval(code, {"look": look, "contains": lambda a, b: b in a, "fromJSON": json.loads})

    def test_who_starts_the_check(self):
        """動かすイベントと、動かさないイベント。何もしない実行が同じ組に入ると、待っている実行を取り消す。"""
        group = re.search(r"review-checks-\$\{\{(.*?)\}\}", self.WORKFLOW, re.S)[1]
        condition = re.search(r"\n    if: >-\n(.*?)\n    runs-on:", self.WORKFLOW, re.S)[1]
        mine, fork = ({"number": 7, "state": "open", "head": {"repo": repo}} for repo in ({"full_name": "o/r"}, None))
        bot, other = "coderabbitai[bot]", "someone"
        for name, event, starts in (
            ("pull_request_target", {"pull_request": mine}, True),
            ("pull_request_target", {"pull_request": fork}, True),
            ("workflow_dispatch", {}, True),
            ("issue_comment", (bot, "NONE", "open"), True),
            *(("issue_comment", (other, person, "open"), True) for person in ("OWNER", "MEMBER", "COLLABORATOR", "CONTRIBUTOR")),
            ("issue_comment", (other, "NONE", "open"), False),
            ("pull_request_review_comment", {"pull_request": mine, "comment": {"user": {"login": bot}, "author_association": "NONE"}}, True),
            ("pull_request_review_comment", {"pull_request": mine, "comment": {"user": {"login": other}, "author_association": "OWNER"}}, False),
            ("pull_request_review_comment", {"pull_request": fork, "comment": {"user": {"login": bot}, "author_association": "NONE"}}, False),
        ):
            if isinstance(event, tuple):
                event = {"issue": {"number": 7, "state": event[2], "pull_request": {"url": "x"}},
                         "comment": {"user": {"login": event[0]}, "author_association": event[1]}}
            github = {"event_name": name, "repository": "o/r", "run_id": 999, "event": event}
            with self.subTest(name=name, event=event):
                self.assertEqual(bool(self.evaluate(condition, github, 7)), starts)
                self.assertEqual(self.evaluate(group, github, 7), 7 if starts else 999)
        for name in ("pull_request_target", "issue_comment", "pull_request_review_comment", "workflow_dispatch"):
            self.assertIn(f"\n  {name}:", self.WORKFLOW)

    def run_step(self, name, files, outcome="success", workspace=ROOT, code=0):
        """ワークフローの1つの手順を、にせの gh と検査で動かし、付いた印の順番を返す。"""
        script = re.search(rf"- name: {name}\n.*?        run: \|\n((?:          [^\n]*\n)+)", self.WORKFLOW, re.S)[1]
        with tempfile.TemporaryDirectory() as tmp:
            where = Path(tmp)
            (where / "answers.json").write_text(json.dumps(files), encoding="utf-8")
            for command, body in (
                ("gh", """import json, os, pathlib, subprocess, sys
here, args = pathlib.Path(os.environ["RUNNER_TEMP"]), sys.argv[1:]
if any(a.startswith("state=") for a in args):
    open(here / "marks", "a").write(next(a for a in args if a.startswith("state="))[6:] + "\\n")
    sys.exit()
answer = next((v for k, v in json.loads((here / "answers.json").read_text()).items() if any(k in a for a in args)), [])
query = args[args.index("--jq") + 1] if "--jq" in args else "."
subprocess.run(["jq", "-r", query], input=json.dumps(answer), text=True, check=True)
"""),
                ("python3", f"""import json, pathlib
pathlib.Path("report.md").write_text("")
pathlib.Path("status.json").write_text(json.dumps({{"state": "{outcome}", "description": "x"}}))
"""),
            ):
                (where / command).write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
                (where / command).chmod(0o755)
            env = {**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}", "RUNNER_TEMP": tmp, "GITHUB_WORKSPACE": str(workspace),
                   "GITHUB_REPOSITORY": "o/r", "GITHUB_REPOSITORY_OWNER": "o", "GITHUB_OUTPUT": f"{tmp}/output", "GITHUB_STEP_SUMMARY": f"{tmp}/summary",
                   "PR": "7", "SHA": HEAD, "ASKED": "false", "QUERY": "", "RUN_URL": "u"}
            done = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", textwrap.dedent(script)], env=env, capture_output=True, text=True, cwd=tmp)
            self.assertEqual(done.returncode, code, done.stderr)
            marks = where / "marks"
            return marks.read_text().split() if marks.exists() else []

    def test_mark_while_checking(self):
        """合格だけを「待ち」に変える。印が無い時は付けない（main に検査が無いと、消えずに残る）。"""
        for state, marks in (("success", ["pending"]), ("failure", []), (None, [])):
            statuses = [{"context": "review-checks", "state": state}] if state else []
            files = {"/status": {"statuses": statuses}, "/pulls/7": {"state": "open", "head": {"sha": HEAD}}}
            self.assertEqual(self.run_step("先頭のコミットを調べ、調べ終わるまで止めておく", files), marks, state)

    def test_closed_pull_is_not_marked(self):
        files = {"/status": {"statuses": [{"context": "review-checks", "state": "success"}]}, "/pulls/7": {"state": "closed", "head": {"sha": HEAD}}}
        self.assertEqual(self.run_step("先頭のコミットを調べ、調べ終わるまで止めておく", files, code=1), [])

    def test_mark_after_checking(self):
        checks = {"check-runs": {"check_runs": []}}
        same, others = ([{"number": n, "head": {"sha": sha}} for n, sha in pulls] for pulls in (((7, HEAD), (8, HEAD)), ((7, HEAD), (8, OLD))))
        for outcome, pulls, workspace, state, marks in (
            ("success", others, ROOT, "open", ["success"]),
            ("success", same, ROOT, "open", ["success", "failure"]),
            ("failure", same, ROOT, "open", ["failure"]),
            ("success", others, ROOT / "no-such-place", "open", []),
            ("failure", others, ROOT, "closed", []),  # 閉じた後に、引き継いだプルリクの印を上書きしない
        ):
            files = {**checks, "/pulls?state=open": pulls, "/pulls/7": {"state": state}}
            with self.subTest(outcome=outcome, marks=marks):
                self.assertEqual(self.run_step("指摘・印・記録を集めて調べる", files, outcome, workspace), marks)

    def test_workflow_is_the_template(self):
        """このリポジトリのワークフローは、配るひな形と、先頭の説明と検査の置き場所だけが違う。"""
        body = [p.read_text(encoding="utf-8").split("name: review-checks\n", 1)[1]
                for p in (ROOT / ".github/workflows/review-checks.yml", SKILL / "assets/templates/ci_review_checks_template.yml")]
        self.assertEqual(body[0].replace("/sdd/requirement-management/scripts/", "/scripts/"), body[1])


if __name__ == "__main__":
    unittest.main()
