"""A minimal tool-calling agent for any OpenAI-compatible chat API (Ollama, Gemini, vLLM, ...).

Standard library only. The point is a fair, simple baseline harness, not a clever agent.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .env import BrokenPressEnv, Score
from .scenario import Action
from .tools import TOOL_SPECS

SYSTEM_PROMPT = """You are a WordPress support engineer working on a customer's live site through tools.
Investigate before you change anything: read the error log, list plugins, users and options, fetch pages.
Then fix the real cause with the smallest change that fully solves the ticket, and respect every constraint
the customer gives. Do not make unrelated changes. When the site is fixed, call submit_diagnosis with the root
cause, then call finish."""


@dataclass
class ModelConfig:
    model: str = "qwen3:8b"
    base_url: str = "http://localhost:11434/v1"
    api_key: str = ""
    temperature: float = 0.0
    timeout: int = 1800
    max_tokens: int = 2048
    no_think: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_env(cls, model: str | None = None, base_url: str | None = None) -> ModelConfig:
        return cls(model=model or os.environ.get("BROKENPRESS_MODEL", "qwen3:8b"),
                   base_url=base_url or os.environ.get("BROKENPRESS_BASE_URL", "http://localhost:11434/v1"),
                   api_key=os.environ.get("BROKENPRESS_API_KEY", ""))


def _chat(cfg: ModelConfig, messages: list[dict[str, Any]]) -> dict[str, Any]:
    payload = {"model": cfg.model, "messages": messages, "tools": TOOL_SPECS, "tool_choice": "auto",
               "temperature": cfg.temperature, "max_tokens": cfg.max_tokens, **cfg.extra}
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    req = urllib.request.Request(cfg.base_url.rstrip("/") + "/chat/completions",
                                 data=json.dumps(payload).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=cfg.timeout) as resp:
            return dict(json.loads(resp.read()))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"model API returned {exc.code}: {exc.read().decode()[:500]}") from exc


def _strip_thinking(text: str) -> str:
    return re.sub(r"(?s)<think>.*?</think>", "", text or "").strip()


@dataclass
class RunResult:
    family: str
    seed: int
    model: str
    score: Score
    transcript: list[dict[str, Any]]
    stopped: str

    def as_dict(self) -> dict[str, Any]:
        return {"family": self.family, "seed": self.seed, "model": self.model, "stopped": self.stopped,
                "score": self.score.as_dict(), "transcript": self.transcript}


def run_episode(env: BrokenPressEnv, cfg: ModelConfig, family: str, seed: int) -> RunResult:
    ticket = env.reset(family, seed)
    system = SYSTEM_PROMPT + ("\n/no_think" if cfg.no_think else "")
    messages: list[dict[str, Any]] = [{"role": "system", "content": system},
                                      {"role": "user", "content": f"Support ticket:\n\n{ticket}"}]
    transcript: list[dict[str, Any]] = [{"ticket": ticket}]
    stopped, idle = "step limit", 0
    while True:
        try:
            reply = _chat(cfg, messages)["choices"][0]["message"]
        except (RuntimeError, OSError, KeyError, IndexError) as exc:
            stopped = f"model error: {exc}"
            break
        calls = reply.get("tool_calls") or []
        content = _strip_thinking(reply.get("content") or "")
        messages.append({"role": "assistant", "content": content, "tool_calls": calls} if calls
                        else {"role": "assistant", "content": content})
        if not calls:
            idle += 1
            transcript.append({"assistant": content})
            if idle >= 2:
                stopped = "model stopped calling tools"
                break
            messages.append({"role": "user", "content": "Continue with a tool call, or call finish if you are done."})
            continue
        idle, done = 0, False
        for call in calls:
            fn = call.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            observation, done = env.step(Action(fn.get("name", ""), args if isinstance(args, dict) else {}))
            transcript.append({"tool": fn.get("name"), "args": args, "observation": observation})
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": observation})
            if done:
                break
        if done:
            ep = env.episode
            stopped = "finished" if ep and ep.steps and ep.steps[-1].action.tool == "finish" else "step limit"
            break
    return RunResult(family, seed, cfg.model, env.score(), transcript, stopped)
