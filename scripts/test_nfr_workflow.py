#!/usr/bin/env python3
"""ipa-nfr-workflow の nfr_workflow.py の回帰テスト。`python3 scripts/test_nfr_workflow.py` で実行する（要 openpyxl・python-docx）。

cue コマンドが無くても動くよう、データファイルの読み書きだけ JSON に差し替える（CUE の型検査は確かめない）。
"""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import docx
import openpyxl

ROOT = Path(__file__).resolve().parent.parent
# NFR_WORKFLOW で別の版を指せる（直す前の版で、足したテストが落ちることを確かめるため）
spec = importlib.util.spec_from_file_location(
    "nfr", os.environ.get("NFR_WORKFLOW") or ROOT / "operations" / "ipa-nfr-workflow" / "scripts" / "nfr_workflow.py")
nfr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nfr)

RATE, RTO = "A.2.1.1", "A.1.3.2"  # 稼働率、RTO
JUDGE, COMMENT = 11, 12  # 顧客が書く列


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.clock, self.tick = 0, 1
        for name, value in {
            "_cue_export": lambda path: json.loads(Path(path).read_text(encoding="utf-8")),
            "_to_cue_text": lambda doc: json.dumps(doc, ensure_ascii=False), "now": self.now,
        }.items():
            patch = mock.patch.object(nfr, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.data = self.project("a", "受発注システム")

    def now(self):
        """読むたびに1秒進む時計。"""
        self.clock += self.tick
        return f"2026-12-31 {self.clock // 3600:02}:{self.clock // 60 % 60:02}:{self.clock % 60:02}"

    def run_cli(self, *args):
        """(終了コード, 画面に出た文) を返す。"""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), mock.patch("sys.argv", ["nfr", *map(str, args)]):
            try:
                nfr.main()
                code = 0
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue()

    def ok(self, *args):
        code, out = self.run_cli(*args)
        self.assertEqual(code, 0, out)
        return out

    def project(self, folder, name, rate="99.9%"):
        data = self.dir / folder / "nfr.cue"
        self.ok("init", "--data", data, "--project", name, "--model-system", 2)
        self.register(data, rate)
        return data

    def register(self, data, rate, note=""):
        source = self.dir / "input.json"
        source.write_text(json.dumps([{"item_id": RATE, "level": "L3", "value": rate, "note": note},
                                      {"item_id": RTO, "level": "L2", "value": "6時間以内"}]), encoding="utf-8")
        self.ok("register", "--data", data, "--input", source)

    def excel(self, data=None, edit=None, **answers):
        """出力したExcelに、顧客の判定とコメントを書く。answers は rate=("承認", "コメント") の形。"""
        path = self.dir / f"review{self.clock}.xlsx"
        self.ok("export-excel", "--data", data or self.data, "--output", path)
        return self.fill(path, edit, **answers)

    def fill(self, path, edit=None, **answers):
        book = openpyxl.load_workbook(path)
        sheet = book[nfr.SHEET_GRADE]
        for row in range(5, sheet.max_row + 1):
            answer = answers.get({RATE: "rate", RTO: "rto"}.get(sheet.cell(row, 4).value, ""))
            if answer:
                sheet.cell(row, JUDGE).value, sheet.cell(row, COMMENT).value = answer
        if edit:
            edit(sheet)
        out = path.with_name(f"filled{self.clock}-{len(list(self.dir.iterdir()))}.xlsx")
        book.save(out)
        return out

    def load(self, data=None):
        return json.loads((data or self.data).read_text(encoding="utf-8"))

    def judgement(self, item=RATE):
        return self.load()["selections"][item]["customer_judgement"]


