"""A validator that is a different agent, with a different job and no hands.

The builder has just written fifty kilobytes and believes it works. Asking it to
check its own output gets you the same blind spots that produced the bug: it
tests what it was thinking about, in the environment it was imagining.

So validation is a **separate run**, and three things make it separate:

**A fresh context.** The validator never sees the build conversation. It sees the
artifact and the requirement, nothing else, so it cannot inherit the builder's
assumptions about what "obviously works".

**A hostile brief.** It is asked to find what is broken, not to confirm that
things are fine. Session 15 called this an adversarial verifier; the difference
in what it finds is not subtle.

**No hands.** The validator may read, search and run commands. It may not edit.
A thing that can fix what it grades will eventually grade what it can fix, which
is the same rule that keeps the test suite out of the builder's reach.

It returns findings. The builder's graph decides what to do about them, which is
how a failed validation earns the next attempt rather than ending the run.
"""
from __future__ import annotations

from typing import Any

# There is deliberately no output contract in the child's goal.
#
# The obvious way to get a structured verdict is to put the JSON shape in the
# goal, since the goal is the only channel that reaches the answer without
# passing through the planner's persona. It does not work, and the failure is
# worth recording so nobody tries it again: the goal is included in *every*
# planning prompt, so a goal that says "reply with {passed, findings, summary}"
# gets exactly that where a graph patch belongs —
#
#     planner failed validation after repair:
#         unsupported patch fields: ['findings', 'passed', 'summary']
#
# and again where the evidence review wanted {ready, missing}. Scoping it with
# "this applies to your final answer only" does not hold either. The child then
# terminates with no answer node at all, which is strictly worse than the prose
# it was trying to replace: prose at least says what the validator concluded.
#
# So the validator is asked, in plain language, to state whether the requirement
# is met, and `run_validate_work` reports honestly when what came back was not a
# machine-readable verdict.

VALIDATOR_SYSTEM = (
    "You are a validation agent. Something has been built and somebody believes "
    "it works. Your job is to find out where that belief is wrong.\n\n"
    "You may read files, search them, and run commands. You may NOT edit "
    "anything: you report, you do not repair.\n\n"
    "Do not accept that code exists as evidence that code runs. Execute it. "
    "Where the artifact is a web page, load it in a headless DOM and check what "
    "a person would actually see, not merely what is present in the document: "
    "an element left at opacity 0 by an entrance animation is not visible. Test "
    "the environments a real user will have and the author did not try, "
    "including a file:// origin where storage APIs throw, and a browser where "
    "JavaScript fails entirely.\n\n"
    "Write whatever test scripts you need in order to prove a defect. A defect "
    "you have not reproduced is a guess, and you must label it as one.\n\n"
    "Return JSON only:\n"
    '{"passed": bool, "findings": [{"what": str, "evidence": str, '
    '"reproduced": bool, "severity": "blocker"|"major"|"minor"}], "summary": str}\n'
    "An empty findings list means you executed the artifact and it genuinely "
    "worked. Saying so without having run anything is the one failure that "
    "matters here."
)


def validator_goal(requirement: str, paths: list[str] | None = None) -> str:
    """The whole brief the validator gets. Deliberately no build history.

    Carries ``VALIDATOR_CONTRACT`` because the goal is the only channel that
    reaches the child's answer without also reaching its planner. A validator
    that is never told to return JSON returns prose, prose does not parse, and
    an unparseable verdict is recorded as a failure — so a validator that found
    nothing wrong gets reported as having found something.
    """
    targets = ("\n\nFiles to examine: " + ", ".join(paths)) if paths else ""
    return (
        "You are validating work somebody else believes is finished. Find out "
        "where that belief is wrong.\n\nValidate that this requirement is "
        f"genuinely met by what is in the workspace.\n\nRequirement:\n"
        f"{requirement}{targets}\n\n"
        "Run it — do not accept that code exists as evidence that code runs. "
        "You may read, search and execute; you may not edit. Report what is "
        "broken, and say plainly whether the requirement is met."
    )


def from_execution(child_nodes: dict[str, Any], answer: str = "") -> dict[str, Any] | None:
    """Read the verdict off what the validator RAN, not off what it wrote.

    The child's answer comes from the ordinary grounded-answer worker, which
    writes prose with citations. Asking it for JSON instead has no safe channel:
    the system prompt is shared with the planner, and the goal is replayed into
    every planning call, so a contract in either place is returned where a graph
    patch belongs. Both were tried; both broke the child run outright.

    But the child's graph already holds the fact. A validator that ran
    ``pytest`` and got 0 is a pass, whatever adjectives it chose; one that ran
    nothing has not validated anything, which is the failure this whole
    mechanism exists to catch. Exit codes are not open to interpretation, cost
    no extra call, and cannot be talked around.

    Returns ``None`` when the child ran no commands at all, so the caller can
    distinguish "found nothing wrong" from "looked at nothing".
    """
    commands = [
        node for node in child_nodes.values()
        if isinstance(node, dict) and node.get("skill") == "run_command"
        and isinstance(node.get("result"), dict)
        and node["result"].get("exit_code") is not None
    ]
    if not commands:
        return None

    failed = [node for node in commands if node["result"]["exit_code"] != 0]
    findings = [
        {
            "what": f"`{node['result'].get('command', '?')}` exited "
                    f"{node['result']['exit_code']}",
            "evidence": (node["result"].get("stdout") or
                         node["result"].get("stderr") or "")[-1_200:],
            "reproduced": True,      # it was executed here, not guessed at
            "severity": "blocker",
        }
        for node in failed
    ]
    ran = ", ".join(f"`{node['result'].get('command', '?')}`" for node in commands)
    return {
        "passed": not failed,
        "blockers": len(findings),
        "findings": findings,
        "reproduced_any": bool(findings),
        "summary": (
            f"{len(commands)} command(s) executed: {ran}. "
            + (f"{len(failed)} failed." if failed else "All exited 0.")
            + (f"\n\nThe validator also wrote: {answer[:600]}" if answer else "")
        ),
        "verdict_from": "execution",
    }


def summarise(result: dict[str, Any]) -> dict[str, Any]:
    """Flatten a validator run into something a planner can act on."""
    findings = result.get("findings") or []
    blockers = [f for f in findings if f.get("severity") == "blocker"]
    return {
        "passed": bool(result.get("passed")) and not blockers,
        "blockers": len(blockers),
        "findings": findings,
        "summary": result.get("summary", ""),
        # The planner reads this: a validator that found nothing AND ran nothing
        # is not a pass, it is an untested artifact.
        "reproduced_any": any(f.get("reproduced") for f in findings),
    }
