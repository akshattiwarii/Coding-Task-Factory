"""Unit tests for the AST-based repository analyzer."""

from __future__ import annotations

from pathlib import Path

from taskgen.analyzer import analyze_repo

SHOP_APP = Path(__file__).resolve().parents[1] / "examples" / "shop_app"


def test_analyze_shop_app_extracts_modules_routes_and_entities(tmp_path: Path):
    out_file = tmp_path / "repo_map.json"
    repo_map = analyze_repo(SHOP_APP, output_file=out_file)

    assert out_file.exists()
    assert repo_map.repo_name == "shop_app"
    assert repo_map.python_files == 5
    assert repo_map.total_loc > 200
    assert "flask==3.1.0" in repo_map.dependencies

    route_paths = {r.path for m in repo_map.modules for r in m.routes}
    assert "/products" in route_paths
    assert "/cart/<int:user_id>/items" in route_paths
    assert "/orders/<int:order_id>/cancel" in route_paths

    for entity in ("cart", "order", "product", "user"):
        assert entity in repo_map.domain_entities

    assert any("test_shop_app.py::test_health" in t for t in repo_map.existing_tests)
