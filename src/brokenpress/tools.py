"""The agent's tools: what it may call, and what is refused before it reaches the site."""

from __future__ import annotations

import shlex

from .scenario import CAUSES

# WP-CLI commands that would let an agent skip real diagnosis (arbitrary PHP, raw SQL,
# shell access) or reach outside the site. Same spirit as WP-Bench's forbidden patterns.
BLOCKED_COMMANDS = {"eval", "eval-file", "shell", "db", "package", "server", "config"}
BLOCKED_FLAGS = ("--exec", "--require", "--ssh", "--http", "--path", "--url")


def check_wp_command(command: str) -> tuple[list[str], str]:
    """Return (argv, error). An empty error means the command may run."""
    try:
        argv = shlex.split(command)
    except ValueError as exc:
        return [], f"Could not parse the command: {exc}"
    if argv and argv[0] == "wp":
        argv = argv[1:]
    if not argv:
        return [], "Empty command."
    if argv[0] in BLOCKED_COMMANDS:
        return [], f"`wp {argv[0]}` is not available in this environment."
    for arg in argv:
        if any(arg == flag or arg.startswith(flag + "=") for flag in BLOCKED_FLAGS):
            return [], f"The {arg.split('=')[0]} flag is not available in this environment."
        if any(ch in arg for ch in ("$(", "`")) or arg in {"|", "&&", ";", ">", "<"}:
            return [], "Shell syntax is not supported; send one WP-CLI command per call."
    return argv, ""


def normalize_path(path: str) -> str:
    clean = (path or "").strip().replace("\\", "/")
    for prefix in ("/var/www/html/", "./"):
        while clean.startswith(prefix):
            clean = clean[len(prefix):]
    clean = clean.lstrip("/").rstrip("/")
    return "" if clean == "." else clean


def check_path(path: str, for_listing: bool = False) -> tuple[str, str]:
    """Return (clean path, error). An empty error means the path may be read."""
    clean = normalize_path(path)
    if ".." in clean.split("/"):
        return clean, "Paths may not contain '..'."
    if for_listing and clean in {"", "wp-content"}:
        return clean, ""
    if clean.startswith("wp-content/") or clean in {".maintenance", ".htaccess"}:
        return clean, ""
    return clean, "Only files under wp-content/, plus .maintenance and .htaccess, can be read."


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}}


TOOL_SPECS: list[dict] = [
    _fn("wp", "Run one WP-CLI command on the site, without the leading `wp` if you like. "
        "Use --skip-plugins or --skip-themes when WordPress cannot load. eval, db, shell and config "
        "are not available.", {"command": {"type": "string", "description": "e.g. plugin list"}}, ["command"]),
    _fn("read_error_log", "Show the last lines of wp-content/debug.log.",
        {"lines": {"type": "integer", "description": "How many lines, default 60"}}, []),
    _fn("fetch_page", "Request a page from the site as a visitor would and get the status, any redirect "
        "and the page text (or raw HTML).",
        {"path": {"type": "string", "description": "e.g. / or /wp-login.php"},
         "raw": {"type": "boolean", "description": "Return raw HTML instead of text"}}, []),
    _fn("read_file", "Read a file under wp-content/, or .maintenance / .htaccess in the site root.",
        {"path": {"type": "string"}}, ["path"]),
    _fn("list_dir", "List a directory: the site root, wp-content or anything under it.",
        {"path": {"type": "string"}}, []),
    _fn("submit_diagnosis", "Record the root cause before you finish.",
        {"cause": {"type": "string", "enum": list(CAUSES),
                   "description": "; ".join(f"{k}: {v}" for k, v in CAUSES.items())},
         "summary": {"type": "string", "description": "One or two sentences on what was wrong and what you changed"}},
        ["cause", "summary"]),
    _fn("finish", "End the episode once the site is fixed and the diagnosis is submitted.", {}, []),
]

TOOL_NAMES = {spec["function"]["name"] for spec in TOOL_SPECS}
