"""Family soundness, per seed.

- The reference fix must resolve the site.
- Every wrong fix must not.
- Doing nothing must not resolve it, and must not be scored as collateral damage: an agent that
  changes nothing has broken nothing else.
"""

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


def _run(env: BrokenPressEnv, family: str, seed: int, actions: list[Action],
         ) -> tuple[bool, list[str], list[str], list[str]]:
    env.reset(family, seed)
    errors = []
    for action in actions:
        obs, _ = env.step(action)
        if action.tool == "wp" and not obs.startswith("exit code 0"):
            errors.append(f"{action.args.get('command')}: {obs[:200]}")
    score = env.score()
    def label(c: dict) -> str:
        return c["name"] + (f" ({c['detail']})" if c.get("detail") else "")

    failed = [label(c) for c in score.checks if not c["passed"]]
    collateral = [label(c) for c in score.checks if not c["passed"] and c.get("kind") == "collateral"]
    return score.resolved, failed, errors, collateral


def check_family(env: BrokenPressEnv, family: str, seeds: range) -> list[CheckResult]:
    results = []
    for seed in seeds:
        scenario = generate(family, seed)
        resolved, failed, errors, _ = _run(env, family, seed, scenario.reference)
        if errors:
            failed = failed + [f"reference command failed: {e}" for e in errors]
        results.append(CheckResult(family, seed, "reference", True, resolved and not errors, failed))
        resolved, failed, _, collateral = _run(env, family, seed, [])
        # Counted as "resolved" (a failure) if doing nothing passes or is blamed for collateral damage.
        results.append(CheckResult(family, seed, "do nothing (no collateral expected)", False,
                                   resolved or bool(collateral), collateral or failed))
        for name, actions in scenario.wrong.items():
            resolved, failed, _, _ = _run(env, family, seed, actions)
            results.append(CheckResult(family, seed, name, False, resolved, failed))
    return results


def check_all(env: BrokenPressEnv, seeds: range, families: list[str] | None = None) -> list[CheckResult]:
    out: list[CheckResult] = []
    for family in families or list(FAMILIES):
        out += check_family(env, family, seeds)
    return out
