# Parallel harness factory

Give two coding harnesses one request, `Add search and dark mode`. Watch them change the same JavaScript file in separate Git worktrees, review each other's work and reconcile a real merge conflict. Open the resulting paper library, type `dao`, and switch themes without losing the three results.

The exercise shows why a clean branch and a confident reviewer are insufficient. Both branches can work alone while their combination loses a control or breaks keyboard navigation. The queue tests the combined page in Chromium before each merge commit.

## Run locally

Use Python 3.11–3.13, Git 2.31+ on PATH and a virtual environment. Install Playwright and its Chromium binary once.

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python -B factory.py "Add search and dark mode" --rework --out artifacts
python -B -m unittest -v
```

Open the printed file URL or `artifacts/after/index.html`. To serve the whole run locally, use `python -m http.server 8080 --bind 127.0.0.1 --directory artifacts` and visit [the merged library](http://127.0.0.1:8080/after/). Use a **fresh output path** for each run.

- `--rework` deliberately ships a title-only search to inspection. The missing byline match triggers a second build. Omit the flag to start with both fields.
- Try `python -B factory.py "Dark mode and search" --out artifacts-reverse` to reverse the merge order. Each feature can also run alone. Intake accepts search, dark mode or both, optionally prefixed with add, build or implement. Unknown requests stop before any work starts.
- Compare `before/` and `after/`. Inspect `changes.diff`, each ticket's JSON, screenshots under the named attempt folders and `queue-*/`, and `run.json` for the two-parent merge history, timings and decisions. The Git repository is temporary. Only the exported evidence and pages survive. No existing repository is modified or pushed.

## How it works

```mermaid
flowchart TD
    I[Single request] --> S[Validate tickets and plan criteria]
    S --> B[Search in worktree B]
    S --> A[Theme in worktree A]
    B --> R[Chromium checks and reviewer A]
    A --> T[Chromium checks and reviewer B]
    R -->|Rework once| B
    T -->|Rework once| A
    R -->|Approved revision| Q[Serial merge queue]
    T -->|Approved revision| Q
    Q --> C[Reconcile features.js on conflict]
    C --> G[Scope check and combined browser tests]
    G -->|Pass| M[Local merge and evidence]
    G -->|Fail| X[Stop for review]
```

1. Intake creates one ticket per requested feature. A coordinator seeds a six-paper library and tests the baseline.
2. Each planner orders the required checks. Omitting a criterion aborts the run. A different harness builds from the plan in a fresh session.
3. The builder returns a **bounded program**. Search selects fields, case handling and input event. Theme selects initial mode and persistence. A local compiler translates these choices into JavaScript. This keeps paths, shell commands and executable text outside the model's control.
4. Each worktree commits its own patch. An independent inspector checks the actual page at 1280 and 390 pixels. The opposite harness reviews the diff and check results. A passing vote cannot override failed checks. A rejection allows one new attempt with feedback.
5. The queue merges the exact reviewed revisions one at a time. Both replaced the same stub, so the second merge encounters a conflict. The resolver receives the conflict and approved programs. It must retain both programs in keyboard order. The compiler rebuilds the script and the gate checks its exact bytes, Git scope, both parents and combined behavior.
6. A bad resolution, unexpected file, failed integration check or exhausted retry stops the run. The final app is exported only after every merge succeeds. The outputs provide evidence for refining the next run's criteria.

## Connect Claude Code and Codex

Offline mode uses deterministic workers with real worktrees, browser tests and merges. Live mode uses the [HarnessRouter](https://github.com/HarnessRouter/harnessrouter) [Unified Harness Protocol task endpoint](https://github.com/HarnessRouter/harnessrouter/blob/main/protocol/versions/2026-10-19/tasks.md). Each stage sends a fresh non-streaming request to `POST /v1/responses` with its own idempotency key. No browser files or local credentials are sent in the task text. The router receives the ticket data, implementation choices, generated diff, check results or conflict appropriate to the stage.

Configure two distinct harness setups on a trusted instance with provider access. Choose Claude Code for A and Codex for B, or substitute two other setups. Use tool-free setups for this exercise. Remote sessions can incur provider charges. The instance controls its own tools and retention. Use HTTPS except on loopback.

Set these process environment variables using values from your instance. Supply `HARNESSROUTER_API_KEY` through your shell's secret manager. There is no automatic .env loading.

```powershell
$env:HARNESSROUTER_BASE_URL = 'http://127.0.0.1:3000'
$env:A_HARNESS_ID = '<Claude Code setup ID>'
$env:A_MODEL = '<model for A>'
$env:B_HARNESS_ID = '<Codex setup ID>'
$env:B_MODEL = '<model for B>'
python -B factory.py --live --out artifacts-live
```

A plans and reviews search, B builds it. The roles reverse for dark mode. A handles the final conflict. Each response must complete with a JSON object. Invalid responses or unavailable providers stop execution. The test suite exercises the full HTTP exchange with a local fixture, so it requires no model account.

## Code map

| File | Responsibility |
| --- | --- |
| `factory.py` | Parses intake, creates worktrees, runs both ticket pipelines, enforces scope and serializes merges. |
| `agents.py` | Defines acceptance criteria, builder grammar and stage prompts, plus the local and UHP worker implementations. |
| `compiler.py` | Validates worker choices and emits the search and theme JavaScript in a deterministic order. |
| `inspection.py` | Drives Chromium, verifies behavior and keyboard focus, checks for browser errors and captures evidence. |
| `paper/index.html` | Contains the six records, offline cover art, results rendering and view switcher. |
| `paper/style.css` | Defines responsive grids, list views, focus treatment and both palettes. |
| `paper/features.js` | Starts as the shared empty implementation. Each isolated builder replaces it. |
| `test_factory.py` | Tests rejection paths, Git integrity, failed review, HTTP routing and both merge orders. |
| `requirements.txt` | Pins the Playwright client used for browser inspection. |
| `.gitignore` | Excludes caches, secrets, environments and default run artifacts. |

The [AI Software Factory](https://github.com/patchy631/ai-software-factory) illustrates the broader plugin pattern. This self-contained exercise targets two features in a disposable catalog. It has no issue listener, production deployment or general-purpose patch execution.
