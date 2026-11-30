"""Generate a self-contained static report.html dashboard from PipelineReport."""

from __future__ import annotations

import html
from collections import Counter
from pathlib import Path

from taskgen.schemas import PipelineReport


def _bar_svg(items: list[tuple[str, int, str]]) -> str:
    if not items:
        return "<p class='muted'>No data recorded.</p>"
    max_val = max((v for _, v, _ in items), default=1) or 1
    rows = []
    y = 10
    for label, val, color in items:
        width = max(4, int((val / max_val) * 260))
        safe_label = html.escape(label)
        rows.append(
            f'<text x="0" y="{y + 14}" fill="#cbd5e1" font-size="12">{safe_label}</text>'
            f'<rect x="170" y="{y + 2}" width="{width}" height="16" rx="4" fill="{color}"/>'
            f'<text x="{178 + width}" y="{y + 14}" fill="#e2e8f0" font-size="12">{val}</text>'
        )
        y += 28
    return f'<svg width="480" height="{y + 6}" role="img">{"".join(rows)}</svg>'


def generate_html_report(report: PipelineReport, output_path: Path) -> Path:
    """Render report.html summarizing acceptance, rejections, mutation, diversity, traceability."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    diff_counts = Counter(t.difficulty.value for t in report.accepted_tasks)
    flaky_count = sum(1 for t in report.accepted_tasks if not t.flakiness_passed)
    mut_scores = [t.mutation_score for t in report.accepted_tasks if t.mutation_score is not None]
    avg_mut = f"{(sum(mut_scores) / len(mut_scores)):.1%}" if mut_scores else "N/A"

    rej_bars = _bar_svg(
        [(k, v, "#f87171") for k, v in sorted(report.rejection_counts.items())]
    )
    diff_bars = _bar_svg(
        [
            ("easy", diff_counts.get("easy", 0), "#34d399"),
            ("medium", diff_counts.get("medium", 0), "#60a5fa"),
            ("hard", diff_counts.get("hard", 0), "#fbbf24"),
        ]
    )

    diversity_rows = "\n".join(
        "<tr>"
        f"<td>{html.escape(c.task_type.value)}</td>"
        f"<td>{html.escape(c.domain_entity)}</td>"
        f"<td>{html.escape(c.difficulty.value)}</td>"
        f"<td>{c.count}</td>"
        "</tr>"
        for c in report.diversity_matrix
    ) or "<tr><td colspan='4' class='muted'>No accepted tasks</td></tr>"

    task_rows_list: list[str] = []
    trace_rows_list: list[str] = []
    for task in report.accepted_tasks:
        mut_txt = f"{task.mutation_score:.1%}" if task.mutation_score is not None else "skipped"
        cal_txt = (
            f"{task.baseline_solve_rate:.0%}" if task.baseline_solve_rate is not None else "N/A"
        )
        task_rows_list.append(
            "<tr>"
            f"<td><code>{html.escape(task.task_id)}</code></td>"
            f"<td>{html.escape(task.task_type.value)}</td>"
            f"<td>{html.escape(task.domain_entity)}</td>"
            f"<td>{html.escape(task.difficulty.value)}</td>"
            f"<td>{task.repeat_runs}x {'PASS' if task.flakiness_passed else 'FLAKY'}</td>"
            f"<td>{mut_txt}</td>"
            f"<td>{cal_txt}</td>"
            "</tr>"
        )
        for row in task.traceability:
            tests_joined = ", ".join(row.test_ids) or "NONE"
            badge = (
                "<span class='badge ok'>COVERED</span>"
                if row.covered
                else "<span class='badge err'>MISSING</span>"
            )
            trace_rows_list.append(
                "<tr>"
                f"<td><code>{html.escape(task.task_id)}</code></td>"
                f"<td><code>{html.escape(row.requirement_id)}</code></td>"
                f"<td>{html.escape(row.description)}</td>"
                f"<td><code>{html.escape(tests_joined)}</code></td>"
                f"<td>{badge}</td>"
                "</tr>"
            )

    rejection_rows = "\n".join(
        "<tr>"
        f"<td><code>{html.escape(r.task_id)}</code></td>"
        f"<td>{html.escape(r.task_type.value)}</td>"
        f"<td><span class='badge err'>{html.escape(r.reason_code.value)}</span></td>"
        f"<td>{r.retries_used}</td>"
        f"<td>{html.escape(r.detail[:180])}</td>"
        "</tr>"
        for r in report.rejections
    ) or "<tr><td colspan='5' class='muted'>No rejections recorded</td></tr>"

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>taskgen Report — {html.escape(report.repo_name)}</title>
  <style>
    body {{
      font-family: system-ui, -apple-system, sans-serif;
      background: #0f172a; color: #e2e8f0; margin: 0; padding: 32px;
    }}
    h1, h2 {{ color: #f8fafc; margin-top: 28px; }}
    .grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 16px; margin: 20px 0;
    }}
    .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 16px; }}
    .metric {{ font-size: 28px; font-weight: 700; color: #38bdf8; margin-top: 6px; }}
    .muted {{ color: #94a3b8; font-size: 13px; }}
    table {{
      width: 100%; border-collapse: collapse; margin-top: 12px;
      background: #1e293b; border-radius: 8px; overflow: hidden;
    }}
    th, td {{
      padding: 10px 12px; text-align: left; border-bottom: 1px solid #334155; font-size: 14px;
    }}
    th {{ background: #0f172a; color: #94a3b8; text-transform: uppercase; font-size: 12px; }}
    code {{
      background: #0f172a; padding: 2px 6px; border-radius: 4px;
      font-size: 12px; color: #7dd3fc;
    }}
    .badge {{ padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }}
    .badge.ok {{ background: #064e3b; color: #6ee7b7; }}
    .badge.err {{ background: #7f1d1d; color: #fca5a5; }}
    .charts {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 16px;
    }}
  </style>
</head>
<body>
  <h1>taskgen Verification Report</h1>
  <p class="muted">
    Repository: <code>{html.escape(report.repo_name)}</code> | Seed: <code>{report.seed}</code>
  </p>

  <div class="grid">
    <div class="card">
      <div class="muted">Generated</div><div class="metric">{report.total_generated}</div>
    </div>
    <div class="card">
      <div class="muted">Accepted</div><div class="metric">{report.total_accepted}</div>
    </div>
    <div class="card">
      <div class="muted">Acceptance Rate</div>
      <div class="metric">{report.acceptance_rate:.1%}</div>
    </div>
    <div class="card">
      <div class="muted">Avg Mutation Score</div><div class="metric">{avg_mut}</div>
    </div>
    <div class="card">
      <div class="muted">Flaky Tasks</div><div class="metric">{flaky_count}</div>
    </div>
  </div>

  <div class="charts">
    <div class="card"><h2>Difficulty Distribution</h2>{diff_bars}</div>
    <div class="card"><h2>Rejection Reasons</h2>{rej_bars}</div>
  </div>

  <h2>Accepted Task Bundles</h2>
  <table>
    <thead>
      <tr>
        <th>Task ID</th><th>Type</th><th>Entity</th><th>Difficulty</th>
        <th>Flakiness</th><th>Mutation Score</th><th>Baseline Solve Rate</th>
      </tr>
    </thead>
    <tbody>{"".join(task_rows_list) or "<tr><td colspan='7' class='muted'>None</td></tr>"}</tbody>
  </table>

  <h2>Diversity Matrix (Type × Entity × Difficulty)</h2>
  <table>
    <thead>
      <tr><th>Task Type</th><th>Domain Entity</th><th>Difficulty</th><th>Count</th></tr>
    </thead>
    <tbody>{diversity_rows}</tbody>
  </table>

  <h2>Requirement-to-Test Traceability</h2>
  <table>
    <thead>
      <tr><th>Task ID</th><th>Req</th><th>Description</th><th>Tests</th><th>Status</th></tr>
    </thead>
    <tbody>{"".join(trace_rows_list) or "<tr><td colspan='5' class='muted'>None</td></tr>"}</tbody>
  </table>

  <h2>Rejections Log</h2>
  <table>
    <thead>
      <tr><th>Task ID</th><th>Type</th><th>Reason</th><th>Retries</th><th>Detail</th></tr>
    </thead>
    <tbody>{rejection_rows}</tbody>
  </table>
</body>
</html>
"""
    output_path.write_text(html_doc, encoding="utf-8")
    return output_path
