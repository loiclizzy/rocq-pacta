# rocq-pacta: User guide

**English** · [中文](guide.zh.md) · [Français](guide.fr.md)

[README](../README.md) · **User guide** · [Spec evidence](evidence.md) · [Agents](agents.md) · [Reference](reference.md) · [Design choices](design.md) · [Internals and limits](internals.md)

Opening a project, what to do when something fails, the command line, the web review desk, the proof desk and writing in words.

---

## Opening a project

Requires Rocq 9.1 or 9.2, dune, and Python 3.9+. Run the commands below inside an opam switch that has Rocq (prefix them with `opam exec --switch=<switch> --`); if you forget, the tool lists the switches on this machine that have Rocq and gives complete command lines you can copy.

```bash
rocq-pacta open
```

Everything starts here. It starts the local server and opens the browser; when the current directory is not inside any project, the page has a single input: **Open a project or a file**.

- The input completes paths like a shell: it lists the folders and `.v` files at the current level, with configured projects and not-yet-configured Rocq projects each marked. ↑↓ to select, ⇥ to enter a folder, ⌥↑ to go up one level, ⏎ to open.
- You can also browse with the mouse: the first row of the list, `..`, goes up one level; every segment of the path bar above is clickable; on the right are Home and Started here (the folder the tool was started from).
- **Browse…** opens the system's own folder picker (the Finder picker on macOS, zenity or kdialog on Linux). If the chosen folder is a project or inside one, it opens directly; if not, the page lists what is inside it and says why it cannot be opened. The button is absent when the server is reached over ssh or the machine has no graphical interface.
- You can open a project folder, any subfolder of a project, or a `.v` file: opening a file opens the project it belongs to and goes straight to that file's proofs.
- Below are recently opened projects and an "open the example project" link.
- Once a project is open, click the project name at the top left to return to this page and switch to another project.

You can also give a path directly: `rocq-pacta open example`, or `rocq-pacta open theories/Sort.v`. When you don't know what to type, type just `rocq-pacta`: it starts nothing, and only says what the current directory is and what to type next.

