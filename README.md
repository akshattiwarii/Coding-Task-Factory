# `taskgen` — Execution-Verified Coding Task Generator

`taskgen` is a modular Python CLI pipeline that analyzes an existing codebase and automatically generates **realistic, execution-verified software engineering tasks** — each packaged with structured requirements, a unified-diff reference solution, spec-only `pytest` tests with requirement traceability, and a reproducible `Dockerfile`.

> **Core Principle:** A task is only accepted if it is proven valid by execution inside an isolated Docker sandbox (fail-before, pass-after, `N >= 3` flakiness checks, and `mutmut` mutation testing) — never just because an LLM wrote it.

---

## Problem

Synthesizing coding benchmarks and agent training tasks with LLMs suffers from three failure modes:
1. **Unverifiable or trivial tests** that already pass on the base repository or couple to private implementation details.
2. **Flaky or incomplete solutions** that break existing functionality or leave new logic untested.
3. **Mode collapse** where generators emit near-duplicate tasks over the same domain entity and difficulty.

`taskgen` solves this by treating generation as a **sandboxed verification funnel**: `testgen` never sees `solution.patch`, and every candidate must clear fail-before/pass-after, repeated-run determinism, mutation score thresholds, and embedding/AST deduplication before export.

---

## Architecture

```mermaid
flowchart LR
    Repo["Target Repository"] --> A["1. analyzer<br/>AST Parser -> repo_map.json"]
    A --> P["2. proposer<br/>Structured TaskSpec + Pydantic Retry"]
    V["6. variation<br/>Type x Entity x Difficulty Planner"] --> P
    P --> S["3. solver<br/>Reference Diff (solution.patch)"]
    P --> T["4. testgen<br/>Spec-Only Pytest (@pytest.mark.req)"]
    S --> G["5. validator (Docker Sandbox)"]
    T --> G
    G -->|Fail Base + 3x Pass + mutmut >= 60%| V2["6. variation<br/>Embedding + AST/Diff Dedupe"]
    G -->|Failure + Retry <= 2| S
    G -->|Exhausted / Duplicate| R["rejections.jsonl"]
    V2 -->|Unique| C["8. calibrator<br/>Baseline Solve Rate"]
    C --> E["7. exporter<br/>Task Bundles"]
    E --> H["9. report<br/>report.html + diversity_matrix.json"]
    R --> H
```

---

## Quickstart

### Prerequisites
- Python 3.11+
- Docker Desktop / Docker Engine running (or pass `--sandbox-mode local` on environments without Docker)
- LLM Provider (choose one):
  - **Google Gemini API (recommended live default)**: set `GEMINI_API_KEY` in `.env` or environment (defaults to `gemini-3.1-flash-lite`, override via `--model`)
  - **Local OpenAI-compatible server**: pass `--llm-url http://localhost:1234/v1` (LM Studio, Ollama, vLLM)
  - **Anthropic Claude**: set `ANTHROPIC_API_KEY`
  - **Offline deterministic mode**: pass `--offline` (or omit API keys) to use the built-in `local-synthesizer` with SHA-256 disk caching

### Install & Run

```bash
# 1. Create Python 3.11+ environment and install taskgen
python -m pip install -e ".[dev]"

# 2. Configure Gemini API key (optional — committed .taskgen_cache replays without a key)
cp .env.example .env
# Edit .env and set GEMINI_API_KEY=... (uses LLM_MODEL=gemini-3.1-flash-lite)

# 3. Run unit & baseline repository tests (separate runs avoid top-level app.py name collisions)
python -m ruff check src tests examples scripts
python -m pytest tests -v
python -m pytest examples/shop_app/tests -v
python -m pytest examples/todo_api/tests -v
python -m pytest examples/notes_api/tests -v

# 4. Run pipeline inside Docker (--network=none + mutmut)
# Live with GEMINI_API_KEY OR zero-quota replay from committed .taskgen_cache/:
python -m taskgen.cli --repo ./examples/shop_app --n 10 --seed 42 --phase 4 --sandbox-mode docker --model gemini-3.1-flash-lite --output ./output/gemini_shop

# 5. Run on a zero-fixture repository (examples/notes_api)
python -m taskgen.cli --repo ./examples/notes_api --n 5 --seed 42 --phase 4 --sandbox-mode docker --model gemini-3.1-flash-lite --output ./output/gemini_notes

# 6. Run offline deterministic demo on shop_app and todo_api
python scripts/demo.py
```

