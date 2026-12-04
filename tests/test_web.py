"""M2: the review desk's HTTP API."""

import json
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from helpers import (HAVE_ROCQ, MAIN_THEOREM, ROOT, SPEC_BODY, WEAK_PROOF, WEAK_SPEC, Agent,
                     Sandbox)

sys.path.insert(0, str(ROOT))
from rocqpacta.events import EventLog  # noqa: E402

THEOREM = "Example.Check.sort_correct"
TOKEN = "test-token"


class Web:
    def __init__(self, test: unittest.TestCase, project: Path):
        from rocqpacta.web import make_server
        self.server, url = make_server(project, 0, token=TOKEN)
        self.base = url.split("/#")[0]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        test.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def request(self, path, body=None, token=TOKEN, headers=None, raw=False):
        head = dict(headers or {})
        if token is not None:
            head["X-Trust-Token"] = token
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            head.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, data=data, headers=head)
        try:
            with urllib.request.urlopen(req, timeout=300) as res:
                payload, status, got = res.read(), res.status, res.headers
        except urllib.error.HTTPError as err:
            payload, status, got = err.read(), err.code, err.headers
        if raw:
            return status, payload.decode("utf-8"), got
        return status, json.loads(payload.decode("utf-8"))

    def ready(self):
        for _ in range(600):
            status, state = self.request("/api/state")
            assert status == 200, state
            if state["build"]["status"] != "building":
                return state
            time.sleep(0.2)
        raise AssertionError("the project never finished building")


