#!/usr/bin/env python3
"""requirement-management の pr_checks.py の回帰テスト。`python3 scripts/test_pr_checks.py` で実行する。"""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "sdd" / "requirement-management"
spec = importlib.util.spec_from_file_location("pr_checks", SKILL / "scripts" / "pr_checks.py")
pr_checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr_checks)

ANSWER = "期限の設定名で検索し、4か所のうち2か所を直した"


def body(changes=None, head="## 作業時チェック", bold=True):
    """全部答えた本文。changes で番号ごとに答えを差し替える（None なら行ごと消す）。"""
    answers = {n: ANSWER for n in pr_checks.LABELS}
    answers.update(changes or {})
    mark = "**" if bold else ""
    rows = [f"{n}. {mark}{pr_checks.LABELS[n]}:{mark} {a}" for n, a in answers.items() if a is not None]
    return "\n".join(["## 概要", "直した", "", head, "", *rows, "", "## 後の節", "1. 別の話"])


def problems(text, files=("src/main.rs",), procedure=()):
    return pr_checks.check_answers(text, list(files), list(procedure))


def run(pr, files="src/main.rs\n"):
    with tempfile.TemporaryDirectory() as tmp:
        pr_path, files_path = Path(tmp, "pr.json"), Path(tmp, "files.txt")
        pr_path.write_text(pr if isinstance(pr, str) else json.dumps(pr), encoding="utf-8")
        files_path.write_text(files, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pr_checks.main(["answers", "--pr", str(pr_path), "--files", str(files_path)])
    return code, out.getvalue()


def pull(text, draft=False, author="someone"):
    return {"body": text, "draft": draft, "user": {"login": author}}


class Answers(unittest.TestCase):
    def test_complete(self):
        for text in (body(), body(bold=False), body(head="### 作業時チェック ###"), body().replace("\n", "\r\n")):
            self.assertEqual(problems(text), [])

    def test_missing_section(self):
        for text in ("", "作業時チェック", "```\n" + body() + "\n```", "<!--\n" + body() + "\n-->", "<!-- " + body()):
            self.assertEqual(len(problems(text)), 1, text[:20])

    def test_each_missing_answer_is_reported(self):
        for number in pr_checks.LABELS:
            for value in (None, "", "はい", "確認済み。", "**OK**", "- [x]", "TODO", "<!-- あとで書く -->"):
                found = problems(body({number: value}))
                self.assertEqual(len(found), 1, (number, value, found))
                self.assertTrue(found[0].startswith(f"{number}. "), found)

    def test_template_as_is_fails_for_all(self):
        template = (SKILL / "assets/templates/pull_request_template_ja.md").read_text(encoding="utf-8")
        self.assertEqual(len(problems(template)), 10)

    def test_not_applicable_needs_reason(self):
        self.assertEqual(problems(body({7: "該当なし: 待つ処理を変えていない"})), [])
        self.assertEqual(problems(body({7: "該当なし（文書だけの変更）"})), [])
        for value in ("該当なし", "該当なし。", "該当なし: なし", "**該当なし**"):
            self.assertEqual(len(problems(body({7: value}))), 1, value)

    def test_not_applicable_is_refused_when_files_say_otherwise(self):
        text = body({5: "該当なし: 部品は変えていない", 10: "該当なし: 手順は変えていない"})
        self.assertEqual(problems(text), [])
        self.assertEqual(problems(text, ["docs/notes.md", "src/Cargo.toml.rs"]), [])
        for path in ("Cargo.toml", "pc-agent/Cargo.toml", "requirements-dev.txt", "main/idf_component.yml"):
            self.assertEqual([p[:2] for p in problems(text, [path])], ["5."], path)
        for path in (".github/workflows/ci.yml", "CLAUDE.md", "pc-agent/CLAUDE.md"):
            self.assertEqual([p[:3] for p in problems(text, [path])], ["10."], path)
        self.assertEqual([p[:3] for p in problems(text, ["docs/release.md"], ["docs/release.md"])], ["10."])
        self.assertEqual(problems(body(), ["Cargo.toml", "CLAUDE.md"]), [])

    def test_answer_on_following_lines(self):
        self.assertEqual(problems(body({3: "\n   - 途中で落ちると一時ファイルが残る\n   - 次の起動で消す"})), [])
        self.assertEqual(problems(body({7: "合計の期限は次のとおり\n3.5秒で切る"})), [])

    def test_wrong_or_repeated_items(self):
        self.assertIn("見出し", problems(body().replace("失敗したとき", "成功したとき"))[0])
        self.assertIn("2回", problems(body({2: ANSWER + "\n1. **同じ場所:** もう1つ"}))[0])


class Command(unittest.TestCase):
    def test_exit_codes(self):
        self.assertEqual(run(pull(body()))[0], 0)
        self.assertEqual(run(pull(body({4: ""})))[0], 1)
        self.assertEqual(run(pull(None))[0], 1)

    def test_draft_warns_without_failing(self):
        code, out = run(pull(body({4: ""}), draft=True))
        self.assertEqual(code, 0)
        self.assertIn("::warning::4.", out)
        self.assertNotIn("::error::", out)

    def test_only_listed_bots_are_exempt(self):
        self.assertEqual(run(pull("", author="dependabot[bot]"))[0], 0)
        self.assertEqual(run(pull("", author="github-actions[bot]"))[0], 0)
        self.assertEqual(run(pull("", author="claude[bot]"))[0], 1)

    def test_unreadable_input_is_not_success(self):
        for pr in ("", "{}", "[]", "null", json.dumps({"message": "Not Found"})):
            self.assertEqual(run(pr)[0], 2, pr)
        self.assertEqual(run(pull(body()), files="")[0], 2)

    def test_body_is_never_printed(self):
        _, out = run(pull(body({4: "", 6: "::error::注入\n::stop-commands::x"}).replace("値の端", "::add-mask::y")))
        for text in ("注入", "stop-commands", "add-mask"):
            self.assertNotIn(text, out)


class Labels(unittest.TestCase):
    def test_shipped_documents_agree(self):
        documents = [SKILL / "assets/templates/work_checks_template_ja.md", SKILL / "assets/templates/pull_request_template_ja.md",
                     ROOT / "CLAUDE.md", ROOT / ".github/PULL_REQUEST_TEMPLATE.md"]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pr_checks.main(["labels", *map(str, documents)]), 0)

    def test_claude_md_has_the_shipped_questions(self):
        shipped = (SKILL / "assets/templates/work_checks_template_ja.md").read_text(encoding="utf-8").strip()
        self.assertTrue(shipped in (ROOT / "CLAUDE.md").read_text(encoding="utf-8"),
                        "CLAUDE.md の「作業時チェック」を work_checks_template_ja.md とそろえる")

    def test_broken_documents_fail(self):
        good = body()
        self.assertEqual(pr_checks.check_labels(good), [])
        for text in ("", good.replace("9. ", "8. "), good.replace("値の端", "値"), body({10: None})):
            self.assertEqual(len(pr_checks.check_labels(text)), 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pr_checks.main(["labels", "/nonexistent.md"]), 1)


if __name__ == "__main__":
    unittest.main()
