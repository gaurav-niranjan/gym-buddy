<div align="center">

# 🏋️ Gym Buddy

**Ask questions about your training. Get a fact-checked report back.**

An AI agent that reads your workout history from the [Strong](https://www.strong.app/) app<br>
and turns it into clear, honest insights about how your training is going.

![Python](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)
![LangChain](https://img.shields.io/badge/LangChain-agents-1C3C3C?logo=langchain&logoColor=white)
![Gradio](https://img.shields.io/badge/UI-Gradio-F97316?logo=gradio&logoColor=white)
![Docker](https://img.shields.io/badge/sandbox-Docker-2496ED?logo=docker&logoColor=white)

</div>

---

## ✨ What it does

You log your sets in Strong. Gym Buddy reads them and answers questions like:

> *"How have my workouts been in the last 2 months compared to the rest of this year?"*
> *"Give me a weekly review of last week compared with the week before."*
> *"Which muscle groups have I trained least this month?"*

The answer comes back as a Markdown report you can read in the browser or download.

The rule behind it is simple: **the language model never does maths in its head.** Every number is computed by real Python code running over your data, and every sentence in the report is checked against those numbers before you see it.

---

## 🔄 How it works

```mermaid
flowchart LR
    subgraph Phone["📱 Your phone"]
        Strong["Strong app"]
    end

    subgraph App["💻 Gym Buddy"]
        UI["Gradio web app"]
        Writer["✍️ Writer agent"]
        Analyst["📊 Analyst agent"]
        Checker["🔍 Checker"]
    end

    subgraph Box["🐳 Docker sandbox (offline)"]
        CSV[("strong_workouts.csv")]
        Code["analysis code"]
        Facts[("facts.json")]
    end

    Strong -- "export CSV" --> CSV
    You(("🙋 You")) -- "question" --> UI
    UI --> Writer
    Writer -- "1 · ask for metrics<br/>with exact dates" --> Analyst
    Analyst -- "2 · writes & runs" --> Code
    CSV --> Code
    Code --> Facts
    Facts -- "3 · verified numbers" --> Writer
    Writer -- "4 · draft report" --> Checker
    Checker -- "5 · issues found → fix" --> Writer
    Checker -- "all clear" --> UI
    UI -- "📄 report" --> You
```

### The flow, step by step

| Step | Who | What happens |
|:---:|---|---|
| **0** | **You** | Export your workouts from Strong as a CSV. Each run copies it into its own fresh workspace folder. |
| **1** | **Writer** | Reads your question, works out the exact date ranges and which metrics it needs, and asks the analyst for them. |
| **2** | **Analyst** | Writes Python (pandas) against your CSV and runs it inside a locked-down Docker container. It saves only numbers to `facts.json`: no opinions, no advice. |
| **3** | **Writer** | Writes the report using *only* those facts: comparisons, trends, PRs, muscle-group balance, and coaching notes tailored to your profile. |
| **4** | **Checker** | Reads the report next to the facts and flags any sentence that doesn't match, such as a wrong direction ("rose" vs "fell"), a bad count, or a claim with no fact behind it. |
| **5** | **Writer** | Fixes only the flagged sentences. The final report appears in the app, ready to download. |

---

## 🧠 The three roles

<table>
<tr>
<td width="33%" valign="top">

### ✍️ Writer
The fitness coach. Knows your goals from `personal_profile.md` and turns verified facts into a readable report.

**Can't:** compute or guess any number.

</td>
<td width="33%" valign="top">

### 📊 Analyst
The data person. Knows the CSV layout from `data_profile.md`, maps exercises to muscle groups, and writes code to get the numbers.

**Can't:** write conclusions or advice.

</td>
<td width="33%" valign="top">

### 🔍 Checker
The fact-checker. Compares every claim in the draft against the facts and the profile.

**Can't:** edit anything. It only reports problems.

</td>
</tr>
</table>

---

## 🛡️ Built-in guardrails

- **Numbers come from code.** Percent changes, directions (`up` / `down` / `same`) and counts are precomputed, so the writer only has to quote them.
- **Fair comparisons.** Periods of different lengths are compared per week. PRs are compared against an equal-length window. Weights are compared per exercise, never averaged across exercises.
- **Assisted machines handled.** More weight on an assisted pull-up means *more help*, so it is never counted as a new best.
- **Sandboxed execution.** Analysis code runs in Docker with no network, 512 MB of memory, 1 CPU and a 55-second timeout. Your raw data is mounted read-only.
- **Clean slate each run.** Old code and output are wiped before every question, so nothing stale leaks into a new report.

---

## 🚀 Getting started

### 1. Export your data from Strong

In the Strong app, go to **Settings → Export Strong Data**, choose **CSV**, and save the file as:

```
sample_data/strong_workouts.csv
```

The expected columns are:

```
Date, Workout Name, Duration, Exercise Name, Set Order, Weight, Reps, Distance, Seconds, RPE
```

### 2. Tell it about yourself

Edit `sample_data/personal_profile.md` with your name, age, how often you train and what you're working towards. The writer uses this to make the advice personal.

### 3. Install

Requires **Python 3.13**, **[uv](https://docs.astral.sh/uv/)** and **Docker**.

```bash
uv sync
```

### 4. Build the sandbox image

```bash
docker build -t gym-sandbox docker/
```

### 5. Add your API keys

Create a `.env` file in the project root:

```env
DEEPSEEK_API_KEY=your-key
```

### 6. Run it

Make sure Docker is running, then:

```bash
uv run app.py
```

Open the local URL Gradio prints, ask a question, and wait a few minutes while the agents crunch your numbers.

### 7. Or run the API

The HTTP API is what the web frontend will use. Each user uploads their own Strong export:

```bash
uv run uvicorn gym_buddy.server:app --reload
```

Interactive docs are at `http://localhost:8000/docs`.

| Endpoint | Does |
|---|---|
| `GET /me` | Whether the user has uploaded data, and their profile text |
| `PUT /me/workout-data` | Upload or replace their Strong CSV (form field `file`, max 10 MB) |
| `PUT /me/profile` | Save `{"profile_text": "..."}` |
| `POST /reports` | Queue `{"question": "..."}`; returns `202` with the report's `id` |
| `GET /reports/{id}` | Status (`queued`, `running`, `done`, `failed`) and, when done, `report_md` |
| `GET /reports` | The user's recent reports, newest first |

A report takes minutes, so poll `GET /reports/{id}` every few seconds. Each user can have one report in progress and a daily allowance (failed reports don't count).

Users sign in with [Clerk](https://clerk.com). Every request except `/health` needs `Authorization: Bearer <Clerk session token>`; the frontend gets one with `getToken()`. The API checks the token's signature, expiry and `azp` (which must be one of `GYM_BUDDY_FRONTEND_ORIGINS`), and uses its `sub` claim as the user id. Add the keys from the Clerk dashboard to `.env`:

```env
CLERK_SECRET_KEY=sk_test_...
NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=pk_test_...
```

Settings, all optional, in `.env`:

| Variable | Default | |
|---|---|---|
| `GYM_BUDDY_FRONTEND_ORIGINS` | `http://localhost:3000` | Comma-separated sites allowed to call the API (token `azp` check and CORS). Add your Vercel URL when you deploy. |
| `GYM_BUDDY_STORAGE_DIR` | `storage/` | Database and uploaded CSVs. Back it up. |
| `GYM_BUDDY_RUNS_DIR` | `runs/` | Temporary run folders. Docker must be able to mount it. |
| `GYM_BUDDY_MAX_PARALLEL_RUNS` | `4` | Reports running at once; the rest wait in a queue. |
| `GYM_BUDDY_DAILY_REPORT_LIMIT` | `10` | Reports per user per day (UTC). |

Run a single server process (no `--workers`): the queue and the clean-up at startup assume one process runs every report.

> [!NOTE]
> Each run works in its own folder under `runs/`, which is deleted when the run ends. Set `GYM_BUDDY_RUNS_DIR` in `.env` to put run folders somewhere else; Docker must be able to mount that path.

### 8. Run the web app

With the API running, start the Next.js frontend in `web/`:

```bash
cd web
npm install
npm run dev
```

It needs `web/.env.local` with your Clerk keys and `NEXT_PUBLIC_API_URL=http://localhost:8000`; see [web/README.md](web/README.md). Open http://localhost:3000, sign in, upload your Strong CSV and ask away.

---

## 📁 Project structure

```
gym_buddy/
├── app.py                        # Gradio web UI (the original single-user app)
├── web/                          # Next.js frontend: Clerk sign-in, uploads, reports
├── docker/
│   ├── Dockerfile                # Sandbox image (python:3.13-slim, non-root user)
│   └── requirements.txt          # pandas, numpy, scipy, matplotlib…
├── static/                       # UI styling and background animation
├── sample_data/                  # Example user data the Gradio app uses
│   ├── strong_workouts.csv
│   └── personal_profile.md       # Who you are and your goals
├── storage/                      # API database and uploaded CSVs (git-ignored)
├── runs/                         # One temporary workspace per run (git-ignored)
│   └── <run id>/
│       ├── data/                 # 🔒 Read-only: the user's CSV + muscle_groups.py
│       ├── muscle_map.json       # This run's copy; the analyst may add machines
│       ├── code/                 # Analysis scripts
│       └── output/               # facts.json and report.md
└── src/gym_buddy/
    ├── agent.py                  # Writer, analyst and checker, plus the report flow
    ├── server.py                 # FastAPI app: uploads, report queue, polling
    ├── auth.py                   # Verifies Clerk session tokens
    ├── db.py                     # SQLite: profiles and reports
    ├── assets/                   # Shared by every run, never written to
    │   ├── data_profile.md       # Describes the CSV so the analyst skips exploring it
    │   ├── muscle_groups.py      # Muscle groups and push/pull/legs regions
    │   └── muscle_map.json       # Exercise → primary/secondary muscles
    └── tools/
        ├── sandbox_tools.py      # File and Docker tools, built per run workspace
        └── search_tools.py       # Web search (unused by the report flow; needs SERPER_API_KEY)
```

---

## 🧰 Tech stack

| Layer | Tool |
|---|---|
| Agents | LangChain `create_agent` and LangGraph checkpointing |
| Model | DeepSeek |
| Analysis | pandas inside a Docker container |
| Backend | FastAPI, SQLite |
| Sign-in | Clerk |
| UI | Next.js (and the original Gradio app) |
| Packaging | uv |

---

<div align="center">
<sub>Log your lifts. Ask your questions. Trust the numbers. 💪</sub>
</div>
