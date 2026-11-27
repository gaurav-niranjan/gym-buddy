"""Workout report agent, moved from playground.ipynb.

An analyst agent computes verified numbers from the workout log, a writer agent
turns them into a report, and a checker compares the report with the facts.
generate_report() runs the whole flow for one question.
"""

import json
import logging
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

# Load .env before importing the sandbox tools: that module builds a Serper
# client at import time, which needs SERPER_API_KEY.
load_dotenv()

from langchain.agents import create_agent
from langchain.agents.middleware import TodoListMiddleware
from langchain.chat_models import init_chat_model
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from gym_buddy.tools.sandbox_tools import (
    SANDBOX_DIR,
    edit_sandbox_file,
    sandbox_tool_list,
    write_sandbox_file,
)

logger = logging.getLogger(__name__)

MODEL = "deepseek:deepseek-flash"
REPORT_FILE = "output/report.md"
FACTS_FILE = SANDBOX_DIR / "output" / "facts.json"

DATA_PROFILE = (SANDBOX_DIR / "data" / "data_profile.md").read_text()
PERSONAL_PROFILE = (SANDBOX_DIR / "data" / "personal_profile.md").read_text()


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------


def writer_prompt(today: str) -> str:
    return f"""
You are a fitness specialist. You have expertise in analyzing workout data and providing insights to help users achieve their fitness goals.

About the user:
<personal_profile>
{PERSONAL_PROFILE}
</personal_profile>

Get every number from the compute_workout_facts tool. Ask it only for the metrics your report will use, and keep that list short.
Never compute or guess numbers yourself. That includes percentages, ratios, differences and counts. Use the pct_change, direction and count fields in the facts.
Words like "rose", "fell", "all", "only", "twice" or "as many as" must match those fields. Make no claim that no fact supports.
Only state numbers together (same date, same exercise) if they come from the same fact.
Write reports with write_sandbox_file. To fix part of a report, use edit_sandbox_file.
Today is {today}.
"""


def analyst_prompt(today: str) -> str:
    return f"""
You are an expert data analyst. You turn the user's workout data into verified numbers. Today is {today}
The main agent gives you a task, such as "compute the weekly review facts for 2026-11-16 to 2026-11-22".
You compute the numbers and save them to output/facts.json. Save only the facts for this task. Another agent writes the report from your facts. You never write conclusions, advice or report text yourself.
Save only the metrics the task asks for. Save summaries and counts, not full per-exercise or per-day tables, unless the task asks for a table.
The data file is data/strong_workouts.csv. Its structure never changes. Everything you need to know about it is in the data profile below. Do not explore the CSV to learn its structure. Trust the profile.
<data_profile>
{DATA_PROFILE}
</data_profile>
Get muscle groups from muscle_map.json. If you find some machine not in the mapping, add it to the mapping and save it. Never change the existing mapping.


For every A-vs-B metric, save A, B, pct_change and direction ("up"/"down"/"same"). For any "how many of N" statement, save the count, and make sure the parts add up to N. The writer must never have to calculate anything.
When the two periods differ in length, compare totals per week.
Never save an average weight across all exercises. Exercises use very different weights, so that average only shows which exercises were done. Compare weights per exercise.
For best weights and PRs, compare the recent period against the same number of days just before it. A longer period has more chances to set a best, so never compare bests against a longer period alone.
On assisted machines, more weight means more help, so a higher number isn't a new best.
"""


CHECKER_PROMPT = """You check a workout report against the facts it was written from and the user's profile.
Statements taken from the user's profile (name, age, goals) are supported.
List every sentence where the wording does not match the facts:
- a wrong direction (rose vs fell)
- a wrong count (all, only, none), or counts that don't add up
- an exaggerated comparison (twice, as many as)
- numbers stated together (same date, same exercise) that come from different facts
- a claim that neither the facts nor the profile support
For each one, quote the sentence and say what the facts show.
If everything matches, reply with exactly: NONE"""


# ---------------------------------------------------------------------------
# Agents
# ---------------------------------------------------------------------------


