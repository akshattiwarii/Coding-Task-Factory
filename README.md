# `taskgen` — Execution-Verified Coding Task Factory (Track 1: Harbor + `pallets/click`)

`taskgen` is an automated Python task factory pipeline built for **Innodata AI Hackathon — Track 1 (Coding Task Factory)**. Operating on a clean release tag of **`pallets/click`** (**release tag `8.5.1`**, committed `2026-11-05`, full 40-char commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), it continuously synthesizes **substantively distinct, user-facing feature and behavior-change tasks**, exports each accepted task as a **Harbor `0.25.0`** benchmark package (`instruction.md`, `solution/`, `tests/` + `fail_to_pass.json` + `pass_to_pass.json`, `environment/Dockerfile`, `task.toml`), and verifies every task inside isolated Linux Docker containers.

> **Core Principle:** No LLM output is trusted by inspection alone. Every accepted task must clear base/upstream/private-internal novelty checks and module-family diversity limits, fail all `fail_to_pass` tests on unmodified Click `8.5.1`, pass `3x` deterministically after `solution/fix.patch` with zero regressions on Click's baseline test suite, clear **Harbor `0.25.0`** container grading (**`nop == 0.0`**, **`oracle == 1.0`**, **`Exceptions == 0`**), and satisfy supporting **`mutmut >= 60%`** mutation checks inside `--network=none` Docker containers.

---

## Innodata AI Hackathon Track 1 Alignment

| Track 1 Requirement | How `taskgen` Satisfies It | Evidence in Repository |
| --- | --- | --- |
| **Automated Task Factory** | End-to-end AST + LLM + Docker verification loop (`analyzer -> variation -> proposer -> novelty guard -> solver + testgen -> validator -> exporter -> harbor`) | [`src/taskgen/cli.py`](src/taskgen/cli.py), [`src/taskgen/validator/gate.py`](src/taskgen/validator/gate.py) |
| **Permitted Starter Repo & Release Tag** | Targets **`pallets/click`** release tag **`8.5.1`** (`2026-11-05`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, `Release version 8.5.1`; `origin/main` is `28` commits ahead at `08b803cf`); all baseline tests passing | [`src/taskgen/exporter/harbor.py`](src/taskgen/exporter/harbor.py), [`task.toml`](docs/track1_click_run/harbor_tasks/task_001_add_context_depth_property/task.toml) |
| **Feature Scope & Novelty Gate** | Excludes bug-fix tasks (`--exclude-bug-fixes`), checks base AST + `git log/diff HEAD..origin/main` to reject already-existing/upstream features (`FEATURE_ALREADY_EXISTS`), and rejects private-internal attributes / memoization refactors (`NON_FEATURE_TASK`) | [`src/taskgen/variation/novelty.py`](src/taskgen/variation/novelty.py) |
| **5 Substantively Distinct Tasks** | `VariationEngine` cycles round-robin across Click subsystems, caps non-core modules (such as `exceptions.py`) at `1` task, and deduplicates by TF-IDF/embedding + AST diff similarity | [`src/taskgen/variation/engine.py`](src/taskgen/variation/engine.py), [`diversity_matrix.json`](docs/track1_click_run/diversity_matrix.json) |
| **Harbor `0.25.0` Package & Spec Scorer** | Exports LF-normalized `solve.sh`/`test.sh`, `fail_to_pass.json`/`pass_to_pass.json`, normalized HTTPS `git clone` Dockerfiles, and Harbor-spec `grade.py` (`0.0` if any `pass_to_pass` fails, `1.0` if all `fail_to_pass` pass, fractional `passed/total` otherwise) | [`docs/track1_click_run/harbor_tasks/`](docs/track1_click_run/harbor_tasks) |
| **Primary Proof + Supporting Evidence** | **Primary proof:** real `harbor run -a nop` (`0.0`) & `harbor run -a oracle` (`1.0`) container logs (`Exceptions == 0`) over `566+` Click tests + `fail_to_pass` tests. **Supporting gate:** Docker `mutmut` checks (`>= 60%`) | [`docs/track1_click_run/logs/`](docs/track1_click_run/logs), [`src/taskgen/sandbox/harbor_runner.py`](src/taskgen/sandbox/harbor_runner.py) |

---

## Architecture

