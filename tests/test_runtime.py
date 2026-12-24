"""Runs against a real WordPress. Set BROKENPRESS_SITE=local (with a snapshot) or docker."""

import json
import os

import pytest

from brokenpress import FAMILIES, BrokenPressEnv, generate
from brokenpress import agent as agent_mod
from brokenpress.check import check_family
from brokenpress.scenario import Action
from brokenpress.site import DockerSite, LocalSite

BACKEND = os.environ.get("BROKENPRESS_SITE")
pytestmark = pytest.mark.skipif(not BACKEND, reason="set BROKENPRESS_SITE=local or docker")


@pytest.fixture(scope="module")
def env():
    site = DockerSite() if BACKEND == "docker" else LocalSite()
    yield BrokenPressEnv(site)
    site.close()


@pytest.mark.parametrize("family", list(FAMILIES))
def test_family_is_sound(env, family):
    bad = [r for r in check_family(env, family, range(0, 2)) if not r.ok]
    assert not bad, bad


def test_blocked_tool_never_reaches_site(env):
    env.reset("url_mismatch", 0)
    obs, done = env.step(Action("wp", {"command": "db query 'DROP TABLE wp_options'"}))
    assert "not available" in obs and not done


def test_agent_loop_with_scripted_model(env, monkeypatch):
    scenario = generate("plugin_conflict", 4)
    script = [*scenario.reference, Action("finish")]

    def fake_chat(_cfg, _messages):
        action = script.pop(0)
        call = {"id": f"c{len(script)}", "type": "function",
                "function": {"name": action.tool, "arguments": json.dumps(action.args)}}
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [call]}}]}

    monkeypatch.setattr(agent_mod, "_chat", fake_chat)
    result = agent_mod.run_episode(env, agent_mod.ModelConfig(model="scripted"), "plugin_conflict", 4)
    assert result.stopped == "finished"
    assert result.score.resolved and result.score.right_cause
