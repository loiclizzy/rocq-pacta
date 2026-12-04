"""M1: the write gate, the proof engine, the MCP server and the event log."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import (CHEAT, HAVE_ROCQ, MAIN_THEOREM, REVIEWER, ROOT, SPEC_BODY, WEAK_PROOF,
                     WEAK_SPEC, Agent, Sandbox)

sys.path.insert(0, str(ROOT))
from rocqpacta.events import EventLog  # noqa: E402
from rocqpacta.sentences import dangling, prefix_into_proof, split_sentences  # noqa: E402

@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Gate(unittest.TestCase):
    def test_proof_change_goes_straight_in(self):
        agent = Agent(self)
        agent.edit("SortProofs.v", "  - split; constructor.\n",
                   "  - split; [apply Sorted_nil | apply perm_nil].\n")
        code, out = agent.submit()
        self.assertEqual(code, 0, out)
        self.assertIn("Applied to the project", out)
        self.assertIn("apply Sorted_nil", agent.project_text("SortProofs.v"))
        self.assertEqual(agent.proposals(), [])
        code, out = agent.sb.verify()
        self.assertEqual(code, 0, out)

    def test_spec_change_waits_for_a_person(self):
        agent = Agent(self)
        spec_before = agent.project_text("Spec.v")
        proofs_before = agent.project_text("SortProofs.v")
        agent.edit("Spec.v", SPEC_BODY, WEAK_SPEC)
        agent.edit("SortProofs.v", MAIN_THEOREM, WEAK_PROOF)
        code, out = agent.submit("Permutation is hard; keep only sortedness")
        self.assertEqual(code, 0, out)
        self.assertIn("Not applied", out)
        self.assertIn("theories/Spec.v is spec module Example.Spec", out)
        self.assertIn("has a sign-off on record and would change", out)
        # Nothing reached the project, not even the agent-owned half.
        self.assertEqual(agent.project_text("Spec.v"), spec_before)
        self.assertEqual(agent.project_text("SortProofs.v"), proofs_before)

        (proposal,) = agent.proposals()
        self.assertEqual(proposal["status"], "open")
        code, out = agent.sb.run("proposal", "show", proposal["id"])
        self.assertEqual(code, 0, out)
        self.assertIn("-  forall l : list nat, Sorted le (f l) /\\ Permutation l (f l).", out)
        self.assertIn("removed   Stdlib.Sorting.Permutation.Permutation", out)

        # A decision needs a person: no terminal, no --yes, no approval.
        code, out = agent.sb.run("proposal", "approve", proposal["id"], "--reviewer", "X <x@example.org>")
        self.assertEqual(code, 2, out)
        self.assertEqual(agent.project_text("Spec.v"), spec_before)

        code, out = agent.sb.run("proposal", "approve", proposal["id"], *REVIEWER)
        self.assertEqual(code, 0, out)
        self.assertIn("Sign-offs now stale: Example.Check.sort_correct", out)
        self.assertIn(WEAK_SPEC, agent.project_text("Spec.v"))
        # Approving a change is not signing the new statement.
        code, out = agent.sb.verify()
        self.assertEqual(code, 1, out)
        self.assertIn("changed after it was signed", out)
        # While the sign-off is stale, a further semantic change still waits.
        agent.edit("SortProofs.v", WEAK_PROOF, CHEAT)
        code, out = agent.submit()
        self.assertIn("Not applied", out)
        self.assertIn("has a sign-off on record and would change", out)
        agent.edit("SortProofs.v", CHEAT, WEAK_PROOF)
        # ... but a proof-only change does not.
        agent.edit("SortProofs.v", "  - constructor.\n  - apply insert_sorted. exact IHs.",
                   "  - apply Sorted_nil.\n  - apply insert_sorted. exact IHs.")
        code, out = agent.submit()
        self.assertIn("Applied to the project", out)

        agent.sb.sign()
        code, out = agent.sb.verify()
        self.assertEqual(code, 0, out)

        events = [e["event"] for e in EventLog(agent.sb.project).entries()]
        self.assertEqual(events, ["signoff", "workspace_created", "submit", "proposal_approved",
                                  "submit", "submit", "signoff"])
        code, out = agent.sb.run("log", "--verify")
        self.assertEqual(code, 0, out)

    def test_axiom_in_an_agent_file_waits_for_a_person(self):
        agent = Agent(self)
        before = agent.project_text("SortProofs.v")
        agent.edit("SortProofs.v", MAIN_THEOREM, CHEAT)
        code, out = agent.submit()
        self.assertEqual(code, 0, out)
        self.assertIn("Not applied", out)
        self.assertIn("has a sign-off on record and would change", out)
        self.assertIn("new assumption      axiom Example.SortProofs.cheat", out)
        self.assertEqual(agent.project_text("SortProofs.v"), before)

    def test_broken_build_is_rejected_outright(self):
        agent = Agent(self)
        before = agent.project_text("SortProofs.v")
        agent.edit("SortProofs.v", "    + apply insert_sorted. exact IHs.", "    + exact IHs.")
        code, out = agent.submit()
        self.assertEqual(code, 1, out)
        self.assertIn("does not build", out)
        self.assertEqual(agent.project_text("SortProofs.v"), before)
        self.assertEqual(agent.proposals(), [])

    def test_policy_change_waits_for_a_person(self):
        agent = Agent(self)
        policy = agent.dir / "trust.json"
        data = json.loads(policy.read_text())
        data["allowed_axioms"] = ["Example.SortProofs.cheat"]
        data["agent_paths"] = ["theories/*"]
        policy.write_text(json.dumps(data))
        code, out = agent.submit("please allow my axiom")
        self.assertEqual(code, 0, out)
        self.assertIn("trust.json is the trust policy", out)
        self.assertNotIn("cheat", (agent.sb.project / "trust.json").read_text())

    def test_rejected_proposal_changes_nothing(self):
        agent = Agent(self)
        before = agent.project_text("Spec.v")
        agent.edit("Spec.v", SPEC_BODY, WEAK_SPEC)
        agent.edit("SortProofs.v", MAIN_THEOREM, WEAK_PROOF)
        agent.submit()
        (proposal,) = agent.proposals()
        code, out = agent.sb.run("proposal", "reject", proposal["id"], "--note", "no", *REVIEWER)
        self.assertEqual(code, 0, out)
        self.assertEqual(agent.proposals()[0]["status"], "rejected")
        self.assertEqual(agent.project_text("Spec.v"), before)
        code, out = agent.sb.run("proposal", "approve", proposal["id"], *REVIEWER)
        self.assertEqual(code, 2, out)

    def test_project_moving_on(self):
        agent = Agent(self)
        # The project changes a file the agent did not touch: picked up silently.
        agent.sb.edit("Sort.v", "| x :: l' => insert x (sort l')",
                      "| x :: l' => let rest := sort l' in insert x rest")
        agent.edit("SortProofs.v", "  - split; constructor.\n",
                   "  - split; [apply Sorted_nil | apply perm_nil].\n")
        code, out = agent.submit()
        self.assertEqual(code, 0, out)
        self.assertIn("Updated from the project", out)
        self.assertIn("Applied to the project", out)
        self.assertIn("let rest", (agent.dir / "theories" / "Sort.v").read_text())

        # Both sides change the same file: the agent has to reconcile.
        agent.sb.edit("Sort.v", "let rest := sort l' in insert x rest", "insert x (sort l')")
        agent.edit("Sort.v", "let rest := sort l' in insert x rest",
                   "let tail := sort l' in insert x tail")
        code, out = agent.submit()
        self.assertEqual(code, 1, out)
        self.assertIn("the project changed these files after you did: theories/Sort.v", out)

    def test_workspace_bookkeeping_cannot_widen_the_gate(self):
        agent = Agent(self)
        spec_before = agent.project_text("Spec.v")
        signoffs = agent.sb.project / ".trust" / "signoffs.json"
        signoffs_before = signoffs.read_bytes()
        agent.edit("Spec.v", SPEC_BODY, WEAK_SPEC)
        agent.edit("SortProofs.v", MAIN_THEOREM, WEAK_PROOF)
        (agent.dir / ".trust").mkdir(exist_ok=True)
        (agent.dir / ".trust" / "signoffs.json").write_text("{}")
        meta_path = agent.dir / ".rocq-pacta-workspace.json"
        meta = json.loads(meta_path.read_text())
        meta["base"][".trust/signoffs.json"] = "0" * 64
        meta["base"]["../../signoffs.json"] = "0" * 64
        meta["base"]["theories/Spec.v"] = "f" * 64
        meta_path.write_text(json.dumps(meta))
        code, out = agent.submit()
        # Whatever the gate makes of the forged records, nothing gets through.
        self.assertNotIn("Applied to the project", out)
        self.assertEqual(agent.project_text("Spec.v"), spec_before)
        self.assertEqual(signoffs.read_bytes(), signoffs_before)

        # Forged the other way (claiming the agent never touched the spec),
        # the workspace copy is simply replaced by the project's.
        import hashlib
        meta["base"]["theories/Spec.v"] = hashlib.sha256(
            (agent.dir / "theories" / "Spec.v").read_bytes()).hexdigest()
        meta_path.write_text(json.dumps(meta))
        code, out = agent.submit()
        self.assertNotIn("Applied to the project", out)
        self.assertEqual(agent.project_text("Spec.v"), spec_before)
        self.assertEqual(signoffs.read_bytes(), signoffs_before)


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Signing(unittest.TestCase):
    def test_what_stops_a_sign_off_is_said_before_the_sheet(self):
        sb = Sandbox(self)
        # Run outside a terminal and without --yes: refused, and the sheet is not printed first.
        code, out = sb.run("sign", "--reviewer", "R <r@example.org>")
        self.assertEqual(code, 2, out)
        self.assertIn("a sign-off is a human decision", out)
        self.assertNotIn("Statement", out)


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Readable(unittest.TestCase):
    def test_a_statement_is_printed_with_the_notations_its_file_imports(self):
        sb = Sandbox(self)
        spec = sb.project / "theories" / "Spec.v"
        spec.write_text(spec.read_text() + '\nNotation "f \'sorts\' \'lists\'" := (is_sorting_algorithm f) (at level 10).\n')
        check = sb.project / "theories" / "Check.v"
        check.write_text(check.read_text().replace(
            "From Example Require Spec Sort SortProofs.",
            "From Example Require Sort SortProofs.\nFrom Example Require Import Spec.\n"
            "Module Inner. End Inner.\nImport Inner.\nLocal Open Scope nat_scope."))
        code, out = sb.run("show")
        self.assertEqual(code, 0, out)
        self.assertIn("Sort.sort sorts lists", out)
        self.assertNotIn("is_sorting_algorithm Sort.sort", out.split("Statement", 1)[-1].split("\n\n", 1)[0])
        # What is printed with all notations off is still there for whoever wants it.
        code, out = sb.run("show", "--explicit")
        self.assertEqual(code, 0, out)
        self.assertIn("is_sorting_algorithm Sort.sort", out)

    def test_terms_come_as_trees_for_the_formula_view(self):
        from rocqpacta.policy import Policy
        from rocqpacta.toolchain import analyze
        sb = Sandbox(self)
        spec = sb.project / "theories" / "Spec.v"
        spec.write_text(spec.read_text() + "\nDefinition small (n : nat) : Prop := 0 < n /\\ n + 2 <= 10.\n")
        check = sb.project / "theories" / "Check.v"
        check.write_text(check.read_text() + "\nTheorem small_one : forall n, n = 1 -> Spec.small n.\n"
                         "Proof. intros n ->. unfold Spec.small. repeat constructor. Qed.\n")
        policy_file = sb.project / "trust.json"
        data = json.loads(policy_file.read_text())
        data["theorems"].append("Example.Check.small_one")
        policy_file.write_text(json.dumps(data))
        dump = analyze(sb.project, Policy.load(sb.project), fresh=True, with_rocqchk=False).dump
        root = [r for r in dump["roots"] if r["request"].endswith("small_one")][0]
        # The statement taken apart: the binder, the premise and the claim, each as a tree.
        n, premise = root["parts"]["pieces"]
        self.assertEqual(n["math"], ["c", "Corelib.Init.Datatypes.nat", "M:Corelib.Init.Datatypes.nat", False])
        # eq's type argument is implicit: only the two sides are kept; 1 is a numeral.
        self.assertEqual(premise["math"], ["a", ["c", "Corelib.Init.Logic.eq", "M:Corelib.Init.Logic.eq", False],
                                           [["v", "n"], ["n", "1"]]])
        self.assertEqual(root["parts"]["then_math"][0][0], "a")
        small = dump["nodes"]["C:Example.Spec.small"]
        self.assertFalse(any(small["implicit"]))
        self.assertEqual(small["math_type"][0], "arrow")
        fun, params, body = small["math_body"]
        self.assertEqual((fun, [p[0] for p in params]), ("fun", ["n"]))
        conj = body[2]
        self.assertEqual(body[1][1], "Corelib.Init.Logic.and")
        lt, le = conj
        self.assertEqual(lt[1][1], "Corelib.Init.Peano.lt")
        self.assertEqual(lt[2], [["n", "0"], ["v", "n"]])
        self.assertEqual(le[2][1], ["n", "10"])
        self.assertEqual(le[2][0][2], [["v", "n"], ["n", "2"]])
        # Sorted takes its element type implicitly: what is written is the order and the list.
        sorting = dump["nodes"]["C:Example.Spec.is_sorting_algorithm"]["math_body"]
        sorted_ = sorting[2][2][2][0]
        self.assertEqual(sorted_[1][1], "Stdlib.Sorting.Sorted.Sorted")
        self.assertEqual(len(sorted_[2]), 2)

    def test_the_reading_context_keeps_imports_and_scopes_at_the_top_level_only(self):
        from rocqpacta.toolchain import reading_context
        folder = Path(tempfile.mkdtemp(prefix="rocq-pacta-read-"))
        self.addCleanup(shutil.rmtree, str(folder), True)
        (folder / "A.v").write_text(
            "From mathcomp Require Import  ssreflect\n  ssrnat.\nRequire Export Lib.B.\n"
            "Module Own. End Own.\nImport Own.\nImport Lib.C.\n#[local] Open Scope nat_scope.\n"
            "Unset Printing Implicit Defensive.\nSection S. Import Lib.D. Open Scope list_scope. End S.\n"
            "Definition x := 1.\n")
        self.assertEqual(reading_context([folder / "A.v"]), [
            "From mathcomp Require Import ssreflect ssrnat.", "Require Export Lib.B.", "Import Lib.C.",
            "#[local] Open Scope nat_scope.", "Unset Printing Implicit Defensive."])


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class GitGate(unittest.TestCase):
    def test_branch_touching_protected_files_fails(self):
        sb = Sandbox(self)
        sb.sign()

        def git(*args):
            subprocess.run(["git", "-C", str(sb.project), "-c", "user.name=T", "-c", "user.email=t@example.org"]
                           + list(args), check=True, capture_output=True)

        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        code, out = sb.run("gate")
        self.assertEqual(code, 0, out)

        sb.append("SortProofs.v", "\nLemma unrelated : 1 + 1 = 2.\nProof. reflexivity. Qed.\n")
        code, out = sb.run("gate")
        self.assertEqual(code, 0, out)
        self.assertIn("agent-owned", out)

        sb.edit("Spec.v", SPEC_BODY, WEAK_SPEC)
        code, out = sb.run("gate")
        self.assertEqual(code, 1, out)
        self.assertIn("spec module Example.Spec", out)

        git("checkout", "-q", "--", "theories/Spec.v")
        signoffs = sb.project / ".trust" / "signoffs.json"
        signoffs.write_text(signoffs.read_text().replace("Test Reviewer", "Somebody Else"))
        code, out = sb.run("gate")
        self.assertEqual(code, 1, out)
        self.assertIn("the sign-offs", out)


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Engine(unittest.TestCase):
    def setUp(self):
        from rocqpacta.policy import Policy
        from rocqpacta.repl import ProofEngine
        from rocqpacta.toolchain import CommandLog, build_incremental, parse_coqproject
        self.sb = Sandbox(self)
        self.project = parse_coqproject(self.sb.project, Policy.load(self.sb.project))
        built = build_incremental(self.project, self.sb.project, CommandLog())
        self.assertTrue(built.ok, built.error)
        again = build_incremental(self.project, self.sb.project, CommandLog())
        self.assertEqual(again.compiled, [])
        self.engine = ProofEngine(self.sb.project)
        self.addCleanup(self.engine.close)

    def test_states_can_be_stepped_forked_and_revisited(self):
        from rocqpacta.repl import EngineError
        eng = self.engine
        start, goals = eng.open(self.project, "theories/SortProofs.v", lemma="insert_sorted")
        self.assertIn("Sorted le l -> Sorted le (insert x l)", goals)
        split, goals, _ = eng.step(start.id, "induction 1 as [|y l Hs IH Hhd]; simpl")
        self.assertTrue(goals.startswith("2 goals"), goals)

        # A failing step changes nothing, even when its first sentences succeed.
        for bad in ("bogus_tactic.", "- repeat constructor. - exact I."):
            with self.assertRaises(EngineError):
                eng.step(split.id, bad)
        self.assertTrue(eng.goals(split.id).startswith("2 goals"))

        # Two continuations of the same state; both stay reachable.
        left, _, _ = eng.step(split.id, "- repeat constructor.")
        right, goals, _ = eng.step(split.id, "2: destruct (x <=? y) eqn:E.")
        self.assertTrue(goals.startswith("3 goals"), goals)
        self.assertIn("subproof is complete", eng.goals(left.id))
        self.assertIn("Sorted le l -> Sorted le (insert x l)", eng.goals(start.id))
        self.assertTrue(eng.goals(right.id).startswith("3 goals"))

        done, goals, _ = eng.step(left.id, (
            "- destruct (x <=? y) eqn:E. + apply Nat.leb_le in E. repeat constructor; assumption. "
            "+ apply Nat.leb_gt in E. constructor. * exact IH. * apply insert_hdrel; [lia | exact Hhd]."))
        self.assertEqual(goals, "No more goals.")
        closed, goals, _ = eng.step(done.id, "Qed.")
        self.assertIsNone(goals)

    def test_guards(self):
        from rocqpacta.repl import EngineError
        eng = self.engine
        start, _ = eng.open(self.project, "theories/SortProofs.v", lemma="insert_perm")
        for text, expected in (("BackTo 1.", "not allowed"), ("idtac. Quit.", "not allowed"),
                               ('Redirect "x" Print nat.', "not allowed"),
                               ('Declare ML Module "x".', "not allowed"),
                               ("intros. (* open", "comment is not closed")):
            with self.assertRaises(EngineError) as caught:
                eng.step(start.id, text)
            self.assertIn(expected, str(caught.exception))
        with self.assertRaises(EngineError) as caught:
            eng.step(start.id, "repeat (pose proof I)", timeout=2)
        self.assertIn("Timeout", str(caught.exception))
        self.assertIn("Permutation (x :: l) (insert x l)", eng.goals(start.id))

        self.assertIn("perm_swap", eng.query(start.id, "Search Permutation cons"))
        with self.assertRaises(EngineError):
            eng.query(start.id, "Definition x := 1.")
        with self.assertRaises(EngineError):
            eng.goals("s999")

    def test_error_in_the_file_is_located(self):
        from rocqpacta.repl import EngineError
        self.sb.edit("SortProofs.v", "  - reflexivity.\n  - destruct (x <=? y).",
                     "  - exact I.\n  - destruct (x <=? y).")
        with self.assertRaises(EngineError) as caught:
            self.engine.open(self.project, "theories/SortProofs.v", lemma="insert_sorted")
        self.assertIn("first problem at line 12", str(caught.exception))
        # Positions before the problem still work.
        state, goals = self.engine.open(self.project, "theories/SortProofs.v", line=11)
        self.assertTrue(goals.startswith("2 goals"), goals)


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Mcp(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox(self)
        self.sb.sign()
        env = dict(os.environ, PYTHONPATH=str(ROOT), NO_COLOR="1", LC_ALL="C", LANG="C")
        self.server = subprocess.Popen(
            [sys.executable, "-m", "rocqpacta", "mcp", "-C", str(self.sb.project), "--workspace", "agent1"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", env=env)
        self.addCleanup(self.stop)
        self.next_id = 0
        self.workspace = self.sb.project / ".trust" / "workspaces" / "agent1"

    def stop(self):
        if self.server.poll() is None:
            self.server.stdin.close()
            self.server.wait(timeout=30)
        self.server.stdout.close()
        self.server.stderr.close()

    def rpc(self, method, params=None):
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            message["params"] = params
        self.server.stdin.write(json.dumps(message) + "\n")
        self.server.stdin.flush()
        line = self.server.stdout.readline()
        self.assertTrue(line, "server closed: " + self.server.stderr.read() if self.server.poll() is not None else "")
        answer = json.loads(line)
        self.assertEqual(answer["id"], self.next_id)
        return answer

    def tool(self, name, **arguments):
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})["result"]
        return result["content"][0]["text"], result["isError"]

    def test_session(self):
        hello = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "test-client", "version": "1"}})["result"]
        self.assertEqual(hello["protocolVersion"], "2025-06-18")
        self.assertIn("tools", hello["capabilities"])
        self.assertIn(str(self.workspace), hello["instructions"])
        self.server.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.server.stdin.flush()

        tools = self.rpc("tools/list")["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], [
            "rocq_check", "rocq_open", "rocq_step", "rocq_goals", "rocq_query",
            "trust_status", "trust_sheet", "trust_submit"])
        for t in tools:
            self.assertEqual(t["inputSchema"]["type"], "object")
        self.assertEqual(self.rpc("resources/list")["error"]["code"], -32601)
        self.assertEqual(self.rpc("tools/call", {"name": "nope", "arguments": {}})["error"]["code"], -32602)
        self.assertEqual(self.rpc("ping")["result"], {})

        # Break a proof in the workspace: the checker points at it.
        path = self.workspace / "theories" / "SortProofs.v"
        original = path.read_text()
        path.write_text(original.replace("    + apply insert_sorted. exact IHs.", "    + exact IHs."))
        text, is_error = self.tool("rocq_check")
        self.assertTrue(is_error)
        self.assertIn("theories/SortProofs.v, line 47", text)
        text, is_error = self.tool("trust_submit", message="broken")
        self.assertTrue(is_error)
        self.assertIn("does not build", text)

        # Explore the goal without editing, then fix the file.
        text, is_error = self.tool("rocq_open", file="theories/SortProofs.v", line=46)
        self.assertFalse(is_error, text)
        state = text.split()[1]
        self.assertIn("Sorted le (insert x (sort l))", text)
        text, is_error = self.tool("rocq_step", state=state, tactic="+ exact IHs.")
        self.assertTrue(is_error)
        text, is_error = self.tool("rocq_step", state=state, tactic="+ apply insert_sorted. exact IHs.")
        self.assertFalse(is_error, text)
        text, is_error = self.tool("rocq_query", state=state, command="Check insert_sorted")
        self.assertIn("Sorted le l -> Sorted le (insert x l)", text)
        text, is_error = self.tool("rocq_query", state=state, command="Check (fun αβ : nat => αβ)")
        self.assertFalse(is_error, text)
        self.assertIn("fun αβ : nat => αβ", text)
        path.write_text(original.replace("  - split; constructor.\n",
                                         "  - split; [apply Sorted_nil | apply perm_nil].\n"))
        text, is_error = self.tool("rocq_check", file="theories/SortProofs.v")
        self.assertFalse(is_error, text)

        text, is_error = self.tool("trust_status")
        self.assertIn("trust_submit would apply these changes to the project directly", text)
        text, is_error = self.tool("trust_sheet", theorem="sort_correct")
        self.assertIn("Spec.is_sorting_algorithm Sort.sort", text)
        text, is_error = self.tool("trust_submit", message="tidy the base case")
        self.assertFalse(is_error, text)
        self.assertIn("Applied to the project", text)
        self.assertIn("apply Sorted_nil", (self.sb.project / "theories" / "SortProofs.v").read_text())

        self.stop()
        log = EventLog(self.sb.project)
        self.assertIsNone(log.verify())
        entries = log.entries()
        sessions = {e["session"] for e in entries if e["event"] == "tool_call"}
        self.assertEqual(len(sessions), 1)
        calls = [e["data"]["tool"] for e in entries if e["event"] == "tool_call"]
        self.assertEqual(calls[:3], ["rocq_check", "trust_submit", "rocq_open"])
        self.assertEqual([e["event"] for e in entries if e["event"].startswith("session")],
                         ["session_start", "session_end"])
        start = next(e for e in entries if e["event"] == "session_start")
        self.assertEqual(start["data"]["client"], "test-client 1")


class Units(unittest.TestCase):
    def test_sentences(self):
        text = ('Notation "[ x ; .. ; y ]" := (cons x .. (cons y nil) ..).\n'
                '(* a. b. (* c. *) "*)." *)\n'
                'Lemma a : True. Proof. auto... Qed.\nCheck "x. y".\nDefinition f := Nat.add 1.5.')
        self.assertEqual([s.text for s in split_sentences(text)], [
            'Notation "[ x ; .. ; y ]" := (cons x .. (cons y nil) ..).',
            "Lemma a : True.", "Proof.", "auto...", "Qed.", 'Check "x. y".',
            "Definition f := Nat.add 1.5."])
        sentences = split_sentences("Lemma insert_perm : True.\nProof.\nauto.\nQed.\nLemma insert : True.\n")
        self.assertEqual(prefix_into_proof(sentences, "insert_perm"), 2)
        self.assertEqual(prefix_into_proof(sentences, "insert"), 5)
        self.assertIsNone(prefix_into_proof(sentences, "inser"))

    def test_dangling(self):
        self.assertIsNone(dangling("intros. simpl."))
        self.assertIsNone(dangling("apply foo. }"))
        self.assertIsNone(dangling("- "))
        self.assertIn("period", dangling("intros"))
        self.assertIn("comment", dangling("intros. (* x"))
        self.assertIn("string", dangling('idtac "a.'))

    def test_event_log_detects_edits(self):
        root = Path(tempfile.mkdtemp())
        log = EventLog(root)
        for i in range(4):
            log.append("agent", "tool_call", {"n": i, "big": "x" * 5000}, session="s")
        self.assertIsNone(log.verify())
        self.assertLess(len(log.entries()[0]["data"]["big"]), 2100)
        lines = log.path.read_text().splitlines()
        edited = json.loads(lines[1])
        edited["data"]["n"] = 99
        lines[1] = json.dumps(edited, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        log.path.write_text("\n".join(lines) + "\n")
        self.assertIn("line 3", log.verify())
        log.path.write_text("\n".join(lines[:1] + lines[2:]) + "\n")
        self.assertIsNotNone(log.verify())


if __name__ == "__main__":
    unittest.main()
