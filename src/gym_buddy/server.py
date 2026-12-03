"""Gym Buddy HTTP API.

Run from the project root (Docker must be running for the analyst's sandbox):
    uv run uvicorn gym_buddy.server:app --reload

Run a single server process: the limit on parallel runs and the clean-up at
startup both assume this process runs every report.

A report takes minutes, so POST /reports only queues it and returns its id.
The report runs as a background task; the client polls GET /reports/{id}.
"""

import asyncio
import csv
import io
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field

from gym_buddy.agent import generate_report, remove_leftover_workspaces
from gym_buddy.db import Database, LimitReached

load_dotenv()

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s: %(message)s")
logging.getLogger("gym_buddy").setLevel(logging.INFO)
logger = logging.getLogger(__name__)

# Where the database and users' uploaded CSVs live. Back this folder up.
STORAGE_DIR = Path(
    os.environ.get("GYM_BUDDY_STORAGE_DIR", Path(__file__).resolve().parents[2] / "storage")
).resolve()
# Each run starts Docker sandboxes (512 MB, 1 CPU each), so size this to the machine.
MAX_PARALLEL_RUNS = int(os.environ.get("GYM_BUDDY_MAX_PARALLEL_RUNS", "4"))
DAILY_REPORT_LIMIT = int(os.environ.get("GYM_BUDDY_DAILY_REPORT_LIMIT", "10"))
MAX_CSV_BYTES = 10 * 1024 * 1024

# The analyst's data profile describes exactly this export format.
STRONG_COLUMNS = [
    "Date", "Workout Name", "Duration", "Exercise Name", "Set Order",
    "Weight", "Reps", "Distance", "Seconds", "RPE",
]

db = Database(STORAGE_DIR / "gym_buddy.db")


def csv_path(user_id: str) -> Path:
    return STORAGE_DIR / "users" / user_id / "strong_workouts.csv"


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

USER_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")


def current_user(x_user_id: Annotated[str, Header()]) -> str:
    """
    PLACEHOLDER until Clerk is added: trusts the X-User-Id header, so anyone
    can act as any user. Never deploy this.

    The id is also used as a folder name, so it must be a plain token.
    """
    if not USER_ID_PATTERN.fullmatch(x_user_id):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid user id.")
    return x_user_id


User = Annotated[str, Depends(current_user)]


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class Me(BaseModel):
    has_workout_data: bool
    workout_data_uploaded_at: str | None
    profile_text: str


class ProfileIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    profile_text: str = Field(max_length=4000)


class ReportIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=1000)


class ReportSummary(BaseModel):
    id: str
    question: str
    status: Literal["queued", "running", "done", "failed"]
    created_at: str
    finished_at: str | None


class Report(ReportSummary):
    report_md: str | None  # None if no report was written: show reply instead
    reply: str | None      # the writer's last chat message
    error: str | None      # set when status is "failed"


# ---------------------------------------------------------------------------
# Background runs
# ---------------------------------------------------------------------------

run_slots = asyncio.Semaphore(MAX_PARALLEL_RUNS)
# asyncio keeps only weak references to tasks: hold them here until they end.
background_tasks: set[asyncio.Task] = set()


async def run_report(report_id: str, user_id: str, question: str) -> None:
    async with run_slots:
        db.set_running(report_id)
        try:
            profile = db.get_profile(user_id)
            reply, report_md = await generate_report(
                question, csv_path(user_id), profile["profile_text"] if profile else ""
            )
        except Exception:
            logger.exception("Report %s failed", report_id)
            db.set_failed(report_id, "Something went wrong while writing this report. Please try again.")
        else:
            db.set_done(report_id, reply, report_md)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    # Runs only live in this process, so any left unfinished were cut off by a restart.
    failed = db.fail_unfinished("The server restarted before this report finished. Please try again.")
    removed = remove_leftover_workspaces()
    if failed or removed:
        logger.warning("Startup: marked %d unfinished reports failed, removed %d run folders", failed, removed)
    yield


app = FastAPI(title="Gym Buddy", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/me")
def get_me(user: User) -> Me:
    profile = db.get_profile(user)
    return Me(
        has_workout_data=csv_path(user).exists(),
        workout_data_uploaded_at=profile["csv_uploaded_at"] if profile else None,
        profile_text=profile["profile_text"] if profile else "",
    )


@app.put("/me/profile")
def save_profile(user: User, body: ProfileIn) -> Me:
    db.save_profile_text(user, body.profile_text)
    return get_me(user)


def check_strong_csv(content: bytes) -> bytes:
    """Return the CSV as UTF-8 without a BOM, or raise 400 if it isn't a Strong export."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file isn't UTF-8 text. Upload the CSV exported from Strong.")

    rows = csv.reader(io.StringIO(text))
    header = next(rows, None)
    if header != STRONG_COLUMNS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This doesn't look like a Strong export. Expected the columns: " + ",".join(STRONG_COLUMNS),
        )
    first = next(rows, None)
    if first is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file has no workouts in it.")
    try:
        datetime.strptime(first[0], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Dates should look like 2026-11-24 18:30:00, not {first[0]!r}."
        )
    return text.encode("utf-8")


@app.put("/me/workout-data")
async def upload_workout_data(user: User, file: UploadFile) -> Me:
    """Upload or replace the user's Strong CSV export."""
    content = await file.read(MAX_CSV_BYTES + 1)
    if len(content) > MAX_CSV_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "The file is larger than 10 MB.")
    content = check_strong_csv(content)

    # Write to a temp file, then swap it in, so a run never reads half a file.
    path = csv_path(user)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(content)
    temp.replace(path)

    db.mark_csv_uploaded(user)
    return get_me(user)


@app.post("/reports", status_code=status.HTTP_202_ACCEPTED)
async def create_report(user: User, body: ReportIn) -> ReportSummary:
    """Queue a report. Poll GET /reports/{id} until its status is done or failed."""
    if not csv_path(user).exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "Upload your workout data first.")
    try:
        report_id = db.create_report(user, body.question, DAILY_REPORT_LIMIT)
    except LimitReached as error:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(error))

    task = asyncio.create_task(run_report(report_id, user, body.question))
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)

    return ReportSummary(**dict(db.get_report(user, report_id)))


@app.get("/reports")
def list_reports(user: User) -> list[ReportSummary]:
    """The user's 50 most recent reports, newest first, without their text."""
    return [ReportSummary(**dict(row)) for row in db.list_reports(user)]


@app.get("/reports/{report_id}")
def get_report(user: User, report_id: str) -> Report:
    row = db.get_report(user, report_id)
    if row is None:  # also when it belongs to someone else
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    return Report(**dict(row))
