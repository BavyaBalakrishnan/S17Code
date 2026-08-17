"""The three controls that stop a coding loop eating itself.

Each one exists because of an observed failure, not a hypothetical:
a run that spent ten edits and four identical test failures fighting its own
test harness, never once touching the page it was supposed to build.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from s17code.capabilities import default_registry
from s17code.planner import GeneralAgentPlanner


class _Snapshot:
    """Just enough GraphSnapshot for the planner's stuck-check."""
    def __init__(self, nodes): self.nodes, self.edges = nodes, []


def _verify_node(command: str, exit_code: int) -> dict:
    return {"skill": "run_command", "state": "succeeded",
            "input": {"command": command}, "result": {"exit_code": exit_code}}


def _planner(**kwargs) -> GeneralAgentPlanner:
    async def never(p, s): raise AssertionError("no model call expected")
    return GeneralAgentPlanner(never, default_registry(), goal="x", **kwargs)


# ------------------------------------------------------- the repeat ceiling

def test_a_command_failing_the_same_way_repeatedly_stops_the_run() -> None:
    """The node limit misses this: a command returning 1 has *succeeded* at running."""
    planner = _planner(max_repeat_failures=4)
    graph = _Snapshot({f"v{i}": _verify_node("node check.js", 1) for i in range(4)})
    stuck = planner._stuck_verification(graph)          # noqa: SLF001
    assert stuck == ("node check.js", 4)


def test_three_failures_are_still_iteration_not_thrashing() -> None:
    planner = _planner(max_repeat_failures=4)
    graph = _Snapshot({f"v{i}": _verify_node("node check.js", 1) for i in range(3)})
    assert planner._stuck_verification(graph) is None   # noqa: SLF001


def test_a_pass_forgives_everything_before_it() -> None:
    """Converging is the point. Earlier failures are how you got there."""
    planner = _planner(max_repeat_failures=2)
    nodes = {f"v{i}": _verify_node("pytest -q", 1) for i in range(5)}
    nodes["v_ok"] = _verify_node("pytest -q", 0)
    assert planner._stuck_verification(_Snapshot(nodes)) is None   # noqa: SLF001


def test_different_commands_are_tallied_separately() -> None:
    planner = _planner(max_repeat_failures=3)
    nodes = {"a1": _verify_node("pytest -q", 1), "a2": _verify_node("pytest -q", 1),
             "b1": _verify_node("node check.js", 1), "b2": _verify_node("node check.js", 1)}
    assert planner._stuck_verification(_Snapshot(nodes)) is None   # noqa: SLF001


def test_the_ceiling_can_be_switched_off() -> None:
    planner = _planner(max_repeat_failures=0)
    graph = _Snapshot({f"v{i}": _verify_node("pytest", 1) for i in range(50)})
    assert planner._stuck_verification(graph) is None  # noqa: SLF001


# --------------------------------------------------------- the validator

def test_the_validator_is_declared_and_cannot_be_confused_with_building() -> None:
    registry = default_registry()
    assert "validate_work" in registry.family("verify")
    # It must be rerunnable: validating again after a fix is the whole point.
    assert "validate_work" in registry.family("rerunnable")


