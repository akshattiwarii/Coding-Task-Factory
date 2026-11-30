# `taskgen` — Execution-Verified Coding Task Factory (Track 1: Harbor + `pallets/click`)

`taskgen` is an automated Python task factory pipeline built for **Innodata AI Hackathon — Track 1 (Coding Task Factory)**. Starting from a clean release commit on **`pallets/click`** (`8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), it continuously synthesizes **substantively distinct, contamination-resistant feature-development tasks** — each exported as a complete **Harbor `0.25.0`** benchmark package (`instruction.md`, `solution/`, `tests/` + `fail_to_pass.json` + `pass_to_pass.json`, `environment/Dockerfile`, `task.toml`) and verified inside isolated Docker sandboxes.

> **Core Principle:** No LLM output is trusted by inspection alone. Every task must fail against the unmodified base repository, pass `3x` deterministically after `solution/fix.patch`, break zero existing Click tests, clear **`mutmut >= 60%`** mutation testing inside `--network=none` Linux Docker containers, and pass real **Harbor `0.25.0`** grading (`nop == 0.0`, `oracle == 1.0`).

---

## Innodata AI Hackathon Track 1 Alignment

| Track 1 Requirement | How `taskgen` Satisfies It | Evidence in Repository |
| --- | --- | --- |
| **Automated Task Factory** | End-to-end AST + LLM + Docker verification loop (`analyzer -> variation -> proposer -> solver + testgen -> validator -> exporter -> harbor`) | [cli.py](src/taskgen/cli.py), [gate.py](src/taskgen/validator/gate.py) |
| **Permitted Starter Repo & Clean Base** | Built and evaluated on **`pallets/click`** tag `8.5.1`, clean 40-char commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, existing tests passing | [harbor.py](src/taskgen/exporter/harbor.py), [`task.toml`](docs/track1_click_run/harbor_tasks/task_001_add_context_depth_property/task.toml) |
| **Feature Scope (No Bug Fixes)** | `--track 1` enables `--exclude-bug-fixes` (`fix_injected_bug` excluded) and feeds `git log HEAD..origin/main` into Proposer to block upstream features | [engine.py](src/taskgen/variation/engine.py), [generator.py](src/taskgen/proposer/generator.py) |
| **5 Distinct Substantive Tasks** | `VariationEngine` stratifies across task type, domain entity, and difficulty while enforcing TF-IDF/embedding + AST diff deduplication | [`diversity_matrix.json`](docs/track1_click_run/diversity_matrix.json) |
| **Harbor `0.25.x` Package Format** | Exports `instruction.md`, SHA-256 pinned `environment/Dockerfile`, LF-normalized `solution/solve.sh` + `fix.patch`, `tests/grade.py` + `test.sh`, `task.toml` (`schema_version = "1.4"`) | [`docs/track1_click_run/harbor_tasks/`](docs/track1_click_run/harbor_tasks) |
| **Harbor `nop` / `oracle` + Mutation Gates** | Real `harbor run -a nop` (`0.0`) & `harbor run -a oracle` (`1.0`) verification + Docker `mutmut` strict exit (`MUTATION_RUN_FAILED` if invalid) | [harbor_runner.py](src/taskgen/sandbox/harbor_runner.py), [docker_runner.py](src/taskgen/sandbox/docker_runner.py) |

---

## Architecture

```mermaid
flowchart LR
    Repo["pallets/click @ cf19179"] --> A["1. analyzer<br/>AST Parser -> repo_map.json"]
    A --> P["2. proposer<br/>Feature TaskSpec (No Bug Fixes)"]
    V["6. variation<br/>Type x Entity x Difficulty Matrix"] --> P
    P --> S["3. solver<br/>Reference Diff (fix.patch)"]
    P --> T["4. testgen (Blind to Solution)<br/>Spec-Only Pytest (@pytest.mark.req)"]
    S --> G["5. validator (Docker --network=none)"]
    T --> G
    G -->|Fail Base + 3x Pass + Existing Tests + mutmut >= 60%| V2["6. variation<br/>Dedupe Check"]
    G -->|Failure + Retry <= 2| S
    G -->|Exhausted / Rejected| R["rejections.jsonl"]
    V2 -->|Unique| E["7. exporter<br/>Harbor 0.25.0 + Standard Bundles"]
    E --> HV["8. harbor_runner<br/>harbor run nop=0.0 & oracle=1.0"]
    HV -->|Verified| Rep["9. report<br/>report.html + report.json"]
    R --> Rep
```

---

## Track 1 Results on `pallets/click` (`gemini-3.1-flash-lite` + Docker + Harbor `0.25.0`)

Verified run (`--repo ./repos/click --track 1 --n 15 --target-accepted 5 --seed 42 --phase 4 --sandbox-mode docker --model gemini-3.1-flash-lite --no-calibrate`) starting from `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (`64` files, `27,846` LOC, `566` recorded `pass_to_pass` Click test nodes):

| Accepted Task ID | Type | Entity (`Module`) | Difficulty | Repeat Runs | `mutmut` Score | Harbor `nop` | Harbor `oracle` | Link |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `task_001_add_context_depth_property` | `add_feature` | `context` (`core.py`) | `easy` | `3x PASS` | **80.0%** (4/5) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_001_add_context_depth_property/instruction.md) |
| `task_002_choice_disallow_empty` | `add_validation` | `paramtype` (`types.py`) | `medium` | `3x PASS` | **75.0%** (6/8) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_002_choice_disallow_empty/instruction.md) |
| `task_005_add_hint_to_clickexception` | `add_feature` | `clickexception` (`exceptions.py`) | `medium` | `3x PASS` | **100.0%** (2/2) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_005_add_hint_to_clickexception/instruction.md) |
| `task_010_bad_option_format_validation` | `add_validation` | `badoptionusage` (`exceptions.py`) | `easy` | `3x PASS` | **80.0%** (4/5) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_010_bad_option_format_validation/instruction.md) |
| `task_012_bash_completion_version_cache` | `performance_fix` | `bashcomplete` (`shell_completion.py`) | `hard` | `3x PASS` | **60.0%** (3/5) | **0.0** | **1.0** | [`instruction.md`](docs/track1_click_run/harbor_tasks/task_012_bash_completion_version_cache/instruction.md) |