def build_writer(run_facts: list[str]):
    """
    Build a fresh analyst and writer for one run.

    Built per run so "today" in the prompts stays current in a long-running
    app, and so old conversations don't pile up in the checkpointer.
    Every facts JSON the analyst returns is appended to run_facts.
    """
    today = f"{datetime.now():%A %d %B %Y}"

    analyst = create_agent(
        model=MODEL,
        tools=sandbox_tool_list,
        system_prompt=analyst_prompt(today),
        middleware=[TodoListMiddleware()],
    )

    @tool
    def compute_workout_facts(task: str) -> str:
        """
        Compute verified numbers from the user's workout data.

        An analyst writes and runs code on the workout log and this tool returns
        the facts it computed. The analyst never writes conclusions or advice.

        Use this for every number in a report. Never compute or guess numbers
        yourself.

        The analyst starts fresh on every call and cannot see this conversation.
        So the task must include:
        - the period, with exact dates
        - the comparison period, if any
        - the list of metrics you need

        Good task: "Weekly review facts for 2026-11-16 to 2026-11-22, compared
        with 2026-11-09 to 2026-11-15: sessions, working sets per muscle group,
        push vs pull sets, personal records, median session duration."

        Bad task: "Analyse last week." (No dates, no metrics.)

        Call it once per report. Call again only to add metrics that are missing.

        Args:
            task: What to compute, with exact dates and the list of metrics.
        """
        FACTS_FILE.unlink(missing_ok=True)  # never return a previous call's facts
        result = analyst.invoke({"messages": [{"role": "user", "content": task}]})
        if not FACTS_FILE.exists():
            return "The analyst did not save output/facts.json. Its reply:\n" + result["messages"][-1].content

        # Compact JSON uses fewer tokens than the indented file.
        facts = json.dumps(json.loads(FACTS_FILE.read_text()), separators=(",", ":"))
        FACTS_FILE.unlink()
        run_facts.append(facts)
        return facts

    return create_agent(
        model=MODEL,
        tools=[compute_workout_facts, write_sandbox_file, edit_sandbox_file],
        system_prompt=writer_prompt(today),
        checkpointer=InMemorySaver(),
    )


checker = init_chat_model(MODEL)


async def check_report(report_file: str, run_facts: list[str]) -> str:
    report = (SANDBOX_DIR / report_file).read_text()
    facts = "\n".join(run_facts)
    reply = await checker.ainvoke([
        {"role": "system", "content": CHECKER_PROMPT},
        {"role": "user", "content": (
            f"<personal_profile>\n{PERSONAL_PROFILE}\n</personal_profile>\n\n"
            f"<facts>\n{facts}\n</facts>\n\n"
            f"<report>\n{report}\n</report>"
        )},
    ])
    return reply.content.strip()


async def ask(worker, message: str, run_facts: list[str], report_file: str | None = None) -> str:
    # New thread per run, so old runs don't leak into this one.
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    result = await worker.ainvoke({"messages": [{"role": "user", "content": message}]}, config=config)
    reply = result["messages"][-1].content

    # One check, then at most one fix.
    if report_file and (SANDBOX_DIR / report_file).exists() and run_facts:
        issues = await check_report(report_file, run_facts)
        logger.info("Checker:\n%s", issues)
        if issues.rstrip(".").upper() != "NONE":
            fix = (f"A checker compared {report_file} with the facts and found these problems:\n{issues}\n\n"
                   f"Fix them in {report_file} with edit_sandbox_file. Change only the wrong sentences.")
            result = await worker.ainvoke({"messages": [{"role": "user", "content": fix}]}, config=config)
            reply = result["messages"][-1].content
    return reply


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def reset_workspace() -> None:
    """Empty code/ and output/ so nothing from an earlier run is reused."""
    for name in ("code", "output"):
        folder = SANDBOX_DIR / name
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)


async def generate_report(question: str) -> tuple[str, Path | None]:
    """
    Answer a question about the user's workouts with a fact-checked report.

    Returns the writer's final reply and the path of the saved report, or None
    if no report was written. Runs share the sandbox, so run one at a time.
    """
    reset_workspace()
    run_facts: list[str] = []
    worker = build_writer(run_facts)
    message = f"{question.strip()}\n\nWrite your answer as a report and save it in {REPORT_FILE}."
    reply = await ask(worker, message, run_facts, report_file=REPORT_FILE)

    report = SANDBOX_DIR / REPORT_FILE
    return reply, report if report.exists() else None
