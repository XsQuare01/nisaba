from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "luculent"
SCRIPTS = PLUGIN / "skills" / "luculent" / "scripts"
CLI = SCRIPTS / "luculent.cjs"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


VERSIONS = load_json(PLUGIN / "writing-guide-versions.json")["guides"]
GUIDE = (PLUGIN / "writing-guide.ko.md").read_text(encoding="utf-8").strip()
P1 = GUIDE.split("\n\n")[1]
OLD_P1 = next(g for g in VERSIONS if "0.1.0" in g["versions"])["firstParagraph"]
OLD_GUIDE = VERSIONS[0]["title"] + "\n\n" + OLD_P1 + "\n\n- 예전 항목 하나다.\n\n예전 예시 문단이다."
COMMAND = load_json(PLUGIN / "hooks/hooks.json")["hooks"]["SessionStart"][0]["hooks"][0]["command"]
CALL = """
const m = require(process.argv[1]);
const result = m[process.argv[2]](...JSON.parse(process.argv[3]));
process.stdout.write(JSON.stringify(result === undefined ? null : result));
"""


def call(module, function, *args):
    """Run one exported function of a script module and return its JSON result."""
    run = subprocess.run(["node", "-e", CALL, str(SCRIPTS / "lib" / module), function,
                          json.dumps(args, ensure_ascii=False)],
                         capture_output=True, encoding="utf-8", timeout=20)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


def known():
    return call("guide.cjs", "loadVersions", str(PLUGIN))


def text(value):
    return {"type": "text", "text": value}


def tool(name, **arguments):
    return {"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex[:8], "name": name, "input": arguments}


class Session:
    """Build a Claude Code session log line by line; each line is one minute after the last."""

    def __init__(self, start=datetime(2026, 12, 11, 4, 0, tzinfo=timezone.utc)):
        self.rows = []
        self.clock = start

    def add(self, row):
        row.setdefault("timestamp", self.clock.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
        row.setdefault("cwd", "C:\\proj")
        row.setdefault("uuid", str(uuid.uuid4()))
        self.clock += timedelta(minutes=1)
        self.rows.append(row)
        return self

    def user(self, content, **extra):
        return self.add({"type": "user", "message": {"role": "user", "content": content}, **extra})

    def command(self, name, args=""):
        return self.user(f"<command-message>{name.lstrip('/')}</command-message>\n"
                         f"<command-name>{name}</command-name>\n<command-args>{args}</command-args>")

    def meta_peer(self, value):
        return self.user(value, isMeta=True, origin={"kind": "peer"})

    def tool_result(self):
        return self.user([{"type": "tool_result", "tool_use_id": "toolu_1", "content": "ok"}])

    def assistant(self, *blocks, model="claude-opus-5-5"):
        return self.add({"type": "assistant",
                         "message": {"role": "assistant", "model": model, "content": list(blocks)}})

    def answer(self, value):
        return self.assistant(text(value))

    def attach(self, kind, **fields):
        return self.add({"type": "attachment", "attachment": {"type": kind, **fields}})

    def context(self, event, *contents):
        return self.attach("hook_additional_context", content=list(contents), hookEvent=event,
                           hookName=event, toolUseID="toolu_hook")

    def queued(self, prompt, mode="prompt", origin=None):
        fields = {"prompt": prompt, "commandMode": mode}
        if origin:
            fields["origin"] = {"kind": origin}
        return self.attach("queued_command", **fields)

    def raw(self, line):
        self.rows.append(line)
        return self

    def write(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [r if isinstance(r, str) else json.dumps(r, ensure_ascii=False) for r in self.rows]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path


@unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
class GuideTest(unittest.TestCase):
    def test_guide_items_follow_the_definition(self):
        phrases = [i["phrase"] for i in call("guide.cjs", "guideItems", GUIDE)]
        self.assertEqual(len(phrases), 10)
        self.assertEqual(len(set(phrases)), 10)
        self.assertEqual(phrases[0], "사용자에게 보이는 첫 문장부터 진행 알림과 최종 답변까지 한국어로 쓴다")
        self.assertIn("버튼은 화면에 표시된 이름으로", phrases)
        self.assertTrue(phrases[-1].startswith("에이전트는 진행 보고에서"))
        old = call("guide.cjs", "guideItems", OLD_GUIDE)
        self.assertEqual([i["text"] for i in old], [OLD_P1, "예전 항목 하나다.", "예전 예시 문단이다."])

    def test_attachments_are_classified_by_content(self):
        versions = known()
        cases = [
            ({"type": "hook_additional_context", "content": ["다른 플러그인 출력", OLD_GUIDE],
              "hookEvent": "SessionStart"},
             {"event": "SessionStart", "kind": "full", "guide": OLD_GUIDE}),
            ({"type": "hook_additional_context", "content": [OLD_P1], "hookEvent": "UserPromptSubmit"},
             {"event": "UserPromptSubmit", "kind": "p1"}),
            ({"type": "hook_additional_context", "content": [P1], "hookEvent": "UserPromptSubmit"},
             {"event": "UserPromptSubmit", "kind": "p1"}),
            ({"type": "hook_additional_context", "content": ["다른 플러그인 출력"], "hookEvent": "SessionStart"},
             None),
            ({"type": "hook_system_message", "content": "Luculent: 작성 지침 파일을 읽지 못해 …",
              "hookEvent": "UserPromptSubmit"},
             {"event": "UserPromptSubmit", "kind": "fail", "message": "Luculent: 작성 지침 파일을 읽지 못해 …"}),
            ({"type": "hook_system_message", "content": "다른 알림", "hookEvent": "SessionStart"}, None),
            ({"type": "hook_non_blocking_error", "command": COMMAND, "stderr": "줄1\n줄2",
              "hookEvent": "SessionStart"},
             {"event": "SessionStart", "kind": "fail", "message": "줄1"}),
            ({"type": "hook_non_blocking_error", "command": "other.sh", "stderr": "x",
              "hookEvent": "SessionStart"}, None),
        ]
        for attachment, expected in cases:
            with self.subTest(attachment=attachment["type"], expected=expected and expected["kind"]):
                self.assertEqual(call("guide.cjs", "classifyAttachment", attachment, versions), expected)


if __name__ == "__main__":
    unittest.main()
