"""Agents in one click: the files Claude Code reads in a workspace, the
person's own agents built from blocks, and the page's calls. Nothing here
opens a terminal: the launcher is replaced."""

import json
import unittest
from unittest import mock

from helpers import Sandbox
from test_web import Web
from rocqpacta import agents
from rocqpacta import workspace as wsp


class Blocks(unittest.TestCase):
    def test_an_agent_needs_something_to_work_on(self):
        with self.assertRaises(ValueError):
            agents._clean({"name": "A", "blocks": [{"kind": "step_check"}]})
        with self.assertRaises(ValueError):
            agents._clean({"name": "A", "blocks": [{"kind": "rm -rf"}]})
        with self.assertRaises(ValueError):
            agents._clean({"name": "", "blocks": [{"kind": "target_admitted"}]})

    def test_blocks_become_instructions_in_order(self):
        a = agents._clean({"name": "Close it", "blocks": [
            {"kind": "target_file", "file": "theories/A.v"}, {"kind": "step_retry", "times": 99},
            {"kind": "step_check"}, {"kind": "rule_axiom"}]})
        self.assertEqual(a["id"], "close-it")
        self.assertEqual(a["blocks"][1]["times"], 20)            # kept within bounds
        text = agents.instructions(a)
        self.assertIn("`theories/A.v`", text)
        self.assertLess(text.index("up to 20 times"), text.index("rocq_check"))
        self.assertIn("## Rules", text)
        unset = agents.instructions(agents._clean({"name": "B", "blocks": [{"kind": "target_file"}]}))
        self.assertIn("the file you are pointed at", unset)
        self.assertNotIn("``", unset)

    def test_every_template_is_a_valid_agent(self):
        for t in agents.TEMPLATES:
            agents._clean(t)
            self.assertTrue(agents.subagent_md(t).startswith("---\n# rocq-pacta"))