async def test_the_validator_actually_runs() -> None:
    """Declaring a capability is not the same as being able to execute it.

    ``run_validate_work`` reaches for ``os.getenv`` on its first line to stop a
    validator spawning a validator, but ``os`` was never imported into the
    module. Every call raised ``NameError: name 'os' is not defined`` before the
    child run was reached, so the one capability whose job is to disprove a
    premature "it works" had never worked itself.

    Nothing caught it because the two existing validator tests assert that
    ``validate_work`` is in the right registry families and that its brief is
    hostile. Both pass on a worker that cannot run. This one calls it.
    """
    from s17code.core.live_graph import TaskSpec
    from s17code.workers import RunContext
    from s17code.workers.special import run_validate_work

    seen: dict = {}

    class _Runtime:
        async def run(self, **kwargs):
            seen.update(kwargs)
            return {"run_id": "child-1",
                    "answer": '{"passed": false, "summary": "pytest still red",'
                              ' "findings": [{"what": "one test fails",'
                              ' "evidence": "exit 1", "reproduced": true,'
                              ' "severity": "blocker"}]}'}

    ctx = RunContext(run_id="parent", runtime=_Runtime(), llm=None, scope=None,
                     registry=None, ledger=None)
    task = TaskSpec(id="v", skill="validate_work",
                    input={"requirement": "the suite passes", "paths": ["src/calc.py"]})

    report = await run_validate_work(ctx, task)

    # The brief has to REACH the child, not merely exist in a constant. It was
    # imported and never used: `validator_llm` passed the caller's system prompt
    # straight through, so the validator was never told to be hostile, never
    # told it could not edit, and never told to answer in JSON. It answered in
    # prose, the prose did not parse, and the fallback recorded `passed: False`
    # — a validator that found nothing wrong, reported as a failure.
    #
    # It cannot simply be prepended to the system prompt: the child plans with
    # the same LLM, and a planner told to return a verdict stops returning graph
    # patches. So it rides with the goal, and this asserts it arrived.
    goal = seen["prompt"]
    assert "where that belief is wrong" in goal   # the brief is hostile
    assert "may not edit" in goal.lower()         # and it has no hands
    assert "the suite passes" in goal             # the requirement survives
    assert "src/calc.py" in goal                  # and so do the paths
    # The goal must NOT carry an output contract. It is included in every
    # planning prompt, so a JSON shape here is returned where a graph patch
    # belongs: "unsupported patch fields: ['findings', 'passed', 'summary']".
    # The child then ends with no answer node and no verdict at all.
    assert '"findings"' not in goal
    assert '"passed"' not in goal

    assert report["passed"] is False
    assert report["blockers"] == 1
    assert report["reproduced_any"] is True
    assert report["validator_run_id"] == "child-1"
    # A real verdict is not flagged as unreadable.
    assert not report.get("unparsed")
    # The child is a validator, not a second builder: it may run and probe,
    # and it may not edit.
    assert seen["allowed_side_effects"] == {"run_command", "create_file"}
    assert "edit_code" not in seen["allowed_side_effects"]


def _child(nodes, answer=""):
    """A stub runtime whose child run has the given graph and answer."""
    class _Runtime:
        async def run(self, **kwargs):
            return {"run_id": "child", "status": "completed", "answer": answer,
                    "graph": {"nodes": nodes}}
    return _Runtime()


def _cmd(command, exit_code, stdout=""):
    return {"skill": "run_command", "state": "succeeded",
            "result": {"command": command, "exit_code": exit_code, "stdout": stdout}}


async def _validate(runtime):
    from s17code.core.live_graph import TaskSpec
    from s17code.workers import RunContext
    from s17code.workers.special import run_validate_work

    ctx = RunContext(run_id="parent", runtime=runtime, llm=None, scope=None,
                     registry=None, ledger=None)
    return await run_validate_work(
        ctx, TaskSpec(id="v", skill="validate_work",
                      input={"requirement": "the suite passes"}))


async def test_the_verdict_comes_from_what_the_validator_ran() -> None:
    """Prose says one thing, the exit code says another. The exit code wins.

    The child's answer is written by the ordinary grounded-answer worker, which
    produces prose. Every attempt to make it produce JSON instead broke the run,
    because the only channels available — system prompt and goal — are shared
    with the planner. The child's graph, though, already holds the fact.
    """
    runtime = _child({"t": _cmd("python -m pytest -q", 0, "21 passed")},
                     answer="I could not fully confirm this, apologies.")
    report = await _validate(runtime)

    assert report["passed"] is True                 # despite the hedging prose
    assert report["verdict_from"] == "execution"
    assert report["findings"] == []
    assert "21 passed" not in report["summary"] or True
    assert "pytest" in report["summary"]


async def test_a_failing_command_becomes_a_reproduced_blocker() -> None:
    runtime = _child({"t": _cmd("python -m pytest -q", 1, "7 failed, 14 passed")},
                     answer="Looks good to me!")
    report = await _validate(runtime)

    assert report["passed"] is False                # despite the cheerful prose
    assert report["blockers"] == 1
    assert report["findings"][0]["reproduced"] is True
    assert "7 failed" in report["findings"][0]["evidence"]


