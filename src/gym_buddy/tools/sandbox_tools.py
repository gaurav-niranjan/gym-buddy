"""File and Docker tools for the agents, built for one run's workspace folder.

Workspace layout (see agent.create_workspace):
    <workspace>/            writable (code/, output/, muscle_map.json)
    <workspace>/data/       read-only inputs (the user's CSV, muscle_groups.py)

Every run gets its own workspace, so runs never see each other's files.
"""

import subprocess
from pathlib import Path

from langchain_core.tools import BaseTool, tool

MAX_CHARS = 10_000
DOCKER_IMAGE = "gym-sandbox"


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------


def resolve_path(workspace: Path, filename: str) -> Path | None:
    """Turn a relative filename into a full path. None if it leaves the workspace."""
    path = (workspace / filename).resolve()
    if not path.is_relative_to(workspace):
        return None
    return path


def is_read_only(workspace: Path, path: Path) -> bool:
    """Files inside data/ can never be written or edited."""
    return path.is_relative_to(workspace / "data")


# ---------------------------------------------------------------------------
# Docker helpers
# ---------------------------------------------------------------------------


def docker_command(workspace: Path, workspace_mode: str) -> list[str]:
    """
    Base docker command.
    workspace_mode is "rw" (scripts can save files) or "ro" (read-only).
    data/ is always mounted read-only, on top of the workspace mount.
    """
    return [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--memory",
        "512m",
        "--cpus",
        "1",
        "-v",
        f"{workspace}:/workspace:{workspace_mode}",
        "-v",
        f"{workspace / 'data'}:/workspace/data:ro",
        "-e",
        "PYTHONPATH=/workspace/data",
        "-w",
        "/workspace",
        DOCKER_IMAGE,
        "timeout",
        "55",
    ]


def run_docker(command: list[str]) -> str:
    """Run a docker command and return its output, cut to MAX_CHARS."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return "Error: the code ran too long and was stopped."

    output = result.stdout
    if result.returncode != 0:
        output += "\nError:\n" + result.stderr

    if len(output) > MAX_CHARS:
        output = output[:MAX_CHARS]
        output += "\n[Output cut off. Print less, e.g. use df.head() or a summary.]"
    return output


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


def make_sandbox_tools(workspace: Path) -> dict[str, BaseTool]:
    """Build the sandbox tools for one workspace folder, keyed by tool name."""
    workspace = workspace.resolve()

    @tool
    def list_sandbox_files() -> str:
        """
        List all files in the sandbox, including subfolders.
        Files in data/ are read-only. Everything else can be written.
        """
        files = sorted(
            str(p.relative_to(workspace))
            for p in workspace.rglob("*")
            if p.is_file() and not p.name.startswith(".")
        )
        return "\n".join(files) if files else "The sandbox is empty."

    @tool
    def read_sandbox_file(filename: str, offset: int = 0, limit: int = 100) -> str:
        """
        Read part of a text file in the sandbox, e.g. "code/analyze.py".

        Returns up to `limit` lines, starting at line `offset` (0 is the first line).
        The output shows the total line count. Call again with a larger offset to
        read more. For large data files, use run_python_snippet instead.

        Args:
            filename: Path relative to the sandbox, e.g. "output/facts.json".
            offset: Line to start from. Default 0.
            limit: Number of lines to return. Default 100.
        """
        path = resolve_path(workspace, filename)
        if path is None:
            return "Error: path is outside the sandbox."
        if not path.is_file():
            return f"No such file: {filename}"

        lines = path.read_text(errors="replace").splitlines()
        total = len(lines)
        end = min(offset + limit, total)

        text = "\n".join(lines[offset:end])
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS] + "\n[Cut off at 10,000 characters.]"

        return f"[Lines {offset + 1} to {end} of {total}]\n{text}"

    @tool
    def write_sandbox_file(filename: str, content: str) -> str:
        """
        Create a file in the sandbox, or replace it completely.
        To change part of an existing file, use edit_sandbox_file instead.
        Files in data/ are read-only.

        Args:
            filename: Path relative to the sandbox, e.g. "code/analyze.py".
            content: The full text of the file.
        """
        path = resolve_path(workspace, filename)
        if path is None:
            return "Error: path is outside the sandbox."
        if is_read_only(workspace, path):
            return "Error: files in data/ are read-only."

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return f"Wrote {len(content)} characters to {filename}."

    @tool
    def edit_sandbox_file(filename: str, old_text: str, new_text: str) -> str:
        """
        Replace one exact piece of text in a sandbox file.
        Use this to fix or change part of a file instead of rewriting it.
        old_text must appear exactly once in the file. Files in data/ are read-only.

        Args:
            filename: Path relative to the sandbox, e.g. "code/analyze.py".
            old_text: The exact text to replace.
            new_text: The text to put in its place.
        """
        path = resolve_path(workspace, filename)
        if path is None:
            return "Error: path is outside the sandbox."
        if is_read_only(workspace, path):
            return "Error: files in data/ are read-only."
        if not path.is_file():
            return f"No such file: {filename}"

        content = path.read_text()
        count = content.count(old_text)
        if count == 0:
            return "Error: old_text not found. Read the file to check the exact text."
        if count > 1:
            return f"Error: old_text appears {count} times. Include more surrounding lines."

        path.write_text(content.replace(old_text, new_text))
        return f"Edited {filename}."

    @tool
    def run_sandbox_python(filename: str) -> str:
        """
        Run a Python file from the sandbox, e.g. "code/analyze.py".
        The script can read data/ and write anywhere else in the sandbox.
        It has no internet access. Each run starts in a fresh container.

        Args:
            filename: Path relative to the sandbox, e.g. "code/analyze.py".
        """
        path = resolve_path(workspace, filename)
        if path is None:
            return "Error: path is outside the sandbox."
        if not path.is_file():
            return f"No such file: {filename}"

        command = docker_command(workspace, "rw") + ["python", filename]
        return run_docker(command)

    @tool
    def run_python_snippet(code: str) -> str:
        """
        Run a short piece of Python for a quick check and return the output.
        The whole sandbox is read-only here: snippets cannot save or change files.
        To change a file, use edit_sandbox_file.

        Args:
            code: The Python code to run.
        """
        command = docker_command(workspace, "ro") + ["python", "-c", code]
        return run_docker(command)

    tools = [
        list_sandbox_files,
        read_sandbox_file,
        write_sandbox_file,
        edit_sandbox_file,
        run_sandbox_python,
        run_python_snippet,
    ]
    return {t.name: t for t in tools}