### Reproducibility & Zero-Quota Cache Replay

- **Committed cache (`.taskgen_cache/`)**: Contains 70 sanitized `gemini-3.1-flash-lite` JSON entries (`317.4 KB`, verified zero secrets) covering all 10 `shop_app` and 5 `notes_api` tasks.
- **Committed sample output ([`docs/sample_run/`](docs/sample_run/))**: Because `output/` is gitignored, a verified `notes_api` run is committed directly in [`docs/sample_run/report.html`](docs/sample_run/report.html), [`docs/sample_run/report.json`](docs/sample_run/report.json), [`docs/sample_run/rejections.jsonl`](docs/sample_run/rejections.jsonl), and two exported bundles ([`task_001_update_note`](docs/sample_run/bundles/task_001_update_note/task.md), [`task_003_note_sorting_and_summary`](docs/sample_run/bundles/task_003_note_sorting_and_summary/task.md)) so reviewers can inspect real outputs immediately without running anything.
- **No API key required to reproduce**: When `--model gemini-3.1-flash-lite` is passed without a `GEMINI_API_KEY`, `LLMClient` automatically replays matching cached Gemini responses without hitting external APIs or spending free-tier quota, then re-executes the full Docker sandbox verification (`pytest` + `mutmut`).
- **Verified repeatability**: Accepted task IDs and rejection reasons were identical across runs (`examples/notes_api --n 5 --seed 42 --phase 4 --sandbox-mode docker --model gemini-3.1-flash-lite`, including under Windows `cp1252` with `0` new cache writes: `task_001_update_note`, `task_002_prevent_duplicate_notebook_names`, `task_003_note_sorting_and_summary` accepted; `LOW_MUTATION_SCORE` and `DUPLICATE_TASK` rejected); mutation scores varied by about 1 to 2 percentage points (`task_005` ranged between `67.7%` and `69.1%`).

---

## Example Task Bundle

Each accepted task is exported under `output/<repo>/bundles/<task_id>/`:

```text
bundles/task_001_cart_discount/
├── task.md             # Human-readable requirements, constraints & traceability table
├── base_commit         # Base repository git commit (or deterministic tree hash)
├── solution.patch      # Verified reference unified diff
├── tests/
│   └── test_task_001_cart_discount.py   # Spec-only tests tagged with @pytest.mark.req("R1")
├── Dockerfile          # Reproducible container pinned to resolved image digest
└── metadata.json       # Seed, model, digest, mutation score, flakiness, solve rate, traceability
```

---

## Benchmark Results

Observed runs inside isolated `--network=none` Docker containers (`python@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5`, `seed=42`, `repeat_runs=3`, `min_mutation_score=60%`):

### Live LLM Runs (`gemini-3.1-flash-lite` + Docker)

| Repository | LOC | Fixtures? | Generated | Accepted | Acceptance Rate | Rejection Reasons Observed |
| --- | --- | --- | --- | --- | --- | --- |
| `examples/shop_app` | 478 | Has offline fixtures (unused in live mode) | 10 | 6 | **60.0%** | `TESTS_PASSED_ON_BASE` (1), `TESTS_FAILED_WITH_SOLUTION` (2), `EXISTING_TESTS_BROKEN` (1) |
| `examples/notes_api` | 276 | **Zero fixtures** | 5 | 3 | **60.0%** | `LOW_MUTATION_SCORE` (1), `DUPLICATE_TASK` (1) |
| **Combined Live Gemini** | **754** | — | **15** | **9** | **60.0%** | **5 distinct verification gates triggered** |

#### Live `shop_app` (`--n 10 --model gemini-3.1-flash-lite`) Breakdown

