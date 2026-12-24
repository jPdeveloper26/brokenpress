"""Family soundness: the reference fix must resolve every seed, and every wrong fix must not."""

from __future__ import annotations

from dataclasses import dataclass

from .env import BrokenPressEnv
from .families import FAMILIES, generate
from .scenario import Action


@dataclass
class CheckResult:
    family: str
    seed: int
    fix: str
    expected_resolved: bool
    resolved: bool
    failed_checks: list[str]

    @property
    def ok(self) -> bool:
        return self.resolved == self.expected_resolved


def _run(env: BrokenPressEnv, family: str, seed: int, actions: list[Action]) -> tuple[bool, list[str], list[str]]:
    env.reset(family, seed)
    errors = []
    for action in actions:
        obs, _ = env.step(action)
        if action.tool == "wp" and not obs.startswith("exit code 0"):
            errors.append(f"{action.args.get('command')}: {obs[:200]}")
    score = env.score()
    failed = [c["name"] + (f" ({c['detail']})" if c.get("detail") else "") for c in score.checks if not c["passed"]]
    return score.resolved, failed, errors


def check_family(env: BrokenPressEnv, family: str, seeds: range) -> list[CheckResult]:
    results = []
    for seed in seeds:
        scenario = generate(family, seed)
        resolved, failed, errors = _run(env, family, seed, scenario.reference)
        if errors:
            failed = failed + [f"reference command failed: {e}" for e in errors]
        results.append(CheckResult(family, seed, "reference", True, resolved and not errors, failed))
        for name, actions in scenario.wrong.items():
            resolved, failed, _ = _run(env, family, seed, actions)
            results.append(CheckResult(family, seed, name, False, resolved, failed))
    return results


def check_all(env: BrokenPressEnv, seeds: range, families: list[str] | None = None) -> list[CheckResult]:
    out: list[CheckResult] = []
    for family in families or list(FAMILIES):
        out += check_family(env, family, seeds)
    return out
