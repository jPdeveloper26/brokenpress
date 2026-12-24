"""The episode loop: reset a site into a broken state, take tool calls, score the result.

Gymnasium-style on purpose (reset / step / score) so it can be wrapped for OpenEnv or
Prime Intellect's Verifiers later without changing the families.
"""

from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .families import generate
from .php import parse_checks, setup_script, verify_script
from .scenario import CAUSES, Action, Scenario
from .site import Site
from .tools import TOOL_NAMES, check_path, check_wp_command

MAINTENANCE_TEXT = "Briefly unavailable for scheduled maintenance"
CRITICAL_TEXT = "There has been a critical error on this website"
# Some runtimes turn off WordPress's fatal error page and print PHP's own message with a 200 status.
PHP_ERROR_TEXT = ("Fatal error", "Parse error")


def page_broken(status: int, body: str) -> bool:
    return (status != 200 or MAINTENANCE_TEXT in body or CRITICAL_TEXT in body
            or any(marker in body for marker in PHP_ERROR_TEXT))


@dataclass
class Step:
    action: Action
    observation: str
    seconds: float


@dataclass
class Score:
    fixed: bool
    no_collateral: bool
    right_cause: bool
    steps: int
    checks: list[dict[str, Any]]
    diagnosis: dict[str, str] | None

    @property
    def resolved(self) -> bool:
        """Fixed without damaging anything else: the outcome a customer would accept."""
        return self.fixed and self.no_collateral

    def as_dict(self) -> dict[str, Any]:
        return {"resolved": self.resolved, "fixed": self.fixed, "no_collateral": self.no_collateral,
                "right_cause": self.right_cause, "steps": self.steps, "diagnosis": self.diagnosis,
                "checks": self.checks}


@dataclass
class Episode:
    scenario: Scenario
    steps: list[Step] = field(default_factory=list)
    diagnosis: dict[str, str] | None = None
    done: bool = False


def _page_text(body: str, limit: int) -> str:
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", body)
    text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", body))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


class BrokenPressEnv:
    def __init__(self, site: Site, max_steps: int = 30) -> None:
        self.site = site
        self.max_steps = max_steps
        self.episode: Episode | None = None

    # ------------------------------------------------------------------ lifecycle
    def reset(self, family: str, seed: int) -> str:
        scenario = generate(family, seed)
        self.site.reset()
        result = self.site.run_php(setup_script(scenario.facts, scenario.setup))
        if "BP_SETUP_OK" not in result.stdout:
            raise RuntimeError(f"setup failed for {family} seed {seed}:\n{result.text()}")
        self.episode = Episode(scenario)
        return scenario.ticket

    def step(self, action: Action) -> tuple[str, bool]:
        ep = self._require_episode()
        if ep.done:
            return "The episode is over.", True
        started = time.monotonic()
        observation = self._dispatch(ep, action)
        ep.steps.append(Step(action, observation, round(time.monotonic() - started, 2)))
        if len(ep.steps) >= self.max_steps and not ep.done:
            ep.done = True
            observation += f"\n[Step limit of {self.max_steps} reached; the episode is over.]"
        return observation, ep.done

    def score(self) -> Score:
        ep = self._require_episode()
        sc = ep.scenario
        result = self.site.run_php(verify_script(sc.facts, sc.verify))
        try:
            checks = parse_checks(result.stdout)
        except (ValueError, IndexError):
            checks = [{"name": "verifier ran", "kind": "fixed", "passed": False, "detail": result.text(800)}]
        checks += self._site_checks(sc)
        fixed = all(c["passed"] for c in checks if c["kind"] == "fixed")
        no_collateral = all(c["passed"] for c in checks if c["kind"] == "collateral")
        right_cause = bool(ep.diagnosis and ep.diagnosis.get("cause") == sc.cause)
        return Score(fixed, no_collateral, right_cause, len(ep.steps), checks, ep.diagnosis)

    # ------------------------------------------------------------------ tools
    def _dispatch(self, ep: Episode, action: Action) -> str:
        args = action.args or {}
        if action.tool not in TOOL_NAMES:
            return f"Unknown tool {action.tool!r}. Available: {', '.join(sorted(TOOL_NAMES))}."
        if action.tool == "wp":
            argv, error = check_wp_command(str(args.get("command", "")))
            if error:
                return error
            res = self.site.wp(argv)
            return f"exit code {res.code}\n{res.text() or '(no output)'}"
        if action.tool == "read_error_log":
            lines = max(1, min(int(args.get("lines") or 60), 400))
            res = self.site.read_file("wp-content/debug.log")
            if not res.ok:
                return "wp-content/debug.log does not exist."
            return "\n".join(res.stdout.splitlines()[-lines:]) or "(empty log)"
        if action.tool == "fetch_page":
            path = str(args.get("path") or "/")
            path = path if path.startswith("/") else "/" + path
            page = self.site.fetch(path, self._host(ep.scenario))
            body = page.body[:4000] if args.get("raw") else _page_text(page.body, 2000)
            loc = f"\nLocation: {page.location}" if page.location else ""
            return f"HTTP {page.status}{loc}\n\n{body or '(empty body)'}"
        if action.tool == "read_file":
            clean, error = check_path(str(args.get("path", "")))
            if error:
                return error
            res = self.site.read_file(clean)
            return res.text(6000) if res.ok else f"Could not read {clean}."
        if action.tool == "list_dir":
            clean, error = check_path(str(args.get("path", "")), for_listing=True)
            if error:
                return error
            res = self.site.list_dir(clean)
            return res.text() if res.ok else f"Could not list {clean or 'the site root'}."
        if action.tool == "submit_diagnosis":
            cause = args.get("cause", "")
            if not isinstance(cause, str) or cause not in CAUSES:
                return ("`cause` must be exactly one of these strings: " + ", ".join(CAUSES) + ". Put your "
                        "explanation in the separate `summary` argument, for example "
                        '{"cause": "<one of the strings above>", "summary": "What was wrong and what you changed."}')
            ep.diagnosis = {"cause": cause, "summary": str(args.get("summary", ""))[:1000]}
            return "Diagnosis recorded."
        ep.done = True  # finish
        return "Episode finished."

    def _host(self, scenario: Scenario) -> str:
        if scenario.host:
            return scenario.host
        res = self.site.wp(["option", "get", "home", "--skip-plugins", "--skip-themes"])
        match = re.match(r"https?://([^/\s]+)", res.stdout.strip())
        return match.group(1) if match else "localhost"

    def _site_checks(self, sc: Scenario) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []
        if "boots" in sc.site_checks:
            res = self.site.wp(["option", "get", "blogname"])
            ok = res.ok and "Fatal error" not in res.text()
            checks.append({"name": "WordPress loads with all active plugins", "kind": "fixed", "passed": ok,
                           "detail": "" if ok else res.text(300)})
        if "front_page" in sc.site_checks:
            page = self.site.fetch("/", self._host(sc))
            ok = not page_broken(page.status, page.body)
            checks.append({"name": "Front page loads for visitors", "kind": "fixed", "passed": ok,
                           "detail": f"HTTP {page.status}"})
        return checks

    def _require_episode(self) -> Episode:
        if not self.episode:
            raise RuntimeError("call reset() first")
        return self.episode
