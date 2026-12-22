"""Build one or both features in a disposable local Git repository."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
from subprocess import run
from tempfile import TemporaryDirectory
from time import monotonic

from agents import CHECKS, GRAMMAR, Local, Router
from compiler import compile_all
from inspection import inspect


def intake(message):
    words = re.sub(r"\s+", " ", message.lower().strip().rstrip(".!"))
    words = re.sub(r"^(?:please )?(?:add|build|implement) ", "", words)
    names = re.split(r" and |,\s*", words)
    if any(n not in ("search", "dark mode") for n in names) or len(set(names)) != len(names):
        raise ValueError("Expected search and/or dark mode. Ambiguous tickets need review.")
    return ["theme" if x == "dark mode" else x for x in names]


def git(path, *args, allow_conflict=False):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("GIT_", "HARNESSROUTER_"))}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_MERGE_AUTOEDIT="no")
    p = run(["git", "-c", "user.name=Factory", "-c", "user.email=factory@example.invalid",
             "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
            cwd=path, env=env, text=True, encoding="utf-8", capture_output=True, timeout=45)
    if p.returncode and not (allow_conflict and p.returncode == 1):
        raise RuntimeError(f"git {args[0]} failed: {p.stderr or p.stdout}")
    return p.stdout.strip()


def snapshot(folder, output):
    output.mkdir()
    for filename in ("index.html", "style.css", "features.js"):
        shutil.copyfile(folder / filename, output / filename)


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def guard(folder, base, expected, staged=False):
    scope = ["--cached"] if staged else ["HEAD"]
    modified = git(folder, "diff", "--name-only", base, *scope)
    # Include untracked and unstaged changes as well as the actual commit.
    dirty = git(folder, "status", "--porcelain", "--untracked-files=all")
    clean = (dirty == "M  features.js") if staged else (not dirty)
    if (modified != "features.js" or not clean or
            (folder / "features.js").read_bytes() != expected.encode()):
        raise RuntimeError("Scope or content changed. Human review required.")


def ticket(folder, base, name, agent, out):
    start = monotonic()
    builder, reviewer = ("B", "A") if name == "search" else ("A", "B")
    request = {"ticket": name, "required": CHECKS[name]}
    spec = agent.ask(reviewer, "plan", request)
    checks = spec.get("checks")
    if not isinstance(checks, list) or sorted(checks) != sorted(CHECKS[name]):
        raise ValueError("Spec is missing acceptance criteria")
    record = {**request, "planner": reviewer, "builder": builder, "reviewer": reviewer,
              "checks": checks, "base": base, "attempts": []}
    feedback = []
    for attempt in (1, 2):
        ctx = {**request, "grammar": GRAMMAR[name], "checks": checks,
               "round": attempt, "feedback": feedback}
        program = agent.ask(builder, "build", ctx)
        patch = compile_all({name: program}, [name])
        (folder / "features.js").write_text(patch, encoding="utf-8", newline="\n")
        git(folder, "add", "features.js")
        git(folder, "commit", "--allow-empty", "-m", f"Build {name} round {attempt}")
        revision = git(folder, "rev-parse", "HEAD")
        guard(folder, base, patch)
        diff = git(folder, "diff", base, revision)
        label = f"{name}-{attempt}"
        proof = inspect(folder, [name], out / label)
        review = agent.ask(reviewer, "review", {**request, "diff": diff, **proof})
        guard(folder, base, patch)
        if git(folder, "rev-parse", "HEAD") != revision:
            raise RuntimeError("Revision moved after inspection")
        approved = review.get("approve") is True and not proof["failures"]
        record["attempts"].append(dict(folder=label, revision=revision, approved=approved,
                                       program=program, **proof))
        record["seconds"] = round(monotonic() - start, 3)
        write_json(out / f"{name}.json", record)
        if approved:
            return revision, program, record
        feedback = [*proof["failures"], str(review.get("reason", "review denied"))[:320]]
    raise RuntimeError(f"{name} stopped after two review rounds")


def merge(main, name, revision, approved, agent, out):
    old = git(main, "rev-parse", "HEAD")
    expected = compile_all(approved, [k for k in CHECKS if k in approved])
    git(main, "merge", "--no-ff", "--no-commit", revision, allow_conflict=True)
    conflict = git(main, "diff", "--name-only", "--diff-filter=U")
    if conflict:
        if conflict != "features.js":
            raise RuntimeError("Unexpected conflict needs review")
        resolution = agent.ask("A", "resolve", {"implementations": approved,
                                                "conflict": (main / conflict).read_text("utf-8")})
        resolved = compile_all(approved, resolution.get("order"))
        (main / conflict).write_text(resolved, encoding="utf-8", newline="\n")
        git(main, "add", conflict)
    guard(main, old, expected, staged=True)
    proof = inspect(main, list(approved), out / f"queue-{name}")
    if proof["failures"]:
        raise RuntimeError(f"Combined checks failed: {proof['failures']}")
    guard(main, old, expected, staged=True)
    git(main, "commit", "-m", f"Integrate {name}")
    guard(main, old, expected)
    parents = git(main, "show", "-s", "--format=%P", "HEAD").split()
    if parents != [old, revision]:
        raise RuntimeError("Unexpected merge parents")
    return dict(ticket=name, parents=parents, revision=git(main, "rev-parse", "HEAD"),
                resolved=conflict or None, **proof)


def build(message, out, agent):
    names = intake(message)
    out.mkdir(parents=True)
    start = monotonic()
    with TemporaryDirectory(prefix="paper-line-") as tmp:
        root = Path(tmp)
        main = root / "main"
        main.mkdir()
        paper = Path(__file__).with_name("paper")
        for filename in ("index.html", "style.css", "features.js"):
            shutil.copyfile(paper / filename, main / filename)
        git(main, "init", "-b", "main")
        git(main, "add", ".")
        git(main, "commit", "-m", "Seed the paper catalog")
        base = git(main, "rev-parse", "HEAD")
        snapshot(main, out / "before")
        baseline = inspect(main, [], out / "baseline")
        if baseline["failures"]:
            raise RuntimeError(str(baseline))
        for name in names:
            git(main, "worktree", "add", "-b", name, str(root / name), base)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {n: pool.submit(ticket, root / n, base, n, agent, out) for n in names}
            candidates = {n: f.result() for n, f in jobs.items()}
        approved, queue = {}, []
        for name, (revision, program, record) in candidates.items():
            approved[name] = program
            queue.append(merge(main, name, revision, approved, agent, out))
        snapshot(main, out / "after")
        (out / "changes.diff").write_text(git(main, "diff", base, "HEAD") + "\n", encoding="utf-8")
        result = {"mode": "HarnessRouter" if agent.live else "offline", "base": base,
                  "tickets": [c[2] for c in candidates.values()], "queue": queue,
                  "seconds": round(monotonic() - start, 3)}
        write_json(out / "run.json", result)
        return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("message", nargs="?", default="Add search and dark mode")
    cli.add_argument("--out", type=Path, default=Path("artifacts"))
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--live", action="store_true")
    group.add_argument("--rework", action="store_true", help="Start with a title-only search")
    args = cli.parse_args()
    result = build(args.message, args.out, Router() if args.live else Local(args.rework))
    print(json.dumps(result, indent=2))
    print((args.out / "after" / "index.html").resolve().as_uri())
