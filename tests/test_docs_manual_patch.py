import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skills", "write-docs-manual")
BUILD = os.path.join(SKILL, "scripts", "build_docx.py")
PATCH = os.path.join(SKILL, "scripts", "patch_docx_chapters.py")
SAMPLE_PNG = os.path.join(SKILL, "templates", "sample-screen.png")

MOCKUP = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>t</title></head><body><main>
<h1>1. 장치 A 켜기</h1>
<p class="lead">{ch1}</p>
<h2>1.1 전원 켜기</h2>
<ol class="steps"><li>'전원' 스위치를 켜십시오.</li></ol>
<p class="warn">첫 화면이 나올 때까지 기다리십시오.</p>
<h1>2. 장치 A 끄기</h1>
<p class="lead">{ch2}</p>
<h2>2.1 전원 끄기</h2>
<ol class="steps"><li>'종료'를 누르십시오.
  <ol class="sub"><li>화면이 꺼집니다.</li></ol></li></ol>
<figure class="shot"><img src="sample-screen.png" alt=""></figure>
<h1>3. 장치 A 보관</h1>
<p class="lead">{ch3}</p>
</main></body></html>
"""


def text_of(xml):
    return "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", xml))


def doc_xml(path):
    with zipfile.ZipFile(path) as z:
        return z.read("word/document.xml").decode("utf-8")


def run(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, encoding="utf-8")


class PatchChapterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        shutil.copy(SAMPLE_PNG, os.path.join(self.tmp, "sample-screen.png"))
        self.base = self.make("base", ch1="옛 1장 소개.", ch2="옛 2장 소개.", ch3="옛 3장 소개.")
        # 새 빌드에서는 세 장을 모두 고쳤지만, 2장만 바꿔 끼운다
        self.new = self.make("new", ch1="새 1장 소개.", ch2="새 2장 소개.", ch3="새 3장 소개.")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make(self, name, **texts):
        html = os.path.join(self.tmp, name + ".html")
        with open(html, "w", encoding="utf-8") as f:
            f.write(MOCKUP.format(**texts))
        out = os.path.join(self.tmp, name + ".docx")
        res = run(BUILD, html, out)
        self.assertEqual(res.returncode, 0, res.stderr)
        return out

    def outside_chapter2(self, path):
        t = text_of(doc_xml(path))
        a, b = t.index("2. 장치 A 끄기"), t.index("3. 장치 A 보관")
        return t[:a] + t[b:]

    def test_replaces_one_chapter_only(self):
        out = os.path.join(self.tmp, "out.docx")
        res = run(PATCH, self.base, self.new, out, "--chapters", "2")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        text = text_of(doc_xml(out))
        self.assertIn("새 2장 소개.", text)
        self.assertNotIn("옛 2장 소개.", text)
        self.assertIn("옛 1장 소개.", text)
        self.assertIn("옛 3장 소개.", text)
        self.assertEqual(self.outside_chapter2(out), self.outside_chapter2(self.base))
        with zipfile.ZipFile(out) as z:
            self.assertTrue(any(n.startswith("word/media/patch_") for n in z.namelist()))
            num = z.read("word/numbering.xml").decode("utf-8")
        for nid in re.findall(r'<w:numId w:val="(\d+)"/>', doc_xml(out)):
            self.assertIn(f'<w:num w:numId="{nid}"', num)

    def test_overwrite_makes_backup(self):
        target = os.path.join(self.tmp, "manual.docx")
        shutil.copy(self.base, target)
        backup_dir = os.path.join(self.tmp, "bk")
        res = run(PATCH, target, self.new, target, "--chapters", "2", "--backup-dir", backup_dir)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        backups = os.listdir(backup_dir)
        self.assertEqual(len(backups), 1)
        self.assertIn("옛 2장 소개.", text_of(doc_xml(os.path.join(backup_dir, backups[0]))))
        self.assertIn("새 2장 소개.", text_of(doc_xml(target)))

    def test_unknown_chapter_fails(self):
        out = os.path.join(self.tmp, "out.docx")
        res = run(PATCH, self.base, self.new, out, "--chapters", "9")
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
