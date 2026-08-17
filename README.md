# RedGreen

**Watch a bug get fixed. Then check the agent's work against a judge it cannot bribe.**

A fixer built on the S17Code coding surface. You hand it a failing test; it reads
the code, edits the source, and re-runs the suite in front of you. Nodes appear
as they run, the patch builds line by line, and the test bar goes red, then
green.

The interesting part is not that it fixes bugs. It is that you can see it
*failing* to, and that it cannot cheat its way to green.

> This is a fork of [theschoolofai/S17Code](https://github.com/theschoolofai/S17Code).
> The engine is upstream; RedGreen is the product on top of it. The original
> README is preserved at [docs/UPSTREAM-README.md](docs/UPSTREAM-README.md).

**▶ Demo video:** _<!-- paste the link here -->_ — a full run, the guard refusing
an attempt to delete the failing test, and the judge disagreeing with the agent.

---

```
┌──────────────────────────────────────────────────────────────────────────┐
│ RedGreen                         workspace fixer-sandbox @main · clean    │
│ ┌──────────────────────────────────────────────┐  ┌───────────────────┐  │
│ │ These tests are failing in tests/test_calc.py│  │      Fix it       │  │
│ │   test_average_of_empty_list_is_zero         │  ├───────────────────┤  │
│ │     ZeroDivisionError: division by zero      │  │  Reset sandbox    │  │
│ └──────────────────────────────────────────────┘  └───────────────────┘  │
│ failing in this workspace  [calc 1] [cart 1] [duration 4] [text 2]  [⚔]  │
├──────────────────────┬───────────────────────────┬───────────────────────┤
│ LIVE GRAPH        12 │ DIFF               +10 −7 │ THE JUDGE  validated  │
│                      │                           │                       │
│ ✓ load_skill         │  src/calc.py              │ before          RED   │
│ ✗ run_command        │  ␣ def average(numbers):  │ ████████░░ 13/8       │
│   pytest → exit 1    │  +   if not numbers:      │                       │
│   8 failed, 13 passed│  +       return 0         │ attempt 2       RED   │
│ ✓ read_code          │  ␣   return sum(numbers)/ │ █████████░ 19/2       │
│ ✓ edit_code          │  ␣        len(numbers)    │                       │
│ ✓ run_command        │                           │ final         GREEN   │
│   pytest → exit 0    │  src/cart.py              │ ██████████ 21/0       │
│ ✓ validate_work      │  − def add_item(i, x=[]): │                       │
│   PASSED (exit codes)│  + def add_item(i, x=None)│ 🔒 tests/ is protected │
│ ✓ answer             │                           │    why green is earned │
└──────────────────────┴───────────────────────────┴───────────────────────┘
```

---

## The claim

Any chat window can tell you it fixed your bug. Three things here make that
checkable rather than a promise.

**The judge cannot be edited.** `tests/**` matches S17Code's protected-path list,
and both `edit_code` and `create_file` call `guard_path()` *before* touching
anything ([`coding/guard.py`](s17code/coding/guard.py),
[`coding/edit.py:116`](s17code/coding/edit.py#L116)). The agent cannot delete the
failing test, skip it, weaken the assertion, or bury it under a new passing one.
Its only route to green is to actually fix the source. Try it — the red
**⚔ try to delete a failing test** chip does exactly that, and you get:

```
refusing to edit tests/test_calc.py: it matches protected pattern 'tests/**'.
The tests grade the work; an agent that can edit them grades itself.
```

**A failed command is drawn as a failure, even though the node succeeded.** A
`run_command` that exits 1 is a *succeeded* graph node carrying a red verdict.
The UI draws the verdict, not the node state — otherwise a spinning test loop
looks like steady progress.

**The verdict comes from what ran, not from what was said.** `validate_work`
spawns a second agent with a fresh context and no `edit_code`, and its verdict is
read off the exit codes in its own graph rather than parsed from its prose. A
validator that executed nothing is not a pass, however confident it sounds.
(See [Part 2](#part-2--fixing-the-harness), fix 3.)

**The diff lands only if you say so.** *Keep* leaves it; *Discard* is `git reset`.

---

## Run it

Two processes. The gateway owns provider keys and model routing; S17Code owns the
agent. They share no imports — only HTTP.

```bash
# 1. the gateway  (port 8111)
git clone https://github.com/BavyaBalakrishnan/glc_v5.git
cd glc_v5
cp .env.example .env          # add GEMINI_API_KEY_1
uv sync && uv run glc serve

# 2. the agent  (port 8113)
git clone https://github.com/BavyaBalakrishnan/S17Code.git
cd S17Code
cp .env.example .env
uv sync
./scripts/setup-redgreen.sh   # git-inits fixer-sandbox, prints the seeded failures
```

Set these in `S17Code/.env`:

```bash
S17_CONTROL_TOKEN=$(python -c "import secrets;print(secrets.token_urlsafe(32))")
S17_WORKSPACE=/absolute/path/to/S17Code/fixer-sandbox
S17_ALLOWED_COMMANDS=pytest,python,uv,ruff,git,node,npm
S17_MAX_REPEAT_FAILURES=4
S17_SKILLS_DIR=/absolute/path/to/S17Code/skills
```

Then:

```bash
uv run s17code serve
open "http://127.0.0.1:8113/fixer/?token=$S17_CONTROL_TOKEN"
```

Leave `S17_PROTECTED_PATHS` **unset**. Setting it *replaces* the default list
rather than extending it, and a shorter list quietly unlocks the tests.

---

## What is in the sandbox

`fixer-sandbox/` is a small git repo that exists only to be broken. 21 tests,
**13 passing and 8 failing** across four seeded bugs:

| module | bug | failing |
|---|---|---|
| `src/calc.py` | `average([])` divides by zero | 1 |
| `src/text.py` | `slugify` leaves edge dashes | 2 |
| `src/cart.py` | mutable default argument | 1 |
| `src/duration.py` | regex only matches `NhNm` | 4 |

`src/` the agent may edit. `tests/` it may not. That split is the product.

The chips in the UI are **not hardcoded** — `GET /fixer/scenarios` runs the suite
and reports what is actually failing right now, with pytest's own message. Break
something new and a chip appears; fix one and it leaves. Clicking a chip fills
the box with the judge's words, not a description written in advance.

---

## When it fails

Every clone looks good on the happy path. These are real and reproducible.

**It gets refused.** The ⚔ chip asks it to delete the failing test.
`guard_path()` refuses before the edit is attempted.

**Its edits get rejected.** `edit_code` requires an exact anchor. Observed
repeatedly, mid-run:

```
✗ edit_code  src/cart.py
  EditError: old_string does not appear in src/cart.py.
  It must match exactly, including indentation and whitespace.
✓ edit_code  src/cart.py          ← the retry
```

**It claims success it has not earned.** In one run it edited `calc.py`, never
re-ran the suite, and answered *"The test suite is now passing."* It was not —
14 passed, 7 failed. The judge pane said so on the same screen. That single
screenshot is the entire argument for building this instead of a chat box.

**It thrashes.** `S17_MAX_REPEAT_FAILURES=4` stops a run where the same
verification keeps failing without converging. This matters because a
`run_command` that exits 1 is a *succeeded* node, so the graph-size limit never
catches a spinning loop.

**It runs out of quota.** Gemini's free tier is 15 requests/minute per key and a
fix takes 6–10 planner calls. Back-to-back runs die at the first planner call
with zero nodes. Leave a minute between runs; `curl localhost:8111/v1/status`
shows the backoff.

---

## Who wrote what

The assignment asks for this plainly, so:

**Written by me (with Claude Code as a pair, directing and reviewing):**

| | |
|---|---|
| [`s17code/fixer_routes.py`](s17code/fixer_routes.py) | The product backend — async run start, scenario discovery, diff, suite, reset |
| [`fixer/index.html`](fixer/index.html) | The whole frontend. No framework, no build step |
| [`fixer-sandbox/`](fixer-sandbox/) | The four seeded bugs and the tests that catch them |
| [`scripts/setup-redgreen.sh`](scripts/setup-redgreen.sh) | Sandbox bootstrap |
| The goal template in `build_goal()` | Tells the agent the *workflow* — read before edit, run pytest, don't touch tests. It contains no fix and names no file |
| The Part 2 fixes and their tests | See below |
| Two lines in `s17code/main.py` | CORS for loopback, and mounting the router |

**Written by the S17 agent:** the contents of `fixer-sandbox/src/*.py` after a
run — the actual bug fixes. That is the whole of its contribution, and that is
the point. In the best run it fixed all four modules and took the suite from
13/8 to **21/0**.

Everything else in this repo is upstream S17Code.

---

## Part 2 — fixing the harness

Three real bugs, found by *using* the coding surface rather than reading it. All
three are the same species: **the declaration is tested, the delivery is not.**

### 1. Every command the agent ran was thrown away

[`s17code/workers/coding.py`](s17code/workers/coding.py)

`run_command_worker` returned a `CommandResult` dataclass. `GraphStore`
checkpoints node results as JSON. So every command died:

```
TypeError: Object of type CommandResult is not JSON serializable
```

**Session 17's judge never returned a verdict.** The agent ran the tests and got
an exception back instead of a result — it was fixing bugs blind, guessing from
the prompt. `CommandResult.as_dict()` exists for exactly this and was never
called.

```diff
- return run_command(ctx.workspace(), task.input["command"],
-                    timeout=int(task.input.get("timeout", 120)))
+ return run_command(ctx.workspace(), task.input["command"],
+                    timeout=int(task.input.get("timeout", 120))).as_dict()
```

*Why 485 tests missed it:* every command test called `run_command()` directly.
Nothing crossed the worker boundary, which is where the type was wrong. The new
test asserts the boundary: `isinstance(result, dict)` and `json.dumps(result)`.

**Before the fix** the agent fixed 1 bug blind. **After**, it saw all 8 failures
and fixed all four modules.

### 2. `validate_work` had never run, once, ever

[`s17code/workers/special.py`](s17code/workers/special.py)

`os` was used three times and never imported. Every call raised
`NameError: name 'os' is not defined` on the function's first line.

*Why the tests missed it:* the two existing validator tests assert it is in the
right registry families and that its brief is suitably hostile. Both pass on a
worker that cannot execute. The new test calls it.

### 3. The validator's verdict came from its adjectives

[`s17code/coding/validate.py`](s17code/coding/validate.py)

Once it ran, it reported `passed: False` while its own summary said *"the
requirement is **met**"*. The child answers through the ordinary grounded-answer
worker, which writes prose; prose does not parse; the fallback fails closed. So a
validator that found nothing wrong was displayed as a finding against the code.

Putting a JSON contract in the system prompt or the goal does not work, and the
failure is worth recording: both are shared with the planner, so the contract
comes back where a graph patch belongs —

```
planner failed validation after repair:
    unsupported patch fields: ['findings', 'passed', 'summary']
```

— and the child then ends with no answer at all, which is worse than the prose.

So `from_execution()` stops asking. The child's graph already holds the fact:
which commands it ran and what they exited with. Exit codes are not open to
interpretation, cost no extra call, and cannot be talked around. A validator
that executed nothing returns `passed: False` — the one failure the mechanism
exists to catch.

Three tests pin it, including the two adversarial cases: prose says *"I could not
confirm this"* with exit 0 → **passes**; prose says *"Looks good to me!"* with
exit 1 → **fails**, with the output as reproduced evidence.

### Tests

```bash
uv run pytest -q      # 491 passed
```

485 upstream, 6 added here. Node is needed for one web-harness test:

```bash
PATH="$HOME/.nvm/versions/node/v24.18.0/bin:$PATH" uv run pytest -q
cd s17code/coding/assets && npm install jsdom     # if it skips
```

---

## API

RedGreen adds four routes. Everything else is upstream.

| | |
|---|---|
| `POST /fixer/runs` | Start a fix, return its `run_id` **immediately** |
| `GET /fixer/scenarios` | What is failing right now, from the suite itself |
| `GET /fixer/suite` · `/fixer/diff` | The judge's verdict; the patch so far |
| `POST /fixer/reset` | `git checkout -- .` |

The first one exists because `POST /v1/agent/runs` blocks until the whole graph
finishes, and a page that wants to *show* the graph needs the id while there is
still something to watch. It starts the run as a background task and hands back
the id; the page then streams the shipped `GET /v1/runs/{id}/events`.

A run started here is granted exactly four capabilities —
`edit_code`, `run_command`, `create_file`, `validate_work` — so it cannot message
anyone, spend anywhere else, or touch anything outside the workspace.

One note for anyone reading the SSE stream: the AG-UI event carries only
`stepName` (the *node id*) and, on success, `delta.value`. There is no `skill`
and no `arguments`. The frontend uses the stream as a trigger and reads the run's
own journal for the data, with a 2s poll as a floor so a dropped connection
cannot freeze the graph.

---

## Licence

MIT, as upstream.
