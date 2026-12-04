import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skills", "write-docs-manual")
COMPOSE = os.path.join(SKILL, "scripts", "compose.cjs")
TEMPLATES = os.path.join(SKILL, "templates")
NODE = shutil.which("node")


def playwright_available():
    if not NODE:
        return False
    code = "require(process.env.PLAYWRIGHT_PATH || 'playwright')"
    return subprocess.run([NODE, "-e", code], capture_output=True, cwd=ROOT).returncode == 0


@unittest.skipUnless(NODE, "node 가 없다")
class ComposeCliTest(unittest.TestCase):
    def test_help(self):
        res = subprocess.run([NODE, COMPOSE, "--help"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0)
        self.assertIn("--spec", res.stdout)

    def test_missing_spec_is_usage_error(self):
        res = subprocess.run([NODE, COMPOSE], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 2)


@unittest.skipUnless(playwright_available(), "Playwright 가 없다(npm install playwright 또는 PLAYWRIGHT_PATH)")
class ComposeExampleTest(unittest.TestCase):
    def test_example_renders(self):
        with tempfile.TemporaryDirectory() as out:
            res = subprocess.run([NODE, COMPOSE, "--spec", os.path.join(TEMPLATES, "compose-example.json"),
                                  "--raw", TEMPLATES, "--out", out],
                                 capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(os.path.isfile(os.path.join(out, "sample-screen.png")))


if __name__ == "__main__":
    unittest.main()
