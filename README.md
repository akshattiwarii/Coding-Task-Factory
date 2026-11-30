# `taskgen` — Execution-Verified Coding Task Factory (Track 1: Harbor + `pallets/click`)

`taskgen` is an automated Python task factory pipeline built for **Innodata AI Hackathon — Track 1 (Coding Task Factory)**. Starting from a clean release commit on **`pallets/click`** (`8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), it continuously synthesizes **substantively distinct, contamination-resistant feature-development tasks** — each exported as a complete **Harbor `0.25.0`** benchmark package (`instruction.md`, `solution/`, `tests/` + `fail_to_pass.json` + `pass_to_pass.json`, `environment/Dockerfile`, `task.toml`) and verified inside isolated Docker sandboxes.

> **Core Principle:** No LLM output is trusted by inspection alone. Every task must clear base/upstream novelty checks, fail on the unmodified base repository, pass `3x` deterministically after `solution/fix.patch`, break zero existing Click tests, achieve **`mutmut >= 60%`** inside `--network=none` Linux Docker containers, and pass **Harbor `0.25.0`** grading (`nop == 0.0`, `oracle == 1.0`, `Exceptions == 0`).

---

## Innodata AI Hackathon Track 1 Alignment

| Track 1 Requirement | How `taskgen` Satisfies It | Evidence in Repository |
| --- | --- | --- |
| **Automated Task Factory** | End-to-end AST + LLM + Docker verification loop (`analyzer -> variation -> proposer -> novelty guard -> solver + testgen -> validator -> exporter -> harbor`) | [cli.py](src/taskgen/cli.py), [gate.py](src/taskgen/validator/gate.py) |
| **Permitted Starter Repo & Clean Base** | Built and evaluated on **`pallets/click`** tag `8.5.1`, clean 40-char commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, all baseline tests passing | [harbor.py](src/taskgen/exporter/harbor.py), [`task.toml`](docs/track1_click_run/harbor_tasks/task_001_add_context_depth_property/task.toml) |
| **Feature Scope & Novelty Gate** | Excludes bug-fix tasks (`--exclude-bug-fixes`), inspects base AST + `git log/diff HEAD..origin/main` to reject existing/upstream features (`FEATURE_ALREADY_EXISTS`), and rejects private-only refactors (`NON_FEATURE_TASK`) | [novelty.py](src/taskgen/variation/novelty.py), [engine.py](src/taskgen/variation/engine.py) |
| **5 Distinct Substantive Tasks** | `VariationEngine` stratifies across task type, domain entity, and difficulty with TF-IDF/embedding + AST diff deduplication | [`diversity_matrix.json`](docs/track1_click_run/diversity_matrix.json) |
| **Harbor `0.25.0` Package & Spec Scorer** | Exports LF-normalized `solve.sh`/`test.sh`, `fail_to_pass.json`/`pass_to_pass.json`, and Harbor-spec `grade.py` (`0.0` on any `pass_to_pass` failure, `1.0` if all `fail_to_pass` pass, fractional `passed/total` otherwise) | [`docs/track1_click_run/harbor_tasks/`](docs/track1_click_run/harbor_tasks) |
| **Harbor `nop` / `oracle` + Mutation Gates** | Real `harbor run -a nop` (`0.0`) & `harbor run -a oracle` (`1.0`) logs archived under `logs/`, plus Docker `mutmut` strict gate (`MUTATION_RUN_FAILED` if invalid) | [`docs/track1_click_run/logs/`](docs/track1_click_run/logs), [harbor_runner.py](src/taskgen/sandbox/harbor_runner.py) |

---

## Architecture

```mermaid
flowchart LR
    Repo["pallets/click @ cf19179"] --> A["1. analyzer<br/>AST Parser -> repo_map.json"]
    A --> P["2. proposer<br/>Feature TaskSpec (No Bug Fixes)"]
    V["6. variation<br/>Type x Entity x Difficulty Matrix"] --> P
    P --> N["Novelty Guard<br/>Base AST + Upstream Diff + Public API"]
    N -->|Exists / Private-Only| R["rejections.jsonl"]
    N -->|Novel| S["3. solver<br/>Reference Diff (fix.patch)"]
    N -->|Novel| T["4. testgen (Blind to Solution)<br/>Spec-Only Pytest (@pytest.mark.req)"]
    S --> G["5. validator (Docker --network=none)"]
    T --> G
    G -->|Fail Base + 3x Pass + Existing Tests + mutmut >= 60%| V2["6. variation<br/>Dedupe Check"]
    G -->|Failure + Retry <= 2| S
    G -->|Exhausted / Rejected| R
    V2 -->|Unique| E["7. exporter<br/>Harbor 0.25.0 (F2P / P2P Partition) + Bundles"]
    E --> HV["8. harbor_runner<br/>harbor run nop=0.0 & oracle=1.0 -> logs/"]
    HV -->|Verified| Rep["9. report<br/>report.html + report.json"]
    R --> Rep
```

---

## Track 1 Results on `pallets/click` (`gemini-3.1-flash-lite` + Docker + Harbor `0.25.0`)

Verified run (`--repo ./repos/click --track 1 --n 14 --target-accepted 5 --seed 42 --phase 4 --sandbox-mode docker --model gemini-3.1-flash-lite --no-calibrate`) starting from `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (`64` files, `27,846` LOC, `566` recorded `pass_to_pass` Click test nodes plus pass-on-base backward-compat tests moved automatically from `test_feature_*.py`):

| Accepted Task ID | Type | Entity (`Module`) | F2P / Extra P2P | Repeat Runs | `mutmut` Score | Harbor `nop` | Harbor `oracle` | Artifacts & Logs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `task_001_add_context_depth_property` | `add_feature` | `context` (`core.py`) | `3` / `0` | `3x PASS` | **80.0%** (4/5) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_001_add_context_depth_property/instruction.md), [`logs`](docs/track1_click_run/logs/task_001_add_context_depth_property_oracle.log) |
| `task_002_choice_disallow_empty` | `add_validation` | `paramtype` (`types.py`) | `5` / `0` | `3x PASS` | **75.0%** (6/8) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_002_choice_disallow_empty/instruction.md), [`logs`](docs/track1_click_run/logs/task_002_choice_disallow_empty_oracle.log) |
| `task_005_add_hint_to_clickexception` | `add_feature` | `clickexception` (`exceptions.py`) | `4` / `1` | `3x PASS` | **100.0%** (2/2) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_005_add_hint_to_clickexception/instruction.md), [`logs`](docs/track1_click_run/logs/task_005_add_hint_to_clickexception_oracle.log) |
| `task_008_argument_help_caching` | `performance_fix` | `argument` (`core.py`) | `4` / `0` | `3x PASS` | **70.0%** (7/10) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_008_argument_help_caching/instruction.md), [`logs`](docs/track1_click_run/logs/task_008_argument_help_caching_oracle.log) |
| `task_011_badparameter_custom_formatter` | `add_feature` | `badparameter` (`exceptions.py`) | `3` / `3` | `3x PASS` | **87.5%** (7/8) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_011_badparameter_custom_formatter/instruction.md), [`logs`](docs/track1_click_run/logs/task_011_badparameter_custom_formatter_oracle.log) |