class Page(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox(self)
        self.web = Web(self, self.sb.project)

    def test_one_click_sets_claude_code_up_in_a_workspace(self):
        with mock.patch.object(agents, "find_claude", return_value="/usr/local/bin/claude"), \
             mock.patch.object(agents, "launch", return_value={"launched": True, "command": "cd x && claude"}) as opened:
            status, out = self.web.request("/api/agents/claude", {})
        self.assertEqual(status, 200, out)
        self.assertTrue(out["launched"])
        ws = wsp.open_workspace(self.sb.project, out["workspace"])
        servers = json.loads((ws.path / ".mcp.json").read_text())["mcpServers"]
        self.assertIn("--workspace", servers["rocq-pacta"]["args"])
        rules = (ws.path / "CLAUDE.md").read_text()
        self.assertIn("Example.Spec", rules)                                   # this project's spec
        self.assertTrue((ws.path / ".claude" / "agents" / "fill-admitted.md").is_file())
        self.assertEqual(json.loads((ws.path / ".claude" / "settings.json").read_text())["permissions"]["allow"],
                         ["mcp__rocq-pacta"])
        opened.assert_called_once()
        # The gate does not see any of it: the workspace has no changes.
        self.assertEqual(wsp.changes(ws), [])
        listing = self.web.request("/api/workspaces")[1]
        self.assertTrue(listing["workspaces"][0]["claude"])

    def test_without_claude_code_the_page_says_how_to_install_it(self):
        with mock.patch.object(agents, "find_claude", return_value=None):
            status, out = self.web.request("/api/agents/claude", {})
            listing = self.web.request("/api/workspaces")[1]
        self.assertEqual(status, 200, out)
        self.assertFalse(out["launched"])
        self.assertIn("install.sh", out["install"])
        self.assertIsNone(listing["claude"]["path"])

    def test_an_agent_is_saved_written_for_claude_and_run(self):
        with mock.patch.object(agents, "find_claude", return_value="/usr/local/bin/claude"), \
             mock.patch.object(agents, "launch", return_value={"launched": False, "command": "cd x && claude"}) as opened:
            ws = self.web.request("/api/agents/claude", {"open": False})[1]["workspace"]
            status, saved = self.web.request("/api/agents/save", {"agent": {
                "name": "Close sort lemmas", "blocks": [{"kind": "target_admitted"}, {"kind": "step_submit"}]}})
            self.assertEqual(status, 200, saved)
            path = wsp.open_workspace(self.sb.project, ws).path / ".claude" / "agents" / "close-sort-lemmas.md"
            self.assertIn("trust_submit", path.read_text())
            status, ran = self.web.request("/api/agents/run", {"workspace": ws, "agent": "close-sort-lemmas"})
            self.assertEqual(status, 200, ran)
            self.assertIn("close-sort-lemmas subagent", opened.call_args[0][2])
            bad = self.web.request("/api/agents/save", {"agent": {"name": "x", "blocks": []}})
            self.assertEqual(bad[0], 400)
            self.web.request("/api/agents/delete", {"id": "close-sort-lemmas"})
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()


class Tools(unittest.TestCase):
    """The extra tools: enabling needs an install, enabled ones reach
    .mcp.json, and a private install builds its own environment. The install
    here uses a package made on the spot: nothing is downloaded."""

    def setUp(self):
        import tempfile, shutil
        from pathlib import Path
        from test_deps import setenv
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        setenv(self, ROCQ_PACTA_CACHE=str(self.dir / "cache"))
        self.root = self.dir / "proj"
        self.root.mkdir()

    def fake_tool(self):
        pkg = self.dir / "fakemcp"
        (pkg / "fakemcp").mkdir(parents=True)
        (pkg / "fakemcp" / "__init__.py").write_text("def main():\n    print('ok')\n")
        (pkg / "setup.py").write_text(
            "from setuptools import setup\nsetup(name='fakemcp', version='0.1', packages=['fakemcp'],"
            " entry_points={'console_scripts': ['fake-mcp=fakemcp:main']})\n")
        return {"id": "fake", "name": "fake", "kind": "python", "python": (3, 9), "pip": str(pkg),
                "run": ["fake-mcp", "mcp"]}

    def test_a_tool_installs_into_its_own_environment_and_reaches_claude(self):
        import sys
        tool = self.fake_tool()
        venv = agents._venv(tool)
        plan = {"python": sys.executable, "venv": str(venv),
                "commands": [[sys.executable, "-m", "venv", str(venv)],
                             [str(venv / "bin" / "python"), "-m", "pip", "install", "--no-index",
                              "--no-build-isolation", tool["pip"]]]}
        lines = []
        with mock.patch.object(agents, "install_plan", return_value=plan), \
             mock.patch.object(agents, "CATALOG", [tool]):
            with self.assertRaises(ValueError):
                agents.set_enabled(self.root, "fake", True)           # not installed yet
            self.assertEqual(agents.install_python(tool, lines.append), 0, "\n".join(lines))
            self.assertTrue(agents.tool_status(tool, {})["installed"])
            agents.set_enabled(self.root, "fake", True)
            servers = agents.extra_servers(self.root)
            self.assertTrue(servers["fake"]["args"][-1] == "mcp")
            self.assertIn(str(venv / "bin" / "fake-mcp"), [servers["fake"]["command"]] + servers["fake"]["args"])
            agents.uninstall(tool)
            self.assertEqual(agents.extra_servers(self.root), {})       # gone, so not offered to Claude

    def test_the_catalog_says_what_each_tool_is(self):
        view = agents.catalog_view(self.root)
        for t in view["tools"]:
            for key in ("name", "by", "url", "license", "what", "rocq"):
                self.assertTrue(t.get(key), (t["id"], key))
            if t["kind"] in ("manual", "claude"):
                self.assertTrue(t["commands"] and t["why"], t["id"])
        self.assertTrue(all(n["why"] for n in view["not_here"]))