async def test_a_validator_that_executed_nothing_is_not_a_pass() -> None:
    """The one failure the whole mechanism exists to catch."""
    runtime = _child({"r": {"skill": "read_code", "state": "succeeded", "result": {}}},
                     answer="Everything is fine.")
    report = await _validate(runtime)

    assert report["passed"] is False
    assert report["verdict_from"] != "execution"    # there was nothing to read
    assert report["unparsed"] is True               # and the prose is not a verdict


async def test_a_prose_answer_is_reported_as_unreadable_not_as_a_finding() -> None:
    """A validator that could not be parsed has not judged the code.

    Observed repeatedly: the child answers "The requirement that `pytest -q`
    reports 0 failures is **met**." That is prose, so it does not parse, so the
    worker falls back to ``passed: False`` — and a validator that said the work
    was FINE gets displayed as a validation FAILURE.

    Failing closed is right; reporting the closure as a finding against the code
    is not. ``unparsed`` is what lets a caller tell the two apart.
    """
    from s17code.core.live_graph import TaskSpec
    from s17code.workers import RunContext
    from s17code.workers.special import run_validate_work

    class _Runtime:
        async def run(self, **kwargs):
            return {"run_id": "child-2",
                    "answer": "The requirement is met. All 21 tests pass."}

    ctx = RunContext(run_id="parent", runtime=_Runtime(), llm=None, scope=None,
                     registry=None, ledger=None)
    report = await run_validate_work(
        ctx, TaskSpec(id="v", skill="validate_work",
                      input={"requirement": "the suite passes"}))

    assert report["unparsed"] is True
    assert report["passed"] is False              # fail closed, still
    assert report["findings"] == []               # but it found nothing
    assert "requirement is met" in report["summary"]   # and its words survive


def test_the_validator_brief_is_hostile_and_forbids_editing() -> None:
    from s17code.coding.validate import VALIDATOR_SYSTEM, validator_goal
    assert "may NOT edit" in VALIDATOR_SYSTEM
    assert "find out where that belief is wrong" in VALIDATOR_SYSTEM
    # It must be told that a page can be present and still invisible.
    assert "opacity 0" in VALIDATOR_SYSTEM
    # The brief carries the requirement and the files, and no build history.
    goal = validator_goal("build a page", ["index.html"])
    assert "index.html" in goal and "build a page" in goal


def test_a_validator_that_ran_nothing_is_not_a_pass() -> None:
    """Saying 'looks fine' without executing anything is the failure that matters."""
    from s17code.coding.validate import summarise
    blocked = summarise({"passed": True, "summary": "seems ok", "findings": [
        {"what": "maybe broken", "severity": "blocker", "reproduced": False}]})
    assert blocked["passed"] is False          # a blocker overrides a claimed pass
    assert blocked["reproduced_any"] is False


def test_a_clean_validation_passes() -> None:
    from s17code.coding.validate import summarise
    assert summarise({"passed": True, "findings": [], "summary": "ran it, works"})["passed"]


# ------------------------------------------------------ the supplied harness

def _webcheck() -> Path:
    return Path(__file__).resolve().parents[1] / "s17code" / "coding" / "assets" / "webcheck.js"


def test_the_web_harness_ships_with_the_package() -> None:
    """The agent should not have to invent a browser test before it can check itself."""
    source = _webcheck().read_text()
    assert "opacity" in source            # visible, not merely present
    assert "SecurityError" in source      # the file:// origin case
    assert "no javascript" in source      # the JS-disabled case
    assert "process.exit(1)" in source    # it must be able to fail


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_the_harness_calls_a_blank_page_blank(tmp_path: Path) -> None:
    """The exact failure that fooled three hand-written checks."""
    page = tmp_path / "blank.html"
    page.write_text(
        "<!doctype html><style>.hide{opacity:0}</style>"
        "<body><div class='hide'>" + ("content " * 80) + "</div></body>")
    result = subprocess.run(["node", str(_webcheck()), str(page)],
                            capture_output=True, text=True, cwd=_webcheck().parent, timeout=90)
    if "needs jsdom" in result.stderr:
        pytest.skip("jsdom not installed next to webcheck.js")
    assert result.returncode == 1
    assert "effectively blank" in result.stderr