- **Overall Click Yield**: `5/12` candidates accepted (`41.7%`), spanning `3` task types, `4` Click source modules, and `3` difficulty levels.
- **Committed Track 1 Artifacts ([`docs/track1_click_run/`](docs/track1_click_run/))**: All 5 Harbor task directories ([`harbor_tasks/`](docs/track1_click_run/harbor_tasks/)), standard bundles ([`bundles/`](docs/track1_click_run/bundles/)), [`report.html`](docs/track1_click_run/report.html), [`report.json`](docs/track1_click_run/report.json), [`diversity_matrix.json`](docs/track1_click_run/diversity_matrix.json), and [`rejections.jsonl`](docs/track1_click_run/rejections.jsonl) are committed for direct inspection and `harbor run` grading.

### Click Rejection Evidence (`7/12` Caught by Gates)

| Gate Code | Count | Concrete Cause Logged in `rejections.jsonl` |
| --- | --- | --- |
| `TESTS_FAILED_WITH_SOLUTION` | 5 | Blind `testgen` mismatches (e.g., strict regex `exceeds the configured col_max` vs `"exceeds the col_max limit"` on `HelpFormatter`; CLI integration assertion on `BadArgumentUsage`; `call_count == 1` vs `2` on `Parameter` help cache) |
| `LOW_MUTATION_SCORE` | 1 | `task_011_add_suggestion_to_badparameter` passed `3x` functionally but killed only **50.0%** (4/8) mutants (`exceptions.py:155,157` survived < `60%` gate) |
| `MALFORMED_SPEC` | 1 | `task_007_malformed` hit a transient Gemini API `503 Service Unavailable` |

---

## Harbor `0.25.0` Package Layout

Every accepted Track 1 task under `docs/track1_click_run/harbor_tasks/<task_id>/` conforms to Harbor `0.25.0`:

```text
task_002_choice_disallow_empty/
├── instruction.md              # Agent-only prompt (base commit, R1..Rn, scope, constraints)
├── task.toml                   # Harbor schema_version = "1.4", 40-char base_commit, mutmut & nop/oracle metadata
├── environment/
│   └── Dockerfile              # SHA-256 pinned Python 3.12 + git clone pallets/click @ cf19179 + pytest + -e .
├── solution/
│   ├── fix.patch               # Verified minimal reference patch
│   └── solve.sh                # LF-normalized script executing `git apply /solution/fix.patch`
└── tests/
    ├── test_feature_*.py       # Blind spec-only pytest suite with @pytest.mark.req("R1")
    ├── fail_to_pass.json       # Feature test node IDs expected to fail on base and pass after fix
    ├── pass_to_pass.json       # 566 Click regression test node IDs
    ├── grade.py                # Deterministic binary Harbor scorer writing /logs/verifier/reward.{txt,json}
    └── test.sh                 # LF-normalized Harbor verifier entrypoint
```

---

## Quickstart & Verification Commands

### Prerequisites
- Python `3.11+`
- Docker Desktop / Docker Engine running
- Harbor CLI `0.25.0` (`pip install "harbor==0.25.*"`)
- Google Gemini API key in `.env` (`GEMINI_API_KEY=...`, `LLM_MODEL=gemini-3.1-flash-lite`) — or replay the committed `.taskgen_cache/` without an API key

