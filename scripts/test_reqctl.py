#!/usr/bin/env python3
"""requirement-management の reqctl.py の回帰テスト。`python3 scripts/test_reqctl.py` で実行する（要 PyYAML）。"""
import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "sdd" / "requirement-management"
# REQCTL で別の版を指せる（直す前の版で、足したテストが落ちることを確かめるため）
spec = importlib.util.spec_from_file_location(
    "reqctl", os.environ.get("REQCTL") or SKILL / "scripts" / "reqctl.py")
reqctl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reqctl)

STORY = {"id": "US-001", "as_a": "利用者", "i_want": "記録したい", "so_that": "後で見返せる", "status": "active"}


def req(number=1, **changes):
    """検査をエラーも警告も無しで通る要求。changes で項目を差し替える。"""
    item = {
        "id": f"REQ-{number:04d}", "title": f"記録{number}",
        "statement": f"記録の操作{'甲乙丙丁戊'[number % 5] * 12}の時、システムは保存しなければならない",
        "type": "functional", "status": "active", "priority": "must", "stories": ["US-001"],
        "rationale": {"why": "記録が無いと後で見返せないため", "source": "利用者の要望",
                      "decided_at": reqctl.datetime.date.today().isoformat()},
        "verification": [{"kind": "test", "ref": "tests/test_record.py::test_save"}],
    }
    item.update(changes)
    return item