| Task ID | Type | Entity | Difficulty | Repeat Runs | `mutmut` Score | Baseline Solve | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `task_001_clear_cart` | `add_feature` | `cart` | `easy` | 3x PASS | **63.8%** (148/232) | 100% | ACCEPTED |
| `task_002_prevent_empty_order` | `fix_injected_bug` | `order` | `medium` | - | - | - | REJECTED (`TESTS_PASSED_ON_BASE`) |
| `task_003_product_sorting_pagination` | `refactor` | `product` | `hard` | 3x PASS | **64.8%** (177/273) | 100% | ACCEPTED |
| `task_004_prevent_duplicate_email` | `add_validation` | `user` | `easy` | 1x PASS | - | - | REJECTED (`TESTS_FAILED_WITH_SOLUTION`) |
| `task_005_update_cart_item_quantity` | `add_endpoint` | `cart` | `medium` | 3x PASS | **61.4%** (156/254) | 100% | ACCEPTED |
| `task_006_paginated_order_history` | `performance_fix` | `order` | `hard` | 3x PASS | **63.8%** (169/265) | 100% | ACCEPTED |
| `task_007_product_search` | `add_feature` | `product` | `easy` | 3x PASS | **60.6%** (140/231) | 100% | ACCEPTED |
| `task_008_unique_email_registration` | `fix_injected_bug` | `user` | `medium` | 1x PASS | - | - | REJECTED (`TESTS_FAILED_WITH_SOLUTION`) |
| `task_009_cart_detail_view` | `refactor` | `cart` | `hard` | 3x PASS | **76.0%** (79/104) | 100% | ACCEPTED |
| `task_010_prevent_double_cancel` | `add_validation` | `order` | `easy` | 3x PASS | - | - | REJECTED (`EXISTING_TESTS_BROKEN`) |

#### Live Zero-Fixture `notes_api` (`--n 5 --model gemini-3.1-flash-lite`) Breakdown

| Task ID | Type | Entity | Difficulty | Repeat Runs | `mutmut` Score | Baseline Solve | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `task_001_update_note` | `add_feature` | `note` | `easy` | 3x PASS | **67.7%** (92/136) | 100% | ACCEPTED |
| `task_002_prevent_duplicate_notebook_names` | `fix_injected_bug` | `notebook` | `medium` | 3x PASS | **60.7%** (34/56) | 100% | ACCEPTED |
| `task_003_note_sorting_and_summary` | `refactor` | `note` | `hard` | 3x PASS | **64.7%** (88/136) | 100% | ACCEPTED |
| `task_004_notebook_name_length_limit` | `add_validation` | `notebook` | `easy` | 3x PASS | **57.9%** (33/57) | - | REJECTED (`LOW_MUTATION_SCORE`) |
| `task_005_update_note_endpoint` | `add_endpoint` | `note` | `medium` | 3x PASS | 67.7% (92/136) | - | REJECTED (`DUPLICATE_TASK`, `emb=0.83`) |

> **Why rejections matter:** Across live Gemini runs, the verification funnel caught and rejected an already-implemented validation rule (`TESTS_PASSED_ON_BASE`), two case-sensitivity mismatches between tests and patches (`TESTS_FAILED_WITH_SOLUTION`), a patch that broke base tests by spelling `"canceled"` vs `"cancelled"` (`EXISTING_TESTS_BROKEN`), weak mutation coverage at `57.9%` (`LOW_MUTATION_SCORE`), and a near-duplicate note update endpoint (`DUPLICATE_TASK`, `emb=0.83`).

### Offline Deterministic Demo (`local-synthesizer` + Docker)

| Repository | LOC | Generated | Accepted | Acceptance Rate | Top Rejection Reasons |
| --- | --- | --- | --- | --- | --- |
| `examples/shop_app` | 478 | 8 | 5 | **62.5%** | `TESTS_PASSED_ON_BASE` (1), `LOW_MUTATION_SCORE` (1), `DUPLICATE_TASK` (1) |
| `examples/todo_api` | 306 | 3 | 2 | **66.7%** | `LOW_MUTATION_SCORE` (1) |
| **Combined Offline** | **784** | **11** | **7** | **63.6%** | `LOW_MUTATION_SCORE` (2), `TESTS_PASSED_ON_BASE` (1), `DUPLICATE_TASK` (1) |

### Offline `shop_app` Per-Task Breakdown

