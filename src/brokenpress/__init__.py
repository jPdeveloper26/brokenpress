"""BrokenPress: broken WordPress sites on demand, for training and evaluating AI agents."""

from .env import BrokenPressEnv, Score
from .families import FAMILIES, generate
from .scenario import CAUSES, Action, Scenario

__all__ = ["BrokenPressEnv", "Score", "FAMILIES", "generate", "CAUSES", "Action", "Scenario"]
__version__ = "0.1.0"
