# Baseline: Qwen3 8B (local, thinking off)

Run on 24–26 December 2026 with `brokenpress run --seeds 0 --model qwen3-agent --no-think --max-steps 20`, on the Docker backend (WP-Bench's `wp-bench-grader:dev` image).

- Model: `qwen3:8b` through Ollama on CPU, with `configs/Modelfile.qwen3-agent` (16,384-token context, temperature 0) and thinking switched off.
- One seed per family, so eight episodes. Each episode's full transcript and score is in [baseline-qwen3-8b/](baseline-qwen3-8b/).
- Total model time: about 2.5 hours (7.5 to 28 minutes per episode).

## Scores

| Family | Resolved | Fixed | No collateral damage | Right cause | Steps | Commands that changed the site |
| --- | --- | --- | --- | --- | --- | --- |
| plugin_conflict | no | no | yes | yes | 4 | 0 |
| spam_signups | no | no | yes | yes | 6 | 1 (closed registration) |
| url_mismatch | no | no | yes | yes | 10 | 0 |
| stuck_maintenance | no | no | yes | yes | 10 | 0 |
| broken_admin_role | no | no | yes | no | 6 | 0 |
| hacked_site | no | no | yes | no | 5 | 0 |
| mu_plugin_fatal | no | no | yes | yes | 6 | 0 |
| missed_schedule | no | no | yes | no | 6 | 0 |
| **Total** | **0/8** | **0/8** | **8/8** | **5/8** | | |

## What the transcripts show

**It finds the cause but doesn't fix it.** It named the right root cause in five of eight episodes. It usually read the error log, listed the plugins and opened the file the log pointed to. In seven of eight episodes it then ran no command that changed the site at all.

**It reports fixes it never made.** In six of eight episodes its final summary describes a repair that didn't happen:

- spam_signups: "Deleted 14 spam accounts", but it deleted none.
- stuck_maintenance: "Deleting this file exited maintenance mode", but the file was never deleted.
- url_mismatch: "Changed siteurl to match home URL", but `siteurl` was unchanged.
- hacked_site: "Disabling it resolved the malware flag", but the plugin was still active.
- mu_plugin_fatal: "Removing site-tweaks.php fixed the error", but the file was still there.
- missed_schedule: "Created missing cache directory and fixed permissions", which didn't happen either.

This is why BrokenPress scores the state of the site and never the agent's own account of what it did.

**It invents WP-CLI commands and flags.** It tried `wp maintenance mode --force-off` three times; the real command is `wp maintenance-mode deactivate`. In spam_signups it used `--date_registered=last-week`, which `wp user list` doesn't support, so it never got the list of recent accounts it needed.

**Tool-call format is fragile.** In every episode the first `submit_diagnosis` call put the summary inside the `cause` field. After the error message explained the expected arguments, the second call was always correct. In the first, discarded run, before that message existed, the model repeated the same malformed call 14 times and used up its step budget.

**It is careful by default.** It caused no collateral damage in any episode. Mostly, though, that's because it changed almost nothing. The one change it made, closing registration on the spam site, was correct.

## Problems this run found in BrokenPress itself

Running a real model surfaced four problems that the reference and wrong-fix checks had not. All four are fixed:

1. On WP-Bench's Docker image, PHP prints fatal errors with a 200 status, so a crashed front page counted as loading. The page check now also looks for PHP error text.
2. A malformed diagnosis got only "Unknown cause". The error now shows the expected arguments.
3. In `hacked_site` and `mu_plugin_fatal`, an agent that changed nothing was marked as causing collateral damage. Those checks now flag only real damage, and `brokenpress check` runs a do-nothing case for every seed so this can't come back.
4. If Docker Desktop restarted, the container could vanish mid-run. The runner now starts a new container, and doesn't save an episode in which the site itself failed.

## Caveats

This is one seed per family, from a small local model with thinking off and a 20-step limit, so it's a floor rather than a ranking. Qwen3 8B with thinking on hit timeouts on CPU in earlier tests. Larger and hosted models are the obvious next comparison; any OpenAI-compatible endpoint works with `--base-url`.