| Task ID | Type | Entity | Difficulty | Repeat Runs | `mutmut` Score | Baseline Solve | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `task_001_cart_discount` | `add_feature` | `cart` | `medium` | 3x PASS | **70.8%** (34/48) | 0% | ACCEPTED |
| `task_002_order_history` | `add_endpoint` | `order` | `easy` | 3x PASS | **83.3%** (15/18) | 100% | ACCEPTED (1 retry) |
| `task_003_product_validation` | `add_validation` | `product` | `medium` | 3x PASS | **72.2%** (26/36) | 0% | ACCEPTED |
| `task_004_weak_test_candidate` | `refactor` | `product` | `easy` | - | - | - | REJECTED (`TESTS_PASSED_ON_BASE`) |
| `task_005_order_bulk_lookup` | `performance_fix` | `product` | `hard` | 3x PASS | **72.1%** (31/43) | 0% | ACCEPTED |
| `task_006_fix_cart_update_qty` | `fix_injected_bug` | `cart` | `medium` | 3x PASS | **65.6%** (21/32) | 0% | ACCEPTED |
| `task_007_user_email_lookup` | `add_validation` | `user` | `easy` | 3x PASS | **45.5%** (5/11) | - | REJECTED (`LOW_MUTATION_SCORE`) |
| `task_008_cart_discount_duplicate` | `add_feature` | `cart` | `medium` | 3x PASS | 70.8% (34/48) | - | REJECTED (`DUPLICATE_TASK`, `emb=0.93`) |

### Offline `todo_api` Per-Task Breakdown (Zero Changes to `taskgen`)

| Task ID | Type | Entity | Difficulty | Repeat Runs | `mutmut` Score | Baseline Solve | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `task_001_todo_tag_filter` | `add_feature` | `todoitem` | `medium` | 3x PASS | **90.9%** (10/11) | 0% | ACCEPTED |
| `task_002_project_summary` | `add_endpoint` | `project` | `easy` | 3x PASS | **88.9%** (8/9) | 100% | ACCEPTED |
| `task_003_project_dup_validation` | `add_validation` | `project` | `easy` | 3x PASS | **0.0%** (0/1) | - | REJECTED (`LOW_MUTATION_SCORE`) |

---

## Limitations

- **Validation and bug-fix tasks reject most often**: `add_validation` and `fix_injected_bug` tasks depend closely on subtle existing repository rules (for example, `TESTS_PASSED_ON_BASE` when a check already existed, `TESTS_FAILED_WITH_SOLUTION` on case-sensitivity mismatches, or `EXISTING_TESTS_BROKEN` when changing `"cancelled"` to `"canceled"`).
- **Variation type labels vs. observable behavior**: Because accepted tasks must fail on the base repository and pass after the solution diff, `refactor` and `performance_fix` variation slots frequently materialize as testable behavior/API enhancements (sorting, `summary` fields, or paginated endpoints) on compact repos.
- **Mutation scores sit near the 60% gate**: Accepted Gemini tasks scored between `60.6%` and `76.0%` (`60.7%–67.7%` on `notes_api`), while borderline test suites such as `notes_api` `task_004` (`57.9%`) were rejected; tasks right above the line such as `task_002` (`60.7%`) can be sensitive to ~1–2 point `mutmut` variance on fresh, uncached runs.
- **Free-tier API quotas limit large live runs**: Models such as `gemini-4-hydrogen` and `gemini-3-flash` cap at `20 requests/day` on Google AI Studio Free Tier, whereas one 10-task pipeline run requires ~30–40 requests. Use `--model gemini-3.1-flash-lite` for live runs or replay `.taskgen_cache/`.
- **Small local models vs. Gemini**: Early live probes with local `qwen2.5-coder-7b-instruct` (via LM Studio on 8 GB VRAM) yielded `0/3` and `0/2` accepted tasks due to slow inference plus patch/test generation errors, compared to **6/10** (`60.0%`) on `shop_app` and **3/5** (`60.0%`) on zero-fixture `notes_api` with `gemini-3.1-flash-lite`.
- **Mutation testing runtime & scope**: `mutmut` runs per mutant inside Linux Docker containers with strict UTF-8 stdio decoding (`PYTHONUTF8=1`, `errors="replace"`), rejecting Docker tasks with `MUTATION_RUN_FAILED` if `mutmut` fails rather than silently skipping; `--sandbox-mode local` skips mutation scoring on Windows (`mutmut` 2.x requires POSIX `fork()`), and the current AST parser and runner target Python + `pytest` repositories.

---

## Use Cases

1. **Coding Agent Evaluation Benchmarks**: Produce contamination-resistant, execution-verified tasks with per-requirement test traceability and empirical baseline difficulty scores.
2. **RLVR / SFT Training Data**: Export self-contained `(task.md, base_commit, tests/, Dockerfile)` environments with verified `solution.patch` trajectories and dense pass/fail verification rewards.
3. **Regression & Spec Coverage Audits**: Identify under-tested product requirements via `mutmut` mutation scores and `report.html`.