```mermaid
flowchart LR
    Repo["pallets/click @ 8.5.1 (cf19179)"] --> A["1. analyzer<br/>AST Parser -> repo_map.json"]
    A --> P["2. proposer<br/>Feature TaskSpec (No Bug Fixes)"]
    V["6. variation<br/>Module Round-Robin + Diversity Caps"] --> P
    P --> N["Novelty Guard<br/>Base AST + Upstream Diff + Public API"]
    N -->|Exists / Private / Cache-Only| R["rejections.jsonl"]
    N -->|Novel| S["3. solver<br/>Reference Diff (fix.patch)"]
    N -->|Novel| T["4. testgen (Blind to Solution)<br/>Spec-Only Pytest (@pytest.mark.req)"]
    S --> G["5. validator (Docker --network=none)"]
    T --> G
    G -->|Fail Base + 3x Pass + Regression Pass + Supporting Mutmut >= 60%| V2["6. variation<br/>Module & AST/Text Dedupe"]
    G -->|Failure + Retry <= 2| S
    G -->|Exhausted / Rejected| R
    V2 -->|Unique| E["7. exporter<br/>Harbor 0.25.0 (F2P / P2P Split) + Bundles"]
    E --> HV["8. harbor_runner<br/>harbor run nop=0.0 & oracle=1.0 -> logs/"]
    HV -->|Verified| Rep["9. report<br/>report.html + report.json"]
    R --> Rep
```

---

## Track 1 Results on `pallets/click` `8.5.1` (`gemini-3.1-flash-lite` + Docker + Harbor `0.25.0`)

Verified factory run (`--repo ./repos/click --track 1 --n 25 --target-accepted 5 --seed 42 --phase 4 --sandbox-mode docker --model gemini-3.1-flash-lite --no-calibrate`) starting from **`pallets/click` release tag `8.5.1`** (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, `64` Python files, `27,846` LOC, `566` Click regression nodes in `pass_to_pass.json` plus any base-compatible feature tests automatically partitioned out of `test_feature_*.py`):

| Accepted Task ID | Type (`Difficulty`) | Click Subsystem (`Module`) | Feature Behavior Added | F2P / Extra P2P | Repeat Runs | Harbor `nop` | Harbor `oracle` | Supporting `mutmut` | Artifacts & Logs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `task_001_add_context_depth_property` | `add_feature` (`easy`) | `Context` (`core.py`) | Public read-only `Context.depth` property (`0` at root, `parent.depth + 1` in nested contexts) | `3` / `0` | `3x PASS` | **0.0** (0/3) | **1.0** (3/3) | 80.0% (4/5) | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_001_add_context_depth_property/instruction.md), [`logs`](docs/track1_click_run/logs/task_001_add_context_depth_property_oracle.log) |
| `task_002_choice_disallow_empty` | `add_validation` (`medium`) | `Choice` (`types.py`) | Public `allow_empty: bool = True` option on `Choice` rejecting empty sequence declarations when `False` | `5` / `0` | `3x PASS` | **0.0** (0/5) | **1.0** (5/5) | 71.4% (5/7) | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_002_choice_disallow_empty/instruction.md), [`logs`](docs/track1_click_run/logs/task_002_choice_disallow_empty_oracle.log) |
| `task_005_add_hint_to_clickexception` | `add_feature` (`medium`) | `ClickException` (`exceptions.py`) | Public `hint: str \| None = None` constructor argument formatted as `'Hint: <hint>'` in `show()` | `4` / `3` | `3x PASS` | **0.0** (0/4) | **1.0** (4/4) | 66.7% (2/3) | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_005_add_hint_to_clickexception/instruction.md), [`logs`](docs/track1_click_run/logs/task_005_add_hint_to_clickexception_oracle.log) |
| `task_009_bash_strict_validation` | `add_validation` (`hard`) | `BashComplete` (`shell_completion.py`) | Public `strict: bool = False` option converting Bash version warnings (`< 4.4` / missing `bash`) into `ClickException` | `5` / `0` | `3x PASS` | **0.0** (0/5) | **1.0** (5/5) | 66.7% (6/9) | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_009_bash_strict_validation/instruction.md), [`logs`](docs/track1_click_run/logs/task_009_bash_strict_validation_oracle.log) |
| `task_024_argument_transform_hook` | `add_feature` (`hard`) | `Argument` (`core.py`) | Public `transform: Callable[[Context, Any], Any] \| None = None` hook invoked post-conversion in `Argument.process_value` | `5` / `1` | `3x PASS` | **0.0** (0/5) | **1.0** (5/5) | 100.0% (6/6) | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_024_argument_transform_hook/instruction.md), [`logs`](docs/track1_click_run/logs/task_024_argument_transform_hook_oracle.log) |

