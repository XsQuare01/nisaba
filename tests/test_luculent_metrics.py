import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from evals.luculent_metrics import instant, language, measure


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "evals/fixtures/luculent-language.json"
NODE_LANGUAGE = ROOT / "plugins/luculent/skills/luculent/scripts/lib/language.cjs"
NODE_CODE = """
const { language } = require(process.argv[1]);
const cases = JSON.parse(require('node:fs').readFileSync(process.argv[2], 'utf8'));
process.stdout.write(JSON.stringify(cases.map((c) => language(c.text, c.minimum))));
"""


class MetricsTest(unittest.TestCase):
    def test_language_matches_historical_cutoffs(self):
        self.assertIsNone(language("a" * 39))
        self.assertEqual(language("`" + "a" * 90 + "`" + "나" * 6 + "b" * 34), "ko")
        self.assertEqual(language("나" * 5 + "b" * 35), "en")

    def test_language_matches_shared_fixture(self):
        for case in json.loads(FIXTURE.read_text(encoding="utf-8")):
            with self.subTest(text=case["text"][:20]):
                self.assertEqual(language(case["text"], case["minimum"]), case["expected"])

    @unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
    def test_node_language_matches_shared_fixture(self):
        cases = json.loads(FIXTURE.read_text(encoding="utf-8"))
        run = subprocess.run(["node", "-e", NODE_CODE, str(NODE_LANGUAGE), str(FIXTURE)],
                             capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), [c["expected"] for c in cases])

    def test_turns_dates_and_followups(self):
        now = "2026-12-09T02:00:00Z"
        later = "2026-12-09T03:00:00Z"
        model = "test-model"

        def event(role, content, stamp=now, **extra):
            msg = {"role": role, "content": content}
            if role == "assistant":
                msg["model"] = model
            return dict(type=role, timestamp=stamp, message=msg, **extra)

        def reply(text, stamp=now):
            return event("assistant", [{"type": "text", "text": text}], stamp)

        rows = [event("user", "어디야? 뭔 뜻이야?"), reply("a" * 60),
                event("user", [{"type": "tool_result", "content": "뭐야"}]), reply("나" * 50),
                event("user", "뭐야", isMeta=True), reply("short"), reply("b" * 50, later),
                event("user", "a" * 50, later), reply("a" * 60, later)]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "session.jsonl"
            log.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            early = measure(log, model, until=instant(later))
            self.assertEqual(early["progress"], {"count": 1, "total": 1, "per_100": 100})
            self.assertEqual(early["final"], {"count": 0, "total": 1, "per_100": 0})
            self.assertEqual(early["followup_candidates"]["count"], 1)
            self.assertEqual(early["followup_candidates"]["total"], 1)
            late = measure(log, model, since=instant(later))
            self.assertEqual(late["final"]["count"], 1)
            self.assertIsNone(late["progress"]["per_100"])

    def test_review_includes_messages_without_keywords(self):
        rows = [
            ("assistant", [{"type": "text", "text": "The previous answer."}]),
            ("user", "어느 단계를 가리키는지 다시 설명해 줘."),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "conversation.jsonl"
            log.write_text("\n".join(json.dumps({
                "type": role, "timestamp": "2026-12-09T01:00:00Z",
                "message": {"role": role, "content": content, "model": "test"},
            }) for role, content in rows), encoding="utf-8")
            seen = []
            def confirm(reply, question):
                seen.append((reply, question))
                return True
            result = measure(log, "test", review=confirm)
            self.assertEqual(seen, [("The previous answer.", rows[1][1])])
            self.assertEqual(result["followup_candidates"]["count"], 0)
            self.assertEqual(result["confirmed_followups"]["per_100"], 100)
