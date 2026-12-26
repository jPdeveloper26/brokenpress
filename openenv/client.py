"""Client for a running BrokenPress OpenEnv server or Hugging Face Space."""

from typing import Any

from openenv.core import EnvClient
from openenv.core.client_types import StepResult
from openenv.core.env_server.types import State

try:
    from .models import BrokenPressAction, BrokenPressObservation
except ImportError:
    from models import BrokenPressAction, BrokenPressObservation


class BrokenPressEnv(EnvClient[BrokenPressAction, BrokenPressObservation, State]):
    """Example:

    >>> with BrokenPressEnv(base_url="http://localhost:8000").sync() as env:
    ...     result = env.reset(seed=6)                       # seed picks the family
    ...     print(result.observation.text)                   # the customer's ticket
    ...     result = env.step(BrokenPressAction(tool="read_error_log", args={"lines": 40}))
    """

    def _step_payload(self, action: BrokenPressAction) -> dict[str, Any]:
        return {"tool": action.tool, "args": action.args}

    def _parse_result(self, payload: dict[str, Any]) -> StepResult[BrokenPressObservation]:
        obs = payload.get("observation", {})
        observation = BrokenPressObservation(
            text=obs.get("text", ""), family=obs.get("family", ""), seed=obs.get("seed", 0),
            tools=obs.get("tools", []), score=obs.get("score"),
            done=payload.get("done", False), reward=payload.get("reward"),
            metadata=payload.get("metadata", obs.get("metadata", {})),
        )
        return StepResult(observation=observation, reward=payload.get("reward"), done=payload.get("done", False),
                          metadata=payload.get("metadata"))

    def _parse_state(self, payload: dict[str, Any]) -> State:
        return State(episode_id=payload.get("episode_id"), step_count=payload.get("step_count", 0))
