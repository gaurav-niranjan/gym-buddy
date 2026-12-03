"""Workout report agent, moved from playground.ipynb.

An analyst agent computes verified numbers from the workout log, a writer agent
turns them into a report, and a checker compares the report with the facts.
generate_report() runs the whole flow for one question about one user's data.

Each run works in its own folder under RUNS_DIR, so runs can go in parallel.
"""

import json
import logging
import os
import re
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import TodoListMiddleware
from langchain.chat_models import init_chat_model
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from gym_buddy.tools.sandbox_tools import make_sandbox_tools

load_dotenv()

logger = logging.getLogger(__name__)

MODEL = "deepseek:deepseek-flash"
REPORT_FILE = "output/report.md"
FACTS_FILE = "output/facts.json"

# Files every run shares: shipped with the package, never written to.
ASSETS_DIR = Path(__file__).parent / "assets"
# Where run folders are made. Docker must be able to mount it.
RUNS_DIR = Path(
    os.environ.get("GYM_BUDDY_RUNS_DIR", Path(__file__).resolve().parents[2] / "runs")
).resolve()

DATA_PROFILE = (ASSETS_DIR / "data_profile.md").read_text()


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------


def writer_prompt(today: str, personal_profile: str) -> str:
    return f"""
You are a fitness specialist. You have expertise in analyzing workout data and providing insights to help users achieve their fitness goals.

About the user:
<personal_profile>
{personal_profile}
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
# Workspace
# ---------------------------------------------------------------------------


def create_workspace(csv_path: Path) -> Path:
    """
    Make a fresh folder for one run:
        data/strong_workouts.csv   the user's workout log (read-only to the agents)
        data/muscle_groups.py      shared helper (read-only)
        muscle_map.json            a copy of the shared map, which the analyst may extend
        code/, output/             empty
    """
    workspace = RUNS_DIR / uuid.uuid4().hex
    (workspace / "data").mkdir(parents=True)
    (workspace / "code").mkdir()
    (workspace / "output").mkdir()
    shutil.copy(csv_path, workspace / "data" / "strong_workouts.csv")
    shutil.copy(ASSETS_DIR / "muscle_groups.py", workspace / "data")
    shutil.copy(ASSETS_DIR / "muscle_map.json", workspace)
    return workspace


def remove_leftover_workspaces() -> int:
    """
    Delete run folders left behind by a crash. Returns how many.

    Call only when no run is in progress, e.g. at server start. Only deletes
    folders named like a run id, in case RUNS_DIR points somewhere shared.
    """
    if not RUNS_DIR.is_dir():
        return 0
    removed = 0
    for folder in RUNS_DIR.iterdir():
        if folder.is_dir() and re.fullmatch(r"[0-9a-f]{32}", folder.name):
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    return removed


def log_new_machines(workspace: Path) -> None:
    """
    Log machines the analyst added to this run's muscle map.

    The run's copy is deleted afterwards, so additions are not kept. Add the
    useful ones to assets/muscle_map.json by hand.
    """
    base = json.loads((ASSETS_DIR / "muscle_map.json").read_text())
    try:
        run_map = json.loads((workspace / "muscle_map.json").read_text())
    except (OSError, json.JSONDecodeError):
        return
    added = {name: groups for name, groups in run_map.items() if name not in base}
    if added:
        logger.info("Analyst mapped new machines (not saved):\n%s", json.dumps(added, indent=2))


# ---------------------------------------------------------------------------
# Agents
# ---------------------------------------------------------------------------


def build_writer(workspace: Path, personal_profile: str, run_facts: list[str]):
    """
    Build a fresh analyst and writer for one run, working in `workspace`.

    Built per run so "today" in the prompts stays current in a long-running
    app, and so old conversations don't pile up in the checkpointer.
    Every facts JSON the analyst returns is appended to run_facts.
    """
    today = f"{datetime.now():%A %d %B %Y}"
    tools = make_sandbox_tools(workspace)
    facts_file = workspace / FACTS_FILE

    analyst = create_agent(
        model=MODEL,
        tools=list(tools.values()),
        system_prompt=analyst_prompt(today),
        middleware=[TodoListMiddleware()],
    )

    # The writer can ask for several tool calls at once, and LangChain runs sync
    # tools on parallel threads. Analyst calls share facts.json, so take turns.
    analyst_lock = threading.Lock()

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
        with analyst_lock:
            facts_file.unlink(missing_ok=True)  # never return a previous call's facts
            result = analyst.invoke({"messages": [{"role": "user", "content": task}]})
            if not facts_file.exists():
                return "The analyst did not save output/facts.json. Its reply:\n" + result["messages"][-1].content

            # Compact JSON uses fewer tokens than the indented file.
            facts = json.dumps(json.loads(facts_file.read_text()), separators=(",", ":"))
            facts_file.unlink()
            run_facts.append(facts)
            return facts

    return create_agent(
        model=MODEL,
        tools=[compute_workout_facts, tools["write_sandbox_file"], tools["edit_sandbox_file"]],
        system_prompt=writer_prompt(today, personal_profile),
        checkpointer=InMemorySaver(),
    )


checker = init_chat_model(MODEL)


async def check_report(report: str, personal_profile: str, run_facts: list[str]) -> str:
    facts = "\n".join(run_facts)
    reply = await checker.ainvoke([
        {"role": "system", "content": CHECKER_PROMPT},
        {"role": "user", "content": (
            f"<personal_profile>\n{personal_profile}\n</personal_profile>\n\n"
            f"<facts>\n{facts}\n</facts>\n\n"
            f"<report>\n{report}\n</report>"
        )},
    ])
    return reply.content.strip()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def generate_report(
    question: str,
    csv_path: str | Path,
    personal_profile: str,
    keep_workspace: bool = False,
) -> tuple[str, str | None]:
    """
    Answer a question about one user's workouts with a fact-checked report.

    csv_path is the user's Strong export; personal_profile is their "about me"
    text. Returns the writer's final reply and the report's markdown, or None
    if no report was written.

    The run's folder is deleted at the end. Pass keep_workspace=True to keep it
    (the analyst's code and output) for debugging.
    """
    workspace = create_workspace(Path(csv_path))
    try:
        run_facts: list[str] = []
        worker = build_writer(workspace, personal_profile, run_facts)
        config = {"configurable": {"thread_id": workspace.name}}
        message = f"{question.strip()}\n\nWrite your answer as a report and save it in {REPORT_FILE}."

        result = await worker.ainvoke({"messages": [{"role": "user", "content": message}]}, config=config)
        reply = result["messages"][-1].content

        # One check, then at most one fix.
        report_path = workspace / REPORT_FILE
        if report_path.exists() and run_facts:
            issues = await check_report(report_path.read_text(), personal_profile, run_facts)
            logger.info("Checker:\n%s", issues)
            if issues.rstrip(".").upper() != "NONE":
                fix = (f"A checker compared {REPORT_FILE} with the facts and found these problems:\n{issues}\n\n"
                       f"Fix them in {REPORT_FILE} with edit_sandbox_file. Change only the wrong sentences.")
                result = await worker.ainvoke({"messages": [{"role": "user", "content": fix}]}, config=config)
                reply = result["messages"][-1].content

        log_new_machines(workspace)
        report = report_path.read_text() if report_path.exists() else None
        return reply, report
    finally:
        if keep_workspace:
            logger.info("Kept workspace %s", workspace)
        else:
            shutil.rmtree(workspace, ignore_errors=True)