class ImportFeedback(Case):
    def take(self, path, *options):
        return self.run_cli("import-feedback", "--data", self.data, "--input", path, *options)

    def test_own_sheet_is_taken(self):
        code, out = self.take(self.excel(rate=("承認", None), rto=("要修正", "2時間にしたい")))
        self.assertEqual((code, self.judgement(), self.judgement(RTO)), (0, "承認", "要修正"), out)
        self.assertEqual([f["feedback"] for f in self.load()["feedback"]], ["2時間にしたい"])
        self.assertNotIn("警告", out)

    def test_sheet_of_another_project_stops(self):
        """値が同じ項目に、別の顧客の「承認」とコメントが入っていた（claude_skils の107番）。"""
        for name in ("在庫管理システム", "受発注システム"):  # 名前が同じでも、作った日時が違えば別の案件
            other = self.project(f"b-{name}", name)
            before = self.data.read_bytes()
            path = self.excel(other, rate=("承認", "別の顧客のコメント"))
            code, out = self.take(path)
            self.assertEqual((code, self.data.read_bytes()), (1, before), out)
            self.assertIn(name, out)
        code, out = self.take(path, "--allow-other-project")
        self.assertEqual((code, self.judgement()), (0, "承認"))
        self.assertIn("警告", out)

    def test_copied_data_with_another_name_is_another_project(self):
        path = self.excel(rate=("承認", None))
        doc = self.load()
        doc["project"]["system_name"] = "在庫管理システム"
        self.data.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.take(path)[0], 1)

    def test_sheet_without_stamp_uses_the_title(self):
        """目印を付ける前の版で出力したExcel。"""
        def old(sheet):
            sheet.cell(3, 1).value = None
            sheet.delete_cols(13)
        code, out = self.take(self.excel(edit=old, rate=("承認", None)))
        self.assertEqual((code, self.judgement()), (0, "承認"), out)
        self.assertIn("出力日時を確かめられません", out)
        self.assertEqual(self.take(self.excel(self.project("b", "在庫管理システム"), edit=old, rate=("承認", None)))[0], 1)

        def unreadable(sheet):
            old(sheet)
            sheet.cell(1, 1).value = "確認シート"
        self.assertEqual(self.take(self.excel(edit=unreadable, rate=("承認", None)))[0], 1)

    def test_older_sheet_does_not_undo_the_judgement(self):
        """後から付いた「要修正」が、古いExcelの取り込み直しで「承認」に戻っていた。"""
        def old(sheet):
            sheet.cell(3, 1).value = None
        first, unstamped = self.excel(rate=("承認", None)), self.excel(edit=old, rate=("承認", None))
        self.assertEqual(self.take(first)[0], 0)
        self.assertEqual(self.take(self.excel(rate=("要修正", "99.95%にしたい")))[0], 0)
        for path in (first, unstamped):
            code, out = self.take(path)
            self.assertEqual((code, self.judgement()), (0, "要修正"), out)
            self.assertIn("判定を反映しなかった項目: 1項目", out)
        self.assertEqual(self.take(self.excel(rate=("承認", None)))[0], 0)
        self.assertEqual(self.judgement(), "承認")

    def test_sheet_without_a_date_counts_as_the_oldest(self):
        def old(sheet):
            sheet.cell(3, 1).value = None
        unstamped, stamped = self.excel(edit=old, rate=("承認", None)), self.excel(rate=("要修正", None))
        self.take(unstamped)
        self.assertEqual(self.judgement(), "承認")
        for path in (stamped, unstamped):
            self.take(path)
            self.assertEqual(self.judgement(), "要修正")

    def test_one_sheet_returned_in_parts(self):
        """顧客が1つのExcelを分けて返す。先に返した分に初めから入っていた「承認」で、後の「要修正」を止めない。"""
        self.take(self.excel(rate=("承認", None), rto=("承認", None)))
        sheet = self.dir / "second.xlsx"
        self.ok("export-excel", "--data", self.data, "--output", sheet)
        self.take(self.fill(sheet, rto=("要修正", "2時間")))
        self.take(self.fill(sheet, rate=("要修正", "99.95%")))
        self.assertEqual((self.judgement(), self.judgement(RTO)), ("要修正", "要修正"))
        self.assertIn("反映しなかった", self.take(self.fill(sheet, rate=("承認", None)))[1])
        self.assertEqual(self.judgement(), "要修正")

    def test_answers_in_one_sheet_that_differ_are_reported(self):
        self.take(self.excel(rate=("要協議", None)))
        sheet = self.dir / "both.xlsx"
        self.ok("export-excel", "--data", self.data, "--output", sheet)
        self.assertNotIn("どちらが正しいか", self.take(self.fill(sheet, rate=("承認", None)))[1])
        self.assertIn("どちらが正しいか", self.take(self.fill(sheet, rate=("要修正", None)))[1])

    def test_row_left_as_printed_is_not_an_answer(self):
        """後から出したExcelで別の項目だけが書かれて返っても、触っていない「承認」で、先に出した分の訂正を止めない。"""
        self.take(self.excel(rate=("承認", None)))
        first, second = self.excel(rate=("要修正", "99.95%")), self.excel(rto=("承認", None))
        self.assertNotIn("警告", self.take(second)[1])
        self.assertEqual(self.take(first)[0], 0)
        self.assertEqual(self.judgement(), "要修正")
        code, out = self.take(second)  # 取り込み直しても、触っていない「承認」には戻さない
        self.assertEqual((code, self.judgement(), self.judgement(RTO)), (0, "要修正", "承認"))
        self.assertIn("出力した時のまま", out)

    def test_comment_on_a_row_still_to_be_fixed_is_an_answer(self):
        """「要修正」のままコメントを書いた行は回答。同じExcelの別の人の「承認」や、先に出した分の「承認」で、黙って通さない。"""
        self.take(self.excel(rate=("要修正", "99.95%")))
        sheet = self.dir / "both.xlsx"
        early = self.excel(rate=("承認", None))
        self.ok("export-excel", "--data", self.data, "--output", sheet)
        self.take(self.fill(sheet, rate=("要修正", "やはり必要")))
        for path in (self.fill(sheet, rate=("承認", None)), early):
            self.assertIn("反映しなかった", self.take(path)[1])
            self.assertEqual(self.judgement(), "要修正")

    def test_comment_on_an_approved_row_does_not_block_the_correction(self):
        self.take(self.excel(rate=("承認", None)))
        first, second = self.excel(rate=("要修正", "99.95%")), self.excel(rate=("承認", "助かります"))
        self.take(second)
        self.take(first)
        self.assertEqual(self.judgement(), "要修正")
        self.assertEqual(len(self.load()["feedback"]), 2)

    def test_hidden_column_out_of_line_is_not_used(self):
        """見える列だけを並べ替えると、隠し列は別の行のものになる。"""
        def shift(sheet):
            row = next(r for r in range(5, sheet.max_row + 1) if sheet.cell(r, 4).value == RATE)
            sheet.cell(row, 13).value = f"{RTO} 要修正"
        self.take(self.excel(rate=("承認", None)))
        self.take(self.excel(edit=shift, rate=("要修正", None)))
        self.assertEqual(self.judgement(), "要修正")

    def test_item_removed_after_the_export_is_reported(self):
        self.take(self.excel(rate=("承認", None)))
        path = self.excel()
        doc = self.load()
        del doc["selections"][RATE]
        self.data.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        self.assertIn("未登録のため", self.take(path)[1])

    def test_printed_judgement_is_hidden_and_sorted_with_the_row(self):
        path = self.dir / "printed.xlsx"
        self.ok("export-excel", "--data", self.data, "--output", path)
        sheet = openpyxl.load_workbook(path)[nfr.SHEET_GRADE]
        self.assertEqual(sheet.cell(4, 13).value, nfr.SHEET_PRINTED)
        self.assertTrue(sheet.column_dimensions["M"].hidden)
        self.assertEqual(sheet.auto_filter.ref, f"A4:M{sheet.max_row}")

    def test_comment_keeps_the_judgement_written_with_it(self):
        """いまの判定に反映しない時も、指摘には顧客が書いた判定を残す。"""
        old = self.excel(rate=("要修正", "99.95%にしたい"), rto=("要協議", "相談したい"))
        self.take(self.excel(rate=("承認", None)))
        self.register(self.data, "99.9%")
        source = self.dir / "input.json"
        source.write_text(json.dumps([{"item_id": RTO, "level": "L2", "value": "2時間以内"}]), encoding="utf-8")
        self.ok("register", "--data", self.data, "--input", source)
        self.take(old)
        self.assertEqual((self.judgement(), self.judgement(RTO)), ("承認", "未確認"))
        self.assertEqual({f["item_id"]: f["judgement"] for f in self.load()["feedback"]}, {RATE: "要修正", RTO: "要協議"})

    def test_approval_of_a_sheet_made_in_the_same_second(self):
        """値を変えてすぐ（同じ秒に）出力したExcelの「承認」は、いまの値への回答。"""
        self.take(self.excel(rate=("要修正", None)))
        self.tick = 0
        self.register(self.data, "99.99%")
        self.assertNotIn("どちらが正しいか", self.take(self.excel(rate=("承認", None)))[1])
        self.assertEqual(self.judgement(), "承認")

    def test_sheets_made_before_the_first_answer_came_back(self):
        """2つのExcelを先に出しておき、順に返ってくる。比べるのは取り込んだ時刻でなく、出力した時刻。"""
        first = self.excel(rate=("承認", None))
        second = self.excel(rate=("要修正", None))
        third = self.excel(rate=("承認", None))
        self.take(first)
        self.take(second)
        self.assertEqual(self.judgement(), "要修正")
        self.take(third)
        self.assertEqual(self.judgement(), "承認")

    def test_same_judgement_keeps_the_newest_time(self):
        """同じ判定をもう一度受け取ったら、新しいほうの出力日時を覚える。古いほうを受け取っても戻さない。"""
        first = self.excel(rate=("要修正", None))
        middle = self.excel(rate=("要協議", None))
        last = self.excel(rate=("要修正", None))
        for sheet in (first, last, first):
            self.take(sheet)
        self.assertIn("反映しなかった", self.take(middle)[1])
        self.assertEqual(self.judgement(), "要修正")

    def test_value_changed_after_two_sheets(self):
        first = self.excel(rate=("承認", None))
        second = self.excel(rate=("承認", None))
        self.take(first)
        self.register(self.data, "99.99%")
        self.register(self.data, "99.9%")
        self.assertIn("反映しなかった", self.take(second)[1])
        self.assertEqual(self.judgement(), "未確認")

    def test_judgement_without_dates_can_be_saved(self):
        doc = self.load()
        doc["selections"][RATE]["customer_judgement"] = "承認"
        for key in ("updated_at", "judged_at"):
            doc["selections"][RATE].pop(key, None)
        self.data.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        self.ok("register", "--data", self.data, "--input", self.dir / "input.json")  # 中身は同じ
        self.assertEqual(self.judgement(), "承認")
        self.take(self.excel(rate=("要修正", None)))
        self.assertEqual(self.judgement(), "要修正")

    def test_unrelated_changes_do_not_block_the_latest_sheet(self):
        first = self.excel(rate=("承認", None))
        self.take(first)
        latest = self.excel(rate=("要修正", "99.95%"))
        self.take(first)  # 取り込み直し
        self.register(self.data, "99.9%", "備考だけ変えた")
        self.take(latest)
        self.assertEqual(self.judgement(), "要修正")

    def test_changing_the_value_and_back_does_not_revive_the_approval(self):
        first = self.excel(rate=("承認", None))
        self.take(first)
        self.register(self.data, "99.99%")
        self.register(self.data, "99.9%")
        self.assertIn("反映しなかった", self.take(first)[1])
        self.assertEqual(self.judgement(), "未確認")
        self.take(self.excel(rate=("承認", None)))
        self.assertEqual(self.judgement(), "承認")

    def test_value_changed_before_any_judgement_is_not_blocked(self):
        first = self.excel(rate=("承認", None))
        self.register(self.data, "99.99%")
        self.register(self.data, "99.9%")
        self.take(first)
        self.assertEqual(self.judgement(), "承認")

    def test_data_of_the_previous_version(self):
        """judged_at の無いデータでは、更新日時で代える。それも無ければ止めない。"""
        old = self.excel(rate=("要修正", None))
        for updated_at, expected in (("2026-12-31 23:00:00", "承認"), (None, "要修正")):
            doc = self.load()
            doc["selections"][RATE].update(customer_judgement="承認", updated_at=updated_at)
            doc["selections"][RATE].pop("judged_at", None)
            self.data.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            self.take(old)
            self.assertEqual(self.judgement(), expected)

    def test_same_judgement_again_is_quiet(self):
        path = self.excel(rate=("承認", None))
        self.take(path)
        self.assertNotIn("警告", self.take(path)[1])

    def test_unknown_rows_are_reported(self):
        """項目IDを書き換えた行と、足した行の判定とコメントが、何も出ずに消えていた。"""
        def edit(sheet):
            row = next(r for r in range(5, sheet.max_row + 1) if sheet.cell(r, 4).value == RATE)
            sheet.cell(row, 4).value = "A.2.1.9"
            sheet.cell(row, COMMENT).value = "書き換えた行"
            last = sheet.max_row
            sheet.cell(last + 1, COMMENT).value = "足した行"
            sheet.cell(last + 2, JUDGE).value = "要協議"
            sheet.cell(last + 3, 4).value = "メモだけの行"
            extra = sheet.parent[nfr.SHEET_EXTRA]
            extra.cell(4, 4).value = "背景だけの行"
        code, out = self.take(self.excel(edit=edit, rto=("承認", None)))
        self.assertEqual((code, self.judgement(RTO)), (0, "承認"), out)
        for text in ("A.2.1.9", "書き換えた行", "足した行", "要協議", "背景だけの行", "取り込まなかった行: 4行"):
            self.assertIn(text, out)
        self.assertNotIn("メモだけの行", out)