- **Primary Correctness Proof (Harbor `0.25.0` + Deterministic Repeat Suite):** Every single Harbor trial across all 5 accepted tasks executed with **`Exceptions: 0`**, **`Regression_Passed: 1`** (`566+` baseline Click tests untouched), **`nop == 0.0`**, and **`oracle == 1.0`**.
- **Supporting Evidence Only (`mutmut`):** Mutation scores (`66.7%–100.0%`) are strictly **supporting gate evidence** rather than standalone proof, because targeted Click feature diffs generate small mutant samples (`3` to `9` mutants per task; `mutmut` outcomes can also shift slightly across container runs).
- **Acceptance Rate & Diversity (`5 / 24` = `20.8%` Overall Candidate Yield):** Across `24` candidate slots evaluated in [`report.json`](docs/track1_click_run/report.json), **`5`** were accepted (`20.8%`), **`8`** failed strict quality/novelty/patch gates (detailed below in [`rejections.jsonl`](docs/track1_click_run/rejections.jsonl)), and **`11`** were skipped by module-saturation limits so non-core modules were not repeated. Earlier developmental runs showed higher percentages only because they used smaller or uncapped candidate pools before enforcing strict blind-test alignment, non-caching novelty rules, and module diversity. The final 5 tasks span **4 distinct Click modules** (`core.py`, `types.py`, `exceptions.py`, `shell_completion.py`), **5 distinct classes**, **2 Track 1 feature categories** (`add_feature`: `3`, `add_validation`: `2`), and **all 3 difficulties**.
- **Committed Artifacts ([`docs/track1_click_run/`](docs/track1_click_run/)):** Complete Harbor task packages ([`harbor_tasks/`](docs/track1_click_run/harbor_tasks/)), standard task bundles ([`bundles/`](docs/track1_click_run/bundles/)), full Harbor `nop`/`oracle` execution & verifier logs ([`logs/`](docs/track1_click_run/logs/)), [`report.html`](docs/track1_click_run/report.html), [`report.json`](docs/track1_click_run/report.json), [`diversity_matrix.json`](docs/track1_click_run/diversity_matrix.json), and [`rejections.jsonl`](docs/track1_click_run/rejections.jsonl).

### Pipeline Rejections Logged (`8` Gate Rejections + `11` Module-Cap Skips in `24` Slots)

| Gate Code | Count | Concrete Cause Logged in [`rejections.jsonl`](docs/track1_click_run/rejections.jsonl) |
| --- | --- | --- |
| `TESTS_FAILED_WITH_SOLUTION` | 4 | Blind `testgen` behavioral mismatches on `ShellComplete` (`post_processor`), `Command` (`max_args`), `Result` (`get_lines`), and `Group` (`pre_invoke` chain order) |
| `INVALID_PATCH` | 2 | LLM `SEARCH` block mismatches on `Parameter` (`required_if`) and `Option` (`min_length`/`max_length`) in `core.py` |
| `EXISTING_TESTS_BROKEN` | 1 | `HelpFormatter(min_width=50)` validation broke `3` existing Click tests in `tests/test_formatting.py` |
| `FEATURE_ALREADY_EXISTS` | 1 | Novelty guard caught `clirunner.invoke` symbol overlap in base repo (`task_004_clirunner_max_output`) |
| `NON_FEATURE_TASK` / `DUPLICATE_TASK` | Automated | Verified via unit tests + Click AST probes: rejects private-internal caching (`_cached_help_record`, `_version_checked`), upstream `origin/main` additions (`context_settings`), and same-module `exceptions.py` duplicates (`BadOptionUsage` after `ClickException`) |

---

## Harbor `0.25.0` Package Layout & Scoring Spec

Every accepted task under [`docs/track1_click_run/harbor_tasks/`](docs/track1_click_run/harbor_tasks/) conforms to Harbor `0.25.0`:

```text
task_009_bash_strict_validation/
├── instruction.md              # Agent-only specification (base commit 8.5.1, R1..R2, scope, constraints)
├── task.toml                   # Harbor schema_version = "1.4", 40-char base_commit, nop/oracle + metadata
├── environment/
│   └── Dockerfile              # SHA-256 pinned Python 3.12 + git clone pallets/click @ cf19179 + pytest + -e .
├── solution/
│   ├── fix.patch               # Verified minimal reference patch
│   └── solve.sh                # LF-normalized script executing `git apply /solution/fix.patch`
└── tests/
    ├── test_feature_*.py       # Blind spec-only pytest suite with @pytest.mark.req(...)
    ├── fail_to_pass.json       # Feature test nodes guaranteed to FAIL on Click 8.5.1 base commit
    ├── pass_to_pass.json       # 566 Click regression nodes + any base-compatible feature tests
    ├── grade.py                # Harbor spec scorer: 0.0 if any P2P fails; 1.0 if all F2P pass; else passed/total
    └── test.sh                 # LF-normalized Harbor verifier entrypoint
```

