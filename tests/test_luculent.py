import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "luculent"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class LuculentPluginTest(unittest.TestCase):
    def test_marketplaces_point_to_the_versioned_plugin(self):
        for host, marketplace in (
            (".claude-plugin", ".claude-plugin/marketplace.json"),
            (".codex-plugin", ".agents/plugins/marketplace.json"),
        ):
            with self.subTest(host=host):
                entry = next(p for p in load_json(ROOT / marketplace)["plugins"]
                             if p["name"] == "luculent")
                source = entry["source"]
                path = source["path"] if isinstance(source, dict) else source
                self.assertEqual((ROOT / path).resolve(), PLUGIN)
                manifest = load_json(PLUGIN / host / "plugin.json")
                self.assertEqual(manifest["name"], entry["name"])
                self.assertEqual(manifest["version"], "0.1.0")

    @unittest.skipUnless(shutil.which("node"), "Node.js가 설치되어 있지 않습니다")
    def test_registered_commands_deliver_the_guide_from_another_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            installed = Path(tmp) / "installed plugins" / "한국어"
            shutil.copytree(PLUGIN, installed)
            hooks = load_json(installed / "hooks" / "hooks.json")["hooks"]
            guide = (installed / "writing-guide.ko.md").read_text(encoding="utf-8").strip()
            reminder = guide.split("\n\n")[1]
            self.assertIn("사용자에게 보이는", reminder)
            cases = [("SessionStart", source) for source in
                     ("startup", "resume", "clear", "fork", "compact")]
            cases += [("UserPromptSubmit", None), ("SubagentStart", None)]
            for event, source in cases:
                with self.subTest(event=event, source=source):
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
                        env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(installed)},
                        input=json.dumps(payload), capture_output=True, encoding="utf-8",
                        timeout=10,
                    )
                    self.assertEqual(json.loads(run.stdout), {"hookSpecificOutput": {
                        "hookEventName": event,
                        "additionalContext": reminder if event == "UserPromptSubmit" else guide,
                    }})
