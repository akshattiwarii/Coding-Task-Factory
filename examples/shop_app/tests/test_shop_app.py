"""Existing baseline tests for the Flask shop application."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


@pytest.fixture()
def client():
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_list_products_and_filter(client):
    all_resp = client.get("/products")
    assert all_resp.status_code == 200
    assert len(all_resp.get_json()["products"]) == 4

    elec_resp = client.get("/products?category=electronics")
    assert elec_resp.status_code == 200
    assert len(elec_resp.get_json()["products"]) == 2


def test_create_and_fetch_user(client):
    resp = client.post("/users", json={"username": "charlie", "email": "c@example.com"})
    assert resp.status_code == 201
    user_id = resp.get_json()["id"]

    get_resp = client.get(f"/users/{user_id}")
    assert get_resp.status_code == 200
    assert get_resp.get_json()["username"] == "charlie"


def test_cart_add_and_remove(client):
    add_resp = client.post("/cart/1/items", json={"product_id": 1, "quantity": 2})
    assert add_resp.status_code == 200
    assert add_resp.get_json()["total_items"] == 2

    cart_resp = client.get("/cart/1")
    assert cart_resp.status_code == 200
    assert cart_resp.get_json()["total_cents"] == 17800

    del_resp = client.delete("/cart/1/items/1")
    assert del_resp.status_code == 200
    assert del_resp.get_json()["total_items"] == 0


def test_create_order_decrements_stock_and_clears_cart(client):
    client.post("/cart/1/items", json={"product_id": 2, "quantity": 3})
    order_resp = client.post("/orders", json={"user_id": 1})
    assert order_resp.status_code == 201
    order = order_resp.get_json()
    assert order["total_cents"] == 10500
    assert order["status"] == "confirmed"

    prod_resp = client.get("/products/2")
    assert prod_resp.get_json()["stock"] == 22

    cart_resp = client.get("/cart/1")
    assert cart_resp.get_json()["total_items"] == 0


def test_cancel_order_restores_stock(client):
    client.post("/cart/1/items", json={"product_id": 3, "quantity": 5})
    order_id = client.post("/orders", json={"user_id": 1}).get_json()["id"]

    cancel_resp = client.post(f"/orders/{order_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.get_json()["status"] == "cancelled"

    prod_resp = client.get("/products/3")
    assert prod_resp.get_json()["stock"] == 40
