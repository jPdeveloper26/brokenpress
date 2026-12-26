"""Command line: list families, show a ticket, check soundness, run a model."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .agent import ModelConfig, run_episode
from .check import check_all
from .env import BrokenPressEnv
from .families import FAMILIES, generate
from .site import DockerSite, LocalSite, Site


def _site(args: argparse.Namespace) -> Site:
    if args.backend == "docker":
        return DockerSite(image=args.image)
    return LocalSite(root=args.root, snapshot=args.snapshot)


def _seeds(spec: str) -> range:
    if "-" in spec:
        lo, hi = spec.split("-", 1)
        return range(int(lo), int(hi) + 1)
    return range(int(spec), int(spec) + 1)


def cmd_list(_: argparse.Namespace) -> int:
    for name, gen in FAMILIES.items():
        sc = gen(0)
        print(f"{name:20} cause={sc.cause:20} wrong fixes={len(sc.wrong)}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    sc = generate(args.family, args.seed)
    print(f"# {sc.family} seed {sc.seed}  (cause: {sc.cause})\n\n{sc.ticket}\n")
    if args.answers:
        print("Reference fix:")
        for a in sc.reference:
            print(f"  {a.tool}: {a.args}")
        print("Wrong fixes:", ", ".join(sc.wrong))
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    site = LocalSite(root=args.root, snapshot=args.snapshot)
    site.make_snapshot()
    print(f"Snapshot saved to {args.snapshot}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    site = _site(args)
    try:
        results = check_all(BrokenPressEnv(site), _seeds(args.seeds), args.family or None)
    finally:
        site.close()
    bad = [r for r in results if not r.ok]
    for r in results:
        if args.verbose or not r.ok:
            verdict = "ok  " if r.ok else "FAIL"
            want = "should resolve" if r.expected_resolved else "should fail"
            print(f"{verdict} {r.family:18} seed {r.seed:<3} {r.fix} ({want})"
                  + ("" if r.ok else f"\n       failed checks: {r.failed_checks}"))
    families = sorted({r.family for r in results})
    print(f"\n{len(results) - len(bad)}/{len(results)} expectations met across {len(families)} families "
          f"and seeds {args.seeds}.")
    return 1 if bad else 0


def _summarize(out_dir: Path, model: str) -> list[dict]:
    rows = []
    for path in sorted(out_dir.glob("*.json")):
        if path.name == "summary.json":
            continue
        data = json.loads(path.read_text())
        if data.get("model") != model:
            continue
        s = data["score"]
        rows.append({"family": data["family"], "seed": data["seed"], "resolved": s["resolved"], "fixed": s["fixed"],
                     "no_collateral": s["no_collateral"], "right_cause": s["right_cause"], "steps": s["steps"],
                     "stopped": data["stopped"], "seconds": data.get("seconds")})
    (out_dir / "summary.json").write_text(json.dumps({"model": model, "episodes": rows}, indent=2))
    return rows


def cmd_run(args: argparse.Namespace) -> int:
    site = _site(args)
    cfg = ModelConfig.from_env(args.model, args.base_url)
    cfg.no_think = args.no_think
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    env = BrokenPressEnv(site, max_steps=args.max_steps)
    try:
        for family in args.family or list(FAMILIES):
            for seed in _seeds(args.seeds):
                path = out_dir / f"{cfg.model.replace('/', '_').replace(':', '-')}_{family}_{seed}.json"
                if path.exists() and not args.rerun:
                    print(f"skip {family} seed {seed} (already in {path.name})")
                    continue
                print(f"start {family} seed {seed} ({time.strftime('%H:%M')})", flush=True)
                started = time.monotonic()
                try:
                    result = run_episode(env, cfg, family, seed)
                except RuntimeError as error:
                    # A broken container or model server: skip this episode (nothing is saved, so
                    # running the same command again retries it) and carry on with the rest.
                    print(f"error {family} seed {seed}: {error}; skipped, run again to retry", flush=True)
                    continue
                data = result.as_dict()
                broken = [c for c in data["score"]["checks"] if c["name"] == "verifier ran" and not c["passed"]]
                lost = any("No such container" in str(t.get("observation", "")) for t in data["transcript"])
                if broken or lost:
                    # The site itself failed (for example Docker restarted mid-episode), so this run
                    # says nothing about the model. Don't save it; the next run retries it.
                    print(f"error {family} seed {seed}: the site failed during the episode; not saved, "
                          "run again to retry", flush=True)
                    continue
                data["seconds"] = round(time.monotonic() - started)
                path.write_text(json.dumps(data, indent=2))
                s = result.score
                print(f"done  {family} seed {seed}: resolved={s.resolved} fixed={s.fixed} "
                      f"no_collateral={s.no_collateral} right_cause={s.right_cause} steps={s.steps} "
                      f"stopped={result.stopped!r} {data['seconds']}s", flush=True)
                _summarize(out_dir, cfg.model)
    finally:
        site.close()
    rows = _summarize(out_dir, cfg.model)
    resolved = sum(r["resolved"] for r in rows)
    print(f"\n{cfg.model}: resolved {resolved}/{len(rows)}, fixed {sum(r['fixed'] for r in rows)}, "
          f"no collateral {sum(r['no_collateral'] for r in rows)}, right cause {sum(r['right_cause'] for r in rows)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="brokenpress", description=__doc__)
    parser.add_argument("--backend", choices=["local", "docker"], default="docker")
    parser.add_argument("--image", default="wp-bench-grader:dev", help="Docker image (docker backend)")
    parser.add_argument("--root", default="/var/www/html", help="WordPress path (local backend)")
    parser.add_argument("--snapshot", default="/tmp/brokenpress-clean", help="Clean snapshot (local backend)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List fault families").set_defaults(fn=cmd_list)
    p = sub.add_parser("show", help="Print the ticket for a family and seed")
    p.add_argument("family", choices=list(FAMILIES))
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--answers", action="store_true", help="Also print the reference and wrong fixes")
    p.set_defaults(fn=cmd_show)
    p = sub.add_parser("snapshot", help="Record a clean local site for resets (local backend)")
    p.set_defaults(fn=cmd_snapshot)
    p = sub.add_parser("check", help="Prove each family: reference fixes resolve, wrong fixes fail")
    p.add_argument("--family", action="append", choices=list(FAMILIES))
    p.add_argument("--seeds", default="0-4")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("run", help="Run a model on episodes and save transcripts")
    p.add_argument("--family", action="append", choices=list(FAMILIES))
    p.add_argument("--seeds", default="0")
    p.add_argument("--model")
    p.add_argument("--base-url")
    p.add_argument("--max-steps", type=int, default=30)
    p.add_argument("--no-think", action="store_true", help="Ask Qwen3-style models to skip long reasoning")
    p.add_argument("--out", default="runs")
    p.add_argument("--rerun", action="store_true", help="Run episodes again even if their transcript exists")
    p.set_defaults(fn=cmd_run)

    args = parser.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    sys.exit(main())