### Install & Run

```bash
# 1. Install taskgen + Harbor 0.25.x
python -m pip install -e ".[dev]"
python -m pip install "harbor==0.25.*"

# 2. Optional: configure .env (committed .taskgen_cache replays without an API key)
cp .env.example .env

# 3. Verify lint and unit test suite
python -m ruff check src tests examples scripts
python -m pytest tests -v

# 4. Inspect & grade committed Track 1 Harbor packages directly
harbor lint docs/track1_click_run/harbor_tasks/task_002_choice_disallow_empty
harbor run -p docs/track1_click_run/harbor_tasks/task_002_choice_disallow_empty -a nop -k 1 -o ./output/judge_verify --no-delete -y
harbor run -p docs/track1_click_run/harbor_tasks/task_002_choice_disallow_empty -a oracle -k 1 -o ./output/judge_verify --no-delete -y

# 5. Reproduce the Track 1 task factory from clean pallets/click checkout
git clone https://github.com/pallets/click.git repos/click
git -C repos/click checkout cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
python -m taskgen.cli --repo ./repos/click --track 1 --n 15 --target-accepted 5 --seed 42 --phase 4 --sandbox-mode docker --model gemini-3.1-flash-lite --no-calibrate --output ./output/track1_click

# 6. Run offline deterministic demo on compact Flask repos
python scripts/demo.py
```

---

## Additional Benchmark Evidence (Flask Microservice & Zero-Fixture Validation)

Before adapting to Track 1 (`pallets/click` + Harbor), the same verification funnel was evaluated across three smaller Python/Flask repositories (`seed=42`, `repeat_runs=3`, `min_mutation_score=60%`). Results are preserved in [`docs/sample_run/`](docs/sample_run/):

| Repository | LOC | Fixtures? | Mode | Accepted / Generated | Rejection Reasons Triggered |
| --- | --- | --- | --- | --- | --- |
| `examples/shop_app` | 478 | Unused in live | `gemini-3.1-flash-lite` | **6 / 10 (60.0%)** | `TESTS_PASSED_ON_BASE`, `TESTS_FAILED_WITH_SOLUTION`, `EXISTING_TESTS_BROKEN` (`"cancelled"` -> `"canceled"`) |
| `examples/notes_api` | 276 | **Zero fixtures** | `gemini-3.1-flash-lite` | **3 / 5 (60.0%)** | `LOW_MUTATION_SCORE` (`57.9%`), `DUPLICATE_TASK` (`emb=0.83`) |
| `examples/shop_app` | 478 | Built-in | `local-synthesizer` (`--offline`) | **5 / 8 (62.5%)** | `TESTS_PASSED_ON_BASE`, `LOW_MUTATION_SCORE`, `DUPLICATE_TASK` (`emb=0.93`) |
| `examples/todo_api` | 306 | Zero custom code | `local-synthesizer` (`--offline`) | **2 / 3 (66.7%)** | `LOW_MUTATION_SCORE` (`0.0%`) |

### Models Declared & Limitations

- **Primary Generator Model**: `gemini-3.1-flash-lite` via Google Gemini Developer API (selected over `gemini-4-hydrogen`, whose free-tier quota capped at `20 req/day`, and over small local `qwen2.5-coder-7b-instruct` which achieved `0/5` across early probes).
- **Large Single-File Modules (`src/click/core.py` at 152 KB)**: Even with class/method/parent AST slicing (`45 KB` budget for touched files and verbatim error-snippet hints on `SEARCH/REPLACE` retries), speculative blind `testgen` prompts still trigger `TESTS_FAILED_WITH_SOLUTION` (`5/12` in the Click run) when `TaskSpec` omits exact formatting or strict error wording.
- **`mutmut 2.5.1` on Modern `pyproject.toml` + Windows**: `mutmut` runs inside ephemeral Linux Docker containers (`--network=none`, `PYTHONUTF8=1`) with an in-container `tomllib` shim for `toml.load` (`pyproject.toml` multiline tables) and `pre_mutation` scoping to solution-touched lines. If `.mutmut-cache` fails in Docker mode, tasks are strictly rejected (`MUTATION_RUN_FAILED`) rather than skipped.
- **Borderline Mutation Variance**: Tasks near the `60%` threshold (such as `task_012_bash_completion_version_cache` at `60.0%` `3/5` or earlier `notes_api` tasks around `61%–68%`) can vary by 1–2 mutants on fresh uncached LLM generations. Commit `.taskgen_cache/` (`239` entries, `846.9 KB`, verified zero keys) enables deterministic prompt replay while Docker + Harbor re-execute everything live.
