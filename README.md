# rocq-pacta

**English** · [中文](README.zh.md) · [Français](README.fr.md)

> *Pacta sunt servanda*: agreements must be kept. The theorem you signed off must always remain the one you signed off.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/project-en-dark.png">
  <img src="docs/images/project-en-light.png" alt="The rocq-pacta project page: one audited theorem waiting for sign-off, what it depends on (2 declarations for a person to read, 6 only the kernel needs, 7 taken on trust), and how the spec is built" width="100%">
</picture>

LLM agents write proofs, the kernel checks them, and a person only confirms "does the theorem say what I want?". rocq-pacta gives that person:

1. **The trust base** of each theorem: the statement, every definition it depends on, and the axioms the proof uses. This is all a person has to read.
2. **Sign-off** of that trust base. What is signed is the hash of the kernel term, not the source text.
3. **Final check** (`verify`): a clean rebuild from the declared sources, `rocqchk`, the policy, and a comparison with the sign-offs.
4. **A write gate** for agents: proof-only changes go straight in; changes to the spec, the policy or axioms wait for a person's approval.
5. **Agents**: Claude Code connected to a workspace in one click, with MCP proof tools; every step goes into an event log.
6. **A local web review desk** for review sheets, proposals and the ledger, and the two actions only a person can take: sign-off and approval.
7. **A proof desk** to write or repair a proof by hand, with millisecond responses per step.
8. **Spec evidence** to judge whether a statement is right: examples, probes, mutation testing, and **Check by cases** for people who do not read Rocq.
9. **Writing in words**: say what should be true, or how a proof should go, and Claude Code drafts the Rocq; Rocq and you decide.

Proof scripts and implementations can change freely without affecting sign-offs; change one character of the spec (even just the meaning of a notation) and verification fails.

## Install

You need [opam](https://opam.ocaml.org/doc/Install.html) and Python 3.9 or later (macOS and most Linux systems already have it). The tool goes into an opam switch with Rocq 9.1 or 9.2, and its Rocq plugin is compiled for that switch while it installs.

If you have no switch with Rocq yet:

```bash
opam switch create rocq-9.2 4.14.2
```

```bash
opam install --switch=rocq-9.2 dune rocq-core.9.2.0 rocq-stdlib
```

Install the tool into the switch (opam asks twice; answer yes):

```bash
opam pin add --switch=rocq-9.2 rocq-pacta https://github.com/loiclizzy/rocq-pacta.git
```

Open it; the start page offers the example project:

```bash
opam exec --switch=rocq-9.2 -- rocq-pacta open
```

With the switch active in your shell (`eval $(opam env --switch=rocq-9.2)`), `rocq-pacta` alone is enough. To update:

```bash
opam update rocq-pacta && opam upgrade --switch=rocq-9.2 rocq-pacta
```

To uninstall, `opam remove rocq-pacta`. The tool also keeps recently opened projects in `~/.config/rocq-pacta/`, and in `~/.cache/rocq-pacta/` the builds of not-yet-configured projects, your copy of the example and the tools you install from the page; delete those two folders as well.

**From a clone**, to work on the tool itself:

```bash
git clone https://github.com/loiclizzy/rocq-pacta.git
```

```bash
cd rocq-pacta && opam exec --switch=rocq-9.2 -- bin/rocq-pacta open example
```

The plugin is then compiled the first time you run it (into `_build/`, about a minute) and again whenever its source changes; update with `git pull`.

## Quick start

`rocq-pacta open` starts a local server and opens the browser; everything starts there. Type just `rocq-pacta` and it says what to type next.

The same steps on the command line, on the example project (`rocq-pacta` alone prints where your copy is; in a clone it is the `example/` folder). Show what a person has to read:

```bash
opam exec --switch=<switch> -- rocq-pacta show -C example
```

Sign it off:

```bash
opam exec --switch=<switch> -- rocq-pacta sign -C example
```

Run the final check:

```bash
opam exec --switch=<switch> -- rocq-pacta verify -C example --report trust-report.json
```

The [user guide](docs/guide.md) walks through all of it, with sample output.

## What it stops

| Case | Result |
|---|---|
| Changing proof scripts, adding lemmas, changing the body of `sort` | Passes, hash unchanged; takes effect directly through the gate |
| Weakening the spec (dropping a conjunct) | Sign-off invalidated; becomes a proposal through the gate |
| Source text unchanged, but a `Notation` turns `/\` into `\/` | Sign-off invalidated; `diff` shows the difference the kernel sees |
| Introducing an axiom in a proof | Final check fails; becomes a proposal through the gate, even if only the agent's own files changed |
| `Admitted`, or writing the theorem as an `Axiom` | Fails: not proved |
| A non-terminating function after `Unset Guard Checking` | Fails: kernel checking was turned off |

The full table, with a test for each row, is in the [reference](docs/reference.md#what-it-stops).

## Documentation

| Page | What it covers |
|---|---|
| [User guide](docs/guide.md) | Opening a project, failures, the command line, the web review desk, the proof desk, writing in words |
| [Spec evidence](docs/evidence.md) | Examples, probes, mutation testing, Check by cases |
| [Agents](docs/agents.md) | Claude Code in a workspace, assembled agents, MCP tools, the event log |
| [Reference](docs/reference.md) | Commands, `trust.json`, the trust base, project layout, what it stops |
| [Design choices](docs/design.md) | Why each part works the way it does |
| [Internals and limits](docs/internals.md) | Large projects, implementation, known limitations, tests |

## License

MIT, see [LICENSE](LICENSE).
