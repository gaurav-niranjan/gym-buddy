"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import ReportCard from "@/components/ReportCard";
import YourData from "@/components/YourData";
import { inProgress, type Me, messageOf, type Report, type ReportSummary, useApi } from "@/lib/api";
import { formatDate } from "@/lib/format";

const EXAMPLES = [
  "How have my workouts been in the last 2 months compared to the rest of this year?",
  "Give me a weekly review of last week compared with the week before.",
  "Which muscle groups have I trained least this month?",
];

const POLL_MS = 3000;

/** The signed-in app: your data, the question box, the current report and past reports. */
export default function Dashboard() {
  const api = useApi();
  const [me, setMe] = useState<Me | null>(null);
  const [history, setHistory] = useState<ReportSummary[]>([]);
  const [current, setCurrent] = useState<Report | null>(null); // the report on screen
  const [question, setQuestion] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refreshHistory = useCallback(async () => {
    try {
      setHistory(await api<ReportSummary[]>("/reports"));
    } catch {
      // The list is a convenience; keep showing the old one.
    }
  }, [api]);

  // First load. If a report is still in progress (e.g. after a page reload), show and follow it.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [loadedMe, loadedHistory] = await Promise.all([
          api<Me>("/me"),
          api<ReportSummary[]>("/reports"),
        ]);
        if (cancelled) return;
        setMe(loadedMe);
        setHistory(loadedHistory);
        const latest = loadedHistory[0];
        if (latest && inProgress(latest.status)) {
          const report = await api<Report>(`/reports/${latest.id}`);
          if (!cancelled) setCurrent(report);
        }
      } catch (e) {
        if (!cancelled) setError(messageOf(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [api]);

  // While the report on screen is queued or running, check on it every few seconds.
  useEffect(() => {
    if (!current || !inProgress(current.status)) return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const report = await api<Report>(`/reports/${current.id}`);
        if (cancelled) return;
        setCurrent(report);
        if (!inProgress(report.status)) refreshHistory();
      } catch {
        // A network blip: try again on the next tick.
        if (!cancelled) setCurrent({ ...current });
      }
    }, POLL_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [current, api, refreshHistory]);

  async function generate(event?: FormEvent) {
    event?.preventDefault();
    const text = question.trim();
    if (!text) {
      setError("Type a question about your training first.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const summary = await api<ReportSummary>("/reports", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text }),
      });
      setCurrent({ ...summary, report_md: null, reply: null, error: null });
      refreshHistory();
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setSubmitting(false);
    }
  }

  async function open(id: string) {
    setError(null);
    try {
      setCurrent(await api<Report>(`/reports/${id}`));
    } catch (e) {
      setError(messageOf(e));
    }
  }

  if (!me) {
    return error ? (
      <p className="error" role="alert">{error}</p>
    ) : (
      <p className="status"><span className="dot" aria-hidden="true" />Loading your data…</p>
    );
  }

  const working = submitting || (current !== null && inProgress(current.status));

  return (
    <div className="stack">
      <YourData me={me} onChange={setMe} />

      <form className="stack" onSubmit={generate}>
        <label htmlFor="question" className="visually-hidden">Your question</label>
        <textarea
          id="question"
          className="input question"
          rows={1}
          maxLength={1000}
          placeholder="e.g. How has my training changed over the last two months?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            // Enter sends; Shift+Enter adds a new line.
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              if (!working && me.has_workout_data) generate();
            }
          }}
        />
        <button type="submit" className="btn btn-primary btn-wide" disabled={working || !me.has_workout_data}>
          {working ? "Working…" : "Generate report"}
        </button>
        {!me.has_workout_data && <p className="hint">Upload your Strong export above to start asking.</p>}

        <div className="examples">
          <span className="label">Try one</span>
          {EXAMPLES.map((example) => (
            <button key={example} type="button" className="chip" onClick={() => setQuestion(example)}>
              {example}
            </button>
          ))}
        </div>
      </form>

      {error && <p className="error" role="alert">{error}</p>}
      {current && <ReportCard report={current} />}

      {history.length > 0 && (
        <section className="panel" aria-label="Past reports">
          <span className="label">Past reports</span>
          <div className="history">
            {history.map((item) => (
              <button
                key={item.id}
                type="button"
                className="history-item"
                aria-current={current?.id === item.id}
                onClick={() => open(item.id)}
              >
                <span className="q">{item.question}</span>
                {item.status !== "done" && <span className={`badge ${item.status}`}>{item.status}</span>}
                <time dateTime={item.created_at}>{formatDate(item.created_at)}</time>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
