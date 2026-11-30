"""Flask HTTP routes for the shop application."""

from __future__ import annotations

from dataclasses import asdict

from flask import Blueprint, current_app, jsonify, request
from store import ShopError, ShopStore

api_bp = Blueprint("shop_api", __name__)


def _store() -> ShopStore:
    return current_app.config["SHOP_STORE"]


@api_bp.errorhandler(ShopError)
def handle_shop_error(err: ShopError):
    """Return structured JSON for domain errors."""
    return jsonify({"error": err.message}), err.status_code


@api_bp.get("/health")
def health():
    """Health check endpoint."""
    return jsonify({"status": "ok"}), 200


@api_bp.get("/products")
def list_products():
    """List catalog products with optional category filter."""
    category = request.args.get("category")
    products = _store().list_products(category=category)
    return jsonify({"products": [asdict(p) for p in products]}), 200


@api_bp.get("/products/<int:product_id>")
def get_product(product_id: int):
    """Retrieve a single product."""
    product = _store().get_product(product_id)
    return jsonify(asdict(product)), 200


@api_bp.post("/users")
def create_user():
    """Register a new user account."""
    payload = request.get_json(silent=True) or {}
    user = _store().create_user(
        username=payload.get("username", ""),
        email=payload.get("email", ""),
        tier=payload.get("tier", "standard"),
    )
    return jsonify(asdict(user)), 201


@api_bp.get("/users/<int:user_id>")
def get_user(user_id: int):
    """Retrieve user profile."""
    user = _store().get_user(user_id)
    return jsonify(asdict(user)), 200


@api_bp.get("/cart/<int:user_id>")
def get_cart(user_id: int):
    """Retrieve user's shopping cart and calculated total."""
    store = _store()
    cart = store.get_cart(user_id)
    items = [
        {"product_id": item.product_id, "quantity": item.quantity}
        for item in cart.items.values()
    ]
    return jsonify(
        {
            "user_id": cart.user_id,
            "items": items,
            "total_items": cart.total_items(),
            "total_cents": store.calculate_cart_total(cart),
        }
    ), 200


@api_bp.post("/cart/<int:user_id>/items")
def add_cart_item(user_id: int):
    """Add an item to user's shopping cart."""
    payload = request.get_json(silent=True) or {}
    product_id = payload.get("product_id")
    quantity = payload.get("quantity", 1)
    if not isinstance(product_id, int) or not isinstance(quantity, int):
        return jsonify({"error": "product_id and quantity must be integers"}), 400
    cart = _store().add_to_cart(user_id, product_id, quantity)
    return jsonify({"user_id": cart.user_id, "total_items": cart.total_items()}), 200


@api_bp.delete("/cart/<int:user_id>/items/<int:product_id>")
def remove_cart_item(user_id: int, product_id: int):
    """Remove an item from user's shopping cart."""
    cart = _store().remove_from_cart(user_id, product_id)
    return jsonify({"user_id": cart.user_id, "total_items": cart.total_items()}), 200


@api_bp.post("/orders")
def create_order():
    """Place an order from user's current cart."""
    payload = request.get_json(silent=True) or {}
    user_id = payload.get("user_id")
    if not isinstance(user_id, int):
        return jsonify({"error": "user_id must be an integer"}), 400
    order = _store().create_order(user_id)
    return jsonify(asdict(order)), 201


@api_bp.get("/orders/<int:order_id>")
def get_order(order_id: int):
    """Fetch an order by ID."""
    order = _store().get_order(order_id)
    return jsonify(asdict(order)), 200


@api_bp.post("/orders/<int:order_id>/cancel")
def cancel_order(order_id: int):
    """Cancel an existing confirmed order."""
    order = _store().cancel_order(order_id)
    return jsonify(asdict(order)), 200