- **Overall Click Yield**: `5/11` candidates accepted (`45.5%`), spanning `3` task types and `3` Click core modules (`core.py`, `types.py`, `exceptions.py`). Every Harbor trial finished with `Exceptions: 0` (`nop = 0/F2P -> 0.0`, `oracle = F2P/F2P -> 1.0`).
- **Committed Artifacts ([`docs/track1_click_run/`](docs/track1_click_run/))**: Complete Harbor task directories ([`harbor_tasks/`](docs/track1_click_run/harbor_tasks/)), standard bundles ([`bundles/`](docs/track1_click_run/bundles/)), full Harbor `nop`/`oracle` execution & verifier logs ([`logs/`](docs/track1_click_run/logs/)), [`report.html`](docs/track1_click_run/report.html), [`report.json`](docs/track1_click_run/report.json), [`diversity_matrix.json`](docs/track1_click_run/diversity_matrix.json), and [`rejections.jsonl`](docs/track1_click_run/rejections.jsonl).

### Rejection & Novelty Verification Evidence (`6/11` Caught by Gates)

| Gate Code | Count | Concrete Cause Logged |
| --- | --- | --- |
| `TESTS_FAILED_WITH_SOLUTION` | 5 | Blind `testgen` mismatches on `shellcomplete`, `clirunner`, `helpformatter`, `abort`, and `badargumentusage` (e.g., strict regex `exceeds the col_max limit` vs `"exceeds the configured col_max"`, missing `exit_code` propagation, un-specced kwargs) |
| `LOW_MUTATION_SCORE` | 1 | `task_010_bad_option_usage_suggestion` passed `3x` functionally but killed only **50.0%** (2/4) mutants (`exceptions.py:330` survived < `60%` gate) |
| `FEATURE_ALREADY_EXISTS` / `NON_FEATURE_TASK` | Verified Gate | Verified via `pytest` + live Click probes: rejects base methods (`Context.get_parameter_source`), upstream Click additions (`CliRunner.invoke(..., context_settings=...)`, `Parameter.spec`), and private-only internal refactors (`_version_checked` replacing earlier `task_012`) |

