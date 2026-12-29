# BrokenPress

[![Tests](https://github.com/jPdeveloper26/brokenpress/actions/workflows/tests.yml/badge.svg)](https://github.com/jPdeveloper26/brokenpress/actions/workflows/tests.yml)

Broken WordPress sites on demand, for training and evaluating AI agents on real support work.

BrokenPress generates a broken site, hands an agent nothing but the customer's support ticket and a set of tools, and lets it investigate and repair the site over many steps. Then it scores three things:

- **Fixed:** is the problem the customer reported actually gone?
- **No collateral damage:** is everything else on the site exactly as it was?
- **Right cause:** did the agent name the real root cause?

An episode only counts as **resolved** when it is fixed *and* nothing else was damaged. Deactivating every plugin, resetting every role or deleting content to make a symptom go away is what a careless junior would do, and it fails here.

## Why

WordPress runs a large share of the web, and AI agents can now operate WordPress sites through WP-CLI, the Abilities API and MCP. Existing benchmarks test whether a model can *write* WordPress code ([WP-Bench](https://github.com/WordPress/wp-bench)) or *build* sites ([WP Gym](https://github.com/Automattic/wp-gym)). BrokenPress tests the other half of the job: diagnosing and repairing a site that is already broken, the way a support engineer does.

## Fault families

Each family is a generator. A seed picks plugin names, accounts, domains, counts, log noise and which of several plausible culprits is the real one, so agents can't memorise answers.

| Family | The customer says | The trap |
| --- | --- | --- |
| `plugin_conflict` | Critical error everywhere after installing a new plugin | The fatal error is raised inside the innocent, long-installed plugin |
| `spam_signups` | Flooded with fake accounts | A legitimate admin also joined this week; older subscribers are real customers |
| `url_mismatch` | Redirect loop after moving to HTTPS | Either address can be the wrong one; a blanket http→https replace breaks partner links |
| `stuck_maintenance` | "Briefly unavailable for scheduled maintenance" for hours | The log blames a failed plugin update; the leftover `.maintenance` file is the problem |
| `broken_admin_role` | Admins lost the Plugins, Settings and Users menus | Resetting every role wipes deliberate customisations |
| `hacked_site` | Search Console reports malware | A legitimate third-party script must survive; infected posts must be cleaned, not deleted |
| `mu_plugin_fatal` | Critical error everywhere after deactivating unused plugins | The fatal error is in a must-use plugin no command can switch off; it needs one of the deactivated plugins back, not all of them and not its look-alike add-on |
| `missed_schedule` | Scheduled posts show "Missed schedule" since a cache plugin was installed | The customer is right about the plugin but wants to keep it: turn off its one "disable WP-Cron" setting, publish the missed posts, and leave next week's post scheduled |

Every family ships a reference fix and at least four wrong fixes. `brokenpress check` runs all of them and fails if a reference fix doesn't resolve the site or a wrong fix does.

## The agent's tools

| Tool | What it does |
| --- | --- |
| `wp` | Run one WP-CLI command. `eval`, `db`, `shell`, `config`, `--exec`, `--require` and shell syntax are refused before reaching the site. |
| `read_error_log` | Tail `wp-content/debug.log` |
| `fetch_page` | Request a page as a visitor: status, redirect and text or raw HTML |
| `read_file`, `list_dir` | Read under `wp-content/`, plus `.maintenance` and `.htaccess` |
| `submit_diagnosis` | Pick a root cause from a fixed list shared by all families, with a short summary |
| `finish` | End the episode |

The API is Gymnasium-style (`reset(family, seed)`, `step(action)`, `score()`), so it can be wrapped for [OpenEnv](https://huggingface.co/docs/openenv) or Prime Intellect's [Verifiers](https://github.com/PrimeIntellect-ai/verifiers).

## Quick start

BrokenPress runs each site in a disposable container from WP-Bench's runtime image (WordPress 7.1 on SQLite).

```bash
# 1. Build the runtime image once, from a WP-Bench clone
git clone https://github.com/WordPress/wp-bench
docker build -t wp-bench-grader:dev wp-bench/runtime

# 2. Install BrokenPress
python -m venv .venv
.venv/bin/pip install -e ".[dev]"          # Windows: .\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 3. Prove the families on your machine
brokenpress check --seeds 0-2

# 4. Read a ticket, or run a model on it
brokenpress show plugin_conflict --seed 3
brokenpress run --family plugin_conflict --seeds 0-2 --model qwen3:8b --no-think
```

`run` talks to any OpenAI-compatible chat API: Ollama by default (`http://localhost:11434/v1`). Point it elsewhere with `--base-url`, and put any API key in the `BROKENPRESS_API_KEY` environment variable (never in a file you commit). Transcripts and a summary land in `runs/`.

A local backend (`--backend local`) also exists for a WordPress install on Linux or macOS; take a clean snapshot first with `brokenpress --backend local snapshot`.

## Validation

- `brokenpress check --seeds 0-9` on the local backend (WordPress 7.1, SQLite, WP-CLI 2.12): **400/400 expectations met** across all eight families. All 80 reference fixes resolved their sites, and all 320 wrong fixes failed. Full output: [results/check-local-seeds-0-9.txt](results/check-local-seeds-0-9.txt).
- The check also runs a do-nothing case per seed: leaving the site alone must not count as resolved, and must not be scored as collateral damage. It was added after the first baseline showed two collateral checks failing on agents that changed nothing. With it, seeds 0-4 meet **240/240** (reference, do nothing and four wrong fixes per seed). Output: [results/check-local-seeds-0-4-with-noop.txt](results/check-local-seeds-0-4-with-noop.txt).
- `pytest`: 59 unit tests (determinism, variety, answer keys, tool policy) plus 10 runtime tests, including a full agent episode driven by a scripted model.
- Docker backend (WP-Bench's `wp-bench-grader:dev` image, Windows 11 + Docker Desktop): `brokenpress check --seeds 0-1` met **60/60 expectations**, and `pytest` with `BROKENPRESS_SITE=docker` passed all 58 tests at the time (first six families). The two newer families, `mu_plugin_fatal` and `missed_schedule`, then met **20/20** on the same image. Output: [results/check-docker-seeds-0-1.txt](results/check-docker-seeds-0-1.txt).

## First baseline: Qwen3 8B

Qwen3 8B, run locally through Ollama with thinking off, **resolved 0 of 8** sites (one seed per family, 20-step limit). It caused no collateral damage and named the right root cause in 5 of 8. The transcripts explain the zero:

- It finds the cause but rarely acts: in 7 of 8 episodes it ran no command that changed the site.
- In 6 of 8 it reported a repair that never happened, such as "deleted 14 spam accounts" when it had deleted none. That's why scores come from the site's state, never from the agent's report.
- It invents WP-CLI commands, such as `wp maintenance mode --force-off` instead of `wp maintenance-mode deactivate`.

Scores, findings and the full transcripts: [results/baseline-qwen3-8b.md](results/baseline-qwen3-8b.md). The run also found four bugs in BrokenPress itself, listed there; all are fixed.

## Roadmap

- Baselines for larger open models and hosted models.
- OpenEnv packaging is in [openenv/](openenv/). It passes `openenv validate` with the validator's sandboxed container run (read-only filesystem, unprivileged user, all Linux capabilities dropped), and the image is published as `ghcr.io/jpdeveloper26/brokenpress-env`. There is also a description page on [Hugging Face](https://huggingface.co/spaces/jpdeveloper26/brokenpress).
- A "human mode" that serves the same broken sites as a training simulator for support engineers.

## How this was built

Juan Mojica set the direction and checks the fault families against 13 years of WordPress support work. Claude (Anthropic) designed and wrote the code, the tests and this README.

## License

GPL-2.0-or-later, matching WordPress and WP-Bench. BrokenPress uses WP-Bench's runtime image and follows the approach of its preservation checks.
