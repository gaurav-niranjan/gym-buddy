"""Gym Buddy web app: ask a question about your training, get a fact-checked report.

Run from the project root (Docker must be running for the analyst's sandbox):
    uv run app.py
"""

import logging
import tempfile
from datetime import datetime
from pathlib import Path

import gradio as gr

from gym_buddy.agent import generate_report

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s: %(message)s")
logging.getLogger("gym_buddy").setLevel(logging.INFO)

EXAMPLES = [
    "How have my workouts been in the last 2 months compared to the rest of this year?",
    "Give me a weekly review of last week compared with the week before.",
    "Which muscle groups have I trained least this month?",
]

HERO = """
<div id="hero">
  <p class="eyebrow">Gym Buddy</p>
  <h1>Ask about your training</h1>
  <p class="sub">Every number comes from your workout log and is fact-checked before you see it.</p>
</div>
"""

# The look lives in static/: colours and layout in style.css, the floating
# specks in background.js.
STATIC = Path(__file__).parent / "static"

# Until users can upload their own data, every report uses the sample data.
SAMPLE_DATA = Path(__file__).parent / "sample_data"
SAMPLE_CSV = SAMPLE_DATA / "strong_workouts.csv"
SAMPLE_PROFILE = (SAMPLE_DATA / "personal_profile.md").read_text()

HEAD = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?'
    'family=Bebas+Neue&family=Manrope:wght@400;500;600;700;800&display=swap">'
    f"<script>{(STATIC / 'background.js').read_text()}</script>"
)

# Font() names Manrope without loading it (the link above does). A bare string
# first in the list crashes launch() in Gradio 6.
THEME = gr.themes.Base(
    radius_size="lg",
    font=[gr.themes.Font("Manrope"), "ui-sans-serif", "system-ui", "sans-serif"],
)


def save_for_download(report: str) -> str:
    """Write the report to a temp file with a readable name, for the download button."""
    folder = Path(tempfile.mkdtemp(prefix="gym-buddy-"))
    target = folder / f"gym-report-{datetime.now():%Y-%m-%d-%H%M}.md"
    target.write_text(report)
    return str(target)


with gr.Blocks(title="Gym Buddy") as demo:
    gr.HTML(HERO)
    question = gr.Textbox(
        show_label=False,
        placeholder="e.g. How has my training changed over the last two months?",
        lines=1,
        max_lines=5,
        autofocus=True,
        container=False,
    )
    generate = gr.Button("Generate report", variant="primary")
    gr.Examples(EXAMPLES, inputs=question, label="Try one")

    status = gr.Markdown(visible=False, elem_id="status")
    with gr.Column(visible=False, elem_id="report-card") as card:
        with gr.Row(elem_id="report-bar"):
            gr.HTML('<span class="label">Report</span>')
            download = gr.DownloadButton(
                "Download .md", size="sm", variant="secondary", scale=0, min_width=150
            )
        report = gr.Markdown(elem_id="report")

    async def run(text: str):
        if not text.strip():
            raise gr.Error("Type a question about your training first.")

        yield {
            status: gr.Markdown("Crunching your numbers. This usually takes a few minutes.", visible=True),
            card: gr.Column(visible=False),
            report: gr.Markdown(),
            download: gr.DownloadButton(visible=False),
            generate: gr.Button("Working…", interactive=False),
        }

        try:
            reply, report_md = await generate_report(text, SAMPLE_CSV, SAMPLE_PROFILE)
        except Exception as error:
            logging.exception("Report run failed")
            yield {
                status: gr.Markdown(f"**Something went wrong:** {error}", visible=True),
                card: gr.Column(visible=False),
                report: gr.Markdown(),
                download: gr.DownloadButton(visible=False),
                generate: gr.Button("Generate report", interactive=True),
            }
            return

        # No report means the agent answered in chat instead (e.g. it asked a
        # clarifying question). Show that reply, with nothing to download.
        if report_md is None:
            body, file = reply, None
        else:
            body, file = report_md, save_for_download(report_md)

        yield {
            status: gr.Markdown(visible=False),
            card: gr.Column(visible=True),
            report: gr.Markdown(body),
            download: gr.DownloadButton(value=file, visible=file is not None),
            generate: gr.Button("Generate report", interactive=True),
        }

    # Each run has its own workspace, so runs can overlap. The limit caps how
    # many Docker sandboxes and LLM runs go at once; the rest wait in the queue.
    # Both triggers are one event, so they share that limit.
    gr.on(
        triggers=[generate.click, question.submit],
        fn=run,
        inputs=question,
        outputs=[status, card, report, download, generate],
        concurrency_limit=4,
        show_progress="minimal",
    )


if __name__ == "__main__":
    demo.launch(theme=THEME, css_paths=STATIC / "style.css", head=HEAD, footer_links=[])