---

## Harbor `0.25.0` Package Layout & Scoring Spec

Every accepted task under `docs/track1_click_run/harbor_tasks/<task_id>/` conforms to Harbor `0.25.0`:

```text
task_005_add_hint_to_clickexception/
├── instruction.md              # Agent-only prompt (base commit, R1..Rn, scope, constraints)
├── task.toml                   # Harbor schema_version = "1.4", 40-char base_commit, mutmut & nop/oracle metadata
├── environment/
│   └── Dockerfile              # SHA-256 pinned Python 3.12 + git clone pallets/click @ cf19179 + pytest + -e .
├── solution/
│   ├── fix.patch               # Verified minimal reference patch
│   └── solve.sh                # LF-normalized script executing `git apply /solution/fix.patch`
└── tests/
    ├── test_feature_*.py       # Blind spec-only pytest suite with @pytest.mark.req("R1")
    ├── fail_to_pass.json       # Feature test node IDs guaranteed to fail on base commit
    ├── pass_to_pass.json       # 566 Click regression nodes + any backward-compat tests passing on base
    ├── grade.py                # Harbor spec scorer: 0.0 if any P2P fails; 1.0 if all F2P pass; else passed/total
    └── test.sh                 # LF-normalized Harbor verifier entrypoint
```

- **Harbor `grade.py` Reward Spec**:
  1. Run `/app/tests` (`pass_to_pass` Click suite) and check every `tests/test_feature_*.py::...` node listed in `pass_to_pass.json`. If **any** `pass_to_pass` test fails, write `reward = 0.0`.
  2. Otherwise compute `passed / total` over `fail_to_pass.json`: **`1.0`** if all `fail_to_pass` tests pass (`passed >= total`), else `round(passed / total, 4)` (`0.0` on `nop`, fractional on partial solutions).
  3. Write strictly numeric fields (`int`/`float`) to `/logs/verifier/reward.json` (plus `reward.txt` and full diagnostics in `details.json`), ensuring Harbor `0.25.0` finishes with `Exceptions: 0`.

---

## Clean Linux / Docker Quickstart (Clone, Install, Run & Cache Replay)

Tested from a clean clone directory on Python `3.11+` with Docker Engine running (`docker ps` accessible to the active user):

