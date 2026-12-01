import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "write-explainer", "scripts")
sys.path.insert(0, SCRIPTS)

import check_quotes as cq  # noqa: E402

CLI = os.path.join(SCRIPTS, "check_quotes.py")

DOC = """# 점과 벡터

점은 **위치**이고, 벡터는 `변위`다.
원점을 옮기면 점의 좌표는 바뀌지만
변위 성분은 그대로다.
"""


class ExtractTest(unittest.TestCase):
    def test_extracts_corner_bracket_quotes(self):
        self.assertEqual(cq.extract_quotes("위치: 「점은 위치이고」 기대: …「변위다」"),
                         ["점은 위치이고", "변위다"])

    def test_ignores_empty_quotes(self):
        self.assertEqual(cq.extract_quotes("「」 「 」"), [])


class FindTest(unittest.TestCase):
    def test_exact_quote_found_ignoring_markdown_and_line_breaks(self):
        self.assertTrue(cq.found("점은 위치이고, 벡터는 변위다.", DOC))
        self.assertTrue(cq.found("좌표는 바뀌지만 변위 성분은 그대로다", DOC))

    def test_missing_quote_not_found(self):
        self.assertFalse(cq.found("벡터는 화살표다", DOC))

    def test_ellipsis_parts_must_appear_in_order(self):
        self.assertTrue(cq.found("점은 위치이고 … 성분은 그대로다", DOC))
        self.assertTrue(cq.found("점은 위치이고...성분은 그대로다", DOC))
        self.assertFalse(cq.found("성분은 그대로다 … 점은 위치이고", DOC))


class CliTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.doc = os.path.join(self.d, "page.md")
        self.report = os.path.join(self.d, "report.md")
        with open(self.doc, "w", encoding="utf-8") as f:
            f.write(DOC)

    def run_cli(self, report_text):
        with open(self.report, "w", encoding="utf-8") as f:
            f.write(report_text)
        return subprocess.run([sys.executable, CLI, "--report", self.report, "--docs", self.doc],
                              capture_output=True, text=True, encoding="utf-8")

    def test_exit_0_when_all_quotes_found(self):
        p = self.run_cli("- 위치: 「원점을 옮기면 점의 좌표는 바뀌지만」")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_exit_1_and_lists_missing_quote(self):
        p = self.run_cli("- 근거: 「벡터는 화살표다」\n- 위치: 「변위 성분은 그대로다」")
        self.assertEqual(p.returncode, 1)
        self.assertIn("벡터는 화살표다", p.stdout)
        self.assertNotIn("변위 성분은 그대로다", p.stdout)

    def test_exit_2_when_doc_missing(self):
        with open(self.report, "w", encoding="utf-8") as f:
            f.write("「점」")
        p = subprocess.run([sys.executable, CLI, "--report", self.report, "--docs",
                            os.path.join(self.d, "없음.md")], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
