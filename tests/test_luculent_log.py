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
CLAUDE_COMMAND = load_json(PLUGIN / "hooks/claude-code-hooks.json")["hooks"]["SessionStart"][0]["hooks"][0]["command"]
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

    def meta_peer(self, value, name=None):
        origin = {"kind": "peer"}
        if name:
            origin["name"] = name
        return self.user(value, isMeta=True, origin=origin)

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

    def test_known_commands_cover_both_hook_files(self):
        # hooks.json holds the Codex command, which is also what Claude Code ran before 0.6.0.
        self.assertEqual(sorted(known()["commands"]), sorted([COMMAND, CLAUDE_COMMAND]))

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
            ({"type": "hook_non_blocking_error", "command": CLAUDE_COMMAND, "stderr": "줄1\n줄2",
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
    return call("session.cjs", "extractSession", str(path), {"versions": known(), "cutAtLastInput": cut})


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
        self.assertEqual(ex["answers"][0]["final"],
                         "세션 기록에서 지침 전달 기록을 찾아 답변마다 정리했습니다. 확인한 범위는 지금 열려 있는 이 세션 하나뿐입니다.")
        self.assertEqual(ex["answers"][2]["final"], "알림에 대한 답입니다.")
        self.assertEqual(ex["inputs"][0]["guide"], GUIDE)
        self.assertEqual(ex["inputs"][5]["guide"], OLD_GUIDE)
        self.assertEqual(ex["inputs"][0]["lastStart"]["kind"], "full")
        self.assertEqual(ex["hookFailures"], [{"event": "UserPromptSubmit", "message": FAILURE}])
        self.assertTrue(ex["hasLuculentRecords"])
        self.assertIsNotNone(ex["cutoffAt"])
        self.assertTrue(all("로그를 만듭니다" not in a["final"] for a in ex["answers"]))
        for removed in ("skills", "agents", "commands", "sessionStart", "firstQuestion", "malformedLines",
                        "unattachedRecords", "multiRecordInputs"):
            self.assertNotIn(removed, ex)
        self.assertEqual(set(ex["answers"][0]), {"n", "input", "final"})
        whole = extract(path, cut=False)
        self.assertEqual(len(whole["answers"]), 7)
        self.assertEqual(whole["inputs"][whole["answers"][-1]["input"]]["label"], "/luculent:luculent")
        self.assertIsNone(whole["cutoffAt"])

    def test_subagent_records_are_counted_separately(self):
        parent = Session()
        parent.user("질문")
        cutoff = parent.clock + timedelta(minutes=30)
        early = Session(start=parent.clock)
        early.context("SubagentStart", GUIDE)
        early.attach("hook_non_blocking_error", command=COMMAND, hookEvent="SubagentStart",
                     stderr="Luculent: 작성 지침 파일을 읽지 못해 하위 에이전트에 지침을 보내지 못했습니다(ENOENT).\nstack")
        early.write(self.tmp / "subagents" / "agent-a.jsonl")
        late = Session(start=cutoff + timedelta(minutes=1))
        late.context("SubagentStart", GUIDE)
        late.write(self.tmp / "subagents" / "agent-late.jsonl")
        (self.tmp / "subagents" / "agent-a.meta.json").write_text("{}", encoding="utf-8")
        result = call("session.cjs", "subagentFailures", str(self.tmp / "subagents"),
                      int(cutoff.timestamp() * 1000), known())
        self.assertEqual(result, [
            {"message": "Luculent: 작성 지침 파일을 읽지 못해 하위 에이전트에 지침을 보내지 못했습니다(ENOENT)."}])
        self.assertEqual(call("session.cjs", "subagentFailures", str(self.tmp / "없는 폴더"), None, known()), [])

    def test_session_without_luculent_records(self):
        path = Session().user("질문").answer("답입니다.").write(self.tmp / "plain.jsonl")
        ex = extract(path, cut=False)
        self.assertFalse(ex["hasLuculentRecords"])
        self.assertIsNone(ex["inputs"][0]["record"])
        self.assertIsNone(ex["inputs"][0]["lastStart"])
        self.assertIsNone(ex["inputs"][0]["guide"])


RULE = "개념, 작업, 검토 결과에 임의로 이름이나 줄임말을 붙이지 않는다"
NAMING = {"item": "버튼은 화면에 표시된 이름으로", "rule": RULE, "reason": "답변이 지은 이름을 썼다."}


def fix(quote, new, *violations):
    return {"quote": quote, "fix": new, "violations": list(violations) or [NAMING]}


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
        if out.get("workdir"):
            self.addCleanup(shutil.rmtree, out["workdir"], True)
        return out

    def session_file(self, session, sid=None):
        sid = sid or str(uuid.uuid4())
        return sid, session.write(self.config / "projects" / "C--proj" / f"{sid}.jsonl")

    def write_result(self, out, value):
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        Path(out["result"]).write_text(text, encoding="utf-8")

    def corrected(self, session, result):
        """prepare, write the judge's result, finish; returns the finish output."""
        _, path = self.session_file(session)
        out = self.run_ok("prepare", "--file", path)
        self.write_result(out, result)
        return self.run_ok("finish", "--workdir", out["workdir"])

    def temp_folders(self):
        return set(Path(tempfile.gettempdir()).glob("luculent-*"))

    def test_prepare_targets_the_last_answer_before_luculent(self):
        sid, _ = self.session_file(full_session())
        out = self.run_ok("prepare", "--session", sid)
        workdir = Path(out["workdir"])
        self.assertTrue(workdir.name.startswith("luculent-"))
        self.assertEqual(workdir.parent.resolve(), Path(tempfile.gettempdir()).resolve())
        self.assertEqual({Path(out[k]).parent for k in ("answer", "criteria", "result")}, {workdir})
        answer = Path(out["answer"]).read_text(encoding="utf-8")
        self.assertIn("=== 입력 · 종류: 작업 중 보낸 메시지 ===\n같은 메시지\n=== 최종 답변 ===\n같은 메시지에 대한 답입니다.", answer)
        for earlier in ("첫 질문입니다", "리뷰 결과입니다", "로그를 만듭니다", sid):
            self.assertNotIn(earlier, answer)
        criteria = Path(out["criteria"]).read_text(encoding="utf-8")
        self.assertIn("- 예전 항목 하나다", criteria)
        self.assertIn(OLD_GUIDE, criteria)
        self.assertEqual(out["hookFailures"], [{"message": FAILURE, "count": 1}])
        self.assertFalse(out["noLuculentRecords"])

    def test_prepare_skips_the_answer_to_every_luculent_command_name(self):
        # /luculent:luculent is the long name before 0.6.0, /nisaba:luculent after.
        for name in ("/luculent", "/luculent:luculent", "/nisaba:luculent"):
            with self.subTest(name=name):
                s = Session().user("질문").answer("첫 답입니다.")
                s.command(name).answer("고친 답변입니다.")
                _, path = self.session_file(s)
                answer = Path(self.run_ok("prepare", "--file", path)["answer"]).read_text(encoding="utf-8")
                self.assertIn("첫 답입니다.", answer)
                self.assertNotIn("고친 답변입니다", answer)

    def test_prepare_skips_the_answer_to_luculent_and_clips_long_inputs(self):
        s = Session().user("가" * 5000).answer("긴 입력에 대한 답입니다.")
        s.command("/luculent").answer("고친 답변입니다.")
        _, path = self.session_file(s)
        out = self.run_ok("prepare", "--file", path)
        answer = Path(out["answer"]).read_text(encoding="utf-8")
        self.assertIn("…(뒤 1000자 생략)\n=== 최종 답변 ===\n긴 입력에 대한 답입니다.", answer)
        self.assertNotIn("고친 답변입니다", answer)

    def prepared_answer(self, session):
        """prepare --session on the session; returns the answer file the judge reads."""
        sid, _ = self.session_file(session)
        return Path(self.run_ok("prepare", "--session", sid)["answer"]).read_text(encoding="utf-8")

    def test_prepare_leaves_out_the_answer_being_written(self):
        # The user asked in a prompt to check every answer, so Claude ran prepare while answering that
        # prompt without a /luculent input; its progress message was judged (2026-12-23 log).
        s = Session().user("질문 하나").answer("첫 답입니다.")
        s.user("답변마다 /nisaba:luculent를 써 줘").answer("직전 답변을 검사하겠습니다.")
        answer = self.prepared_answer(s)
        self.assertIn("=== 최종 답변 ===\n첫 답입니다.", answer)
        self.assertNotIn("직전 답변을 검사하겠습니다", answer)

    def test_prepare_without_a_new_luculent_does_not_go_back_to_an_earlier_one(self):
        s = Session().user("질문 하나").answer("첫 답입니다.")
        s.command("/luculent").answer("고친 답변입니다.")
        s.user("질문 둘").answer("둘째 답입니다.")
        s.user("질문 셋")
        self.assertIn("=== 최종 답변 ===\n둘째 답입니다.", self.prepared_answer(s))

    @staticmethod
    def background_agent(s, agent, during, after_report, after_notice):
        """An agent run in the background: Claude answers meanwhile, then gets its report and notice."""
        call = tool("Agent", subagent_type=agent, prompt="답변: a\n판정 기준: c")
        s.assistant(call).tool_result().answer(during)
        s.meta_peer("[Subagent hand-back] 보고", name=agent).answer(after_report)
        s.queued(f"<task-notification>\n<task-id>t1</task-id>\n<tool-use-id>{call['id']}</tool-use-id>\n"
                 "</task-notification>", mode="task-notification", origin="task-notification")
        return s.answer(after_notice)

    def test_prepare_skips_the_answers_to_a_judge_run_in_the_background(self):
        # The judge's report and notice came after Claude's answer, so the answer to the notice was
        # Luculent's own report and the next run judged it (2026-12-23 log).
        for agent in ("nisaba:guide-checker", "luculent:guide-checker"):
            with self.subTest(agent=agent):
                s = Session().user("질문 하나").answer("첫 답입니다.").user("질문 둘")
                self.background_agent(s, agent, "둘째 답입니다.", "판정 결과를 적용합니다.",
                                      "직전 답변에서 지침을 어긴 1곳을 고친 답변입니다.")
                answer = self.prepared_answer(s.user("질문 셋"))
                self.assertIn("=== 입력 · 종류: 질문 ===\n질문 둘\n=== 최종 답변 ===\n둘째 답입니다.", answer)

    def test_prepare_keeps_the_answer_written_after_a_judge_result_that_came_while_answering(self):
        # The judge finished while Claude was still calling tools for the question, so its report and
        # notice came in the middle of that answer. The answer Claude wrote after them was taken as its
        # reply to the notice and skipped (2026-12-23 log, 2 of 15 runs).
        s = Session().user("질문 하나").answer("첫 답입니다.").user("질문 둘")
        call = tool("Agent", subagent_type="nisaba:guide-checker", prompt="답변: a\n판정 기준: c")
        s.assistant(call).tool_result()
        s.assistant(text("둘째 질문을 살펴보겠습니다.")).assistant(tool("Bash", command="ls")).tool_result()
        s.attach("queued_command", prompt="[Subagent hand-back] 보고", commandMode="prompt",
                 origin={"kind": "peer", "name": "nisaba:guide-checker"})
        s.queued(f"<task-notification>\n<task-id>t1</task-id>\n<tool-use-id>{call['id']}</tool-use-id>\n"
                 "</task-notification>", mode="task-notification", origin="task-notification")
        s.assistant(text("판정 결과를 적용했습니다."), tool("Bash", command="finish")).tool_result()
        s.answer("둘째 답입니다.")
        answer = self.prepared_answer(s.user("질문 셋"))
        self.assertIn("=== 입력 · 종류: 질문 ===\n질문 둘\n=== 최종 답변 ===\n둘째 답입니다.", answer)

    def test_prepare_skips_the_report_on_a_judge_result_that_came_after_the_user_stopped_claude(self):
        # The user stopped Claude while it was calling a tool, then the judge result came before the next
        # question. Claude is no longer answering, so the report Claude writes on it is not that answer.
        s = Session().user("질문 하나").answer("첫 답입니다.").user("질문 둘")
        s.assistant(tool("Agent", subagent_type="nisaba:guide-checker", prompt="답변: a\n판정 기준: c"))
        s.tool_result()
        s.assistant(text("둘째 질문을 살펴보겠습니다.")).assistant(tool("Bash", command="ls")).tool_result()
        s.user([{"type": "text", "text": "[Request interrupted by user for tool use]"}])
        s.meta_peer("판정 결과", name="nisaba:guide-checker")
        s.answer("Luculent의 보고입니다.")
        answer = self.prepared_answer(s.user("질문 셋"))
        self.assertIn("=== 입력 · 종류: 질문 ===\n질문 둘\n=== 최종 답변 ===\n둘째 질문을 살펴보겠습니다.", answer)
        self.assertNotIn("Luculent의 보고입니다.", answer)

    def test_prepare_keeps_the_answers_to_other_background_agents(self):
        s = Session().user("질문 하나").answer("첫 답입니다.").user("질문 둘")
        self.background_agent(s, "Explore", "찾는 중입니다.", "보고를 읽었습니다.", "조사 결과입니다.")
        answer = self.prepared_answer(s.user("질문 셋"))
        self.assertIn("=== 최종 답변 ===\n조사 결과입니다.", answer)

    def draft(self, value, name="초안.md"):
        path = self.tmp / name
        path.write_text(value, encoding="utf-8")
        return path

    def test_prepare_checks_a_draft_as_the_answer_to_the_input_being_answered(self):
        # 2026-12-23 log: asked to answer through /luculent every time, Claude built a fake session file
        # from its draft, so the log had made-up times and said the session had no guide records.
        s = Session().context("SessionStart", GUIDE).user("질문 하나").answer("첫 답입니다.")
        asked = s.clock
        s.user("질문 둘").context("UserPromptSubmit", P1)
        s.assistant(text("살펴보겠습니다."), tool("Write", file_path="초안.md")).tool_result()
        sid, _ = self.session_file(s)
        draft = self.draft("초안 답입니다.\n")
        out = self.run_ok("prepare", "--session", sid, "--draft", draft)
        self.assertFalse(out["noLuculentRecords"])
        self.assertEqual(Path(out["answer"]).read_text(encoding="utf-8"),
                         "=== 입력 · 종류: 질문 ===\n질문 둘\n=== 최종 답변 ===\n초안 답입니다.\n")
        self.write_result(out, [fix("초안 답입니다.", "고친 답입니다.")])
        done = self.run_ok("finish", "--workdir", out["workdir"])
        self.assertEqual(Path(done["corrected"]).read_text(encoding="utf-8"), "고친 답입니다.")
        log = Path(done["log"])
        self.assertEqual(log.name, asked.astimezone().strftime("%Y-%m-%d-%H%M") + ".md")
        logged = log.read_text(encoding="utf-8")
        self.assertIn("- 고친 답변: 이 입력에 대한 답변 초안", logged)
        self.assertIn("훅이 보낸 지침: 첫 문단", logged)
        self.assertNotIn("Luculent 지침 전달 기록이 없다", logged)
        self.assertEqual(draft.read_text(encoding="utf-8"), "초안 답입니다.\n")

    def test_prepare_draft_keeps_the_question_when_a_message_came_while_claude_worked(self):
        s = Session().user("앞 질문").answer("앞 답입니다.").user("본 질문")
        s.assistant(tool("Bash", command="ls")).tool_result().queued("덧붙인 말").tool_result()
        sid, _ = self.session_file(s)
        out = self.run_ok("prepare", "--session", sid, "--draft", self.draft("초안입니다."))
        answer = Path(out["answer"]).read_text(encoding="utf-8")
        self.assertIn("종류: 질문 ===\n본 질문\n\n덧붙인 말\n=== 최종 답변 ===\n초안입니다.", answer)
        self.assertNotIn("앞 질문", answer)

    def test_prepare_draft_answers_the_question_not_a_late_judge_result(self):
        s = Session().user("질문 하나").answer("답입니다.").meta_peer("판정 결과", name="nisaba:guide-checker")
        sid, _ = self.session_file(s)
        out = self.run_ok("prepare", "--session", sid, "--draft", self.draft("초안입니다."))
        self.assertIn("종류: 질문 ===\n질문 하나\n", Path(out["answer"]).read_text(encoding="utf-8"))

    def test_prepare_refuses_a_draft_it_cannot_check(self):
        sid, path = self.session_file(Session().user("질문"))
        before = self.temp_folders()
        for args, message in (
                (("--session", sid, "--draft", self.tmp / "없음.md"), "초안 파일을 찾지 못했습니다"),
                (("--session", sid, "--draft", self.draft(" \n", "빈.md")), "초안 파일이 비어 있습니다"),
                (("--file", path, "--draft", self.draft("초안입니다.")), "사용법")):
            with self.subTest(message=message):
                run = self.run_raw("prepare", *args)
                self.assertEqual(run.returncode, 1)
                self.assertIn(message, run.stderr)
        self.assertEqual(self.temp_folders(), before)

    def judged_draft(self, s, folder="luculent-ab12CD"):
        """Claude hands a draft to the background judge and ends the turn with a notice."""
        s.assistant(tool("Agent", subagent_type="nisaba:guide-checker",
                         prompt=f"답변: C:\\Temp\\{folder}\\draft.txt\n판정 기준: C:\\Temp\\{folder}\\criteria.md"))
        return s.tool_result().answer("답변을 검사하고 있습니다.")

    def test_prepare_picks_the_answer_shown_after_a_draft_was_judged(self):
        s = self.judged_draft(Session().user("질문 하나"))
        s.meta_peer("판정 결과", name="nisaba:guide-checker").assistant(tool("Bash", command="finish")).tool_result()
        s.answer("검사를 마친 답입니다.")
        # The same result comes a second time as another input; what Claude writes there is no answer.
        s.meta_peer("판정 결과", name="nisaba:guide-checker").answer("이미 보여 드렸습니다.")
        answer = self.prepared_answer(s.command("/nisaba:luculent"))
        self.assertIn("종류: 질문 ===\n질문 하나\n=== 최종 답변 ===\n검사를 마친 답입니다.", answer)

    def test_prepare_does_not_put_a_late_draft_into_the_next_answer(self):
        s = self.judged_draft(Session().user("질문 하나")).user("질문 둘").answer("둘째 답입니다.")
        s.meta_peer("판정 결과", name="nisaba:guide-checker").answer("첫 질문의 고친 답입니다.")
        answer = self.prepared_answer(s.command("/nisaba:luculent"))
        self.assertIn("종류: 질문 ===\n질문 둘\n=== 최종 답변 ===\n둘째 답입니다.", answer)

    def test_prepare_names_the_judged_file_by_what_it_holds(self):
        # The session reader tells a judged draft from a judged earlier answer by this file name.
        sid, _ = self.session_file(Session().user("질문").answer("답입니다.").command("/luculent"))
        self.assertEqual(Path(self.run_ok("prepare", "--session", sid)["answer"]).name, "answer.txt")
        out = self.run_ok("prepare", "--session", sid, "--draft", self.draft("초안입니다."))
        self.assertEqual(Path(out["answer"]).name, "draft.txt")

    def test_prepare_without_a_claude_code_session(self):
        for sid in ("00000000-0000-0000-0000-000000000000", "${CLAUDE_SESSION_ID}", "../x"):
            with self.subTest(sid=sid):
                run = self.run_raw("prepare", "--session", sid)
                self.assertEqual(run.returncode, 3)
                self.assertIn("Claude Code 세션에서만", run.stderr)
        run = self.run_raw("prepare", "--file", self.tmp / "없는 파일.jsonl")
        self.assertEqual(run.returncode, 1)
        self.assertIn("세션 기록 파일을 찾지 못했습니다", run.stderr)

    def test_prepare_with_no_answer_to_correct(self):
        before = self.temp_folders()
        sid, _ = self.session_file(Session().command("/luculent:luculent"))
        out = self.run_ok("prepare", "--session", sid)
        self.assertEqual(out, {"workdir": None, "hookFailures": [], "noLuculentRecords": True})
        self.assertEqual(self.temp_folders(), before)

    def private_repo(self, ignore="evals/private/\n"):
        repo = self.tmp / "비공개 저장소"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=self.env)
        (repo / ".gitignore").write_text(ignore, encoding="utf-8")
        subprocess.run(["git", "config", "--file", str(self.gitconfig), "luculent.privateRepo", str(repo)],
                       check=True, env=self.env)
        return repo

    def test_finish_applies_the_fixes_and_logs_each_one(self):
        repo = self.private_repo()
        final = ("원인 1 표를 보면 됩니다.\n다음 단계로\n  넘어가세요. Run the tests now.\n"
                 "```py\nx = 1\n```\n</details>\n### 가짜 제목")
        sid, path = self.session_file(Session().user("첫 질문입니다").answer("첫 답입니다.")
                                      .user("둘째 질문").answer(final))
        out = self.run_ok("prepare", "--file", path)
        unknown = {"item": "없는 항목", "rule": "없는 문장", "reason": "이유."}
        item_only = {"item": NAMING["item"], "rule": "없는 문장", "reason": "문장을 옮기지 못했다."}
        rule_only = {"item": "없는 항목", "rule": RULE, "reason": "항목을 잘못 옮겼다."}
        self.write_result(out, "```json\n" + json.dumps([
            fix("원인 1 표를 보면", "저장 실패 원인을 모은 표를 보면", NAMING, unknown, item_only, rule_only),
            fix("다음 단계로 넘어가세요.", "다음 단계인 테스트 실행으로 넘어가세요."),
            fix("Run the tests now.", ""),
            fix("원인을 먼저 설명하면", "x"),
            fix("1 표를", "y"),
            fix("됩니다.", "됩니다."),
        ], ensure_ascii=False) + "\n```")
        done = self.run_ok("finish", "--workdir", out["workdir"])
        self.assertEqual((done["fixes"], done["skipped"]), (2, 4))
        self.assertEqual(Path(done["corrected"]).read_text(encoding="utf-8"),
                         "저장 실패 원인을 모은 표를 보면 됩니다.\n다음 단계인 테스트 실행으로 넘어가세요. Run the tests now.\n"
                         "```py\nx = 1\n```\n</details>\n### 가짜 제목")
        log = Path(done["log"])
        self.assertEqual(log.parent, (repo / "evals/private/luculent/logs").resolve())
        self.assertRegex(log.name, r"^\d{4}-\d{2}-\d{2}-\d{4}\.md$")
        text = log.read_text(encoding="utf-8")
        self.assertNotIn(sid, str(log) + text)
        for line in ("- 고친 답변: 세션의 답변 2개 가운데 2번째",
                     "- 고친 곳: 2곳",
                     "- 원래 문장: 「원인 1 표를 보면」\n- 고친 문장: 「저장 실패 원인을 모은 표를 보면」\n"
                     f"- 어긴 지침: 「{RULE}」 — 답변이 지은 이름을 썼다.\n"
                     "- 어긴 지침: 항목을 알 수 없는 지적 — 이유.\n"
                     "- 어긴 지침: 첫 구절이 「버튼은 화면에 표시된 이름으로」인 항목 — 문장을 옮기지 못했다.\n"
                     f"- 어긴 지침: 「{RULE}」 — 항목을 잘못 옮겼다.",
                     "- 원래 문장: 「다음 단계로 넘어가세요.」",
                     "### 적용하지 않은 고침 1 (고친 문장 없음)",
                     "### 적용하지 않은 고침 2 (답변에서 찾지 못함)\n\n- 판정 에이전트가 낸 원래 문장: 원인을 먼저 설명하면\n",
                     "(다른 고친 곳과 겹침)", "(고친 문장이 원래 문장과 같음)"):
            self.assertIn(line, text)
        self.assertNotIn("「원인을 먼저 설명하면」", text)
        # The final answer's own fence, </details> and heading stay inside a longer fence.
        self.assertIn("\n````\n원인 1 표를", text)
        self.assertLess(text.rindex("### 가짜 제목"), text.rindex("\n</details>"))
        self.assertIn("<summary>고친 답변</summary>", text)
        self.assertIn("<summary>원래 최종 답변</summary>", text)
        self.assertTrue(Path(out["workdir"]).exists())
        self.run_ok("cleanup", "--workdir", out["workdir"])
        self.assertFalse(Path(out["workdir"]).exists())
        status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--ignored"],
                                capture_output=True, encoding="utf-8", env=self.env).stdout
        self.assertIn("!! evals/", status)

    def test_finish_saves_nothing_when_nothing_broke_the_guide(self):
        session = Session().user("질문").answer("답입니다.")
        _, path = self.session_file(session)
        out = self.run_ok("prepare", "--file", path)
        self.write_result(out, "[]")
        done = self.run_ok("finish", "--workdir", out["workdir"])
        self.assertEqual((done["log"], done["corrected"], done["fixes"], done["skipped"]), (None, None, 0, 0))
        self.assertFalse(Path(out["workdir"]).exists())
        self.assertFalse((self.config / "luculent").exists())

    def test_finish_logs_fixes_it_could_not_apply(self):
        _, path = self.session_file(Session().user("질문").answer("답입니다. 답입니다."))
        out = self.run_ok("prepare", "--file", path)
        self.write_result(out, [fix("없는 문장", "x"), fix("답입니다.", "답변입니다.")])
        done = self.run_ok("finish", "--workdir", out["workdir"])
        self.assertEqual((done["corrected"], done["fixes"], done["skipped"]), (None, 0, 2))
        self.assertFalse(Path(out["workdir"]).exists())
        text = Path(done["log"]).read_text(encoding="utf-8")
        for line in ("- 고친 곳: 없음", "### 적용하지 않은 고침 1 (답변에서 찾지 못함)",
                     "### 적용하지 않은 고침 2 (답변에 두 번 이상 나옴)",
                     "Luculent 지침 전달 기록이 없다",
                     "지금 설치된 지침(이 답변 전에 본 대화에 전달된 지침 전체가 없다)"):
            self.assertIn(line, text)
        self.assertNotIn("<summary>고친 답변</summary>", text)
        self.assertTrue(done["noLuculentRecords"])

    def test_prepare_refuses_before_judging_when_git_does_not_ignore_the_folder(self):
        repo = self.private_repo(ignore="")
        _, path = self.session_file(Session().user("질문").answer("답입니다."))
        before = self.temp_folders()
        run = self.run_raw("prepare", "--file", path)
        self.assertEqual(run.returncode, 4)
        self.assertIn("로그 문서를 저장하지 않았습니다", run.stderr)
        self.assertEqual(run.stdout, "")
        self.assertFalse((repo / "evals").exists())
        self.assertEqual(self.temp_folders(), before)

    def test_finish_refuses_a_folder_git_stopped_ignoring_after_prepare(self):
        repo = self.private_repo()
        _, path = self.session_file(Session().user("질문").answer("답입니다."))
        out = self.run_ok("prepare", "--file", path)
        self.write_result(out, [fix("답입니다.", "답변입니다.")])
        (repo / ".gitignore").write_text("", encoding="utf-8")
        run = self.run_raw("finish", "--workdir", out["workdir"])
        self.assertEqual(run.returncode, 4)
        self.assertIn("로그 문서를 저장하지 않았습니다", run.stderr)
        self.assertFalse((repo / "evals").exists())
        self.assertTrue(Path(out["workdir"]).exists())
        self.run_ok("cleanup", "--workdir", out["workdir"])
        self.assertFalse(Path(out["workdir"]).exists())

    def test_prepare_refuses_a_private_repo_that_is_not_a_repository_top(self):
        folder = self.tmp / "그냥 폴더"
        folder.mkdir()
        subprocess.run(["git", "config", "--file", str(self.gitconfig), "luculent.privateRepo", str(folder)],
                       check=True, env=self.env)
        _, path = self.session_file(Session().user("질문").answer("답입니다."))
        run = self.run_raw("prepare", "--file", path)
        self.assertEqual(run.returncode, 4)
        self.assertIn("luculent.privateRepo", run.stderr)

    def test_finish_uses_the_default_folder_and_numbers_same_names(self):
        session = Session().user("같은 질문").answer("답입니다.")
        logs = [Path(self.corrected(session, [fix("답입니다.", "답변입니다.")])["log"]) for _ in range(2)]
        self.assertEqual(logs[0].parent, (self.config / "luculent" / "logs").resolve())
        self.assertRegex(logs[0].name, r"^\d{4}-\d{2}-\d{2}-\d{4}\.md$")
        self.assertEqual(logs[1].name, logs[0].name[:-3] + "-2.md")

    def test_finish_log_names_only_the_time_and_keeps_the_whole_input_inside(self):
        question = "이슈 #42(로그 이름) 설명을 다듬어 줘. 독자는 이 이슈를 처음 보는 사람이다.\n둘째 줄도 있다."
        log = Path(self.corrected(Session().user(question).answer("답입니다."), [fix("답입니다.", "답변입니다.")])["log"])
        self.assertRegex(log.name, r"^\d{4}-\d{2}-\d{2}-\d{4}\.md$")
        text = log.read_text(encoding="utf-8")
        self.assertIn(f"## 입력 원문\n\n```\n{question}\n```\n", text)
        self.assertLess(text.index("## 입력 원문"), text.index("## 답변 원문"))

    def test_finish_reports_a_missing_or_broken_result(self):
        _, path = self.session_file(Session().user("질문").answer("답입니다."))
        out = self.run_ok("prepare", "--file", path)
        for content in (None, "판정을 마쳤습니다.", '{"quote": "답입니다."}'):
            with self.subTest(content=content):
                if content is not None:
                    self.write_result(out, content)
                run = self.run_raw("finish", "--workdir", out["workdir"])
                self.assertEqual(run.returncode, 2)
                self.assertIn("판정 결과를 읽지 못했습니다(result.json).", run.stderr)
        self.assertTrue(Path(out["workdir"]).exists())

    def test_finish_log_shows_the_record_the_failure_and_the_old_guide(self):
        s = Session().context("SessionStart", OLD_GUIDE).user("질문입니다")
        s.attach("hook_system_message", content=FAILURE, hookEvent="UserPromptSubmit", hookName="UserPromptSubmit")
        s.answer("답입니다.")
        done = self.corrected(s, [fix("답입니다.", "답변입니다.")])
        text = Path(done["log"]).read_text(encoding="utf-8")
        self.assertEqual(done["hookFailures"], [{"message": FAILURE, "count": 1}])
        for line in (f"- 이 입력에 `UserPromptSubmit` 훅이 보낸 지침: 실패({FAILURE})",
                     "세션에 전달된 지침(지금 설치된 지침과 다르다. 부록)",
                     "- 이 세션의 Luculent 훅 실패: 1회", f"  - `{FAILURE}` 1회",
                     "## 부록. 판정에 쓴 지침", OLD_GUIDE):
            self.assertIn(line, text)
        self.assertRegex(text, r"입력: \d\d:\d\d 질문 「질문입니다」\n")

    def test_finish_writes_the_date_when_a_resumed_session_crosses_days(self):
        s = Session().context("SessionStart", GUIDE).user("첫날 질문").answer("첫날 답입니다.")
        s.clock += timedelta(days=4)
        s.context("SessionStart", GUIDE).user("나흘 뒤 질문").answer("나흘 뒤 답입니다.")
        text = Path(self.corrected(s, [fix("나흘 뒤 답입니다.", "나흘 뒤의 답입니다.")])["log"]).read_text(encoding="utf-8")
        self.assertRegex(text, r"입력: \d{4}-\d\d-\d\d \d\d:\d\d 질문 「나흘 뒤 질문」\n")
        self.assertRegex(text, r"마지막으로 들어온 때: \d{4}-\d\d-\d\d \d\d:\d\d\n")
        self.assertIn("세션에 전달된 지침(지금 설치된 지침과 같다)", text)

    def test_cleanup_only_removes_luculent_temp_folders(self):
        for name in ("other", "luculent-nested"):
            with self.subTest(name=name):
                folder = self.tmp / name
                folder.mkdir()
                run = self.run_raw("cleanup", "--workdir", folder)
                self.assertEqual(run.returncode, 1)
                self.assertTrue(folder.exists())

    def test_file_name_is_the_local_input_time(self):
        at = 1765425600000
        self.assertEqual(call("store.cjs", "fileBase", at), datetime.fromtimestamp(at / 1000).strftime("%Y-%m-%d-%H%M"))


if __name__ == "__main__":
    unittest.main()
