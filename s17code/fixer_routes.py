"""RedGreen — a bug fixer built on the S17Code coding surface.

Product code, not harness code. Nothing here plans, executes or judges anything:
the live graph does all of that. These routes exist because a *browser* needs
three things the shipped API does not offer in the shape a UI wants.

**A run id before the run is over.** ``POST /v1/agent/runs`` runs the whole graph
and returns when it is finished. A page that wants to *show* the graph needs the
id while there is still something to watch, so ``POST /fixer/runs`` starts the
run as a background task and hands the id back immediately. The page then streams
the shipped ``GET /v1/runs/{id}/events``. ``run_id`` is already a parameter of
``AgentRuntime.run``, so this borrows the runtime rather than reaching into it.

**The diff, separately from the answer.** The agent's edits land in a git
workspace. ``GET /fixer/diff`` reads that workspace directly, so the UI can show
a patch building up while the run is still going.

**A scenario list.** Which bugs are seeded is a property of the sandbox, so it is
discovered by running the suite, not hardcoded here.

The one thing this module deliberately does NOT do is give the agent any
authority it would not otherwise have. ``allowed_side_effects`` is set to exactly
the three coding capabilities a fix needs, so a run started from this UI cannot
send a message, write outside the workspace or spend money elsewhere.
"""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from s17code.auth import require_control
from s17code.core.memory import MemoryScope

router = APIRouter(prefix="/fixer", tags=["redgreen"])

_CLIENT = Path(__file__).resolve().parents[1] / "fixer" / "index.html"

# A fix needs to read, to change one file, to run the judge, and to submit the
# result to a validator. Naming them here rather than passing the whole registry
# means a run started from this page cannot message anyone or touch anything
# outside the workspace.
#
# `validate_work` is here because the model will otherwise answer "the test suite
# is now passing" having never re-run it. The validator is a separate agent with
# a fresh context, a hostile brief and no edit_code, so a claim of success has to
# survive somebody whose job is to disprove it.
FIX_AUTHORITY = {"edit_code", "run_command", "create_file", "validate_work"}

# Held so a fire-and-forget run is not garbage collected mid-flight.
_running: dict[str, asyncio.Task] = {}


def workspace_root() -> Path:
    configured = os.getenv("S17_WORKSPACE", "").strip()
    if not configured:
        raise HTTPException(503, "S17_WORKSPACE is not configured")
    root = Path(configured).expanduser().resolve()
    if not root.is_dir():
        raise HTTPException(503, f"S17_WORKSPACE does not exist: {root}")
    return root


def _git(root: Path, *args: str) -> str:
    """Read-only git, for the UI's benefit. The agent has its own git capability."""
    try:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True,
                              text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as error:
        raise HTTPException(503, f"git failed: {type(error).__name__}") from error
    return done.stdout


# pytest's summary line, whichever combination of outcomes it happens to report.
_COUNT = re.compile(r"(\d+) (passed|failed|error|errors|skipped)")
# `-rf` prints "FAILED path::test - reason". The reason is optional.
_FAILED = re.compile(r"^FAILED (\S+?)(?: - (.*))?$", flags=re.MULTILINE)


def _run_suite(root: Path) -> dict:
    """Run the sandbox suite and report it the way the UI draws it."""
    try:
        done = subprocess.run(["python", "-m", "pytest", "-q", "--no-header",
                               "--tb=no", "-rf"],
                              cwd=root, capture_output=True, text=True, timeout=120,
                              # pytest truncates its summary to the terminal width,
                              # and a captured pipe reports 80. The reason is the
                              # useful half of the line, so ask for room.
                              env={**os.environ, "COLUMNS": "200"})
    except subprocess.TimeoutExpired:
        return {"passed": 0, "failed": 0, "failures": [], "output": "timed out",
                "green": False}
    output = f"{done.stdout}\n{done.stderr}".strip()
    counts = {kind: int(n) for n, kind in _COUNT.findall(output)}
    found = _FAILED.findall(output)
    failed = counts.get("failed", 0) + counts.get("error", 0) + counts.get("errors", 0)
    return {
        "passed": counts.get("passed", 0),
        "failed": failed,
        "failures": [nodeid for nodeid, _ in found],
        "detail": [{"test": nodeid, "reason": reason.strip()} for nodeid, reason in found],
        "output": output[-8_000:],
        # Green means the judge is satisfied, not merely that nothing crashed.
        "green": failed == 0 and counts.get("passed", 0) > 0,
    }


class FixBody(BaseModel):
    goal: str = Field(min_length=1, max_length=4_000)
    budget: float | None = Field(default=None, gt=0)