- **Harbor `grade.py` Reward Spec:**
  1. Run Click's regression suite (`/app/tests`) and every `tests/test_feature_*.py::...` node placed in `pass_to_pass.json`. If **any** `pass_to_pass` test fails, write `reward = 0.0`.
  2. Otherwise compute `passed / total` across `fail_to_pass.json`: **`1.0`** if `passed >= total`, else `round(passed / total, 4)` (`0.0` on `nop`, fractional on partial implementations).
  3. Write strictly numeric (`int`/`float`) fields to `/logs/verifier/reward.json` (plus `reward.txt` and full diagnostics in `details.json`), guaranteeing clean Harbor `0.25.0` parsing (`Exceptions: 0`).

---

## Clean Linux / Docker Quickstart (Clone, Install, Run & Cache Replay)

Tested from a clean clone directory on Python `3.11+` / Linux Docker (`python:3.12-slim`) with Docker Engine running (`docker ps` accessible to the active user):

```bash
# 1. Clone this repository into a clean working folder
git clone <THIS_REPO_URL> taskgen-clean
cd taskgen-clean

# 2. Clone pallets/click and check out Click release tag 8.5.1 (cf19179e)
git clone https://github.com/pallets/click.git repos/click
git -C repos/click checkout cf19179e8e2fd54c601378cec9e0d21bb12b6fb1

# 3. Create a clean Python 3.11+ virtual environment and install taskgen + Harbor 0.25.x
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]" "harbor==0.25.*"

# 4. Run lint and the full unit test suite (offline & Harbor spec tests)
ruff check src tests examples scripts
pytest tests -v

# 5. Zero-quota replay from committed .taskgen_cache/ (no GEMINI_API_KEY required)
#    Replays LLM responses deterministically from .taskgen_cache/ and runs
#    live Docker pytest, Docker mutmut, and Harbor nop/oracle containers.
python -m taskgen.cli \
  --repo ./repos/click \
  --track 1 \
  --n 25 \
  --target-accepted 5 \
  --seed 42 \
  --phase 4 \
  --sandbox-mode docker \
  --model gemini-3.1-flash-lite \
  --no-calibrate \
  --output ./output/track1_replay

# 6. Fresh live run against Gemini Developer API (bypasses committed cache)
cp .env.example .env
# Edit .env to set GEMINI_API_KEY=<your-key> (keep LLM_MODEL=gemini-3.1-flash-lite)
python -m taskgen.cli \
  --repo ./repos/click \
  --track 1 \
  --n 25 \
  --target-accepted 5 \
  --seed 42 \
  --phase 4 \
  --sandbox-mode docker \
  --model gemini-3.1-flash-lite \
  --no-calibrate \
  --cache-dir ./output/live_cache \
  --output ./output/track1_live

# 7. Lint and grade any committed Track 1 Harbor package directly
for task_dir in docs/track1_click_run/harbor_tasks/*; do
  harbor lint --ignore shared-verifier "$task_dir"
  harbor run -p "$task_dir" -a nop -k 1 -o ./output/judge_harbor --no-delete -y
  harbor run -p "$task_dir" -a oracle -k 1 -o ./output/judge_harbor --no-delete -y
done
```

> **Windows Note:** Invoke `python -m ...` directly in PowerShell with Docker Desktop Linux containers running and `harbor.exe` / Docker available on `PATH`.

---

## Repository Layout, Test Fixtures & Limitations

- **Sole Track 1 Benchmark Target (`pallets/click`):** All Track 1 deliverables, generated Harbor packages, and logs in [`docs/track1_click_run/`](docs/track1_click_run/) target **`pallets/click`** (`8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`).
- **Internal Unit-Test Fixtures Only (`examples/`):** The small sample directories under [`examples/`](examples/) exist **strictly as fast offline unit-test fixtures** exercised by `pytest tests/` (e.g., [`tests/test_analyzer.py`](tests/test_analyzer.py), [`tests/test_validator_phase1.py`](tests/test_validator_phase1.py)) and are not Track 1 evaluation targets.
- **Primary Model Declared & Acceptance Rate Tradeoff:** Uses `gemini-3.1-flash-lite` via the Google Gemini Developer API (replayed deterministically from the [`373` sanitized cache entries in `.taskgen_cache/`](.taskgen_cache/) with zero API keys). Keeping `testgen` blind to `solution/fix.patch` prevents benchmark leakage, which contributed to speculative assertion mismatches (`TESTS_FAILED_WITH_SOLUTION`: `4` of `24` candidate slots, contributing to the final `5/24` / `20.8%` acceptance rate) alongside strict schema/novelty/regression gates and `11` module-cap skips.
- **`mutmut` Runtime Constraints (Supporting Evidence):** `mutmut 2.5.1` executes inside `--network=none` Linux Docker containers (`PYTHONUTF8=1`) with a `tomllib` compatibility shim and fails closed (`MUTATION_RUN_FAILED`) if mutation execution errors in Docker mode; because compact Click diffs have only `3–9` mutants, `mutmut` serves strictly as supporting evidence behind Harbor `nop`/`oracle`.
