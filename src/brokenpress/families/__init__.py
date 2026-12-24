"""Fault families. Each module exposes NAME and generate(seed) -> Scenario.

All randomness happens here in Python from the seed, so a (family, seed) pair always
produces the same broken site, ticket and answer key. The PHP side is deterministic.
"""

from __future__ import annotations

from collections.abc import Callable

from ..scenario import Scenario
from . import (
    broken_admin_role,
    hacked_site,
    missed_schedule,
    mu_plugin_fatal,
    plugin_conflict,
    spam_signups,
    stuck_maintenance,
    url_mismatch,
)

FAMILIES: dict[str, Callable[[int], Scenario]] = {
    module.NAME: module.generate
    for module in (plugin_conflict, spam_signups, url_mismatch, stuck_maintenance, broken_admin_role, hacked_site,
                   mu_plugin_fatal, missed_schedule)
}


def generate(family: str, seed: int) -> Scenario:
    try:
        return FAMILIES[family](seed)
    except KeyError:
        raise KeyError(f"unknown family {family!r}; choose from {', '.join(FAMILIES)}") from None