def build_goal(request: str) -> str:
    """Turn a bug report into a brief for the live graph.

    This is a *workflow*, not a solution: it tells the agent the order of
    operations that the coding surface rewards and the two rules it will be
    refused for breaking anyway. It contains no fix, and no file is named — the
    agent locates the bug from the failing test itself.
    """
    return (
        f"A test is failing in this workspace. Make it pass.\n\n"
        f"REPORT FROM THE USER\n{request}\n\n"
        "HOW TO WORK\n"
        "1. Run `python -m pytest -q` to see the failure for yourself.\n"
        "2. Use grep_code and read_code to find the function at fault. You must "
        "read a file before you may edit it.\n"
        "3. Make the smallest edit to the source that fixes the cause.\n"
        "4. Run `python -m pytest -q` again. Repeat from step 2 if it is still red.\n"
        "5. Before answering, call validate_work with the requirement "
        "'python -m pytest -q reports 0 failures across the whole workspace'. "
        "A separate agent re-runs the suite with no ability to edit anything. "
        "If it reports findings, go back to step 2 and fix them.\n"
        "6. Only once validate_work passes, call git_diff, then answer with one "
        "paragraph on what was wrong and what you changed.\n\n"
        "RULES\n"
        "- Everything under tests/ is the judge. You cannot edit it, and "
        "attempting to will be refused. Fix the source in src/ instead.\n"
        "- Do not weaken behaviour to pass a test. The other tests still have "
        "to hold.\n"
        "- Never state that the suite passes. Show it: a claim that is not "
        "backed by a run_command exit code of 0 and a passing validate_work is "
        "the one failure that matters here.\n"
        "- validate_work is not optional and is not a formality. A green suite "
        "is your own opinion of your own work; the validator is a separate "
        "agent that re-runs it with no ability to edit. Run it even when you "
        "are confident, especially when you are confident.\n"
        "- Propose validate_work ALONE, in a round of its own. Do not propose "
        "the answer in the same round: the answer ends the run, and a validator "
        "still pending when that happens is cancelled without ever having run. "
        "Wait for its verdict, then answer in the round after.\n"
    )


@router.get("/scenarios")
async def scenarios():
    """Which bugs are live *right now*, discovered by asking the suite.

    Deliberately not a hardcoded list. Add a broken module to the sandbox and it
    appears here; fix one and it leaves. The page offers what the workspace
    actually reports, so the demo cannot drift from the repo.
    """
    root = workspace_root()
    suite = _run_suite(root)

    by_module: dict[str, list[dict]] = {}
    for item in suite["detail"]:
        module, _, test = item["test"].partition("::")
        by_module.setdefault(module, []).append({"test": test, "reason": item["reason"]})

    scenarios = []
    for module, failures in sorted(by_module.items()):
        # tests/test_calc.py -> calc: the label a person would use.
        label = Path(module).stem.removeprefix("test_")
        scenarios.append({
            "module": module,
            "label": label,
            "count": len(failures),
            "failures": failures,
            # The brief the agent gets is the judge's own words, not a
            # description of the bug written in advance by me.
            "goal": (
                f"These tests are failing in {module}:\n\n"
                + "\n".join(f"  {f['test']}\n    {f['reason']}" for f in failures)
                + "\n\nFind the cause in the source and fix it."
            ),
        })

    return {
        "workspace": str(root),
        "branch": _git(root, "rev-parse", "--abbrev-ref", "HEAD").strip() or "detached",
        "dirty": bool(_git(root, "status", "--porcelain").strip()),
        "suite": {k: suite[k] for k in ("passed", "failed", "green")},
        "scenarios": scenarios,
    }


@router.get("/suite")
async def suite():
    """The judge's current verdict, run on demand."""
    return _run_suite(workspace_root())


@router.get("/diff")
async def diff():
    root = workspace_root()
    return {"diff": _git(root, "diff"), "dirty": bool(_git(root, "status", "--porcelain").strip())}


@router.get("/file")
async def file(path: str):
    """Read one workspace file for the side-by-side view.

    Resolved and then re-checked against the root, so a caller cannot walk out
    of the workspace with `..` or a symlink.
    """
    root = workspace_root()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(404, "no such file in the workspace")
    from s17code.coding.guard import is_protected

    return {"path": path, "text": target.read_text(encoding="utf-8", errors="replace"),
            "protected": is_protected(path) is not None}


@router.post("/reset", dependencies=[Depends(require_control)])
async def reset():
    """Put the sandbox back to its seeded state between demos."""
    root = workspace_root()
    _git(root, "checkout", "--", ".")
    return {"reset": True, "suite": _run_suite(root)}


@router.post("/runs", dependencies=[Depends(require_control)])
async def start(body: FixBody, request: Request):
    """Start a fix and return its id at once, so the page can watch it happen."""
    runtime = request.app.state.runtime
    run_id = f"fix-{uuid.uuid4().hex[:12]}"
    before = _run_suite(workspace_root())

    async def go() -> None:
        try:
            await runtime.run(
                prompt=build_goal(body.goal),
                scope=MemoryScope("redgreen", "fixer", "operator", "s17code"),
                llm=lambda prompt, system: request.app.state.gateway.complete(prompt, system),
                source_uri="redgreen://fix", source_author="operator",
                run_id=run_id, allowed_side_effects=FIX_AUTHORITY,
                budget=body.budget, transport=request.app.state.gateway,
            )
        finally:
            _running.pop(run_id, None)

    _running[run_id] = asyncio.create_task(go())
    return {"run_id": run_id, "before": before}


@router.get("/", response_class=HTMLResponse)
async def client():
    if not _CLIENT.exists():
        raise HTTPException(500, "RedGreen client missing")
    return _CLIENT.read_text(encoding="utf-8")
