import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_DIR = os.path.join(ROOT, "skills", "write-explainer")
SKILL_MD = os.path.join(SKILL_DIR, "SKILL.md")
REFS = ["spec-template.md", "claims-evidence.md", "structure.md",
        "explain-devices.md", "korean-style.md", "review-rubric.md", "numbers-format.md"]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


class SkillLayoutTest(unittest.TestCase):
    def test_skill_md_under_150_lines(self):
        self.assertLessEqual(len(read(SKILL_MD).splitlines()), 150)

    def test_skill_frontmatter_has_name_and_description(self):
        fm = frontmatter(read(SKILL_MD))
        self.assertEqual(fm.get("name"), "write-explainer")
        self.assertTrue(fm.get("description"))

    def test_every_reference_file_is_linked_from_skill_md(self):
        text = read(SKILL_MD)
        for ref in REFS:
            self.assertIn(f"references/{ref}", text)
            self.assertTrue(os.path.exists(os.path.join(SKILL_DIR, "references", ref)), ref)

    def test_scripts_referenced_exist(self):
        names = set(re.findall(r"scripts/([a-z_]+\.py)", read(SKILL_MD)))
        self.assertEqual(names, {"check_numbers.py", "check_terms.py", "check_style.py",
                                 "list_questions.py", "review_state.py", "check_quotes.py"})
        for n in names:
            self.assertTrue(os.path.exists(os.path.join(SKILL_DIR, "scripts", n)), n)

    def test_skill_has_handoff_and_state_rules(self):
        text = read(SKILL_MD)
        for needle in ("AGENTS.md", "review_state.py status", "미검토"):
            self.assertIn(needle, text)

    def test_claims_only_if_is_one_direction(self):
        text = read(os.path.join(SKILL_DIR, "references", "claims-evidence.md"))
        self.assertIn("B ⇒ A", text)
        self.assertNotIn("양방향을 각각 증명하거나", text)

    def test_agents_frontmatter(self):
        # cold-reader는 받은 경로만 순서대로 읽는다: Grep으로 뒤쪽 정의를 찾거나 Glob으로 spec.md를 찾지 못하게 한다.
        # CLAUDE.md의 작성 규칙을 아는 독자는 처음 읽는 독자가 아니므로 omitClaudeMd로 막는다.
        tools = {"cold-reader": "Read", "rubric-reviewer": "Read, Glob, Grep"}
        for name, expected in tools.items():
            fm = frontmatter(read(os.path.join(ROOT, "agents", f"{name}.md")))
            self.assertEqual(fm.get("name"), name)
            self.assertTrue(fm.get("description"), name)
            self.assertEqual(fm.get("tools"), expected, name)
        cold = frontmatter(read(os.path.join(ROOT, "agents", "cold-reader.md")))
        self.assertEqual(cold.get("omitClaudeMd"), "true")

    def test_each_agent_has_user_invocable_skill(self):
        # 에이전트는 / 목록에 뜨지 않는다. 사용자가 부를 입구 스킬이 에이전트마다 있어야 한다.
        pairs = {"cold-read": "cold-reader", "rubric-review": "rubric-reviewer"}
        for skill, agent in pairs.items():
            text = read(os.path.join(ROOT, "skills", skill, "SKILL.md"))
            fm = frontmatter(text)
            self.assertEqual(fm.get("name"), skill)
            self.assertTrue(fm.get("description"), skill)
            self.assertTrue(fm.get("argument-hint"), skill)
            self.assertIn(f'subagent_type: "nisaba:{agent}"', text, skill)
            self.assertIn(f"agents/{agent}.md", text, skill)
            self.assertIn("review_state.py record", text, skill)
            for rel in re.findall(r"`\.\./write-explainer/([\w/.-]+)`", text):
                self.assertTrue(os.path.exists(os.path.join(SKILL_DIR, rel)), (skill, rel))

    def test_cold_read_withholds_expected_answers(self):
        text = read(os.path.join(ROOT, "skills", "cold-read", "SKILL.md"))
        self.assertIn("기대 답", text)
        self.assertIn("넘기지 않는다", text)

    def test_write_explainer_points_to_entry_skills(self):
        text = read(SKILL_MD)
        self.assertIn("/nisaba:cold-read", text)
        self.assertIn("/nisaba:rubric-review", text)

    def test_manifests_parse(self):
        plugin = json.loads(read(os.path.join(ROOT, ".claude-plugin", "plugin.json")))
        market = json.loads(read(os.path.join(ROOT, ".claude-plugin", "marketplace.json")))
        self.assertEqual(market["plugins"][0]["name"], plugin["name"])


if __name__ == "__main__":
    unittest.main()
