"""What a generated episode is made of, and the shared cause taxonomy."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# The agent picks one of these when it submits a diagnosis. The list is the same for
# every family, so it hints at nothing.
CAUSES: dict[str, str] = {
    "plugin_conflict": "Two plugins clash (for example both declare the same function or class)",
    "plugin_fatal": "A single plugin or must-use plugin throws a fatal error on its own",
    "theme_fatal": "The active theme or child theme throws a fatal error",
    "url_mismatch": "WordPress Address (siteurl) and Site Address (home) disagree or are wrong",
    "stuck_maintenance": "Maintenance mode was left on",
    "corrupted_roles": "User roles or capabilities are damaged",
    "spam_registrations": "Bots are creating accounts through open registration",
    "site_compromised": "The site was hacked: rogue users, malicious code or injected content",
    "cron_stuck": "Scheduled tasks are not running",
    "server_resources": "The server is out of memory, disk or processes",
    "other": "Something not listed here",
}


@dataclass(frozen=True)
class Action:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)


def wp(command: str) -> Action:
    return Action("wp", {"command": command})


def diagnose(cause: str, summary: str) -> Action:
    return Action("submit_diagnosis", {"cause": cause, "summary": summary})


@dataclass
class Scenario:
    family: str
    seed: int
    ticket: str
    cause: str
    facts: dict[str, Any]
    setup: str
    verify: str
    reference: list[Action]
    wrong: dict[str, list[Action]]
    site_checks: tuple[str, ...] = ()
    host: str = ""

    def __post_init__(self) -> None:
        if self.cause not in CAUSES:
            raise ValueError(f"unknown cause {self.cause!r}")
        if len(self.wrong) < 3:
            raise ValueError(f"{self.family} needs at least three wrong fixes")
