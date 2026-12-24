import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "hooks" / "review-log.cjs"
HOOKS = ROOT / "plugins" / "luculent" / "hooks" / "claude-code-hooks.json"
AGENT_ID = "ad4e57a286323dc04"


def assistant(*blocks):
    return {"type": "assistant", "timestamp": "2026-12-24T02:31:00.000Z",
            "message": {"role": "assistant", "content": list(blocks)}}


def tool(name, tool_id, **tool_input):
    return {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}


def result(tool_id, content, **extra):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tool_id, "content": content, **extra}]}}


@unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
class ReviewLogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "비공개 저장소"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / ".gitignore").write_text("evals/private/\n", encoding="utf-8")
        self.gitconfig = self.tmp / "gitconfig"
        self.configure(self.repo)
        self.config = self.tmp / "claude"
        self.session = self.config / "projects" / "C--work" / "11111111-2222.jsonl"
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": str(self.gitconfig),
                    "CLAUDE_CONFIG_DIR": str(self.config), "CLAUDE_PLUGIN_ROOT": str(ROOT)}
        self.logs = self.repo / "evals" / "private" / "nisaba" / "reviews"

    def configure(self, repo):
        value = f'[luculent]\n\tprivateRepo = "{repo.as_posix()}"\n' if repo else ""
        self.gitconfig.write_text(value, encoding="utf-8")

    def write(self, path, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    def review(self, *ending, agent="nisaba:cold-reader", agent_id=AGENT_ID, hands_over=False):
        """A session that loaded a skill and then ran one review agent."""
        reminder = "<system-reminder>call SubagentHandback({message: <your full report>})</system-reminder>"
        self.write(self.session, [
            {"type": "user", "message": {"content": "<command-name>/nisaba:write-explainer</command-name>"}},
            assistant(tool("Skill", "s1", skill="writing-for-first-time-readers")),
            assistant(tool("Agent", "call-1", subagent_type=agent)),
            assistant(tool("Skill", "s2", skill="later-skill")),
        ])
        transcript = self.session.with_suffix("") / "subagents" / f"agent-{agent_id}.jsonl"
        self.write(transcript, [
            {"type": "user", "timestamp": "2026-12-24T02:30:00.000Z", "cwd": "C:\\work",
             "message": {"role": "user", "content": "## 독자 요약서\n- 누구: 신입"}},
            *([{"type": "user", "isMeta": True, "message": {"role": "user", "content": reminder}}] if hands_over else []),
            assistant(tool("Read", "r1", file_path="C:\\work\\page.md")),
            result("r1", "1\t# 점검\n2\t```sh\n3\trun\n4\t```\n"),
            *ending,
        ])
        transcript.with_suffix(".meta.json").write_text(json.dumps({
            "agentType": agent, "description": "독자 검토 1회차", "toolUseId": "call-1",
            "model": "claude-opus-5-6"}, ensure_ascii=False), encoding="utf-8")
        return transcript

    def hook(self, transcript, agent="nisaba:cold-reader", message="", agent_id=AGENT_ID):
        command = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["SubagentStop"][0]["hooks"][0]["command"]
        return subprocess.run(command, shell=True, cwd=self.tmp, env=self.env, capture_output=True,
                              encoding="utf-8", timeout=20, input=json.dumps({
                                  "hook_event_name": "SubagentStop", "agent_type": agent, "agent_id": agent_id,
                                  "agent_transcript_path": str(transcript), "transcript_path": str(self.session),
                                  "last_assistant_message": message}))

    def saved(self):
        return sorted(self.logs.rglob("*.md")) if self.logs.exists() else []

    def test_hook_runs_only_for_the_two_review_agents(self):
        group, = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["SubagentStop"]
        for name in ("nisaba:cold-reader", "nisaba:rubric-reviewer"):
            self.assertRegex(name, group["matcher"])
        for name in ("nisaba:guide-checker", "other-nisaba:cold-reader", "nisaba:cold-reader-2", ""):
            self.assertIsNone(re.search(group["matcher"], name), name)
        # Codex has no such agents, and changing its hooks asks the user to trust them again.
        self.assertNotIn("SubagentStop", (HOOKS.parent / "hooks.json").read_text(encoding="utf-8"))

    def test_plain_report_is_saved_with_the_request_and_the_text_read(self):
        report = "- 위치: 점검 / 「run」"
        run = self.hook(self.review(assistant({"type": "text", "text": report})), message=report)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        log, = self.saved()
        self.assertEqual(log.parent.name, "cold-reader")
        self.assertRegex(log.name, r"^2026-12-24-\d{4}-ad4e57a2\.md$")
        text = log.read_text(encoding="utf-8")
        for needle in (report, "- 누구: 신입", "독자 검토 1회차", "C:\\work\\page.md", "claude-opus-5-6",
                       "nisaba:write-explainer, writing-for-first-time-readers", "# 점검\n```sh\nrun\n```"):
            self.assertIn(needle, text)
        self.assertNotIn("later-skill", text)

    def test_report_sent_through_handback_is_saved(self):
        # Half of the 2026-11-23~12-24 runs sent the report this way. The hook's last message then
        # holds only the closing text.
        transcript = self.review(assistant({"type": "text", "text": "인용을 확인합니다."}),
                                 assistant(tool("SubagentHandback", "h1", message="막힘 없음 — 전달한 보고")),
                                 hands_over=True)
        self.hook(transcript, message="인용을 확인합니다.")
        text = self.saved()[0].read_text(encoding="utf-8")
        self.assertIn("막힘 없음 — 전달한 보고", text)
        self.assertNotIn("인용을 확인합니다.", text)
        self.assertNotIn("your full report", text)

    def test_hook_waits_for_a_handback_that_is_written_late(self):
        # Most of these agents end with no closing text at all, and some with a text that is not the report.
        for closing in ("", "인용을 확인합니다."):
            with self.subTest(closing=closing):
                shutil.rmtree(self.logs, ignore_errors=True)
                ending = [assistant({"type": "text", "text": closing})] if closing else []
                transcript = self.review(*ending, hands_over=True)
                late = json.dumps(assistant(tool("SubagentHandback", "h1", message="늦게 적힌 보고")), ensure_ascii=False)

                def append():
                    with open(transcript, "a", encoding="utf-8") as f:
                        f.write(late + "\n")

                timer = threading.Timer(1.2, append)
                timer.start()
                self.hook(transcript, message=closing)
                timer.join()
                self.assertIn("늦게 적힌 보고", self.saved()[0].read_text(encoding="utf-8"))

    def test_last_message_is_used_when_the_transcript_is_behind(self):
        self.hook(self.review(), message="아직 기록 파일에 없는 보고")
        self.assertIn("아직 기록 파일에 없는 보고", self.saved()[0].read_text(encoding="utf-8"))

    def test_rubric_review_lists_the_files_without_copying_them(self):
        agent = "nisaba:rubric-reviewer"
        self.hook(self.review(assistant({"type": "text", "text": "🔴 0"}), agent=agent), agent, "🔴 0")
        log, = self.saved()
        self.assertEqual(log.parent.name, "rubric-reviewer")
        text = log.read_text(encoding="utf-8")
        self.assertIn("C:\\work\\page.md", text)
        self.assertNotIn("# 점검", text)

    def test_nothing_is_saved_without_the_setting_a_report_or_a_review_agent(self):
        done = assistant({"type": "text", "text": "보고"})
        self.assertEqual(self.hook(self.review(), message="").stdout, "")
        self.assertEqual(self.hook(self.review(done), "other:agent", "보고").stdout, "")
        self.configure(None)
        run = self.hook(self.review(done), message="보고")
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        self.assertEqual(self.saved(), [])
        self.assertFalse((self.config / "nisaba").exists())

    def test_refused_save_is_reported_and_never_blocks_the_agent(self):
        (self.repo / ".gitignore").write_text("", encoding="utf-8")
        run = self.hook(self.review(assistant({"type": "text", "text": "보고"})), message="보고")
        self.assertEqual(run.returncode, 0)
        notice = json.loads(run.stdout)
        self.assertEqual(list(notice), ["systemMessage"])
        self.assertIn("무시하지 않습니다", notice["systemMessage"])
        self.assertEqual(self.saved(), [])

    def test_past_sessions_are_saved_once(self):
        transcript = self.review(assistant({"type": "text", "text": "지난 보고"}))
        self.hook(transcript, message="지난 보고")
        self.review(agent_id="b0000000interrupted")
        for _ in range(2):
            run = subprocess.run(["node", str(SCRIPT), "--past-sessions"], env=self.env, check=True,
                                 capture_output=True, encoding="utf-8", timeout=20)
            self.assertEqual(json.loads(run.stdout), {"saved": 1, "noReport": 1, "failed": 0,
                                                      "dir": str(self.logs.resolve())})
        self.assertEqual(len(self.saved()), 1)


if __name__ == "__main__":
    unittest.main()
