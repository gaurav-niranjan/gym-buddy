# Data Profile: `strong_workouts.csv`

*Structural profiling only — shape, columns, grain, formats and integrity checks. No training analysis.*

---

## 1. File overview

| Property | Value |
|---|---|
| File | `strong_workouts.csv` |
| Size | ~381 KB |
| Delimiter | comma `,` |
| Header | 1 line, 10 columns |
| Columns | 10 |
| Encoding | UTF-8 without BOM (non-ASCII characters present in one column) |
| Quoting | text fields wrapped in double quotes; no field actually contains a comma |
| Structure | "long"/tidy — one observation per row (one **set**), with workout attributes repeated on every row |

Column order as exported:

```
Date,Workout Name,Duration,Exercise Name,Set Order,Weight,Reps,Distance,Seconds,RPE
```

---

## 2. Columns

| # | Column | Inferred type | Format / unit | Distinct values | Missing (blank) | Notes |
|---|---|---|---|---|---|---|
| 1 | `Date` | datetime (`YYYY-MM-DD HH:MM:SS`) | timestamp, second precision, 24h | 295 | 0 | Repeated on every set row of a workout; all 4,546 values match the pattern `9999-99-99 99:99:99` |
| 2 | `Workout Name` | text (categorical-ish, free text) | quoted string | 43 raw / 41 after trimming | 0 | Repeats once per workout |
| 3 | `Duration` | text (needs parsing to minutes) | `1h 22m`, `12m`, `1h`, `45s` | 130 | 0 | Constant per workout; not a numeric column as-is |
| 4 | `Exercise Name` | text (categorical) | quoted string, many with `(Equipment)` suffix | 105 | 0 | Repeated across its sets |
| 5 | `Set Order` | integer | 1–5 | 5 | 0 | Set/position index inside an exercise block |
| 6 | `Weight` | float | numeric, one decimal, steps of 0.25 | 71 | 0 | Unit not stored in file (no column/label); 80 rows are `0` |
| 7 | `Reps` | float (always whole numbers) | 0–107 | 26 | 0 | Stored as float (`8.0`); 4 rows are `0` |
| 8 | `Distance` | float | numeric | 2 (`0`, `40.0`) | 0 | Effectively unused: 4,545 rows are `0`, 1 row = `40.0` |
| 9 | `Seconds` | float | numeric | 4 (`0`, `300`, `1342`, `2400`) | 0 | Only 4 rows non-zero (time-based cardio) |
| 10 | `RPE` | float | numeric, observed 9–10 | 2 | **4,539 (99.85%)** | Only 7 rows have a value; effectively an empty column |

### Value domains

- **`Set Order`** counts: `1` = 1,590 · `2` = 1,556 · `3` = 1,291 · `4` = 103 · `5` = 6 (monotonically decreasing, as expected).
- **`Weight`** range 0–160, fractional parts only `.0`, `.25`, `.5`; 0 values (80 rows) are placeholders used with bodyweight/assisted/time-based exercises.
- **`Reps`** range 0–107 (all integers), 4 zero rows.
- **`Duration`** patterns: `Nh Nm` 2,881 rows · `Nm` 1,588 · `Nh` 76 · `Ns` 1.
- **`Workout Name`** mixes: generic time-of-day labels (`Evening Workout` 1,701 rows, `Afternoon Workout` 901, `Morning Workout` 347, `Midday Workout` 281) and body-part labels (`Back Biceps`, `Arms`, `Legs`, `Chest`, `Push`, `Pull`, `Full body`, …).
- **`Exercise Name`** 105 distinct names, ~83% carry a parenthetical equipment qualifier (e.g. `Bench Press (Barbell)`, `Bicep Curl (Cable)`).

---

## 3. Row / grain structure

The file is hierarchical but flattened:

```
Workout (identified by Date)      → 295 workouts
  └── Exercise block              → 1,589 blocks
        └── Set                   → 4,546 rows (one row per set)
```