class ExportWord(Case):
    def setUp(self):
        super().setUp()
        self.design, self.word = self.dir / "design.md", self.dir / "design.docx"

    def generate(self, data=None):
        self.ok("generate-design", "--data", data or self.data, "--output", self.design)

    def export(self):
        self.word.unlink(missing_ok=True)
        code, out = self.run_cli("export-word", "--data", self.data, "--design", self.design, "--output", self.word)
        self.assertEqual(self.word.exists(), code == 0)
        return code, out

    def test_current_design_becomes_word(self):
        self.generate()
        self.assertEqual(self.export()[0], 0)
        text = "\n".join(p.text for p in docx.Document(self.word).paragraphs)
        self.assertNotIn("nfr-source", text)

    def test_stale_or_foreign_design_stops(self):
        """本文は 99.9%、付録は 99.99% のように食い違うWordが、警告なしで作られていた。"""
        self.generate()
        self.register(self.data, "99.99%")
        self.assertIn("generate-design で作り直して", self.export()[1])
        self.generate()
        self.assertEqual(self.export()[0], 0)
        self.register(self.data, "99.99%", "推奨値（要確認）")  # 本文に ※要確認 が付く
        self.assertEqual(self.export()[0], 1)
        self.register(self.data, "99.99%")
        self.generate(self.project("b", "受発注システム", "99.99%"))  # 値も名前も同じ別の案件
        self.assertEqual(self.export()[0], 1)

    def test_every_value_in_the_body_counts(self):
        def change(doc, key, value):
            if key == "level":
                doc["selections"][RATE]["level"] = value
            elif key == "status":
                doc["feedback"][0]["status"] = value
            else:
                doc["project"][key] = value
        doc = self.load()
        doc["feedback"] = [{"id": 1, "kind": "out_of_grade", "feedback": "月次報告がほしい", "status": "open"}]
        original = json.dumps(doc, ensure_ascii=False)
        self.data.write_text(original, encoding="utf-8")
        self.generate()
        self.assertEqual(self.export()[0], 0)
        for key, value in (("level", "L4"), ("status", "accepted"), ("model_system", 3), ("system_name", "別の名前")):
            doc = json.loads(original)
            change(doc, key, value)
            self.data.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(self.export()[0], 1, key)

    def test_design_without_stamp_stops(self):
        self.generate()
        lines = self.design.read_text(encoding="utf-8").rstrip().split("\n")
        for text in ("", "\n".join(lines[:-1]), "\n".join([*lines, "後から足した文"])):
            self.design.write_text(text, encoding="utf-8")
            self.assertIn("確かめられない", self.export()[1])

    def test_only_what_the_body_shows_counts(self):
        def extra(sheet):
            sheet.parent[nfr.SHEET_EXTRA].cell(4, 3).value = "月次報告がほしい"
        self.ok("import-feedback", "--data", self.data, "--input", self.excel(edit=extra, rate=("要修正", "直してほしい")))
        self.generate()
        kinds = {f["kind"]: f["id"] for f in self.load()["feedback"]}
        self.ok("update-feedback", "--data", self.data, "--id", kinds["item"], "--status", "reflected")
        self.ok("import-feedback", "--data", self.data, "--input", self.excel(rate=("承認", None)))
        self.assertEqual(self.export()[0], 0)
        self.ok("update-feedback", "--data", self.data, "--id", kinds["out_of_grade"], "--response", "対応する")
        self.assertEqual(self.export()[0], 1)

    def test_handwritten_data_without_dates_keeps_its_identity(self):
        doc = self.load()
        for key in ("created_at", "updated_at"):
            del doc["project"][key]
        self.data.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        path = self.excel(rate=("承認", None))
        self.generate()
        self.assertEqual(self.export()[0], 0)
        self.ok("import-feedback", "--data", self.data, "--input", path)


if __name__ == "__main__":
    unittest.main()
