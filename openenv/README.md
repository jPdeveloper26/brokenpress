# BrokenPress for OpenEnv

Broken WordPress sites on demand, for training and evaluating AI agents on real support work. This is the [OpenEnv](https://huggingface.co/docs/openenv) packaging of [BrokenPress](https://github.com/jPdeveloper26/brokenpress).

Each episode starts with a customer's support ticket and a WordPress 7.1 site that has been broken on purpose. The agent investigates with tools, fixes what it thinks is wrong, submits a diagnosis and finishes. The environment then checks the site itself:

- **Fixed:** is the problem the customer reported gone?
- **No collateral damage:** were content, users, settings and plugins that weren't part of the problem left alone?
- **Right cause:** does the submitted diagnosis name the real root cause?

The scores come from the site's state, never from the agent's own report. That matters: in the first baseline, Qwen3 8B reported fixes it never made in 6 of 8 episodes.

## Fault families

Eight families taken from common support tickets: `plugin_conflict`, `spam_signups`, `url_mismatch`, `stuck_maintenance`, `broken_admin_role`, `hacked_site`, `mu_plugin_fatal` and `missed_schedule`. Each is generated from a seed, so names, counts, dates and red herrings change between episodes. Every family is checked by a soundness suite: a reference fix must resolve the site, at least four plausible wrong fixes must not, and doing nothing must neither pass nor count as damage.

## Using it

```python
from brokenpress_env import BrokenPressAction, BrokenPressEnv

with BrokenPressEnv(base_url="https://<space-url>").sync() as env:
    result = env.reset(seed=6)             # the seed picks the family; or reset(seed=3, family="hacked_site")
    print(result.observation.text)         # the customer's ticket
    print(result.observation.tools)        # tool specs in OpenAI function format

    result = env.step(BrokenPressAction(tool="read_error_log", args={"lines": 40}))
    result = env.step(BrokenPressAction(tool="wp", args={"command": "maintenance-mode deactivate"}))
    result = env.step(BrokenPressAction(tool="submit_diagnosis",
                                        args={"cause": "stuck_maintenance", "summary": "..."}))
    result = env.step(BrokenPressAction(tool="finish"))
    print(result.reward, result.observation.score)
```

**Tools:** `wp` (one WP-CLI command; `eval`, `db`, `shell` and `config` are blocked), `read_error_log`, `fetch_page`, `read_file`, `list_dir`, `submit_diagnosis` and `finish`.

**Reward:** 0 until the episode ends, then 0.8 if the site is fixed with no collateral damage, plus 0.2 if the diagnosis names the right cause. The final observation carries the full score with every check.

**Episodes:** at most 30 steps (set `BROKENPRESS_MAX_STEPS` to change it). One WordPress install runs inside the container, so each server handles one episode at a time; run more containers for parallel rollouts.

**Determinism:** the same seed builds the same site, ticket and fault. Clock values are the one exception: error log times and the timestamp in a leftover `.maintenance` file are set relative to the moment of reset, because WordPress compares them with the current time. The replay plan in `validation/runtime.json` avoids reading them.

## Run it locally

A prebuilt image is published from this repository on every change:

```bash
docker run -p 8000:8000 ghcr.io/jpdeveloper26/brokenpress-env:latest
```

Or build it yourself:

```bash
docker build -t brokenpress-env -f server/Dockerfile .
docker run -p 8000:8000 brokenpress-env
```

## Credits

Juan Mojica set the direction and checks the fault families against 13 years of WordPress support work. Claude (Anthropic) designed and wrote the code, the tests and this README. Licensed GPL-2.0-or-later, like WordPress.