**Missing libraries are reported as soon as you open the project.** The top of the project page lists the libraries that the sources load but that are not installed in this opam switch, and the opam packages that provide them (first from the project's own `*.opam` files, then from the `logpath:` tags of packages in the opam repository). You can select all or only some. As soon as the card appears, the page asks opam for an install plan (`--dry-run`, about ten seconds, installs nothing). If the plan only adds new packages, the card shows an **Install …** button that installs in one click. If it would downgrade, rebuild or remove any installed package, the card lists the packages that would change and only gives the command; a person decides. During installation the top bar and the card say only what is being installed, into which switch, and opam's output; when it finishes, analysis reruns automatically and the card reports the result. You can also install in a terminal yourself and then click **Check again**. When another switch already has these libraries, the card offers a button to "reopen in that switch". When the project requires a Rocq version that differs from this switch's, that is explained here too: installing libraries cannot fix it. On the command line this is `rocq-pacta deps` (add `--plan` to see the install plan; nothing is installed).

**Projects that are not configured yet can be opened too** (they have `_CoqProject` but no `trust.json`). Once open, you can look at its files and proofs and write proofs in the proof desk; but no theorem is audited, and nothing is written into the project (builds go under `~/.cache/rocq-pacta/projects/`). The project page has a **Choose what to audit**: tick the theorems to vouch for (you can search by name); the page first shows the complete `trust.json` it will write, writes the file only after you confirm, and the project then becomes audited in place. On the command line the same thing is `rocq-pacta init`.

**After configuration you can still change which theorems are audited.** **+ Audit more theorems** below the theorem list in the left column (or Audit more to the right of the theorems section on the project page) opens the same picker, with already audited theorems pre-ticked: you can search, add new ones, or remove old ones. Before writing, it says what will change (which theorems are added, which are removed, which `spec_modules` are added), and the complete new file can be expanded. On the command line: `rocq-pacta audit add name…` and `audit remove name…`; with no arguments it lists the theorems being audited.

The first time you open a configured project, it has to be compiled in full; the page shows which file it has reached and how much time remains.

## When something goes wrong

Every failure comes with a **What you can do** card listing what can be done: each step is a button, a place to go, or a command to copy, and the last one is always **Build again**.

| Failure | Steps offered |
|---|---|
| Compile error | Open the failing file and line in the proof desk or an editor; when the project looks like it was compiled with another opam switch, the first step is to reopen in that switch |
| Missing libraries | See the missing-library card above |
| Rocq or the plugin cannot run in this switch | Switch to one where it runs |
| `trust.json` is unusable | Choose what to audit again, or edit the file by hand |
| The project file cannot be read | Fix the project file, or open another project |
| The tool itself fails | Copy the error for a report |

Below the card you can expand all opam switches on this machine that have Rocq: each one's Rocq version, whether rocq-pacta can run there (the plugin supports 9.1 and 9.2, and dune is also needed), which modules loaded by the project it lacks, and evidence of which one the project was compiled with. There are two pieces of evidence, and neither requires running anything: the `*.conf` that `rocq makefile` left in the project records the Rocq path it used (`COQMF_COQLIB`); and the version stamp at the start of the compiled `.vo` files next to the sources is compared with each switch's `Prelude.vo`. **Reopen in …** makes the server replace itself with `opam exec --switch=… -- rocq-pacta open`, keeping the same port and token, and the page reconnects automatically; if it has not reconnected within a minute, the page gives the start command. If the proof desk has unsaved steps, it asks first.

Pages that need analysis results (Check by cases and others) show the same card when the build fails. When a button action fails (Final check, mutation testing, installation), only a dismissible notice appears at the top of the page. When the server cannot be reached, the page gives the command to restart it.

## Quick start (command line)

The same things can be done without a browser:

```bash
opam exec --switch=<switch> -- rocq-pacta show -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta sign -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta verify -C example --report trust-report.json
```

The first run compiles the plugin with the current toolchain; the output goes into `_build/`.

The review sheet printed by `show` (excerpt):

```text
Example.Check.sort_correct
  proof       proved, no axioms
  sign-off    unsigned
  to review   9 lines

Statement
    Spec.is_sorting_algorithm Sort.sort

Subjects - what the theorem is about. Only the type is trusted; the body may change.
    Sort.sort : list nat -> list nat

Spec definitions - read these
  -- Example.Spec.is_sorting_algorithm (definition)
    Spec.is_sorting_algorithm =
    fun f : list nat -> list nat =>
    forall l : list nat,
    Sorted.Sorted le (f l) /\ Permutation.Permutation l (f l)
         : (list nat -> list nat) -> Prop

Assumptions - what the proof takes for granted
    none

Trusted libraries - hashed, not shown: 7 definitions
```

## Review desk (web)

```bash
opam exec --switch=<switch> -- rocq-pacta serve -C example --open
```

The server listens only on `127.0.0.1` and prints a URL with a token at startup. The page and the command line use the same code and show the same content. The interface is in English, Chinese or French; see Languages.

The token is written after the `#` in the URL. The page reads it, removes it from the address bar, and keeps it only in that tab. So in a new tab, or after the server restarts (each start uses a new token), open the full printed URL again; pasting it into the tab that is already open also works. To keep the token fixed, set the environment variable `ROCQ_PACTA_TOKEN`.

| Page | Contents |
|---|---|
| Start page | The page when no project is open: one input to open a project or a file; recent projects |
| Project | The current state and the next step; see below |
| Theorem | The review sheet, read one card at a time: statement, evidence, definitions, assumptions, trusted libraries, sign-off; when a sign-off is stale, the kernel-level difference comes first |
| Check by cases | For people who know the domain but do not read Rocq: a set of multiple-choice questions whose answers the kernel computes. See "Check by cases" |
| Proof desk | The project's proofs listed by directory; click one to start writing or repairing it |
| Agents | One-click Claude Code setup, runnable agents and the builder page, more proof tools, workspaces. See "Agents" |
| Proposals | The agent's description (marked as unverified), why approval is needed, the effect on each theorem's trust base, file diffs |
| Ledger | All assumptions, sign-offs and their history, proposal records, who owns each file, the policy, whether the log hash chain is intact; in a git repository, it can also run the gate check against a git revision (same as `gate --base`) |
| Activity | Agent sessions and every event |

Everything the command line can do, the page can do too, except starting the server itself (`serve`, `open`) and `mcp`, which is for agents (the Agents page connects it for you).

The top bar has only the project name (click it to switch projects), the Rocq version, whether the analysis is in sync with the sources on disk, **Final check**, and the **Environment** toggle.

### Interface

The interface itself is only black, white and grey. Color is used only to show where a statement comes from, so whenever color appears, it means something:

- Blue: signed off by a person.
- Green: checked by the kernel; also used for "done" (fully signed modules, a passed Final check).
- Amber dashed: said by an agent, verified by no one.
- Red: assumptions, or something that was blocked.

Each page has at most one solid primary button, the most important action on that page (sign, open, save, the next step on the project page); in-place actions have a light blue background; everything else is a rounded button on a light grey background. Only the system's own interface font is used, with a monospace font for code, and the page requests nothing from outside. Body text is 15px, minimum 12px; titles are 32px and section titles 21px; secondary text has a contrast ratio above 5:1 in both light and dark modes. Colors and spacing are all variables at the start of `app.css`, one set for light and one for dark. Each sidebar item shows only its name; its purpose is in the hover tooltip and is repeated at the top of each page; when the window is narrow, the sidebar collapses into a row of links.

### Languages

The page speaks English (the default), 中文 or Français. The switcher is in the top bar and on the start page; each language is written in its own language, so it can be found by someone who reads no other. The choice is remembered by the browser.

What is never translated: Rocq code and anything in a code block, names of theorems, modules, files and folders, commands, and what a person or an agent wrote (a proposal's message, a source comment). Compiler and opam output is shown as it comes. The command line and everything written for agents (`CLAUDE.md`, the MCP tools, the instructions of an agent built from blocks) stay in English.

To add or change a text: write it in English in the page code, then run `python3 tools/i18n_extract.py` to see the keys, add the Chinese and French to `tools/i18n/zh.json` and `tools/i18n/fr.json`, and run `python3 tools/i18n_build.py`. `tests/test_i18n.py` fails when a text has no translation. In the browser, `I18N.missed()` in the console lists what was shown in English for want of a translation.

### Project page

The first page you see after opening a project, from top to bottom:

- **A one-sentence status**, for example `1 of 2 audited theorems are signed. 1 is waiting for a person.`
- **The next step, as one button**: review and sign the next waiting theorem, or decide on a proposal; when everything is signed it is **Run the final check**, and once that passes, a green mark. Beside it, a line of links for people who do not read Rocq: **Check by cases**.
- **Dependency bar**: all declarations the audited theorems depend on, split into three segments by the kernel's own dependency graph, with widths proportional to counts: **for a person to read** (definitions that give the statements their meaning; blue, darker for the part already read), **needed only by the kernel** (lemmas and definitions used only in proofs; green, nobody needs to read them), **accepted on trust** (from trusted libraries; hatched). This one bar is the whole idea of the tool.
- **Proposals** waiting for a decision.
- **How the spec is built / How the project is built**: architecture maps; see below.
- **The audited theorems**: one card per theorem: name, location, the first lines of the statement, whether it is kernel-checked, sign-off status, how much has been read, and the action to take. **Audit more** on the right changes which theorems are audited.
- **How a review works**: a three-step explanation (read, judge, sign) and the keys; it can be collapsed, and brought back with `?` or from the sidebar.
- **Where it lives**: the project map. Each source file is a block whose area equals its line count, grouped by folder, with the same colors as the dependency bar: contains something for a person to read, needed only by the kernel, used by no audited theorem (grey). Spec modules have a thick border; files containing unproved lemmas have a red dot. Hover to see the file's numbers; click to go to its proofs in the proof desk. Beyond 1500 files, only the folder level is drawn.
- **Proofs**: the total and how many are unfinished.
- **Small changes to the spec**: mutation testing; click **Try 40 changes** to start.
- **Final check**: see below.

A project that is not configured shows the card for choosing what to audit, the proof status and the file map.

### Architecture maps

The toggle to the right of the title switches between the two maps; the choice is remembered in the browser.

**The spec** answers "where do I start reading". A statement may rest on hundreds of definitions spread across dozens of modules; start reading from any one of them and every concept you meet is built on something you have not read yet. This map draws only the modules whose definitions give the audited statements their meaning (the top says how many of the project's modules that is), arranged in rows:

- A module goes one row below the lowest of the modules that use it. So **each row uses only the rows below it**.
- **The top row is what the statements are written directly on top of; start reading there**; the bottom row is the foundation of everything (identifiers, time and the like). Reading downward, each concept appears before the things it is made of.
- Each box is a module: name, how many definitions to read, how many lines, and a thin bar at the bottom showing its length (darker for the part already read). A box with a vertical bar on its left is a module named directly by some statement.
- A box's color shows how far the review has got: light blue means still to read; with all its definitions marked read, a deeper blue, labeled `✓ read · not signed yet`; when all the audited theorems that rest on it are signed, solid green, labeled `✓ signed`; when only some of them are signed, light green, labeled `✓ signed · 1 of 2`; when one of those signatures has gone stale because the content changed, amber. Hovering says which theorem it was signed along with and which ones are still waiting. Signature state is updated on every poll.
- Lines mean "uses", and only those that cannot be inferred from other lines are drawn (if A uses B and B uses C, there is no line from A to C). Hovering a module keeps only what it uses and what uses it; the rest fades.
- Click a module to go to its first definition in the review sheet. **Start at the top** goes to the first definition in the top row.

**Whole project** answers "what does the project look like": every module of the project, arranged in rows by import (`rocq dep` reads only the sources and compiles nothing; it rereads only when the sources change). The top row holds modules that nothing imports; each row imports only the rows below it. Colors match the dependency bar and the file map: blue gives the audited statements their meaning, green is used only in the proofs of these theorems, grey is used by no audited theorem; a vertical bar on the left means the module contains an audited theorem, and a red dot means it has unfinished proofs. Click a module to go to its proofs in the proof desk.

In both maps, modules that do not fit in a row fold into `+ N more`; hovering lists the folded module names. Beyond 400 modules, lines are no longer computed.

During review, definition cards follow the order of The spec, and each card shows which row its module is in; within a module, the order is the order in which they are written in the source file. Paging through card by card follows this top-down order.

### Final check

This is the same code as `rocq-pacta verify` on the command line and what runs in CI; it is the formal check before handing over or merging. The section of the same name on the project page lists its four steps before it runs:

1. Recompile every source file from scratch, reusing nothing compiled before.
2. Check the compiled results again with `rocqchk`, rather than trusting only the compiler that wrote them.
3. Every audited theorem is fully proved (no `Admitted`) and depends only on axioms that `trust.json` allows.
4. Every theorem has been signed by a person, and nothing it rests on has changed since.

After the run, each step gets a tick or a cross, with problems listed under the step that failed; steps not reached say `Not reached`, and without `rocqchk` installed it says `Skipped`. When it is bound to fail as things stand (theorems still unsigned or unproved), it says so before running and links to those theorems, and the run button is not the primary button. The result is valid only for the sources, `trust.json` and signatures as they were at the time of the run; if any of them changes, the header no longer shows passed, and the section says the result is out of date. It is as slow as the first build.

### Environment panel

When you review a statement or write a proof, the right side of the page has an **Environment** column stating the conditions under which this project is checked:

| Group | Contents |
|---|---|
| Toolchain | Rocq and OCaml versions, the opam switch, the path of `rocq` |
| Libraries | Trusted libraries, the opam package and version for each, and how many of their definitions the audited statements use |
| Project | The project file, `-Q`/`-R` mappings, arguments passed to rocq |
| Policy | How many theorems are audited, how many spec modules, which axioms and plugins are allowed |
| Compiled files | Size of the shared compiled files, how much the last build reused, how many files compile at once |
| Tools | Whether the kernel, `rocqchk`, the analysis plugin and dune are available |
| This proof (proof desk only) | File and line, module, enclosing Section, the `Require`s above it, the closing tactics tried automatically, available queries, the per-step time limit |

It sits next to the work because all of this is part of what a sign-off and a `Qed` mean: the same statement under a different Rocq version, a different library version or one extra argument is a different statement. The **Environment** button at the top right toggles this column, and its state is remembered. The opam package for each library is matched by package name and read from the package directory in the switch; opam is not run.

### Review cards

Code blocks have four views, switched in the `View` menu at the top right: **Formula** (drawn as mathematical formulas: `f(x, y)`, `Σ`, `≤`, `∈`; implicit arguments and coercions do not appear; long formulas are broken into indented lines at ∀/∃, ⇒, ∧; definitions are written `f(x, y) ≔ …`), **Readable** (the default: printed the way the theorem's own file reads it, with the notations and scopes that file imports, written `F <= R`, `A + 1` rather than `is_true (leq F R)`, `addn A 1`), **Expanded** (notations, implicit arguments and coercions all spelled out), **Kernel term** (the normalized form that is hashed; these are the characters the sign-off covers). In Readable, `<=` `>=` `<>` `->` `<->` `/\` `\/` `forall` `exists` `\in` are by default drawn as ≤ ≥ ≠ → ↔ ∧ ∨ ∀ ∃ ∈; hovering a symbol shows the original; **math symbols** in `View` turns this off.

**Review is read one card at a time; the page itself does not scroll.** The screen holds only three things: a line at the top saying where you are in the whole, one card in the middle, and a bar at the bottom saying what to do next. When a card is longer than the window, it scrolls inside the card.

The order of the cards is fixed; it is the order of the review:

| Card | Contents |
|---|---|
| Statement | The statement split into three parts (For every / if / then) and the original as Rocq prints it; when the sign-off is stale, an extra card "what changed since the sign-off" comes first; after it comes a card with the words the statement uses |
| Evidence | Examples, probes, unnoticed changes |
| Definitions | First a contents card (the modules to read, in reading order, and how much of each has been read), then **one card per definition** |
| Assumptions | What the proof uses without proving it |
| Trusted | Definitions used from trusted libraries; click a name to see one of them |
| Sign | Three confirmations and the signature |

The top line has six tabs (these six steps, numbered) and a thin bar: each segment of the bar is a module, with width proportional to its number of definitions; the filled part is what has been read, and the current module is framed. Clicking a tab or a segment jumps there.

The bottom bar is always in the same place: `← Previous` on the left, the card's main action on the right. On definition cards it is `Mark read · next`; on other cards it is `Next`.

| Key | Action |
|---|---|
| `↵` | Move forward; if the current card is an unread definition, mark it read first |
| `←` `→` (or `k` `j`) | Previous card, next card, without marking |
| `m` | Mark or unmark the current definition without moving |
| `n` | Next unread definition |
| `/` | Search box: find a definition or constructor by name; Enter jumps to it |
| `?` | Help and keys |

Moving between cards:

- **Names are links.** Click a name in the statement or in any definition to go to that definition's card; click a constructor to go to its inductive type. The browser's Back returns to the card you were just reading.
- **Names are shown short.** `Example.Spec.is_sorting_algorithm` is shown as `is_sorting_algorithm`: the shortest form that does not share its ending with any other name on the page; hovering shows the full kernel name. `short names` in the `View` menu turns this off; the Kernel term view is never altered.
- **Each definition shows where it is written** (`theories/Spec.v:10`). Click it to expand the original source below the kernel view, together with the comment above it and line numbers; `Open in editor ↗` opens that line in an editor. Examples, unnoticed changes and the theorem itself carry the same location links, and `Proof` next to the theorem goes straight to the proof desk to replay its proof.
- **Each card is an address** (`?at=…`), so you can send the link to someone. Paging card by card adds no browser history entries; only jumps do. So Back means "back to the card I was reading before the jump", not "the previous card".

**Check by cases uses the same cards**: one question per card; the thin bar at the top has one segment per question (green agrees, red disagrees, grey unanswered); after answering, `Next question` goes to the next unanswered question, and the last card is a summary.

Hundreds of definitions cannot be read in one go. The main action under each definition card is `Mark read · next`:

- **Cards already read carry `✓ read`**; when you pass them again, the main action becomes `Next`, with `Mark unread` beside it.
- **The mark is bound to the content read** (the kernel form of the definition), not to the name. If the definition changes, the mark is automatically invalidated and the card says `changed since you read it`; change it back and the mark is valid again. So after a sign-off goes stale, only the few definitions that changed need rereading.
- **Each definition is read only once**: if several theorems rest on it, it counts as read in the review of each of them.
- Progress shows in several places: the number on the Definitions tab (`7/467`), the thin bar, each module's small bar on the contents card, the architecture map, the sidebar, and the sign-off card. `Next unread` (`n`) jumps to the next unread one.

Marks are stored in `.trust/reading.json`, not in git; they are the reviewer's own record. They are not part of the sign-off and do not block signing off.

Rocq code is colored in the usual way: commands (`Theorem`, `Definition`, `Inductive`, `Qed`), term keywords (`forall`, `fun`, `match`), tactics, `Prop`/`Type` and numbers, and comments each have their own color; `Admitted`, `Axiom` and `admit` are red. The same holds for the review sheet, the statement, script, goals and query results in the proof desk, and diffs everywhere.

Editor links default to VS Code (`vscode://file/{path}:{line}`). To use another editor:

```bash
rocq-pacta serve -C example --editor-url 'cursor://file/{path}:{line}'
```

You can also set the environment variable `ROCQ_PACTA_EDITOR_URL`; an empty string hides editor links, and the source is then shown only in the page.

When you sign off, the page sends the server the trust-base hash it displayed; the server rebuilds from the sources and records the sign-off only if the result is the same. If the sources changed after you loaded the page, the sign-off is refused and you are asked to review again.

Because this page can sign off and approve, it has these protections:

- Every endpoint requires the token. The token sits after the `#` in the URL, so the browser never sends it to the server and it does not end up in logs.
- `Host` and `Origin` are checked, rejecting DNS rebinding and cross-site requests.
- Everything from the project is shown only as text; the page does not use `innerHTML`, and it has a CSP that forbids inline scripts and inline styles. Even a `<script>` in a proposal description written by an agent is just a piece of text.

### For people who do not read Rocq

People who know the domain but not Rocq should also be able to judge whether a statement says what they want. The review sheet does three things for this, and none of the three **rewrites anything**: a rewrite would be a different text, while what is signed off is the original one.

- **The statement is split into three parts** (first card, *What it says*): **For every** is the objects it talks about, **if** is its premises, **then** is the conclusion it asserts. Rocq does the split, and every line is printed from the kernel term; whether something is "a premise or an object" is decided by whether it is a proposition. A conclusion that is a conjunction is split into several items. Many spec problems are in the premises (with premises too strong, the theorem hardly ever applies), and listing the premises separately is the cheapest check.
- **The words the statement uses** (second card, *The words it uses*): the definitions the statement names directly are listed one by one, each followed by the comment just above it in the source, that is, the author's own explanation. Each definition card also shows its comment at the top. Comments use the "verified by no one" style (amber dashed): they help understanding, but the kernel does not look at comments, and if one is wrong nothing will notice.
- **A key to Rocq notation** (*How to read the Rocq on this page*): about thirty forms such as `forall`, `->`, `/\`, `match`, `fun`, `option`, one line each, with those that appear in this statement listed first. With **explain Rocq** ticked in the `View` menu, each code block lists the forms it uses below it. The key is the same for every project; it explains the language, not a particular piece of code.

These let a domain expert understand the **top level**: what the statement says, what its premises are, what each of the words it uses means, and then follow the architecture map downward. They do not replace reading every definition: what is finally signed off is still the kernel term, and the person signing is still responsible for "I have read it".

Understanding is one path; the other is **answering questions instead of reading**: give a concrete situation, ask what the result should be, and see whether the spec gives that. This is **Check by cases** in the sidebar; see "Check by cases" below.

## Proof desk (writing proofs by hand)

Click **Proof desk** in the sidebar, or **Prove** next to any Admitted lemma.

**Proofs are listed directory by directory:**

- The top line shows the total and the number of unfinished proofs; when there are unfinished proofs, they are listed separately first (at most 8, expandable to all).
- Below is the directory tree: folders, then `.v` files, then the proofs in each file, in the order written. Each folder and file shows the number of proofs, the number unfinished (in red) and a completion bar, so you can see which branch has the problems without opening anything.
- A folder that contains only one subfolder is merged into one line (`analysis/facts/`).
- At first only the first level is expanded; **Open all folders** and **Close all** expand or collapse everything at once.
- When you type in the filter box (or tick unproved only), only matching branches are shown, expanded automatically, and Enter opens the first one. When you arrive from the file map on the project page, the tree is expanded straight to that file and it is highlighted.
- Only expanded parts are drawn, so even a project with thousands of proofs starts as just a few lines.

When you open a proof, the script already in the file is replayed automatically up to the first failing step, and the cursor stops there. So it serves both for writing from scratch and for repairing a proof broken by an upstream change.

**Three lines of context at the top** answer "where is this, what is it for, why prove it":

| Line | Contents | Source |
|---|---|---|
| Where | File and line, module, enclosing Section / Module, which proof in the file it is, links to the previous and next proofs | Source |
| Says | The `(** ... *)` comment above the statement | Source |
| Needed by | The dependency chain from some audited theorem down to this lemma, for example `sort_correct ← sort_is_sorting ← insert_perm` | The kernel's dependency graph, including proof terms |

Click More to expand "directly used by" and "uses". Every name in the chain is clickable. Long chains show only both ends; the middle expands when clicked.

**The script with a cursor is on the left, the goals on the right.** As in an IDE, the script is in two parts: steps above the cursor have been executed, those below are waiting. The right side always shows the proof state at the cursor.

**Move forward and back as in an IDE.** Four buttons sit above the script pane, with the current step number next to them:

| Button | Key | Action | IDE equivalent |
|---|---|---|---|
| ↓ Step | ⌥↓ | Execute the next step: if the input has text, execute that; only when the input is empty, execute the next waiting step | Forward |
| ↑ Back | ⌥↑ | Go back one step | Backward |
| ⇊ Run all | ⌥⇧↓ | Execute what is in the input first, then all waiting steps, stopping at the first failure; press Esc during execution to stop | Go to end |
| ⇈ Start | ⌥⇧↑ | Go back to the start of the proof | Go to start |
| Click any step | | The cursor goes straight to that step: clicking an executed step goes back to it, clicking a waiting step executes up to it | Go to cursor |
| Edit | ⌥⏎ | Take the next waiting step into the input to edit and then execute it; clearing the input deletes it | Editing unexecuted text directly |

**The input sits at the cursor, and what is written in it is the next step.** After you type a tactic, pressing Enter, clicking ↓ Step and pressing ⌥↓ do the same thing: they execute it; this holds even when waiting steps follow, and it goes in front of them. When you click a waiting step, likewise, what is in the input is executed first, then everything up to the clicked step.

These keys work anywhere on the proof page; focus does not need to be in the input. Going back needs no recomputation, because the state after every step is kept; only going forward actually executes. When you open a proof that is already finished, the script has been fully executed, and the goals pane shows a hint: press ⇈ Start to go back to the beginning, then step through.

Keys in the input:

| Key | Action |
|---|---|
| Enter | Run the tactic typed; several sentences can be typed at once; a missing final period is added automatically |
| ⇧Enter | New line |
| ⇥ | When the input is empty, accept the first tactic that closes the goal |
| ↑ / ↓ | Input history |
| ⌘S, or typing `Qed.` | Have the kernel recheck the whole proof with `Qed`, then write it back to the source file |

- **The same input is used for queries**: typing `Search …`, `Check …`, `Print …` or `About …` does not go into the script; the result appears at the bottom right, and clicking a name in the result inserts it into the input.
- **Closing tactics are tried automatically**: at each new goal, the background tries `assumption`, `reflexivity`, `easy`, `auto`, `eauto`, `lia`, `congruence`, `tauto`, `constructor` in turn, and shows only those that really close the current goal. Accepting one needs no re-execution, because that state has already been computed.
- **Bullets follow automatically**: when a subgoal is done, Rocq says what the next bullet is, and the input fills it in for you.
- **Moving the cursor never loses steps or changes their order**: steps you go back over move to the front of the waiting queue; a step taken into the input and edited is put back into the queue in its edited form before the cursor moves. When a step fails, it is handed to the input together with Rocq's error, and the following steps keep waiting.
- **Changes are marked in the goals**: hypotheses added or changed by the last step have a green edge. After a step runs, only what that step itself said is shown (warnings, `idtac` output); the goals are not printed again.
- **What is to be proved is always on screen**: the statement is pinned to the top of the script pane, the conclusion of the current goal is pinned to the bottom of the goals pane, and the hypotheses scroll above it.
- **Saving touches only what changed**: steps that were already in the file and still hold are kept as they were, including their indentation and the comments between steps; new steps are aligned with the existing columns, and bullets go back to the original column of their level. Saving with no changes leaves the file byte-for-byte unchanged (at most `Admitted.` becomes `Qed.`). Before saving, it checks that no one else has changed the file above this proof.
- **Braces**: when `{ tac. }` is immediately followed by `Qed.`, the last `}` counts as a step of the script. When all goals are done but a `{` is still open, the page says so and fills in the `}` for you.
- **Unsaved steps: ask before losing them**: before switching projects, reopening in another switch or closing the tab, the page compares the script in the file when it was opened with the current script, and asks first if they differ.

The proof desk runs in a shadow copy of the sources (`.trust/prove/`) and leaves no `.vo` in the project directory. Like everything else here it is only an aid: after saving, the project is reanalyzed as usual. The proof desk is a tool for people, and does not go through the gate.

## Writing in words

Reviewing is one half; the other is writing. **Write** in the sidebar turns a statement said in plain language into Rocq, and the proof desk turns a hint said in plain language into proof steps. The writing is done by Claude Code, the assistant already on this machine; rocq-pacta asks it one question at a time, without tools, and still handles no key.

**A statement.** On the Write page:

1. Say what should be true, in any language, and choose the file it goes into.
2. **If the words can be read in more than one way, you are asked first**: a short question with the readings to pick from ("does it count duplicates, or only which values are present?"). Nothing is written until you have chosen; the choice goes back with your words.
3. The draft is compiled by Rocq **where it would go** (at the end of the file, inside the module the file ends with) before you see it. If Rocq refuses, the writer is given what Rocq said and tries again, up to three rounds.
4. You are shown the Rocq, the writer's own reading of it in your language, and whether Rocq accepts it. The card has the amber dashed border of everything an agent says: the Rocq is what counts, the reading is a claim.
5. **Add to the file** writes it. A theorem goes in as `Admitted`, with a link to prove it on the proof desk. A draft Rocq does not accept cannot be added.

**A larger result.** Switch the page to **A larger result** when what you want cannot be one statement. The writer is then shown what the project already has (every definition and lemma of the file and of the files it loads, as they are stated, with the comment above each; in a large project it first sees only the names and asks for the ones it wants written out), and answers with an outline in four parts:

| Part | What it is | Who checks it |
|---|---|---|
| The result | one `Theorem` | you read it |
| New definitions | only where nothing existing will do | you read them: the result means what they say |
| Left to prove | lemmas, each one sentence, added as `Admitted` | nobody needs to read them; the kernel will, when they are proved |
| Already in the project | the existing definitions and lemmas it stands on, with file and line | already there |

The result comes **with its proof from the lemmas actually written**, and Rocq compiles the whole outline with the lemmas admitted. When that goes through, the kernel has checked the outline: if the lemmas hold, the result holds. So the decomposition is not a matter of anyone's judgment, and a lemma that turns out to be wrong shows up as a lemma nobody can prove. If no proof of the result from the lemmas goes through in three rounds, the page says so in amber and the result would be added `Admitted` too. **Add all of it to the file** writes it; each lemma left is a link to the proof desk, or work for the "complete Admitted proofs" agent.

On the sample project, "after sorting, the first element is the smallest of the original list" came back in 31 seconds as: one theorem, one new lemma (`sorted_head_le`), three things reused (`sort_is_sorting`, `sort`, `is_sorting_algorithm`), and a five-step proof of the theorem from them that Rocq accepted on the third round.

**A proof.** On the proof desk, under the script, there is a line *or say it*: "by induction on l, then simplify". The writer sees the statement, the steps already run, the goal, the file, and what you said; it answers with tactics, which are put in the script as **waiting steps**. Nothing has run: Step and Run all run them one by one like steps you typed, and the kernel says which go through. Where the writer is not sure it stops, and says so.

What this does not change: a statement added this way is read and signed like any other, a proof is whatever passes `Qed`, and the event log records what was drafted (`agent`) and what was added (`human`). A draft may not contain `Axiom`, `Parameter`, `Require` or a proof.

What leaves the machine: the file the statement goes into (or the file the proof is in), your words, the goal, and Rocq's error messages are sent to Claude Code, which sends them to its model. Nothing is sent until you press the button.