def measure(op, value, subject="record.count"):
    return {"subject": subject, "op": op, "value": value}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name, "requirements")
        self.write()

    def write(self, *reqs, where=None, **glossary):
        """要求のファイルと用語集を書く（要求を省くと1件）。glossary は用語集に入れるキー。"""
        where = where or self.dir
        where.mkdir(parents=True, exist_ok=True)
        data = {"stories": [STORY], "requirements": list(reqs) or [req()]}
        # 別の要求と値を共有すると YAML の参照（&id001）になるため、写しを書く
        self.dump(where / "requirements.yaml", data)
        if glossary:
            self.dump(where / "glossary.yaml", glossary)

    @staticmethod
    def dump(path, data):
        path.write_text(yaml.safe_dump(copy.deepcopy(data), allow_unicode=True, sort_keys=False), encoding="utf-8")

    def run_cli(self, *args, where=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = reqctl.main(["--dir", str(where or self.dir), *args])
        return code, out.getvalue(), err.getvalue()

    def findings(self, *args):
        """validate --json の結果を (終了コード, [(コード, 対象)]) で返す。"""
        code, out, _ = self.run_cli("validate", "--json", *args)
        return code, [(f["code"], f["target"]) for f in json.loads(out)["findings"]]

    def assertFinds(self, *expected):
        self.assertEqual(self.findings(), (1, list(expected)))

    def assertClean(self):
        self.assertEqual(self.findings(), (0, []))


class Unreadable(Case):
    """読めない・空のレジストリを、成功として扱わない。"""

    READERS = (["generate"], ["next-id", "req"], ["next-id", "us"], ["stats"], ["impact", "REQ-0001"],
               ["digest", "REQ-0001"], ["trace"], ["human-review"])

    def assertUnreadable(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual((code, out), (1, ""), args)
        self.assertIn("レジストリ", err, args)

    def test_no_requirements(self):
        self.write(terms=[{"name": "記録"}])
        self.run_cli("generate")
        before = (self.dir / "generated" / "index.md").read_text(encoding="utf-8")
        for name, prepare in (
                ("要求のファイルが無い", lambda p: p.unlink()),
                ("書き出しが空", lambda p: p.write_text("", encoding="utf-8")),
                ("要求が0件", lambda p: p.write_text("requirements: []\nstories: []\n", encoding="utf-8")),
                ("値が無い", lambda p: p.write_text("requirements:\n", encoding="utf-8"))):
            with self.subTest(name):
                self.write(terms=[{"name": "記録"}])
                prepare(self.dir / "requirements.yaml")
                self.assertFinds(("E-LOAD", str(self.dir)))
                self.assertEqual(self.run_cli("validate", "--strict")[0], 1)
                for args in (["generate"], ["trace"], ["human-review"]):
                    self.assertUnreadable(*args)
                self.assertEqual((self.dir / "generated" / "index.md").read_text(encoding="utf-8"), before)

    def test_first_id_is_still_issued_with_a_notice(self):
        (self.dir / "requirements.yaml").unlink()
        for kind, first in (("req", "REQ-0001"), ("us", "US-001")):
            code, out, err = self.run_cli("next-id", kind)
            self.assertEqual((code, out.strip()), (0, first))
            self.assertIn("1件も読み込めていません", err)
        self.write()
        self.assertEqual(self.run_cli("next-id", "req"), (0, "REQ-0002\n", ""))

    def test_broken_file_stops_every_reader(self):
        self.run_cli("generate")
        index = self.dir / "generated" / "index.md"
        before = index.read_text(encoding="utf-8")
        for name, text in (("構文エラー", "requirements: [\n"), ("トップレベルがリスト", "- a\n"),
                           ("ID重複", yaml.safe_dump({"requirements": [req()]})),
                           ("型エラー", yaml.safe_dump({"requirements": [req(9, stories="US-001")]}))):
            (self.dir / "other.yaml").write_text(text, encoding="utf-8")
            with self.subTest(name):
                for args in self.READERS:
                    self.assertUnreadable(*args)
                self.assertEqual(index.read_text(encoding="utf-8"), before)
                code, found = self.findings()  # validate は検査結果として報告する
                self.assertEqual(code, 1)
                self.assertTrue({c for c, _ in found} & {"E-LOAD", "E-SCHEMA"})

    def test_readable_registry_passes(self):
        self.assertClean()
        for args in (["generate"], ["next-id", "req"], ["next-id", "us"], ["stats"], ["impact", "REQ-0001"], ["human-review"]):
            self.assertEqual(self.run_cli(*args)[0], 0, args)


class ReleaseFreeze(Case):
    """止まっているリリースと比べる前に、正本の範囲を両側で確かめる。"""

    def setUp(self):
        super().setUp()
        self.base = self.dir.parent / "base"
        self.frozen = req(verification=[{"kind": "manual", "ref": "実機で保存", "method": "device"}])
        self.policy = {"canonical_files": ["requirements.yaml"]}
        for where in (self.dir, self.base):
            self.write(self.frozen, req(2), where=where, policy=self.policy)

    def freeze(self):
        return self.run_cli("release-freeze", "--base", str(self.base))

    def test_same_registry_passes(self):
        self.assertEqual(self.freeze()[0], 0)

    def test_requirement_moved_out_of_the_canonical_file(self):
        self.write(req(2), policy=self.policy)
        self.assertEqual(self.freeze()[0], 1)
        self.dump(self.dir / "old.yaml", {"requirements": [self.frozen]})
        code, _, err = self.freeze()
        self.assertEqual(code, 1)
        self.assertRegex(err, "^現在のレジストリ: E-NONCANONICAL REQ-0001")

    def test_base_side_is_checked_too(self):
        self.write(req(2), where=self.base, policy=self.policy)
        self.dump(self.base / "old.yaml", {"requirements": [self.frozen]})
        code, _, err = self.freeze()
        self.assertEqual(code, 1)
        self.assertRegex(err, "^止まっているリリースの版のレジストリ: E-NONCANONICAL REQ-0001")


class Types(Case):
    """型の違いは、例外ではなく E-SCHEMA で報告する。"""

    def test_alias_elements(self):
        self.write(terms=[{"name": "記録", "aliases": [100, "ログ"]}])
        self.assertFinds(("E-SCHEMA", "記録"))
        self.write(req(statement="ログの操作の時、システムは保存しなければならない"),
                   terms=[{"name": "記録", "aliases": [100, "ログ"]}])
        self.assertFinds(("E-SCHEMA", "記録"), ("W-TERM-ALIAS", "REQ-0001"))  # 残りの別名の検査は続ける

    def test_null_policy_falls_back_to_the_default(self):
        fuzzy = req(statement="記録の操作の時、システムは適切に保存しなければならない")
        for field in ("multi_value_keys", "ambiguous_words", "human_verifiers", "canonical_files",
                      "trace_src", "trace_tests", "trace_exclude"):
            with self.subTest(field):
                self.write(fuzzy, policy={field: None})
                self.assertFinds(("E-SCHEMA", "policy"), ("W-AMBIGUOUS", "REQ-0001"))

    def test_missing_policy_key_is_not_an_error(self):
        self.write(policy={"stale_days": 365})
        self.assertClean()

    def test_why(self):
        for why in (12345678901, ["記録が無いと後で見返せないため"], {"a": 1}, True, 0):
            with self.subTest(why=why):
                self.write(req(rationale={**req()["rationale"], "why": why}))
                self.assertFinds(("E-RATIONALE", "REQ-0001"), ("E-SCHEMA", "REQ-0001"))
        self.write(req(rationale={**req()["rationale"], "why": None}))
        self.assertFinds(("E-RATIONALE", "REQ-0001"))


class Conflicts(Case):
    NUM, FACT = "E-CONFLICT-NUM", "E-CONFLICT-FACT"

    def accept(self, *numbers, **changes):
        """numbers の要求と許容済みの衝突を宣言した項目。"""
        rationale = {**req()["rationale"], "tradeoff": "試験のため許容する"}
        return {"conflicts_with": [f"REQ-{n:04d}" for n in numbers], "rationale": rationale, **changes}

    def test_measures_in_one_requirement(self):
        for pair, bad in (((">=", 10, "<=", 5), True), (("==", 1, "==", 2), True), ((">", 5, "<=", 5), True),
                          (("==", 5, "!=", 5), True), ((">=", 5, "<=", 10), False), ((">=", 5, "<=", 5), False),
                          (("==", 5, "!=", 6), False), (("==", 5, "==", 5.0), False)):
            with self.subTest(pair):
                self.write(req(measures=[measure(*pair[:2]), measure(*pair[2:])]))
                self.assertFinds((self.NUM, "REQ-0001")) if bad else self.assertClean()

    def test_different_subjects_do_not_conflict(self):
        self.write(req(measures=[measure(">=", 10), measure("<=", 5, "record.size")]))
        self.assertClean()

    def test_facts_in_one_requirement(self):
        one, two = {"key": "storage", "value": "local"}, {"key": "storage", "value": "remote"}
        self.write(req(asserts=[one, two]))
        self.assertFinds((self.FACT, "REQ-0001"))
        self.write(req(asserts=[one], forbids=[one]))
        self.assertFinds((self.FACT, "REQ-0001"))
        self.write(req(asserts=[one, one], forbids=[two]))
        self.assertClean()
        self.write(req(asserts=[one, two]), policy={"multi_value_keys": ["storage"]})
        self.assertClean()

    def test_declaring_a_conflict_with_itself_hides_nothing(self):
        one = {"key": "storage", "value": "local"}
        for content in ({"measures": [measure(">=", 10), measure("<=", 5)]},
                        {"measures": [measure("==", 5), measure("!=", 5)]},
                        {"asserts": [one], "forbids": [one]}):
            with self.subTest(content):
                self.write(req(**self.accept(1, **content)))
                self.assertEqual(self.findings()[0], 1)

    def test_not_equal_is_checked_for_each_value(self):
        eq0, eq1, ne0 = ({"measures": [measure(op, v)]} for op, v in (("==", 0), ("==", 1), ("!=", 0)))
        self.write(req(1, **eq0), req(2, **eq1), req(3, **ne0))
        self.assertFinds((self.NUM, "REQ-0001 x REQ-0002"), (self.NUM, "REQ-0003"))
        self.write(req(1, **self.accept(2, **eq0)), req(2, **self.accept(1, **eq1)), req(3, **ne0))
        self.assertFinds((self.NUM, "REQ-0003"))
        self.write(req(1, **self.accept(2, 3, **eq0)), req(2, **self.accept(1, **eq1)), req(3, **self.accept(1, **ne0)))
        self.assertClean()

    def test_not_equal_against_a_range_fixed_to_one_point(self):
        low, high, ne = ({"measures": [measure(op, 5)]} for op in (">=", "<=", "!="))
        self.write(req(1, **low), req(2, **high), req(3, **ne))
        self.assertFinds((self.NUM, "REQ-0003"))
        self.write(req(1, **low), req(3, **ne))
        self.assertClean()
        self.write(req(1, **low), req(2, **high), req(3, measures=ne["measures"] * 2))
        self.assertFinds((self.NUM, "REQ-0003"))  # 同じ != を2回書いても、報告は1件
        # 値を確定させている要求の一部とだけ衝突を宣言しても、報告は消えない
        self.write(req(1, **self.accept(3, **low)), req(2, **high), req(3, **self.accept(1, **ne)))
        self.assertFinds((self.NUM, "REQ-0003"))
        self.write(req(1, **self.accept(3, **low)), req(2, **self.accept(3, **high)), req(3, **self.accept(1, 2, **ne)))
        self.assertClean()

    def test_own_contradiction_is_not_hidden_by_a_declaration(self):
        self.write(req(1, **self.accept(2, measures=[measure("==", 5), measure("!=", 5)])),
                   req(2, **self.accept(1, measures=[measure("==", 5)])))
        self.assertFinds((self.NUM, "REQ-0001"))

    def test_values_of_different_types(self):
        def pair(kind, a, b):
            self.write(req(1, asserts=[{"key": "k", "value": a}]), req(2, **{kind: [{"key": "k", "value": b}]}))
            return self.findings()

        conflict = (1, [(self.FACT, "REQ-0001 x REQ-0002")])
        different = (([1], "[1]"), ({"a": 1}, "{'a': 1}"), ([], "[]"), ([1], ["1"]), ([True], [1]), (True, 1), (1, "1"),
                     (None, "None"), ([[1], 2], [[1, 2]]), ({"a": [1]}, {"a": "[1]"}), ({"a": 1}, [["a", 1]]),
                     (reqctl.datetime.date(2026, 1, 2), "datetime.date(2026, 1, 2)"))
        same = (([1, "a"], [1, "a"]), ({"a": 1, "b": [2]}, {"b": [2], "a": 1}), (1, 1.0), ("a", "a"), ([], []),
                (reqctl.datetime.date(2026, 1, 2), reqctl.datetime.date(2026, 1, 2)))
        for a, b in different:
            with self.subTest(a=a, b=b):
                self.assertEqual(pair("asserts", a, b), conflict)
                self.assertEqual(pair("forbids", a, b), (0, []))
        for a, b in same:
            with self.subTest(a=a, b=b):
                self.assertEqual(pair("asserts", a, b), (0, []))
                self.assertEqual(pair("forbids", a, b), conflict)


class CheckTests(Case):
    def test_only_files_count_as_tests(self):
        root = self.dir.parent
        (root / "tests").mkdir()
        (root / "tests" / "test_a.py").touch()
        for kind in ("test", "acceptance"):
            for ref, ok in (("tests/test_a.py::test_x", True), ("tests/test_a.py", True), ("tests", False),
                            ("tests/::test_x", False), (".", False), ("::test_x", False), ("tests/no.py", False)):
                with self.subTest(kind=kind, ref=ref):
                    self.write(req(verification=[{"kind": kind, "ref": ref, "observable": "保存される"}]))
                    self.assertEqual(self.findings("--check-tests", "--repo-root", str(root)),
                                     (0, []) if ok else (1, [("E-TESTMISS", "REQ-0001")]))


class Tables(Case):
    @staticmethod
    def split(line):
        """表の1行をセルに分ける。表示ソフトで違う2つの規則（直前が `\\` なら区切りにしない／`\\` と次の1文字を組で読む）の結果を返す。"""
        return ([c.strip() for c in re.split(r"(?<!\\)\|", line)[1:-1]],
                [c.strip() for c in re.findall(r"((?:\\.|[^|\\])*)\|", line)[1:]])

    def test_escape(self):
        for value, cell in (("a|b", r"a\|b"), (r"a\|b", r"a\\\|b"), ("a\nb", "a<br>b"), ("a\r\nb\rc", "a<br>b<br>c"),
                            ("a\n\nb\n", "a<br><br>b"), ("|", r"\|"), (None, ""), ("", ""), (3, "3"), ("a\\", "a\\"),
                            # 改行の直前の `\\` が <br> を打ち消さない
                            ("a\\\nb", "a\\ <br>b"), ("a\\\r\nb", "a\\ <br>b"),
                            # コードの中は `\\` がそのまま表示されるので倍にせず、縦線の直前にあるときは文字参照で書く
                            (r"`a|b`", r"`a\|b`"), (r"`a\|b`", "<code>a&#92;&#124;b</code>"), ("`a\nb`", "`a b`"),
                            (r"`` `<a>\| ``", "<code>&#96;&#60;a&#62;&#92;&#124;</code>"),
                            (r"x\|`a\|b`|", r"x\\\|<code>a&#92;&#124;b</code>\|"), (r"``a`|b``|", r"``a`\|b``\|"),
                            (r"`閉じない|", r"`閉じない\|"), (r"\`a\|b`", r"\`a\\\|b`")):
            with self.subTest(value):
                row = reqctl._row(value, "次")
                self.assertEqual(row, f"| {cell} | 次 |")
                self.assertEqual([len(cells) for cells in self.split(row)], [2, 2])

    def test_every_table_keeps_its_columns(self):
        nasty = "甲|乙\n丙\\|丁\\\n`甲\\|乙`\n"
        story = {**STORY, "as_a": nasty, "i_want": nasty, "so_that": nasty}
        rationale = {**req()["rationale"], "why": nasty * 3, "retired_why": nasty}
        statement = f"{nasty}の時、システムは保存しなければならない"
        checks = [{"kind": "manual", "ref": nasty, "method": "device"}, {"kind": "review", "ref": nasty}]
        self.dump(self.dir / "requirements.yaml", {"stories": [story, {**STORY, "id": "US-002"}], "requirements": [
            req(1, statement=statement, rationale=rationale, verification=checks),
            req(2, statement=statement, rationale=rationale, status="deprecated"),
            req(3, statement=statement, stories=[])]})
        self.assertEqual(self.run_cli("generate")[0], 0)
        tables = 0
        for name in ("index.md", "traceability.md", "human_review.md"):
            lines = (self.dir / "generated" / name).read_text(encoding="utf-8").splitlines()
            columns = None
            for line in lines:
                if not line.startswith("|"):
                    self.assertNotRegex(line, "^(乙|丙|丁|の時)", name)  # 値の途中で行が変わっていない
                    columns = None
                    continue
                if columns is None:
                    columns, tables = line.count("|") - 1, tables + 1  # 見出しの行
                self.assertEqual([len(cells) for cells in self.split(line)], [columns] * 2, line)
        self.assertEqual(tables, 5)

    def test_ordinary_values_are_unchanged(self):
        self.run_cli("generate")
        index = (self.dir / "generated" / "index.md").read_text(encoding="utf-8")
        self.assertIn("| US-001 | 利用者 | 記録したい | 後で見返せる | 有効 | REQ-0001 |\n", index)
        self.assertIn(f"| REQ-0001 | functional | must | 有効 | {req()['statement']} | 記録が無いと後で見返せないため | "
                      "US-001 | test:tests/test_record.py::test_save |\n", index)


class Version(unittest.TestCase):
    def test_script_and_skill_have_the_same_version(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(f'version: "{reqctl.REQCTL_VERSION}"', skill)


if __name__ == "__main__":
    unittest.main()
