import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skills", "write-docs-manual")
BUILD = os.path.join(SKILL, "scripts", "build_docx.py")
SKELETON = os.path.join(SKILL, "templates", "mockup-skeleton.html")


def build(html, out, *args):
    return subprocess.run([sys.executable, BUILD, html, out, *args],
                          capture_output=True, text=True, encoding="utf-8")


class BuildSkeletonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = os.path.join(cls.tmp.name, "skeleton.docx")
        cls.res = build(SKELETON, cls.out, "--title", "장치 A 사용 매뉴얼", "--version", "2.0.0",
                        "--date", "2030-01-02", "--author", "작성 팀")
        if cls.res.returncode == 0:
            with zipfile.ZipFile(cls.out) as z:
                cls.names = z.namelist()
                cls.doc = z.read("word/document.xml").decode("utf-8")
                cls.numbering = z.read("word/numbering.xml").decode("utf-8")
                cls.styles = z.read("word/styles.xml").decode("utf-8")
                cls.footer = z.read("word/footer1.xml").decode("utf-8")
                cls.core = z.read("docProps/core.xml").decode("utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.assertEqual(self.res.returncode, 0, self.res.stderr)

    def test_docx_exists(self):
        self.assertTrue(os.path.isfile(self.out))
        self.assertIn("word/document.xml", self.names)

    def test_caution_box_shading(self):
        self.assertIn('w:fill="FFF2CC"', self.doc)
        self.assertIn('w:color="E6A700"', self.doc)
        self.assertIn('<w:color w:val="80340D"/>', self.doc)

    def test_note_box_shading(self):
        self.assertIn('w:fill="F2F2F2"', self.doc)
        self.assertIn('w:color="7F7F7F"', self.doc)

    def test_step_numbering(self):
        self.assertIn('<w:lvlText w:val="%1)"/>', self.numbering)
        self.assertIn('<w:numFmt w:val="decimalEnclosedCircle"/>', self.numbering)
        self.assertIn("<w:numPr>", self.doc)

    def test_author_note_absent(self):
        self.assertNotIn("작성 메모", self.doc)
        self.assertNotIn("목업 안내", self.doc)
        self.assertNotIn("그림 1-1", self.doc)  # 그림 캡션도 넣지 않는다

    def test_body_text_present(self):
        self.assertIn("1. 장치 A 켜기", self.doc)
        self.assertIn("장치 A 앞면의", self.doc)

    def test_image_embedded_and_capped(self):
        self.assertTrue(any(n.startswith("word/media/") for n in self.names))
        heights = [int(h) for h in re.findall(r'<wp:extent cx="\d+" cy="(\d+)"/>', self.doc)]
        self.assertTrue(heights)
        self.assertLessEqual(max(heights), 3492000)

    def test_page_format(self):
        self.assertIn('<w:pgSz w:w="11906" w:h="16838"', self.doc)
        self.assertIn('w:top="907" w:right="1020" w:bottom="907" w:left="1020"', self.doc)
        self.assertIn('w:eastAsia="맑은 고딕"', self.styles)
        self.assertIn('<w:sz w:val="21"/>', self.styles)
        self.assertIn(" PAGE ", self.footer)

    def test_cover_and_toc(self):
        self.assertIn("장치 A 사용 매뉴얼", self.doc)
        self.assertIn("버전 2.0.0", self.doc)
        self.assertIn("2030-01-02", self.doc)
        self.assertNotIn("{{", self.doc)
        self.assertIn('TOC \\o "1-2"', self.doc)
        self.assertIn("<dc:title>장치 A 사용 매뉴얼</dc:title>", self.core)
        self.assertIn("<dc:creator>작성 팀</dc:creator>", self.core)

    def test_chapter_starts_on_new_page(self):
        i = self.doc.index("1. 장치 A 켜기")
        self.assertIn('<w:br w:type="page"/>', self.doc[max(0, i - 600):i])


class BuildFromUserTemplateTest(unittest.TestCase):
    def test_template_placeholders_and_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = os.path.join(tmp, "first.docx")
            res = build(SKELETON, first, "--title", "{{TITLE}}", "--version", "{{VERSION}}")
            self.assertEqual(res.returncode, 0, res.stderr)
            # 첫 빌드(자리 표시가 남은 표지)를 틀로 다시 빌드한다
            second = os.path.join(tmp, "second.docx")
            res = build(SKELETON, second, "--template", first, "--title", "다른 제목", "--version", "3.1")
            self.assertEqual(res.returncode, 0, res.stderr)
            with zipfile.ZipFile(second) as z:
                doc = z.read("word/document.xml").decode("utf-8")
            self.assertIn("다른 제목", doc)
            self.assertIn("버전 3.1", doc)
            self.assertEqual(doc.count("1. 장치 A 켜기"), 1)  # 틀의 옛 본문은 표지 뒤라 버려진다


if __name__ == "__main__":
    unittest.main()