- **One row = one set** of one exercise, in one workout session.
- **Workout-level attributes repeated on every row:** `Date`, `Workout Name`, `Duration`.
- **Exercise-level attributes repeated:** `Exercise Name`.
- **Set-level attributes (vary per row):** `Set Order`, `Weight`, `Reps`, `Distance`, `Seconds`, `RPE`.
- **`Date` is the workout identifier:** 295 distinct timestamps = 295 distinct workouts, and each timestamp maps to exactly one `Workout Name`. There is exactly one workout per calendar day (295 distinct calendar days, no day with two sessions).
- **Candidate primary key:** `Date` + `Exercise Name` + `Set Order` — holds for all but **4 duplicate groups** (same exercise logged twice in one session, each restarting `Set Order` at 1). 0 fully duplicated rows.
- **Ordering:** rows are sorted chronologically by `Date`; within a workout, rows are grouped into contiguous exercise blocks and sorted by `Set Order` (only 1 workout has a non-contiguous/repeated exercise block).
- **Sizes:** rows per workout — min 1, median 15, max 42. Distinct exercises per workout — min 1, median 5, max 13. Sets per exercise block — min 1, median 3, max 5.

---

## 4. Structural quality flags (things to handle before any analysis)

1. **`RPE` is essentially empty** — 4,539 of 4,546 values blank. Treat as unusable unless deliberately ignored.
2. **`Distance` and `Seconds` are almost entirely zero** — only 4 rows use `Seconds` and 1 row uses `Distance` (on `Elliptical Machine`, value `40.0`, unit undocumented). They act as "not applicable" placeholders rather than true measures.
3. **Zero vs. missing conflated.** `Weight = 0` (80 rows) and `Reps = 0` (4 rows) mean "no load / not recorded", not a real zero. `Weight > 0` and `Seconds > 0` are mutually exclusive across all rows (strength vs. cardio logging).
4. **`Duration` is a string, not a number** and must be parsed (`"1h 22m"` → 82 min). Formats are `Nh Nm`, `Nm`, `Nh`, and one `Ns`. Values are implausible outliers: 11 workouts exceed 24 h and the max is `137h 17m` (median is 66 min), so the field looks like elapsed/clock time rather than active training time.
5. **Trailing whitespace in text fields:** 102 rows in `Workout Name` and 91 rows in `Exercise Name` have trailing spaces. This creates fake categories: `Workout Name` has 43 raw values but only 41 after trimming (e.g. `Back` vs `Back `).
6. **Inconsistent naming / manual entry:** inconsistent casing and spelling in `Workout Name` (`Chest Triceps`, `Chest triceps`, `Chest Tricep`; `Back Biceps` vs `Back Biceps `; `Leg Day‼️`, `Leg Day‼️‼️`, `Leg day`) and emoji in 2 workouts. Only `Workout Name` contains non-ASCII characters. `Exercise Name` has no case/whitespace collisions after trimming (105 distinct either way).
7. **Workout names are partly auto-generated:** 229 of 295 workouts use generic time-of-day labels (containing the word "Workout"), so `Workout Name` mixes session labels with body-part splits and cannot be treated as one consistent taxonomy.
8. **Units are not stored** — no unit columns or metadata; `Weight` (kg vs lb), `Distance` (km vs mi) must be inferred externally.
9. `Date` is a full timestamp, so it must be split into date (unique per workout) and time-of-day if needed; equality on the raw string works, but parsing to datetime is safer.

---

## 5. Suggested load configuration

```python
import pandas as pd

df = pd.read_csv(
    "strong_workouts.csv",
    dtype={"Workout Name": "string", "Exercise Name": "string", "Duration": "string"},
    parse_dates=["Date"],
)

# structures implied by the profile
df["Exercise Name"] = df["Exercise Name"].str.strip()
df["Workout Name"]  = df["Workout Name"].str.strip()

# "1h 22m" / "12m" / "1h" / "45s"  -> minutes
import re
def duration_to_minutes(s):
    h = re.search(r"(\d+)h", s); m = re.search(r"(\d+)m", s); sec = re.search(r"(\d+)s", s)
    return (int(h.group(1))*60 if h else 0) + (int(m.group(1)) if m else 0) + (int(sec.group(1))/60 if sec else 0)

df["Duration Min"] = df["Duration"].map(duration_to_minutes)
```

Workout-level attributes (`Date`, `Workout Name`, `Duration`) should be de-duplicated to one row per workout (295 rows) before being aggregated; set-level analysis can use the file as-is.
