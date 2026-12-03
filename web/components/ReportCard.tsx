"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Report } from "@/lib/api";
import { reportFileName } from "@/lib/format";

const QUEUED = "In the queue. Your report starts as soon as a slot is free.";
const RUNNING = "Crunching your numbers. This usually takes a few minutes.";

/** One report: its progress while it runs, then the markdown (or the reason it failed). */
export default function ReportCard({ report }: { report: Report }) {
  if (report.status === "queued" || report.status === "running") {
    return (
      <p className="status" role="status">
        <span className="dot" aria-hidden="true" />
        {report.status === "queued" ? QUEUED : RUNNING}
      </p>
    );
  }

  if (report.status === "failed") {
    return (
      <p className="error" role="alert">
        <strong>Something went wrong:</strong> {report.error ?? "the report could not be written."}
      </p>
    );
  }

  // Done. No report_md means the writer answered in chat instead (e.g. it asked
  // a clarifying question): show that reply, with nothing to download.
  const body = report.report_md ?? report.reply ?? "";

  function download() {
    const url = URL.createObjectURL(new Blob([body], { type: "text/markdown" }));
    const link = Object.assign(document.createElement("a"), { href: url, download: reportFileName(report.created_at) });
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="card" aria-label="Report">
      <div className="row card-bar">
        <span className="label">{report.report_md ? "Report" : "Reply"}</span>
        <span className="spacer" />
        {report.report_md && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={download}>
            Download .md
          </button>
        )}
      </div>
      <div className="report">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>{body}</ReactMarkdown>
      </div>
    </section>
  );
}