class PageCode(unittest.TestCase):
    def test_the_script_carries_the_fingerprint_the_server_reports(self):
        """A tab left open across a server restart reloads itself when the
        page code changed: it compares the fingerprint written into its
        script with the one each state answer carries."""
        from rocqpacta.web import ASSETS
        web = Web(self, None)
        status, script, _ = web.request("/app.js", raw=True)
        self.assertEqual(status, 200)
        self.assertIn('assets: "%s"' % ASSETS, script)
        self.assertNotIn("@ASSETS@", script)
        self.assertEqual(web.request("/api/state")[1]["assets"], ASSETS)


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class WebApi(unittest.TestCase):
    def test_locked_down(self):
        web = Web(self, Sandbox(self).project)
        self.assertEqual(web.request("/api/state", token=None)[0], 401)
        self.assertEqual(web.request("/api/state", token="guess")[0], 401)
        # DNS rebinding: the right token, the wrong name for this server.
        self.assertEqual(web.request("/api/state", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(web.request("/", headers={"Host": "evil.example"}, raw=True)[0], 403)
        # Another site's page calling in.
        self.assertEqual(web.request("/api/state", headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(web.request("/api/sign", body=b"theorem=x", headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(web.request("/api/nope")[0], 404)
        self.assertEqual(web.request("/../trust.json", raw=True)[0], 404)

        status, page, headers = web.request("/", token=None, raw=True)
        self.assertEqual(status, 200)
        self.assertIn('<script src="app.js">', page)
        policy = headers["Content-Security-Policy"]
        self.assertIn("script-src 'self'", policy)
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("unsafe-inline", policy)
        self.assertNotIn(TOKEN, page)

    def test_review_and_sign(self):
        sb = Sandbox(self)
        web = Web(self, sb.project)
        state = web.ready()
        self.assertEqual(state["build"]["status"], "ready")
        self.assertEqual(state["counts"], {"theorems": 1, "signed": 0, "proved": 1, "axioms": 0,
                                           "open_proposals": 0})
        status, t = web.request("/api/theorem?name=" + THEOREM)
        self.assertEqual(status, 200)
        self.assertEqual(t["signoff"]["state"], "unsigned")
        self.assertEqual(t["statement"]["pretty"], "Spec.is_sorting_algorithm Sort.sort")
        self.assertEqual(t["statement"]["kernel"],
                         "(app C:Example.Spec.is_sorting_algorithm C:Example.Sort.sort)")
        roles = {i["name"]: i["role"] for i in t["items"]}
        self.assertEqual(roles["Example.Sort.sort"], "subject")
        self.assertEqual(roles["Example.Spec.is_sorting_algorithm"], "spec")
        self.assertEqual(roles["Stdlib.Sorting.Sorted.Sorted"], "trusted")
        spec = next(i for i in t["items"] if i["role"] == "spec")
        self.assertIn("Permutation.Permutation l (f l)", spec["pretty"])
        self.assertIn("@Permutation.Permutation nat", spec["explicit"])
        self.assertIn("M:Stdlib.Sorting.Permutation.Permutation#0", spec["kernel"])
        # Trusted definitions are fetched only when someone asks to see one.
        trusted = next(i for i in t["items"] if i["name"] == "Stdlib.Sorting.Sorted.Sorted")
        self.assertNotIn("pretty", trusted)
        status, shown = web.request("/api/item?key=M:Stdlib.Sorting.Sorted.Sorted")
        self.assertIn("Inductive Sorted", shown["pretty"])

        signoffs = sb.project / ".trust" / "signoffs.json"
        status, out = web.request("/api/sign", {"theorem": THEOREM, "trust_hash": "0" * 64,
                                                "reviewer": "R <r@example.org>"})
        self.assertEqual(status, 409, out)
        status, out = web.request("/api/sign", {"theorem": THEOREM, "trust_hash": t["trust_hash"],
                                                "reviewer": "  "})
        self.assertEqual(status, 400, out)
        self.assertFalse(signoffs.exists())

        status, out = web.request("/api/sign", {"theorem": THEOREM, "trust_hash": t["trust_hash"],
                                                "reviewer": "R <r@example.org>", "note": "read it"})
        self.assertEqual(status, 200, out)
        state = web.ready()
        self.assertEqual(state["theorems"][0]["state"], "signed")
        self.assertEqual(state["theorems"][0]["reviewer"], "R <r@example.org>")
        code, text = sb.verify()
        self.assertEqual(code, 0, text)
        last = EventLog(sb.project).entries()[-1]
        self.assertEqual((last["actor"], last["event"], last["data"]["via"]), ("human", "signoff", "web"))

        status, ledger = web.request("/api/ledger")
        self.assertEqual(ledger["signoffs"][0]["state"], "signed")
        self.assertEqual(ledger["assumptions"], [])
        owners = {f["path"]: f["owner"] for f in ledger["files"]}
        self.assertEqual(owners["theories/Spec.v"], "protected")
        self.assertEqual(owners["theories/SortProofs.v"], "agent")
        self.assertEqual(owners["trust.json"], "protected")
        self.assertTrue(ledger["log"]["ok"])

    def test_the_page_gets_the_evidence_and_a_signature_remembers_it(self):
        sb = Sandbox(self, examples=True)
        web = Web(self, sb.project)
        web.ready()
        status, t = web.request("/api/theorem?name=" + THEOREM)
        self.assertEqual(status, 200)
        ev = t["evidence"]
        self.assertTrue(ev["available"])
        self.assertEqual(ev["probe"]["vacuous"], False)
        self.assertEqual(ev["probe"]["trivial"], False)
        self.assertEqual(ev["coverage"], {"with": 1, "of": 1, "without": []})
        about = {key: [(e["short"], e["negative"]) for e in found] for key, found in ev["by_item"].items()}
        self.assertEqual(about["C:Example.Spec.is_sorting_algorithm"],
                         [("identity_is_not_sorting", True), ("dropping_is_not_sorting", True)])
        self.assertEqual([e[0] for e in about["C:Example.Sort.sort"]], ["sort_small", "sort_keeps_duplicates"])
        self.assertIsNone(ev["mutants"]["survived"] or None)

        status, out = web.request("/api/sign", {"theorem": THEOREM, "trust_hash": t["trust_hash"],
                                                "reviewer": "Web Reviewer <w@example.org>"})
        self.assertEqual(status, 200, out)
        record = json.loads((sb.project / ".trust" / "signoffs.json").read_text())["signoffs"][THEOREM]
        self.assertEqual(len(record["evidence"]["examples"]), 4)

    def test_a_printed_name_leads_to_the_definition_it_stands_for(self):
        # The page shortens names and makes them links. It may do so only for
        # names the analysis vouches for, so every definition must say how the
        # printer writes it, and an inductive type also how its constructors
        # are written.
        sb = Sandbox(self)
        web = Web(self, sb.project)
        web.ready()
        _, t = web.request("/api/theorem?name=" + THEOREM)
        stands_for = {}
        for item in t["items"]:
            self.assertTrue(item["printed"], item["name"])
            for printed in item["printed"]:
                self.assertNotIn(printed, stands_for, "one printed name, two definitions")
                stands_for[printed] = item["key"]
        self.assertEqual(stands_for["Spec.is_sorting_algorithm"], "C:Example.Spec.is_sorting_algorithm")
        self.assertEqual(stands_for["Sort.sort"], "C:Example.Sort.sort")
        self.assertEqual(stands_for["cons"], "M:Corelib.Init.Datatypes.list")
        # Every qualified name in what a reviewer reads is one of them.
        import re
        texts = [t["statement"]["pretty"]] + [i["pretty"] for i in t["items"] if i.get("pretty")]
        qualified = {w for text in texts for w in re.findall(r"[^\W\d][\w']*(?:\.[^\W\d][\w']*)+", text)}
        self.assertTrue(qualified)
        self.assertEqual(sorted(w for w in qualified if w not in stands_for), [])

    def test_a_definition_says_where_it_is_written(self):
        sb = Sandbox(self)
        web = Web(self, sb.project)
        state = web.ready()
        self.assertEqual(state["editor"], "vscode://file/{path}:{line}")
        _, t = web.request("/api/theorem?name=" + THEOREM)
        where = {i["name"]: i.get("where") for i in t["items"]}
        spec = where["Example.Spec.is_sorting_algorithm"]
        self.assertEqual(spec["file"], "theories/Spec.v")
        written = (sb.project / "theories" / "Spec.v").read_text().splitlines()
        self.assertTrue(written[spec["line"] - 1].startswith("Definition is_sorting_algorithm"))
        self.assertEqual(where["Example.Sort.sort"]["file"], "theories/Sort.v")
        self.assertIsNone(where["Corelib.Init.Datatypes.list"])     # an installed library: nothing to open
        self.assertEqual(t["where"]["file"], "theories/Check.v")

        # The declaration as written, with the comment right above it.
        status, src = web.request("/api/source?file=theories/Spec.v&line=%d" % spec["line"])
        self.assertEqual(status, 200, src)
        self.assertTrue(src["text"].startswith("(** [f] is a sorting algorithm"), src["text"])
        self.assertIn("Definition is_sorting_algorithm", src["text"])
        self.assertEqual((src["line_start"], src["line_end"]), (8, 11))
        # Only sources of the project can be read this way.
        for file in ("trust.json", "../example/theories/Spec.v", "/etc/hosts"):
            status, out = web.request("/api/source?file=%s&line=1" % urllib.parse.quote(file, safe=""))
            self.assertEqual(status, 404, out)

    def test_a_position_is_never_taken_from_a_stale_build(self):
        # Positions are byte offsets recorded when the file was compiled. Once
        # the file has changed they point somewhere else: better none than a
        # wrong one.
        from rocqpacta import locate
        from rocqpacta.policy import Policy
        from rocqpacta.toolchain import parse_coqproject
        sb = Sandbox(self)
        web = Web(self, sb.project)
        web.ready()
        project = parse_coqproject(sb.project, Policy.load(sb.project))
        name = "Example.Spec.is_sorting_algorithm"
        self.assertEqual(locate.positions(sb.project, project, [name])[name]["line"], 10)
        spec = sb.project / "theories" / "Spec.v"
        spec.write_text("(* a line that was not there when this was compiled *)\n" + spec.read_text())
        self.assertEqual(locate.positions(sb.project, project, [name]), {})
        web.ready()                                     # the desk notices and builds again
        _, t = web.request("/api/theorem?name=" + THEOREM)
        self.assertEqual(next(i for i in t["items"] if i["name"] == name)["where"]["line"], 11)

    def test_the_editor_link_cannot_be_made_to_run_script(self):
        from rocqpacta.policy import PolicyError
        from rocqpacta.web import editor_url
        self.assertEqual(editor_url("cursor://file/{path}:{line}"), "cursor://file/{path}:{line}")
        self.assertEqual(editor_url(""), "")
        for bad in ("javascript:alert({path})", "data:text/html,{path}", "{path}", "vscode://file/x"):
            with self.assertRaises(PolicyError):
                editor_url(bad)

    def test_a_reading_mark_is_tied_to_what_was_read(self):
        sb = Sandbox(self)
        web = Web(self, sb.project)
        state = web.ready()
        progress = state["theorems"][0]["reading"]
        self.assertEqual((progress["of"], progress["read"], progress["changed"]), (2, 0, 0))
        _, t = web.request("/api/theorem?name=" + THEOREM)
        spec = next(i for i in t["items"] if i["name"] == "Example.Spec.is_sorting_algorithm")
        self.assertIsNone(spec["read"])
        self.assertNotIn("content", next(i for i in t["items"] if i["role"] == "trusted"))

        # The marks are a reviewer's own; the file is kept out of git from the
        # moment it exists, also where no build has written the ignore file.
        (sb.project / ".trust" / ".gitignore").unlink()
        mark = {"items": [{"key": spec["key"], "content": spec["content"]}], "read": True}
        status, out = web.request("/api/read", mark)
        self.assertEqual(status, 200, out)
        self.assertEqual(out["marks"][spec["key"]]["state"], "read")
        self.assertEqual(out["theorems"][THEOREM]["read"], 1)
        self.assertLess(out["theorems"][THEOREM]["lines_left"], progress["lines_left"])
        state = web.ready()
        self.assertEqual(state["read_stamp"], out["read_stamp"])
        _, again = web.request("/api/theorem?name=" + THEOREM)
        # Bookkeeping only: nothing a signature covers has moved.
        self.assertEqual(again["trust_hash"], t["trust_hash"])
        self.assertEqual(again["reading"]["read"], 1)
        self.assertIn("reading.json", (sb.project / ".trust" / ".gitignore").read_text().split())

        # A mark made on a page that has gone stale would vouch for another text.
        status, out = web.request("/api/read", {"items": [{"key": spec["key"], "content": "0" * 64}]})
        self.assertEqual((status, out["refused"]), (200, [spec["key"]]))
        status, out = web.request("/api/read", {"items": [{"key": "C:Example.Nowhere.x", "content": "0" * 64}]})
        self.assertEqual(status, 400, out)
        status, _ = web.request("/api/read", mark, token=None)
        self.assertEqual(status, 401)

        # The definition changes: the mark no longer applies, and the desk says so.
        sb.edit("Spec.v", SPEC_BODY, WEAK_SPEC)
        sb.edit("SortProofs.v", MAIN_THEOREM, WEAK_PROOF)
        state = web.ready()
        progress = state["theorems"][0]["reading"]
        self.assertEqual((progress["read"], progress["changed"]), (0, 1))
        _, marks = web.request("/api/reading?name=" + THEOREM)
        self.assertEqual(marks["marks"][spec["key"]]["state"], "changed")
        # Changed back, it is the text that was read.
        sb.edit("Spec.v", WEAK_SPEC, SPEC_BODY)
        sb.edit("SortProofs.v", WEAK_PROOF, MAIN_THEOREM)
        web.ready()
        _, marks = web.request("/api/reading?name=" + THEOREM)
        self.assertEqual(marks["marks"][spec["key"]]["state"], "read")

        status, out = web.request("/api/read", {"items": [{"key": spec["key"]}], "read": False})
        self.assertEqual(status, 200, out)
        self.assertIsNone(out["marks"][spec["key"]])
        self.assertEqual(out["theorems"][THEOREM]["read"], 0)

    def test_a_signature_covers_what_was_on_the_page(self):
        sb = Sandbox(self)
        web = Web(self, sb.project)
        web.ready()
        _, t = web.request("/api/theorem?name=" + THEOREM)
        # The sources change after the reviewer loaded the page.
        sb.edit("Spec.v", SPEC_BODY, WEAK_SPEC)
        sb.edit("SortProofs.v", MAIN_THEOREM, WEAK_PROOF)
        status, out = web.request("/api/sign", {"theorem": THEOREM, "trust_hash": t["trust_hash"],
                                                "reviewer": "R <r@example.org>"})
        self.assertEqual(status, 409, out)
        self.assertIn("sources changed", out["error"])
        self.assertFalse((sb.project / ".trust" / "signoffs.json").exists())
        # After a reload the new statement is what gets shown, and signed.
        state = web.ready()
        _, t2 = web.request("/api/theorem?name=" + THEOREM)
        self.assertNotEqual(t2["trust_hash"], t["trust_hash"])
        self.assertNotIn("Permutation", next(i for i in t2["items"] if i["role"] == "spec")["pretty"])

    def test_broken_project_is_reported_not_hidden(self):
        sb = Sandbox(self)
        sb.edit("SortProofs.v", "    + apply insert_sorted. exact IHs.", "    + exact IHs.")
        web = Web(self, sb.project)
        state = web.ready()
        self.assertEqual(state["build"]["status"], "error")
        self.assertIn("SortProofs.v", state["build"]["error"])
        status, out = web.request("/api/theorem?name=" + THEOREM)
        self.assertEqual(status, 409, out)
        status, out = web.request("/api/sign", {"theorem": THEOREM, "trust_hash": "0" * 64,
                                                "reviewer": "R <r@example.org>"})
        self.assertEqual(status, 409, out)

    def test_proposal_decision(self):
        agent = Agent(self)
        agent.edit("Spec.v", SPEC_BODY, WEAK_SPEC)
        agent.edit("SortProofs.v", MAIN_THEOREM, WEAK_PROOF)
        agent.submit("<b>just a refactor</b>")
        web = Web(self, agent.sb.project)
        state = web.ready()
        self.assertEqual(state["counts"]["open_proposals"], 1)
        pid = state["proposals"][0]["id"]

        status, p = web.request("/api/proposal?id=" + pid)
        self.assertEqual(status, 200)
        self.assertEqual(p["message"], "<b>just a refactor</b>")  # data, never markup
        self.assertTrue(p["base_ok"])
        spec = next(f for f in p["files"] if f["path"] == "theories/Spec.v")
        self.assertEqual(spec["owner"], "protected")
        self.assertIn("-  " + SPEC_BODY, spec["diff"])
        impact = p["impact"][0]
        self.assertTrue(impact["signed_before"])
        self.assertEqual(impact["diff"]["changed"][0]["name"], "Example.Spec.is_sorting_algorithm")
        _, t = web.request("/api/theorem?name=" + THEOREM)
        self.assertEqual([q["id"] for q in t["proposals"]], [pid])

        status, out = web.request("/api/decide", {"id": pid, "approve": True, "reviewer": ""})
        self.assertEqual(status, 400, out)
        status, out = web.request("/api/decide", {"id": pid, "approve": "yes", "reviewer": "R"})
        self.assertEqual(status, 400, out)
        self.assertIn(SPEC_BODY, agent.project_text("Spec.v"))

        status, out = web.request("/api/decide", {"id": pid, "approve": True,
                                                  "reviewer": "R <r@example.org>", "note": "ok"})
        self.assertEqual(status, 200, out)
        self.assertIn(WEAK_SPEC, agent.project_text("Spec.v"))
        status, out = web.request("/api/decide", {"id": pid, "approve": False, "reviewer": "R"})
        self.assertEqual(status, 409, out)

        # Approving is not signing: the sign-off is stale and says why.
        state = web.ready()
        self.assertEqual(state["theorems"][0]["state"], "stale")
        self.assertEqual(state["counts"]["open_proposals"], 0)
        _, t = web.request("/api/theorem?name=" + THEOREM)
        self.assertEqual(t["diff"]["changed"][0]["name"], "Example.Spec.is_sorting_algorithm")
        _, ledger = web.request("/api/ledger")
        self.assertEqual([q["status"] for q in ledger["proposals"]], ["approved"])
        _, activity = web.request("/api/activity?limit=5")
        self.assertEqual(activity["entries"][0]["event"], "proposal_approved")

    def test_verification_job(self):
        sb = Sandbox(self)
        sb.sign()
        web = Web(self, sb.project)
        web.ready()
        status, out = web.request("/api/verify", {})
        self.assertEqual(status, 200, out)
        for _ in range(900):
            _, state = web.request("/api/state")
            if not state["verify"]["running"]:
                break
            time.sleep(0.2)
        report = state["verify"]["report"]
        self.assertTrue(report["ok"], report)
        self.assertTrue(report["rocqchk"])
        self.assertEqual(report["problems"], [])
        self.assertEqual([(c["key"], c["ok"]) for c in report["checks"]],
                         [("build", True), ("rocqchk", True), ("proofs", True), ("signoffs", True)])
        self.assertFalse(state["verify"]["outdated"])
        # Once the sources change, the result is no longer about them.
        spec = sb.project / "theories" / "Sort.v"
        spec.write_text(spec.read_text() + "\nLemma extra : True.\nProof. exact I. Qed.\n")
        for _ in range(600):
            _, state = web.request("/api/state")
            if state["build"]["status"] == "ready" and state["verify"]["outdated"]:
                break
            time.sleep(0.1)
        self.assertTrue(state["verify"]["outdated"])

    def test_final_check_steps(self):
        from rocqpacta.web import final_checks
        report = {"problems": ["T: nobody has signed off the statement (rocq-pacta sign)",
                               "T: depends on axiom ax, which the policy does not allow"],
                  "rocqchk": None,
                  "theorems": [{"name": "T", "errors": ["depends on axiom ax, which the policy does not allow"]}]}
        by = {c["key"]: c for c in final_checks(report)}
        self.assertEqual((by["build"]["ok"], by["rocqchk"]["ok"], by["proofs"]["ok"], by["signoffs"]["ok"]),
                         (True, None, False, False))
        self.assertEqual(len(by["signoffs"]["problems"]), 1)
        self.assertEqual(len(by["proofs"]["problems"]), 1)
        failed = {c["key"]: c for c in final_checks({"problems": ["could not build"]})}
        self.assertFalse(failed["build"]["ok"])
        self.assertIsNone(failed["signoffs"]["ok"])


class Page(unittest.TestCase):
    def test_page_never_builds_markup_from_data(self):
        script = (ROOT / "rocqpacta" / "web" / "app.js").read_text(encoding="utf-8")
        for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write",
                       "eval(", "new Function", "setAttribute('style'", "srcdoc"):
            self.assertNotIn(banned, script)
        page = (ROOT / "rocqpacta" / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("onclick=", page)
        self.assertNotIn("<style", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)


if __name__ == "__main__":
    unittest.main()