```bash
# 1. Clone this repository into a clean working folder
git clone <THIS_REPO_URL> taskgen-clean
cd taskgen-clean

# 2. Clone pallets/click and check out the exact verified Track 1 base commit
git clone https://github.com/pallets/click.git repos/click
git -C repos/click checkout cf19179e8e2fd54c601378cec9e0d21bb12b6fb1

# 3. Create a clean Python 3.11+ virtual environment and install taskgen + Harbor 0.25.x
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]" "harbor==0.25.*"

# 4. Run lint and the full unit test suite (including offline & Harbor spec tests)
ruff check src tests examples scripts
pytest tests -v

# 5. Zero-quota replay from committed .taskgen_cache/ (no GEMINI_API_KEY required)
#    Replays LLM responses deterministically from .taskgen_cache/ and executes
#    real Docker pytest, Docker mutmut, and Harbor nop/oracle containers live.
python -m taskgen.cli \
  --repo ./repos/click \
  --track 1 \
  --n 14 \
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
  --n 20 \
  --target-accepted 5 \
  --seed 42 \
  --phase 4 \
  --sandbox-mode docker \
  --model gemini-3.1-flash-lite \
  --no-calibrate \
  --cache-dir ./output/live_cache \
  --output ./output/track1_live

# 7. Grade any committed Track 1 Harbor package directly
for task_dir in docs/track1_click_run/harbor_tasks/*; do
  harbor lint --ignore shared-verifier "$task_dir"
  harbor run -p "$task_dir" -a nop -k 1 -o ./output/judge_harbor --no-delete -y
  harbor run -p "$task_dir" -a oracle -k 1 -o ./output/judge_harbor --no-delete -y
done
```

> **Windows Note**: On Windows PowerShell, activate or invoke Python directly (`python -m ...`), ensure Docker Desktop Linux containers are running, and ensure `harbor.exe` / Docker are on `PATH` (`harbor_runner.py` also auto-discovers standard user Scripts and Docker Desktop directories).

---

## Additional Benchmark Evidence (Flask Microservice & Zero-Fixture Validation)

Before adapting to Track 1 (`pallets/click` + Harbor), the same verification funnel was evaluated across smaller Python/Flask repositories (`seed=42`, `repeat_runs=3`, `min_mutation_score=60%`). Results are preserved in [`docs/sample_run/`](docs/sample_run/):

| Repository | LOC | Fixtures? | Mode | Accepted / Generated | Rejection Reasons Triggered |
| --- | --- | --- | --- | --- | --- |
| `examples/shop_app` | 478 | Unused in live | `gemini-3.1-flash-lite` | **6 / 10 (60.0%)** | `TESTS_PASSED_ON_BASE`, `TESTS_FAILED_WITH_SOLUTION`, `EXISTING_TESTS_BROKEN` (`"cancelled"` -> `"canceled"`) |
| `examples/notes_api` | 276 | **Zero fixtures** | `gemini-3.1-flash-lite` | **3 / 5 (60.0%)** | `LOW_MUTATION_SCORE` (`57.9%`), `DUPLICATE_TASK` (`emb=0.83`) |
| `examples/shop_app` | 478 | Built-in | `local-synthesizer` (`--offline`) | **5 / 8 (62.5%)** | `TESTS_PASSED_ON_BASE`, `LOW_MUTATION_SCORE`, `DUPLICATE_TASK` (`emb=0.93`) |
| `examples/todo_api` | 306 | Zero custom code | `local-synthesizer` (`--offline`) | **2 / 3 (66.7%)** | `LOW_MUTATION_SCORE` (`0.0%`) |

### Models Declared & Limitations

- **Primary Generator Model**: `gemini-3.1-flash-lite` via Google Gemini Developer API (chosen over `gemini-4-hydrogen`, whose free-tier quota capped at `20 req/day`, and local `qwen2.5-coder-7b-instruct` which scored `0/5` in early probes).
- **Blind Test Generation Alignment**: Keeping `testgen` strictly blind to `solution/fix.patch` prevents data leakage, which causes speculative assertion mismatches (`TESTS_FAILED_WITH_SOLUTION`: `5/11` in the Click run) whenever `TaskSpec` omits exact exception message templates or return-value conventions.
- **`mutmut 2.5.1` on Modern `pyproject.toml` + Windows**: `mutmut` executes inside Linux Docker containers (`--network=none`, `PYTHONUTF8=1`) with an in-container `tomllib` shim for `toml.load` and `pre_mutation` scoping to solution-touched lines. If `.mutmut-cache` fails in Docker mode, tasks reject cleanly (`MUTATION_RUN_FAILED`).
- **Deterministic Replay Cache**: `.taskgen_cache/` (`290` sanitized JSON files, verified zero keys) lets reviewers reproduce exact LLM outputs offline with zero API quota while re-running live Docker + Harbor verification.
