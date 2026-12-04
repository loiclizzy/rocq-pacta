"""What used to need the command line and now also runs from the page:
mutation testing, agent workspaces and the gate, and the git check."""

import json
import subprocess
import time
import unittest

from helpers import HAVE_ROCQ, Sandbox
from test_web import Web

THEOREM = "Example.Check.sort_correct"


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Workspaces(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox(self)
        self.web = Web(self, self.sb.project)
        self.web.ready()

    def test_create_check_submit_and_connect(self):
        web = self.web
        listing = web.request("/api/workspaces")[1]
        self.assertEqual(listing["workspaces"], [])
        # What an agent may change is said before anything is set up, from trust.json.
        self.assertEqual(listing["rules"]["spec_modules"], ["Example.Spec", "Example.Check"])
        self.assertIn("theories/SortProofs.v", listing["rules"]["agent_paths"])
        self.assertEqual(web.request("/api/workspaces/new", {"name": "bot"}, token=None)[0], 401)
        status, made = web.request("/api/workspaces/new", {"name": "bot"})
        self.assertEqual(status, 200, made)
        self.assertEqual(web.request("/api/workspaces/new", {"name": "bot"})[0], 409)   # exists

        listed = web.request("/api/workspaces")[1]["workspaces"]
        self.assertEqual([(w["name"], w["changes"]) for w in listed], [("bot", [])])
        mcp = listed[0]["mcp"]
        self.assertIn("mcp --workspace bot -C " + str(self.sb.project.resolve()), mcp["command"])
        self.assertTrue(mcp["claude"].startswith("claude mcp add rocq-pacta-bot -- "))
        self.assertIn("rocq-pacta-bot", json.loads(mcp["json"])["mcpServers"])

        # An agent-owned file: the gate would apply it, and does.
        ws = self.sb.project / ".trust" / "workspaces" / "bot"
        proofs = ws / "theories" / "SortProofs.v"
        proofs.write_text(proofs.read_text() + "\n(* tidied by the agent *)\n")
        listed = web.request("/api/workspaces")[1]["workspaces"]
        self.assertEqual([(c["path"], c["owner"]) for c in listed[0]["changes"]],
                         [("theories/SortProofs.v", "agent")])
        status, would = web.request("/api/workspaces/check", {"name": "bot"})
        self.assertEqual((status, would["would"], would["reasons"]), (200, "applied", []), would)
        self.assertNotIn("tidied", (self.sb.project / "theories" / "SortProofs.v").read_text())

        status, done = web.request("/api/workspaces/submit", {"name": "bot", "message": "tidy"})
        self.assertEqual((status, done["outcome"]), (200, "applied"), done)
        self.assertIn("tidied", (self.sb.project / "theories" / "SortProofs.v").read_text())
        log = [json.loads(line) for line in (self.sb.project / ".trust" / "log" / "events.jsonl").read_text().splitlines()]
        submits = [e for e in log if e["event"] == "submit"]
        self.assertEqual((submits[-1]["actor"], submits[-1]["data"]["message"]), ("human", "tidy"))

        # The spec: only a person may change it, so it becomes a proposal.
        spec = ws / "theories" / "Spec.v"
        spec.write_text(spec.read_text() + "\nDefinition added_by_the_agent := 0.\n")
        would = web.request("/api/workspaces/check", {"name": "bot"})[1]
        self.assertEqual(would["would"], "proposal")
        self.assertTrue(any("Spec.v" in r for r in would["reasons"]), would["reasons"])
        done = web.request("/api/workspaces/submit", {"name": "bot", "message": "weaker spec"})[1]
        self.assertEqual(done["outcome"], "proposal")
        self.assertTrue(done["proposal"])
        self.assertNotIn("added_by_the_agent", (self.sb.project / "theories" / "Spec.v").read_text())

        self.assertEqual(web.request("/api/workspaces/check", {"name": "nobody"})[0], 404)


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Mutation(unittest.TestCase):
    def test_a_run_started_from_the_page(self):
        sb = Sandbox(self, examples=True)
        web = Web(self, sb.project)
        web.ready()
        self.assertEqual(web.request("/api/state")[1]["mutate"]["status"], "idle")
        self.assertEqual(web.request("/api/mutate", {"theorem": "No.Such.theorem"})[0], 404)

        status, started = web.request("/api/mutate", {"theorem": THEOREM, "max": 2})
        self.assertEqual((status, started["status"], started["theorem"]), (200, "running", THEOREM))
        again = web.request("/api/mutate", {"max": 2})[1]          # one run at a time
        self.assertEqual(again["theorem"], THEOREM)
        for _ in range(900):
            m = web.request("/api/state")[1]["mutate"]
            if m["status"] not in ("running", "stopping"):
                break
            time.sleep(0.2)
        self.assertEqual(m["status"], "done", m)
        self.assertEqual(m["summary"]["ran"], 2)
        self.assertEqual(m["done"], 2)
        shown = web.request("/api/theorem?name=" + THEOREM)[1]["evidence"]["mutants"]
        self.assertEqual(shown["tried"] + shown.get("invalid", 0) >= 1, True, shown)
        log = (sb.project / ".trust" / "log" / "events.jsonl").read_text()
        self.assertIn('"mutation_run"', log)

    def test_stop_keeps_what_was_built(self):
        sb = Sandbox(self, examples=True)
        web = Web(self, sb.project)
        web.ready()
        web.request("/api/mutate", {"max": 40})
        stopped = web.request("/api/mutate/stop", {})[1]
        self.assertIn(stopped["status"], ("stopping", "done", "stopped"))
        for _ in range(900):
            m = web.request("/api/state")[1]["mutate"]
            if m["status"] not in ("running", "stopping"):
                break
            time.sleep(0.2)
        self.assertIn(m["status"], ("stopped", "done"), m)
        self.assertLess(m["summary"]["ran"], 40)


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class GitCheck(unittest.TestCase):
    def test_changes_outside_the_gate(self):
        sb = Sandbox(self)
        web = Web(self, sb.project)
        web.ready()
        self.assertFalse(web.request("/api/ledger")[1]["git"])
        self.assertEqual(web.request("/api/git/check", {"base": "HEAD"})[0], 409)   # not a repository

        def git(*args):
            subprocess.run(["git", "-C", str(sb.project), "-c", "user.name=T", "-c", "user.email=t@example.org"]
                           + list(args), check=True, capture_output=True)
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        self.assertTrue(web.request("/api/ledger")[1]["git"])
        clean = web.request("/api/git/check", {"base": "HEAD"})[1]
        self.assertEqual((clean["files"], clean["protected"]), ([], []))

        spec = sb.project / "theories" / "Spec.v"
        spec.write_text(spec.read_text() + "\n(* edited by hand *)\n")
        proofs = sb.project / "theories" / "SortProofs.v"
        proofs.write_text(proofs.read_text() + "\n(* edited by hand *)\n")
        found = web.request("/api/git/check", {"base": "HEAD"})[1]
        self.assertEqual(found["protected"], ["theories/Spec.v"])
        self.assertEqual({f["path"]: f["owner"] for f in found["files"]},
                         {"theories/Spec.v": "protected", "theories/SortProofs.v": "agent"})
        self.assertEqual(web.request("/api/git/check", {"base": "--output=x"})[0], 409)


if __name__ == "__main__":
    unittest.main()
