"""BrokenPress as an OpenEnv environment.

WordPress runs inside the same container, and every reset restores it from a clean snapshot,
so each server handles one episode at a time.

Reward is 0 until the episode ends, then 0.8 if the site is fixed with no collateral damage
plus 0.2 if the submitted diagnosis names the right root cause. The full score, with every
check, is in the final observation.
"""

import os
import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

from brokenpress.env import BrokenPressEnv
from brokenpress.families import FAMILIES
from brokenpress.scenario import Action
from brokenpress.site import LocalSite
from brokenpress.tools import TOOL_SPECS
from openenv.core.env_server.interfaces import Environment
from openenv.core.env_server.types import State

try:
    from ..models import BrokenPressAction, BrokenPressObservation
except ImportError:
    from models import BrokenPressAction, BrokenPressObservation

FAMILY_NAMES = sorted(FAMILIES)


def reward_for(score: dict[str, Any]) -> float:
    return 0.8 * bool(score["resolved"]) + 0.2 * bool(score["right_cause"])


class BrokenPressEnvironment(Environment):
    # One WordPress install per container, so sessions cannot run side by side.
    SUPPORTS_CONCURRENT_SESSIONS: bool = False

    def __init__(self) -> None:
        root = os.getenv("BROKENPRESS_ROOT", "/var/www/html")
        pristine = os.getenv("BROKENPRESS_PRISTINE")
        # Sandboxes run the container read-only with only /tmp writable, so the working site is a
        # copy of the pristine install made at startup.
        if pristine and not (Path(root) / "wp-load.php").exists():
            shutil.copytree(pristine, root, symlinks=True, dirs_exist_ok=True)
        self._site = LocalSite(root=root,
                               snapshot=os.getenv("BROKENPRESS_SNAPSHOT", "/tmp/brokenpress-clean"))
        self._env = BrokenPressEnv(self._site, max_steps=int(os.getenv("BROKENPRESS_MAX_STEPS", "30")))
        self._state = State(episode_id=str(uuid4()), step_count=0)
        self._family = ""
        self._seed = 0

    def reset(self, seed: int | None = None, episode_id: str | None = None, family: str | None = None,
              **kwargs: Any) -> BrokenPressObservation:
        """Start an episode. Without `family`, the seed picks one, so seeds 0-7 cover every family."""
        self._seed = int(seed or 0)
        self._family = family or FAMILY_NAMES[self._seed % len(FAMILY_NAMES)]
        if self._family not in FAMILIES:
            raise ValueError(f"Unknown family {self._family!r}. Choose one of: {', '.join(FAMILY_NAMES)}")
        ticket = self._env.reset(self._family, self._seed)
        self._state = State(episode_id=episode_id or str(uuid4()), step_count=0)
        return BrokenPressObservation(text=ticket, family=self._family, seed=self._seed, tools=TOOL_SPECS,
                                      done=False, reward=0.0)

    def step(self, action: BrokenPressAction) -> BrokenPressObservation:  # type: ignore[override]
        self._state.step_count += 1
        text, done = self._env.step(Action(action.tool, dict(action.args)))
        score = self._env.score().as_dict() if done else None
        return BrokenPressObservation(
            text=text, family=self._family, seed=self._seed, done=done,
            reward=reward_for(score) if score else 0.0, score=score,
            metadata={"step": self._state.step_count},
        )

    @property
    def state(self) -> State:
        return self._state
