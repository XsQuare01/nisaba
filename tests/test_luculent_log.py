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


FAILURE = "Luculent: 작성 지침 파일을 읽지 못해 지침을 보내지 못했습니다(ENOENT). 플러그인을 다시 설치하세요."


def full_session():
    """A session with every input kind and record case of the design's section 5."""
    s = Session()
    s.context("SessionStart", "다른 플러그인 출력", GUIDE)
    s.user("<system-reminder>x</system-reminder>\n첫 질문입니다")
    s.context("UserPromptSubmit", P1)
    s.answer("I am reading the session log to find the hook records first.")
    s.assistant(tool("Skill", skill="nisaba:cold-read"))
    s.assistant(tool("Agent", subagent_type="nisaba:cold-reader", prompt="읽어 줘"))
    s.tool_result()
    s.answer("세션 기록에서 지침 전달 기록을 찾아 답변마다 정리했습니다. 확인한 범위는 지금 열려 있는 이 세션 하나뿐입니다.")
    s.queued("작업 중 메시지", origin="human")
    s.answer("작업 중 메시지에 대한 답입니다.")
    s.user("<task-notification>\n<task-id>t1</task-id>\n</task-notification>")
    s.assistant(text("synthetic 줄"), model="<synthetic>")
    s.answer("알림에 대한 답입니다.")
    s.meta_peer("하위 에이전트의 보고")
    s.context("UserPromptSubmit", OLD_P1)
    s.answer("보고에 대한 답입니다.")
    s.command("/clear")
    s.user("<local-command-stdout></local-command-stdout>")
    s.user("이전 대화의 요약", isCompactSummary=True)
    s.context("SessionStart", OLD_GUIDE)
    s.user("[Request interrupted by user]")
    s.command("/react-code-review-plugin:code-review-full", "main")
    s.attach("hook_system_message", content=FAILURE, hookEvent="UserPromptSubmit", hookName="UserPromptSubmit")
    s.answer("리뷰 결과입니다.")
    s.queued("같은 메시지", origin="human")
    s.user("같은 메시지")
    s.context("UserPromptSubmit", P1)
    s.context("UserPromptSubmit", P1)
    s.answer("같은 메시지에 대한 답입니다.")
    s.context("UserPromptSubmit", P1)
    s.raw("not json")
    s.command("/luculent:luculent")
    s.answer("로그를 만듭니다.")
    return s


def extract(path, cut):
    return call("session.cjs", "extractSession", str(path), {"versions": known(), "cutAtLastLuculent": cut})


@unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
class ExtractTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name) / "세션 폴더"

    def test_extract_follows_the_design_rules(self):
        path = full_session().write(self.tmp / "session.jsonl")
        ex = extract(path, cut=True)
        self.assertEqual([i["kind"] for i in ex["inputs"]], [
            "질문", "작업 중 보낸 메시지", "백그라운드 작업 완료 알림", "다른 세션이나 에이전트의 메시지",
            "명령", "명령", "작업 중 보낸 메시지"])
        self.assertEqual([i["record"] for i in ex["inputs"]], ["p1", None, None, "p1", None, "fail", "p1"])
        self.assertEqual(ex["inputs"][5]["recordMessage"], FAILURE)
        self.assertEqual([a["input"] for a in ex["answers"]], [0, 1, 2, 3, 5, 6])
        a1 = ex["answers"][0]
        self.assertEqual((a1["skills"], a1["agents"]), ({"nisaba:cold-read": 1}, {"nisaba:cold-reader": 1}))
        self.assertEqual((a1["progress"], a1["finalLanguage"]), ({"ko": 0, "en": 1, "none": 0}, "ko"))
        self.assertEqual(ex["answers"][2]["final"], "알림에 대한 답입니다.")
        self.assertEqual(ex["inputs"][0]["guide"], GUIDE)
        self.assertEqual(ex["inputs"][5]["guide"], OLD_GUIDE)
        self.assertEqual(ex["inputs"][0]["lastStart"]["kind"], "full")
        self.assertEqual((ex["unattachedRecords"], ex["multiRecordInputs"], ex["malformedLines"]), (1, 1, 1))
        self.assertEqual(ex["commands"], {"/clear": 1, "/react-code-review-plugin:code-review-full": 1})
        self.assertEqual((ex["skills"], ex["agents"]), ({"nisaba:cold-read": 1}, {"nisaba:cold-reader": 1}))
        self.assertEqual(ex["sessionStart"], {"full": 2, "fail": 0})
        self.assertEqual(ex["hookFailures"], [{"event": "UserPromptSubmit", "message": FAILURE}])
        self.assertEqual(ex["firstQuestion"], "첫 질문입니다")
        self.assertTrue(ex["hasLuculentRecords"])
        self.assertIsNotNone(ex["cutoffAt"])
        self.assertTrue(all("로그를 만듭니다" not in a["final"] for a in ex["answers"]))
        whole = extract(path, cut=False)
        self.assertEqual(len(whole["answers"]), 7)
        self.assertIsNone(whole["cutoffAt"])

    def test_subagent_records_are_counted_separately(self):
        parent = Session()
        parent.user("질문")
        cutoff = parent.clock + timedelta(minutes=30)
        early = Session(start=parent.clock)
        early.context("SubagentStart", GUIDE)
        early.assistant(tool("Skill", skill="x:y"))
        early.attach("hook_non_blocking_error", command=COMMAND, hookEvent="SubagentStart",
                     stderr="Luculent: 작성 지침 파일을 읽지 못해 하위 에이전트에 지침을 보내지 못했습니다(ENOENT).\nstack")
        early.write(self.tmp / "subagents" / "agent-a.jsonl")
        late = Session(start=cutoff + timedelta(minutes=1))
        late.context("SubagentStart", GUIDE)
        late.write(self.tmp / "subagents" / "agent-late.jsonl")
        (self.tmp / "subagents" / "agent-a.meta.json").write_text("{}", encoding="utf-8")
        result = call("session.cjs", "readSubagents", str(self.tmp / "subagents"),
                      int(cutoff.timestamp() * 1000), known())
        self.assertEqual(result, {
            "full": 1, "fail": 1, "skills": {"x:y": 1}, "agents": {},
            "failures": [{"message": "Luculent: 작성 지침 파일을 읽지 못해 하위 에이전트에 지침을 보내지 못했습니다(ENOENT)."}]})

    def test_session_without_luculent_records(self):
        path = Session().user("질문").answer("답입니다.").write(self.tmp / "plain.jsonl")
        ex = extract(path, cut=False)
        self.assertFalse(ex["hasLuculentRecords"])
        self.assertIsNone(ex["inputs"][0]["record"])
        self.assertIsNone(ex["inputs"][0]["lastStart"])
        self.assertIsNone(ex["inputs"][0]["guide"])


@unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.config = self.tmp / "설정 폴더"
        self.gitconfig = self.tmp / "gitconfig"
        self.gitconfig.write_text("", encoding="utf-8")
        self.env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.config), "GIT_CONFIG_GLOBAL": str(self.gitconfig)}

    def run_raw(self, *args):
        return subprocess.run(["node", str(CLI), *map(str, args)], capture_output=True, encoding="utf-8",
                              env=self.env, timeout=30)

    def run_ok(self, *args):
        run = self.run_raw(*args)
        self.assertEqual(run.returncode, 0, run.stderr)
        out = json.loads(run.stdout)
        if "workdir" in out:
            self.addCleanup(shutil.rmtree, out["workdir"], True)
        return out

    def session_file(self, session, sid=None):
        sid = sid or str(uuid.uuid4())
        return sid, session.write(self.config / "projects" / "C--proj" / f"{sid}.jsonl")

    def test_prepare_finds_the_session_and_cuts_luculent(self):
        sid, _ = self.session_file(full_session())
        out = self.run_ok("prepare", "--session", sid)
        self.assertEqual(out["answers"], 6)
        workdir = Path(out["workdir"])
        self.assertTrue(workdir.name.startswith("luculent-"))
        self.assertEqual(workdir.parent.resolve(), Path(tempfile.gettempdir()).resolve())
        batches = "".join(Path(b["batch"]).read_text(encoding="utf-8") for b in out["batches"])
        self.assertIn("=== 답변 1 시작 · 입력 종류: 질문 ===", batches)
        self.assertNotIn("로그를 만듭니다", batches)
        self.assertNotIn(sid, batches)
        self.assertEqual(len({b["criteria"] for b in out["batches"]}), 2)
        criteria = Path(out["batches"][-1]["criteria"]).read_text(encoding="utf-8")
        self.assertIn("- 예전 항목 하나다", criteria)
        self.assertIn(OLD_GUIDE, criteria)
        self.assertEqual([Path(b["result"]).parent for b in out["batches"]], [workdir] * len(out["batches"]))

    def test_prepare_splits_batches_by_size_and_clips_long_inputs(self):
        s = full_session()
        s.user("가" * 5000).answer("긴 입력에 대한 답입니다.")
        _, path = self.session_file(s)
        out = self.run_ok("prepare", "--file", path, "--batch-chars", "50")
        self.assertEqual(len(out["batches"]), out["answers"])
        self.assertEqual(out["answers"], 8)
        last = Path(out["batches"][-1]["batch"]).read_text(encoding="utf-8")
        self.assertIn("…(뒤 1000자 생략)", last)

    def test_prepare_without_a_claude_code_session(self):
        for sid in ("00000000-0000-0000-0000-000000000000", "${CLAUDE_SESSION_ID}", "../x"):
            with self.subTest(sid=sid):
                run = self.run_raw("prepare", "--session", sid)
                self.assertEqual(run.returncode, 3)
                self.assertIn("Claude Code 세션에서만", run.stderr)
        run = self.run_raw("prepare", "--file", self.tmp / "없는 파일.jsonl")
        self.assertEqual(run.returncode, 1)
        self.assertIn("세션 기록 파일을 찾지 못했습니다", run.stderr)

    def test_prepare_session_with_no_answers(self):
        sid, _ = self.session_file(Session().command("/luculent:luculent"))
        out = self.run_ok("prepare", "--session", sid)
        self.assertEqual((out["answers"], out["batches"]), (0, []))


if __name__ == "__main__":
    unittest.main()
