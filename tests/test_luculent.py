import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_layout import frontmatter


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "luculent"
FEEDBACK_SKILL = PLUGIN / "skills" / "feedback"
# Codex installs plugins/luculent as its own plugin and has trusted this exact string since 0.1.0.
CODEX_COMMAND = "node -e \"require(require('node:path').join(process.env.CLAUDE_PLUGIN_ROOT, 'hooks', 'context.cjs'))\""
# Claude Code installs the repository as Nisaba, so its plugin root is two folders above plugins/luculent.
CLAUDE_COMMAND = ("node -e \"require(require('node:path').join(process.env.CLAUDE_PLUGIN_ROOT, "
                  "'plugins', 'luculent', 'hooks', 'context.cjs'))\"")
HOOK_EVENTS = {"SessionStart", "UserPromptSubmit", "SubagentStart"}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class LuculentPluginTest(unittest.TestCase):
    def test_claude_marketplace_lists_only_nisaba(self):
        catalog = load_json(ROOT / ".claude-plugin/marketplace.json")
        self.assertEqual([p["name"] for p in catalog["plugins"]], ["nisaba"])
        self.assertIs(catalog["forceRemoveDeletedPlugins"], True)
        nisaba = load_json(ROOT / ".claude-plugin/plugin.json")
        self.assertNotIn("dependencies", nisaba)
        self.assertEqual(nisaba["version"], "0.6.5")
        self.assertFalse((PLUGIN / ".claude-plugin").exists())

    def test_nisaba_manifest_loads_luculent(self):
        nisaba = load_json(ROOT / ".claude-plugin/plugin.json")
        self.assertEqual(nisaba["skills"], ["./plugins/luculent/skills/"])
        self.assertEqual(nisaba["hooks"], "./plugins/luculent/hooks/claude-code-hooks.json")
        # Listing agents replaces Claude Code's default agents/ folder, so every agent file in
        # agents/ and plugins/luculent/agents/ must be listed.
        agents = {f"./{folder}/{f}" for folder in ("agents", "plugins/luculent/agents")
                  for f in os.listdir(ROOT / folder) if f.endswith(".md")}
        self.assertEqual(set(nisaba["agents"]), agents)
        for path in nisaba["skills"] + nisaba["agents"] + [nisaba["hooks"]]:
            self.assertTrue(path.startswith("./") and (ROOT / path).exists(), path)

    def test_codex_marketplace_points_to_luculent(self):
        entry = next(p for p in load_json(ROOT / ".agents/plugins/marketplace.json")["plugins"]
                     if p["name"] == "luculent")
        self.assertEqual((ROOT / entry["source"]["path"]).resolve(), PLUGIN)
        manifest = load_json(PLUGIN / ".codex-plugin/plugin.json")
        self.assertEqual(manifest["name"], "luculent")
        self.assertEqual(manifest["version"], load_json(ROOT / ".claude-plugin/plugin.json")["version"])
        self.assertTrue((PLUGIN / manifest["skills"] / "feedback" / "SKILL.md").is_file())

    def test_codex_hook_command_is_unchanged(self):
        for name, command in (("hooks.json", CODEX_COMMAND), ("claude-code-hooks.json", CLAUDE_COMMAND)):
            with self.subTest(file=name):
                hooks = load_json(PLUGIN / "hooks" / name)
                self.assertEqual(list(hooks), ["hooks"])
                # tests/test_review_log.py covers the hook only Claude Code has.
                review = {"SubagentStop"} if name == "claude-code-hooks.json" else set()
                self.assertEqual(set(hooks["hooks"]), HOOK_EVENTS | review)
                for event in HOOK_EVENTS:
                    groups = hooks["hooks"][event]
                    self.assertEqual([h["command"] for g in groups for h in g["hooks"]], [command])

    @unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
    def test_registered_commands_deliver_the_guide_from_another_project(self):
        layouts = (("codex", Path(), "hooks.json"),
                   ("claude-code", Path("plugins", "luculent"), "claude-code-hooks.json"))
        for host, inside, hook_file in layouts:
            with self.subTest(host=host), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "installed plugins" / "한국어"
                shutil.copytree(PLUGIN, root / inside)
                hooks = load_json(root / inside / "hooks" / hook_file)["hooks"]
                guide = (root / inside / "writing-guide.ko.md").read_text(encoding="utf-8").strip()
                reminder = guide.split("\n\n")[1]
                self.assertIn("사용자에게 보이는", reminder)
                for term in ("에이전트가 지은 이름", "번호가 있으면", "번호가 없으면", "문단 첫 구절"):
                    self.assertIn(term, reminder)
                cases = [("SessionStart", source) for source in
                         ("startup", "resume", "clear", "fork", "compact")]
                cases += [("UserPromptSubmit", None), ("SubagentStart", None)]
                for event, source in cases:
                    with self.subTest(host=host, event=event, source=source):
                        group, = hooks[event]
                        self.assertNotIn("matcher", group)
                        handler, = group["hooks"]
                        self.assertEqual(handler["type"], "command")
                        payload = {"hook_event_name": event}
                        if source:
                            payload["source"] = source
                        if event == "UserPromptSubmit":
                            payload["prompt"] = "무엇이 달라졌어?"
                        run = subprocess.run(
                            handler["command"], shell=True, cwd=tmp, check=True,
                            env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(root), "LUCULENT_DISABLE_GUIDE": "0"},
                            input=json.dumps(payload), capture_output=True, encoding="utf-8",
                            timeout=10,
                        )
                        self.assertEqual(json.loads(run.stdout), {"hookSpecificOutput": {
                            "hookEventName": event,
                            "additionalContext": reminder if event == "UserPromptSubmit" else guide,
                        }})

    def test_versions_file_lists_every_guide_and_this_version(self):
        guides = load_json(PLUGIN / "writing-guide-versions.json")["guides"]
        guide = (PLUGIN / "writing-guide.ko.md").read_text(encoding="utf-8").strip()
        title, first = guide.split("\n\n")[:2]
        version = load_json(ROOT / ".claude-plugin/plugin.json")["version"]
        current = [g for g in guides if g["title"] == title and g["firstParagraph"] == first]
        self.assertEqual(len(current), 1)
        self.assertIn(version, current[0]["versions"])
        old = next(g for g in guides if "0.1.0" in g["versions"])
        self.assertTrue(old["firstParagraph"].startswith(
            "에이전트는 사용자에게 보이는 첫 문장부터 진행 알림, 질문, 오류 설명,"))
        self.assertNotEqual(old["firstParagraph"], first)
        listed = [v for g in guides for v in g["versions"]]
        self.assertEqual(len(listed), len(set(listed)))

    @unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
    def test_hook_failures_are_reported_in_korean(self):
        command = load_json(PLUGIN / "hooks/hooks.json")["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        with tempfile.TemporaryDirectory() as tmp:
            installed = Path(tmp) / "installed plugins" / "한국어"
            shutil.copytree(PLUGIN, installed)
            guide_file = installed / "writing-guide.ko.md"

            def run(stdin, disabled="0"):
                return subprocess.run(
                    command, shell=True, cwd=tmp, timeout=10, input=stdin, capture_output=True,
                    encoding="utf-8",
                    env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(installed), "LUCULENT_DISABLE_GUIDE": disabled})

            guide_file.unlink()
            for event in ("SessionStart", "UserPromptSubmit"):
                with self.subTest(event=event, guide="missing"):
                    result = run(json.dumps({"hook_event_name": event}))
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
                    message = json.loads(result.stdout)["systemMessage"]
                    self.assertTrue(message.startswith("Luculent: 작성 지침 파일을 읽지 못해"), message)
                    self.assertIn("ENOENT", message)
            with self.subTest(event="SubagentStart", guide="missing"):
                result = run(json.dumps({"hook_event_name": "SubagentStart", "agent_type": "Explore"}))
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                line, = result.stderr.strip().splitlines()
                self.assertTrue(line.startswith("Luculent:"), line)
                self.assertIn("ENOENT", line)
            with self.subTest(input="not json"):
                result = run("not json")
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                message = json.loads(result.stdout)["systemMessage"]
                self.assertTrue(message.startswith("Luculent: Claude Code가 보낸 훅 정보를 읽지 못해"), message)
            with self.subTest(disabled=True):
                result = run("not json", disabled="1")
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

            guide_file.write_text("# 제목만 있는 지침\n", encoding="utf-8")
            with self.subTest(guide="one paragraph"):
                result = run(json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": "질문"}))
                message = json.loads(result.stdout)["systemMessage"]
                self.assertTrue(message.startswith("Luculent: 작성 지침 파일의 형식이 달라"), message)
            # Only the per-prompt reminder needs the opening paragraph; the full guide still goes out.
            for event in ("SessionStart", "SubagentStart"):
                with self.subTest(event=event, guide="one paragraph"):
                    result = run(json.dumps({"hook_event_name": event}))
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
                    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
                    self.assertEqual(context, "# 제목만 있는 지침")

    @unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
    def test_guide_is_silent_for_cold_reader_and_when_turned_off(self):
        hooks = load_json(PLUGIN / "hooks/hooks.json")["hooks"]
        guide = (PLUGIN / "writing-guide.ko.md").read_text(encoding="utf-8").strip()
        silent = ("nisaba:cold-reader", "nisaba:guide-checker", "luculent:guide-checker")
        for event, groups in hooks.items():
            for agent, disabled in (("nisaba:cold-reader", False), ("nisaba:guide-checker", False),
                                    ("luculent:guide-checker", False),
                                    ("nisaba:rubric-reviewer", True),
                                    ("nisaba:rubric-reviewer", False), ("other:cold-reader", False)):
                with self.subTest(event=event, agent=agent, disabled=disabled):
                    payload = {"hook_event_name": event, "agent_type": agent}
                    result = subprocess.run(
                        groups[0]["hooks"][0]["command"], shell=True, check=True, timeout=10,
                        env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(PLUGIN),
                             "LUCULENT_DISABLE_GUIDE": "1" if disabled else "0"},
                        input=json.dumps(payload), capture_output=True, encoding="utf-8",
                    )
                    if disabled or agent in silent:
                        self.assertEqual(result.stdout, "")
                    else:
                        expected = guide.split("\n\n")[1] if event == "UserPromptSubmit" else guide
                        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"], expected)

    def test_luculent_skill_runs_only_when_called_and_shows_the_corrected_answer(self):
        skill = (PLUGIN / "skills/luculent/SKILL.md").read_text(encoding="utf-8")
        fm = frontmatter(skill)
        self.assertEqual(fm["name"], "luculent")
        # With disable-model-invocation, Claude Code refuses the Skill call on every later message that
        # does not hold the name, so a request for every answer stopped working (2026-12-24 session).
        # The description is what keeps Claude from running it without a request.
        self.assertNotIn("disable-model-invocation", fm)
        self.assertIn("요청이 없었으면 실행하지 않는다", fm["description"])
        self.assertEqual(fm["argument-hint"], '"[세션 기록 파일 경로]"')
        for needle in ("node --version", '--session "${CLAUDE_SESSION_ID}"', "$ARGUMENTS",
                       '"${CLAUDE_SKILL_DIR}/scripts/luculent.cjs" prepare',
                       'subagent_type: "nisaba:guide-checker"', "finish --workdir", "cleanup --workdir",
                       "Claude Code 세션에서만", '"corrected"', "글자 그대로", "로그 문서는 저장하지 않았다"):
            self.assertIn(needle, skill)
        self.assertNotIn("batches", skill)
        # Nisaba carries this skill in Claude Code, so the plugin root is no longer the Luculent folder.
        self.assertNotIn("${CLAUDE_PLUGIN_ROOT}", skill)
        self.assertNotIn("luculent:guide-checker", skill)
        agent = frontmatter((PLUGIN / "agents/guide-checker.md").read_text(encoding="utf-8"))
        self.assertEqual((agent["name"], agent["tools"], agent["omitClaudeMd"]), ("guide-checker", "Read", "true"))

    def test_luculent_skill_for_every_answer_checks_a_draft_before_showing_it(self):
        # 2026-12-23 log: asked to answer through /luculent every time, Claude built a fake session file
        # from its draft because the script could only judge an answer already in the session.
        skill = (PLUGIN / "skills/luculent/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("답변마다", frontmatter(skill)["description"])
        for needle in ("그만하라고 할 때까지", "Skill 도구로 이 스킬을 다시 실행한다",
                       "답변마다 `/luculent`를 쓰라고", '--session "${CLAUDE_SESSION_ID}" --draft "<초안 경로>"',
                       "세션 기록 파일을 만들지 않는다", "초안의 내용을 미리 보이지 않는다",
                       "초안을 글자 그대로 보인다", "새 판정을 시작하지 않는다"):
            self.assertIn(needle, skill)

    def test_luculent_skill_keeps_the_report_on_an_earlier_answer_apart(self):
        # Claude once ran cleanup in the same command as finish, which removed the corrected answer
        # before it was shown (2026-12-23 log).
        skill = (PLUGIN / "skills/luculent/SKILL.md").read_text(encoding="utf-8")
        for needle in ("보고만 쓴다", "`finish`와 같은 명령에 `cleanup`을 잇지 않는다",
                       # A result that comes while Claude is still answering stays in that answer, so
                       # the answer has to be the last thing Claude writes there (2026-12-23 log).
                       "아직 그 입력에 답하는 도중에 판정 결과를 받으면", "마지막 글은 그 입력에 대한 답으로",
                       # A block of text ends only at a tool call, and step 5 runs cleanup before the
                       # report: a report written mid-answer needs cleanup after it to stay apart.
                       "보고를 쓴 뒤에 `cleanup`을 실행하고"):
            self.assertIn(needle, skill)

    def test_luculent_docs_say_one_request_covers_every_later_answer(self):
        docs = (ROOT / "docs/skills/luculent.md").read_text(encoding="utf-8")
        readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
        for text in (docs, readme):
            self.assertIn("이제부터 답변마다 /nisaba:luculent 써 줘", text)
            self.assertNotIn("앞뒤에 공백을 두고", text)
        for needle in ("한 번만 요청하면", "그만하라고 할 때까지"):
            self.assertIn(needle, docs)

    def test_guide_checker_adds_only_titles_copied_from_the_document(self):
        # A list the answer wrote to introduce a page is not the page's titles (2026-12-14 log).
        agent = (PLUGIN / "agents/guide-checker.md").read_text(encoding="utf-8")
        for needle in ("절·단계·그림의 제목", "문서에서 그대로 옮겼다고 드러난 제목",
                       "소개하려고 쓴 목록이나 요약", "`fix`를 빈 문자열로 둔다"):
            self.assertIn(needle, agent)


@unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
class FeedbackTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        self.transcript = "PRIVATE_PROJECT_91 user@example.com"
        (self.workspace / "private.log").write_text(self.transcript, encoding="utf-8")
        self.sent = self.workspace / "calls.jsonl"
        self.mock = self.workspace / "fake-github.cjs"
        self.mock.write_text("""
const fs = require('node:fs');
require('node:child_process').execFileSync = (cmd, args, options) => {
  fs.appendFileSync('calls.jsonl', JSON.stringify({cmd, args, data: JSON.parse(options.input)}) + '\\n');
  return process.env.FEEDBACK_TEST_RESPONSE ?? '{"number":7}';
};
""", encoding="utf-8")

    def run_feedback(self, *args, stdin="", response='{"number":7}'):
        return subprocess.run(
            ["node", "--require", str(self.mock), str(FEEDBACK_SKILL / "scripts" / "feedback.cjs"), *args],
            input=stdin, cwd=self.workspace, capture_output=True, encoding="utf-8", timeout=8,
            env={**os.environ, "FEEDBACK_TEST_RESPONSE": response},
        )

    def calls(self):
        return [json.loads(line) for line in self.sent.read_text(encoding="utf-8").splitlines()]

    def test_preview_matches_sent_issue_and_raw_context_is_not_forwarded(self):
        args = ["interface", "internal-name", "not-found"]
        preview = self.run_feedback("preview", *args)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertFalse(self.sent.exists())
        run = self.run_feedback("send", *args, stdin=self.transcript)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), "https://github.com/XsQuare01/nisaba/issues/7")
        call, = self.calls()
        self.assertEqual(call["cmd"], "gh")
        self.assertEqual(call["args"], ["api", "--hostname", "github.com", "--method", "POST",
                                        "repos/XsQuare01/nisaba/issues", "--input", "-"])
        title, body = preview.stdout.strip().split("\n\n")
        self.assertEqual(call["data"], {"title": title, "body": body})
        self.assertNotIn(self.transcript, body)
        self.assertNotIn(str(self.workspace), body)

    def test_invalid_arguments_and_raw_reviewed_content_stay_local(self):
        for args, stdin in [
            (["send", "reply", self.transcript], ""),
            (["send", "reply", "unsupported", "corrected", self.transcript], ""),
            (["send-reviewed"], self.transcript),
            (["send-reviewed"], "로그 내용\n두 번째 줄"),
            (["send-reviewed"], "https://example.com/private"),
            (["send-reviewed"], "경로 C:\\private\\report.txt"),
        ]:
            with self.subTest(args=args, stdin=stdin):
                run = self.run_feedback(*args, stdin=stdin)
                self.assertNotEqual(run.returncode, 0)
                self.assertNotIn(self.transcript, run.stderr)
                self.assertFalse(self.sent.exists())

    def test_reviewed_paragraph_is_sent_verbatim(self):
        paragraph = "에이전트가 두 사람의 서로 다른 요청을 한 사람의 요청처럼 설명했다."
        run = self.run_feedback("send-reviewed", stdin=paragraph)
        self.assertEqual(run.returncode, 0, run.stderr)
        call, = self.calls()
        self.assertEqual(call["data"], {"title": "[Luculent] 답변 작성 피드백", "body": paragraph})

    def test_uncertain_response_does_not_repeat_post_or_claim_success(self):
        run = self.run_feedback("send", "reply", "unsupported", response="incomplete")
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(run.stdout, "")
        self.assertEqual(len(self.calls()), 1)

    def configure_private_repo(self):
        repo = self.workspace / "local checkout"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        config = self.workspace / "gitconfig"
        env = {**os.environ, "GIT_CONFIG_GLOBAL": str(config)}
        subprocess.run(["git", "config", "--global", "luculent.privateRepo", str(repo)], env=env, check=True)
        (repo / ".gitignore").write_text("evals/private/\n", encoding="utf-8")
        return repo, env

    @unittest.skipUnless(shutil.which("powershell.exe"), "Windows PowerShell 5.1이 필요합니다")
    def test_powershell_feedback_pipelines_preserve_korean(self):
        repo, env = self.configure_private_repo()
        paragraph = "에이전트가 신청서와 승인서에 같은 이름을 붙였다."
        example = {"sentence": "3.2의 저장", "feedback": "어느 문단을 말하나요?"}
        # Use the documented setup in a fresh shell, just as each agent tool call would.
        instructions = (FEEDBACK_SKILL / "SKILL.md").read_text(encoding="utf-8")
        setup = instructions.split("```powershell\n", 1)[1].split("\n```", 1)[0]
        env.update(FEEDBACK_MOCK=str(self.mock), FEEDBACK_SCRIPTS=str(FEEDBACK_SKILL / "scripts"))
        for payload, command in [
            (paragraph, 'node --require "$env:FEEDBACK_MOCK" "$env:FEEDBACK_SCRIPTS/feedback.cjs" send-reviewed'),
            (json.dumps(example, ensure_ascii=False), 'node "$env:FEEDBACK_SCRIPTS/keep-example.cjs"'),
        ]:
            script = f"{setup}\n$env:FEEDBACK_INPUT | {command}\nexit $LASTEXITCODE"
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                           env={**env, "FEEDBACK_INPUT": payload}, cwd=self.workspace, capture_output=True,
                           check=True, timeout=15)
        call, = self.calls()
        self.assertEqual(call["data"]["body"], paragraph)
        file, = (repo / "evals/private/luculent/examples").glob("*.json")
        self.assertEqual(load_json(file), example)

    def test_private_example_is_ignored_and_independent_from_publication(self):
        repo, env = self.configure_private_repo()
        command = ["node", str(FEEDBACK_SKILL / "scripts" / "keep-example.cjs")]
        example = {"sentence": self.transcript, "feedback": "어느 절인지 밝혀 주세요."}
        def run():
            return subprocess.run(command, input=json.dumps(example), capture_output=True,
                                  cwd=self.workspace, encoding="utf-8", env=env, timeout=10)

        for _ in range(2):
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(self.transcript, result.stdout + result.stderr)
        file, = (repo / "evals/private/luculent/examples").glob("*.json")
        self.assertEqual(load_json(file), example)
        self.assertFalse(self.sent.exists())
        (repo / ".gitignore").write_text("", encoding="utf-8")
        example["sentence"] = "Another private sentence"
        self.assertNotEqual(run().returncode, 0)
        self.assertEqual(list(file.parent.glob("*.json")), [file])
