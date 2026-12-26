"""Action and observation types for BrokenPress on OpenEnv."""

from typing import Any

from openenv.core.env_server.types import Action, Observation
from pydantic import Field


class BrokenPressAction(Action):
    """One tool call: `wp`, `read_error_log`, `fetch_page`, `read_file`, `list_dir`, `submit_diagnosis` or `finish`."""

    tool: str = Field(..., description="Tool name, for example wp or read_error_log")
    args: dict[str, Any] = Field(default_factory=dict, description='Tool arguments, for example {"command": "plugin list"}')


class BrokenPressObservation(Observation):
    """What the agent sees: the ticket after reset, then each tool's output."""

    text: str = Field(default="", description="The ticket after reset, otherwise the tool output")
    family: str = Field(default="", description="Fault family of this episode")
    seed: int = Field(default=0, description="Seed of this episode")
    tools: list[dict[str, Any]] = Field(default_factory=list, description="Tool specs, sent on reset")
    score: dict[str, Any] | None = Field(default=None, description="Final score, sent when the episode ends")
