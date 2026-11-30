"""Built-in deterministic task, solution, and spec-only test synthesizer (no Claude needed)."""

from __future__ import annotations

import json
import re

from taskgen.schemas import TaskType

# ---------------------------------------------------------------------------
# Curated multi-type tasks for shop_app
# ---------------------------------------------------------------------------

_SHOP_SPECS: list[dict] = [
    {
        "id": "task_001_cart_discount",
        "title": "Add promo code discount support to cart and order checkout",
        "task_type": TaskType.ADD_FEATURE.value,
        "domain_entity": "cart",
        "difficulty": "medium",
        "requirements": [
            {
                "id": "R1",
                "description": (
                    "Users can apply a promo code (SAVE10 for 10% off or SAVE20 for 20% off) "
                    "to their shopping cart via POST /cart/<user_id>/promo."
                ),
                "acceptance_criteria": (
                    "POST /cart/<user_id>/promo returns 200 with discount_percent for valid "
                    "codes and 400 for invalid codes."
                ),
            },
            {
                "id": "R2",
                "description": (
                    "GET /cart/<user_id> and POST /orders reflect the applied promo discount "
                    "using integer floor division, and reset promo_code after order creation."
                ),
                "acceptance_criteria": (
                    "GET /cart/<user_id> includes discount_cents and discounted total_cents; "
                    "POST /orders creates order with discounted total_cents and resets promo."
                ),
            },
        ],
        "acceptance_criteria": [
            "POST /cart/<user_id>/promo validates SAVE10 and SAVE20.",
            "GET /cart/<user_id> returns discount_cents and discounted total_cents.",
            "POST /orders applies discount to total_cents and clears cart promo.",
        ],
        "files_likely_touched": ["models.py", "store.py", "routes.py"],
        "constraints": [
            "Keep existing cart and order endpoints backwards compatible without promo.",
            "Compute discounts in integer cents using floor division.",
        ],
    },
    {
        "id": "task_002_order_history",
        "title": "Add user order history endpoint with optional status filter",
        "task_type": TaskType.ADD_ENDPOINT.value,
        "domain_entity": "order",
        "difficulty": "easy",
        "requirements": [
            {
                "id": "R1",
                "description": (
                    "Expose GET /users/<user_id>/orders returning all orders belonging to that "
                    "user sorted by ascending order id."
                ),
                "acceptance_criteria": (
                    "GET /users/<user_id>/orders returns 200 with {'orders': [...]} for valid "
                    "user and 404 if user does not exist."
                ),
            },
            {
                "id": "R2",
                "description": (
                    "Support optional ?status=confirmed|cancelled query parameter to filter "
                    "returned orders."
                ),
                "acceptance_criteria": (
                    "GET /users/<user_id>/orders?status=cancelled returns only cancelled orders."
                ),
            },
        ],
        "acceptance_criteria": [
            "GET /users/<user_id>/orders returns 404 for unknown user.",
            "Optional status query param filters user orders accurately.",
        ],
        "files_likely_touched": ["store.py", "routes.py"],
        "constraints": [
            "Return 400 if status filter is not one of confirmed or cancelled.",
        ],
    },
    {
        "id": "task_003_product_validation",
        "title": "Add strict input validation and POST /products creation endpoint",
        "task_type": TaskType.ADD_VALIDATION.value,
        "domain_entity": "product",
        "difficulty": "medium",
        "requirements": [
            {
                "id": "R1",
                "description": (
                    "Expose POST /products accepting name, category, price_cents, and stock, "
                    "rejecting blank names, empty categories, non-positive price_cents, or "
                    "negative stock with HTTP 400."
                ),
                "acceptance_criteria": (
                    "Valid payload returns HTTP 201 with created product JSON; invalid payloads "
                    "return HTTP 400 with error field."
                ),
            },
            {
                "id": "R2",
                "description": (
                    "ShopStore.add_product trims whitespace from name/category and rejects "
                    "duplicate product names case-insensitively with HTTP 409."
                ),
                "acceptance_criteria": (
                    "Creating a product with an existing name (case-insensitive) returns 409."
                ),
            },
        ],
        "acceptance_criteria": [
            "POST /products validates name, category, price_cents > 0, and stock >= 0.",
            "Duplicate product names return HTTP 409.",
        ],
        "files_likely_touched": ["store.py", "routes.py"],
        "constraints": [
            "Default seeded products must continue to load without errors.",
        ],
    },
    {
        "id": "task_004_weak_test_candidate",
        "title": "Add product stock audit helper (weak test rejection demo)",
        "task_type": TaskType.REFACTOR.value,
        "domain_entity": "product",
        "difficulty": "easy",
        "requirements": [
            {
                "id": "R1",
                "description": (
                    "Expose GET /health with optional verbose flag returning ok status."
                ),
                "acceptance_criteria": "GET /health returns 200 and status ok.",
            },
        ],
        "acceptance_criteria": ["GET /health returns 200."],
        "files_likely_touched": ["routes.py"],
        "constraints": ["Backwards compatible /health response."],
    },
    {
        "id": "task_005_order_bulk_lookup",
        "title": "Optimize product search endpoint with price range and pagination",
        "task_type": TaskType.PERFORMANCE_FIX.value,
        "domain_entity": "product",
        "difficulty": "hard",
        "requirements": [
            {
                "id": "R1",
                "description": (
                    "GET /products supports optional min_price and max_price integer cent "
                    "filters, returning HTTP 400 if min_price > max_price."
                ),
                "acceptance_criteria": (
                    "Filtered products fall within [min_price, max_price] inclusive; inverted "
                    "bounds return 400."
                ),
            },
            {
                "id": "R2",
                "description": (
                    "GET /products supports limit and offset query parameters and includes "
                    "total_count in the JSON payload."
                ),
                "acceptance_criteria": (
                    "Response JSON contains products slice and total_count of matching items."
                ),
            },
        ],
        "acceptance_criteria": [
            "Price filtering and pagination work together cleanly.",
            "total_count reflects total matches before limit/offset slicing.",
        ],
        "files_likely_touched": ["store.py", "routes.py"],
        "constraints": ["Keep GET /products without query params backwards compatible."],
    },
    {
        "id": "task_006_fix_cart_update_qty",
        "title": "Add cart item quantity update endpoint with stock boundary checks",
        "task_type": TaskType.FIX_INJECTED_BUG.value,
        "domain_entity": "cart",
        "difficulty": "medium",
        "requirements": [
            {
                "id": "R1",
                "description": (
                    "Expose PUT /cart/<user_id>/items/<product_id> to set exact item quantity, "
                    "removing the item when quantity == 0 and rejecting negative quantity with 400."
                ),
                "acceptance_criteria": (
                    "PUT with quantity=0 deletes the item; quantity < 0 returns 400."
                ),
            },
            {
                "id": "R2",
                "description": (
                    "Reject quantities exceeding product.stock with HTTP 409."
                ),
                "acceptance_criteria": (
                    "PUT with quantity > stock returns 409 and leaves cart unchanged."
                ),
            },
        ],
        "acceptance_criteria": [
            "PUT /cart/<user_id>/items/<product_id> updates, removes, or validates stock.",
        ],
        "files_likely_touched": ["store.py", "routes.py"],
        "constraints": ["Existing add/remove cart endpoints remain unchanged."],
    },
    {
        "id": "task_007_user_email_lookup",
        "title": "Prevent duplicate user email registration and add email normalization",
        "task_type": TaskType.ADD_VALIDATION.value,
        "domain_entity": "user",
        "difficulty": "easy",
        "requirements": [
            {
                "id": "R1",
                "description": (
                    "Normalize user emails to lowercase trimmed strings during registration."
                ),
                "acceptance_criteria": "POST /users stores email lowercased and trimmed.",
            },
            {
                "id": "R2",
                "description": (
                    "Reject duplicate email registrations case-insensitively with HTTP 409."
                ),
                "acceptance_criteria": "POST /users with an existing email returns 409.",
            },
        ],
        "acceptance_criteria": [
            "Emails normalized to lowercase and deduplicated case-insensitively.",
        ],
        "files_likely_touched": ["store.py"],
        "constraints": ["Existing alice and bob seeded users remain intact."],
    },
    {
        "id": "task_008_cart_discount_duplicate",
        "title": "Add promo code discount support to cart and checkout",
        "task_type": TaskType.ADD_FEATURE.value,
        "domain_entity": "cart",
        "difficulty": "medium",
        "requirements": [
            {
                "id": "R1",
                "description": (
                    "Users can apply a promo code (SAVE10 for 10% off or SAVE20 for 20% off) "
                    "to their shopping cart via POST /cart/<user_id>/promo."
                ),
                "acceptance_criteria": (
                    "POST /cart/<user_id>/promo returns 200 for valid codes and 400 otherwise."
                ),
            },
            {
                "id": "R2",
                "description": (
                    "GET /cart/<user_id> and POST /orders reflect applied promo discount "
                    "using integer floor division and clear promo after checkout."
                ),
                "acceptance_criteria": (
                    "Order total_cents reflects discount and resets cart promo."
                ),
            },
        ],
        "acceptance_criteria": [
            "POST /cart/<user_id>/promo validates SAVE10 and SAVE20.",
        ],
        "files_likely_touched": ["models.py", "store.py", "routes.py"],
        "constraints": ["Compute discounts in integer cents."],
    },
]

_SHOP_SOLUTIONS: dict[str, dict] = {
    "task_001_cart_discount": {
        "files_modified": ["models.py", "store.py", "routes.py"],
        "summary": "Add promo_code field to Cart and discount calculation on checkout.",
        "diff": """--- a/models.py
+++ b/models.py
@@ -26,6 +26,7 @@
 
     user_id: int
     items: dict[int, CartItem] = field(default_factory=dict)
+    promo_code: str | None = None
 
     def total_items(self) -> int:
         \"\"\"Return total unit count across all cart items.\"\"\"
--- a/store.py
+++ b/store.py
@@ -15,6 +15,11 @@
 class ShopStore:
     \"\"\"Deterministic in-memory repository for users, products, carts, and orders.\"\"\"
 
+    PROMO_CODES: dict[str, int] = {
+        "SAVE10": 10,
+        "SAVE20": 20,
+    }
+
     def __init__(self, seed_defaults: bool = True) -> None:
         self.users: dict[int, User] = {}
         self.products: dict[int, Product] = {}
@@ -106,12 +111,32 @@
         del cart.items[product_id]
         return cart
 
+    def apply_promo_code(self, user_id: int, code: str) -> tuple[Cart, int]:
+        \"\"\"Validate and attach a promo code to the user's cart.\"\"\"
+        cart = self.get_cart(user_id)
+        normalized = code.strip().upper()
+        if normalized not in self.PROMO_CODES:
+            raise ShopError(f"Invalid promo code: {code}", 400)
+        cart.promo_code = normalized
+        return cart, self.PROMO_CODES[normalized]
+
+    def calculate_cart_discount(self, cart: Cart) -> int:
+        \"\"\"Compute discount in integer cents for the cart's active promo code.\"\"\"
+        if not cart.promo_code or cart.promo_code not in self.PROMO_CODES:
+            return 0
+        subtotal = sum(
+            self.get_product(item.product_id).price_cents * item.quantity
+            for item in cart.items.values()
+        )
+        return (subtotal * self.PROMO_CODES[cart.promo_code]) // 100
+
     def calculate_cart_total(self, cart: Cart) -> int:
-        \"\"\"Compute total price in cents for all items in a cart.\"\"\"
+        \"\"\"Compute total price in cents for all items in a cart after promo discount.\"\"\"
         total = 0
         for item in cart.items.values():
             product = self.get_product(item.product_id)
             total += product.price_cents * item.quantity
-        return total
+        return max(0, total - self.calculate_cart_discount(cart))
 
     def create_order(self, user_id: int) -> Order:
         \"\"\"Convert user's cart into a confirmed order and deduct inventory.\"\"\"
@@ -134,7 +159,8 @@
         for item in order_items:
             self.products[item.product_id].stock -= item.quantity
 
-        total_cents = sum(oi.subtotal_cents for oi in order_items)
+        subtotal_cents = sum(oi.subtotal_cents for oi in order_items)
+        total_cents = max(0, subtotal_cents - self.calculate_cart_discount(cart))
         order = Order(
             id=self._next_order_id,
             user_id=user_id,
@@ -144,6 +170,7 @@
         )
         self.orders[order.id] = order
         self._next_order_id += 1
         cart.items.clear()
+        cart.promo_code = None
         return order
--- a/routes.py
+++ b/routes.py
@@ -63,6 +63,8 @@
         {
             "user_id": cart.user_id,
             "items": items,
             "total_items": cart.total_items(),
+            "promo_code": cart.promo_code,
+            "discount_cents": store.calculate_cart_discount(cart),
             "total_cents": store.calculate_cart_total(cart),
         }
     ), 200
@@ -79,6 +81,18 @@
     return jsonify({"user_id": cart.user_id, "total_items": cart.total_items()}), 200
 
 
+@api_bp.post("/cart/<int:user_id>/promo")
+def apply_promo(user_id: int):
+    \"\"\"Apply a promo discount code to a user's shopping cart.\"\"\"
+    payload = request.get_json(silent=True) or {}
+    code = payload.get("code")
+    if not isinstance(code, str) or not code.strip():
+        return jsonify({"error": "code must be a non-empty string"}), 400
+    cart, pct = _store().apply_promo_code(user_id, code)
+    return jsonify(
+        {"user_id": cart.user_id, "promo_code": cart.promo_code, "discount_percent": pct}
+    ), 200
+
+
 @api_bp.delete("/cart/<int:user_id>/items/<int:product_id>")
 def remove_cart_item(user_id: int, product_id: int):
     \"\"\"Remove an item from user's shopping cart.\"\"\"
""",
    },
    "task_002_order_history_a1": {
        "files_modified": ["store.py", "routes.py"],
        "summary": "Initial attempt missing status validation.",
        "diff": """--- a/store.py
+++ b/store.py
@@ -156,6 +156,12 @@
         if order is None:
             raise ShopError(f"Order {order_id} not found", 404)
         return order
+
+    def list_user_orders(self, user_id: int, status: str | None = None) -> list[Order]:
+        \"\"\"List orders for a user.\"\"\"
+        self.get_user(user_id)
+        orders = [o for o in self.orders.values() if o.user_id == user_id]
+        return sorted(orders, key=lambda o: o.id)
 
     def cancel_order(self, order_id: int) -> Order:
         \"\"\"Cancel a confirmed order and restore product stock.\"\"\"
--- a/routes.py
+++ b/routes.py
@@ -111,6 +111,14 @@
     return jsonify(asdict(order)), 200
 
 
+@api_bp.get("/users/<int:user_id>/orders")
+def list_user_orders(user_id: int):
+    \"\"\"List orders belonging to a user.\"\"\"
+    status = request.args.get("status")
+    orders = _store().list_user_orders(user_id, status=status)
+    return jsonify({"orders": [asdict(o) for o in orders]}), 200
+
+
 @api_bp.post("/orders/<int:order_id>/cancel")
 def cancel_order(order_id: int):
     \"\"\"Cancel an existing confirmed order.\"\"\"
""",
    },
    "task_002_order_history": {
        "files_modified": ["store.py", "routes.py"],
        "summary": "Add list_user_orders with status validation and GET /users/<id>/orders route.",
        "diff": """--- a/store.py
+++ b/store.py
@@ -156,6 +156,17 @@
         if order is None:
             raise ShopError(f"Order {order_id} not found", 404)
         return order
+
+    def list_user_orders(self, user_id: int, status: str | None = None) -> list[Order]:
+        \"\"\"List orders for a user, optionally filtered by status.\"\"\"
+        self.get_user(user_id)
+        if status is not None and status not in {"confirmed", "cancelled"}:
+            raise ShopError(f"Invalid order status: {status}", 400)
+        orders = [o for o in self.orders.values() if o.user_id == user_id]
+        if status is not None:
+            orders = [o for o in orders if o.status == status]
+        return sorted(orders, key=lambda o: o.id)
 
     def cancel_order(self, order_id: int) -> Order:
         \"\"\"Cancel a confirmed order and restore product stock.\"\"\"
--- a/routes.py
+++ b/routes.py
@@ -111,6 +111,14 @@
     return jsonify(asdict(order)), 200
 
 
+@api_bp.get("/users/<int:user_id>/orders")
+def list_user_orders(user_id: int):
+    \"\"\"List orders belonging to a user with optional status filter.\"\"\"
+    status = request.args.get("status")
+    orders = _store().list_user_orders(user_id, status=status)
+    return jsonify({"orders": [asdict(o) for o in orders]}), 200
+
+
 @api_bp.post("/orders/<int:order_id>/cancel")
 def cancel_order(order_id: int):
     \"\"\"Cancel an existing confirmed order.\"\"\"
""",
    },
    "task_003_product_validation": {
        "files_modified": ["store.py", "routes.py"],
        "summary": "Enforce strict product validation and add POST /products endpoint.",
        "diff": """--- a/store.py
+++ b/store.py
@@ -47,13 +47,20 @@
     def add_product(self, name: str, category: str, price_cents: int, stock: int) -> Product:
         \"\"\"Create and store a catalog product.\"\"\"
-        if price_cents < 0 or stock < 0:
-            raise ShopError("Price and stock must be non-negative", 400)
+        clean_name = name.strip() if isinstance(name, str) else ""
+        clean_cat = category.strip() if isinstance(category, str) else ""
+        if not clean_name or not clean_cat:
+            raise ShopError("Product name and category must be non-empty", 400)
+        if price_cents <= 0 or stock < 0:
+            raise ShopError("Price must be positive and stock must be non-negative", 400)
+        for existing in self.products.values():
+            if existing.name.lower() == clean_name.lower():
+                raise ShopError(f"Product '{clean_name}' already exists", 409)
         product = Product(
             id=self._next_product_id,
-            name=name,
-            category=category,
+            name=clean_name,
+            category=clean_cat,
             price_cents=price_cents,
             stock=stock,
         )
--- a/routes.py
+++ b/routes.py
@@ -28,6 +28,21 @@
     return jsonify({"products": [asdict(p) for p in products]}), 200
 
 
+@api_bp.post("/products")
+def create_product():
+    \"\"\"Create a new catalog product with validation.\"\"\"
+    payload = request.get_json(silent=True) or {}
+    name = payload.get("name")
+    category = payload.get("category")
+    price_cents = payload.get("price_cents")
+    stock = payload.get("stock")
+    if not isinstance(price_cents, int) or not isinstance(stock, int):
+        return jsonify({"error": "price_cents and stock must be integers"}), 400
+    product = _store().add_product(name, category, price_cents, stock)
+    return jsonify(asdict(product)), 201
+
+
 @api_bp.get("/products/<int:product_id>")
 def get_product(product_id: int):
     \"\"\"Retrieve a single product.\"\"\"
""",
    },
    "task_004_weak_test_candidate": {
        "files_modified": ["routes.py"],
        "summary": "Add verbose query parameter to /health.",
        "diff": """--- a/routes.py
+++ b/routes.py
@@ -18,7 +18,9 @@
 @api_bp.get("/health")
 def health():
     \"\"\"Health check endpoint.\"\"\"
-    return jsonify({"status": "ok"}), 200
+    if request.args.get("verbose") == "1":
+        return jsonify({"status": "ok", "service": "shop_app"}), 200
+    return jsonify({"status": "ok"}), 200
 """,
    },
    "task_005_order_bulk_lookup": {
        "files_modified": ["store.py", "routes.py"],
        "summary": "Add price range filtering and pagination to list_products.",
        "diff": """--- a/store.py
+++ b/store.py
@@ -59,11 +59,23 @@
         self._next_product_id += 1
         return product
 
-    def list_products(self, category: str | None = None) -> list[Product]:
-        \"\"\"List catalog products, optionally filtered by category.\"\"\"
+    def list_products(
+        self,
+        category: str | None = None,
+        min_price: int | None = None,
+        max_price: int | None = None,
+    ) -> list[Product]:
+        \"\"\"List catalog products with optional category and price range filters.\"\"\"
+        if min_price is not None and max_price is not None and min_price > max_price:
+            raise ShopError("min_price cannot exceed max_price", 400)
         products = list(self.products.values())
         if category:
             products = [p for p in products if p.category == category]
+        if min_price is not None:
+            products = [p for p in products if p.price_cents >= min_price]
+        if max_price is not None:
+            products = [p for p in products if p.price_cents <= max_price]
         return products
 
     def get_product(self, product_id: int) -> Product:
--- a/routes.py
+++ b/routes.py
@@ -23,9 +23,23 @@
 @api_bp.get("/products")
 def list_products():
     \"\"\"List catalog products with optional category filter.\"\"\"
     category = request.args.get("category")
-    products = _store().list_products(category=category)
-    return jsonify({"products": [asdict(p) for p in products]}), 200
+    try:
+        min_price = int(request.args["min_price"]) if "min_price" in request.args else None
+        max_price = int(request.args["max_price"]) if "max_price" in request.args else None
+        limit = int(request.args["limit"]) if "limit" in request.args else None
+        offset = int(request.args.get("offset", 0))
+    except ValueError:
+        return jsonify({"error": "Numeric query parameters must be integers"}), 400
+    if offset < 0 or (limit is not None and limit < 0):
+        return jsonify({"error": "offset and limit must be non-negative"}), 400
+    products = _store().list_products(
+        category=category, min_price=min_price, max_price=max_price
+    )
+    total_count = len(products)
+    sliced = products[offset : offset + limit] if limit is not None else products[offset:]
+    return jsonify({"products": [asdict(p) for p in sliced], "total_count": total_count}), 200
 """,
    },
    "task_006_fix_cart_update_qty": {
        "files_modified": ["store.py", "routes.py"],
        "summary": "Add set_cart_item_quantity and PUT /cart/<user_id>/items/<product_id>.",
        "diff": """--- a/store.py
+++ b/store.py
@@ -106,6 +106,19 @@
         del cart.items[product_id]
         return cart
 
+    def set_cart_item_quantity(self, user_id: int, product_id: int, quantity: int) -> Cart:
+        \"\"\"Set exact quantity for a cart item or remove if quantity is zero.\"\"\"
+        if quantity < 0:
+            raise ShopError("Quantity cannot be negative", 400)
+        cart = self.get_cart(user_id)
+        product = self.get_product(product_id)
+        if quantity == 0:
+            cart.items.pop(product_id, None)
+            return cart
+        if quantity > product.stock:
+            raise ShopError("Insufficient stock for requested quantity", 409)
+        cart.items[product_id] = CartItem(product_id=product_id, quantity=quantity)
+        return cart
+
     def calculate_cart_total(self, cart: Cart) -> int:
         \"\"\"Compute total price in cents for all items in a cart.\"\"\"
--- a/routes.py
+++ b/routes.py
@@ -80,6 +80,17 @@
     return jsonify({"user_id": cart.user_id, "total_items": cart.total_items()}), 200
 
 
+@api_bp.put("/cart/<int:user_id>/items/<int:product_id>")
+def update_cart_item(user_id: int, product_id: int):
+    \"\"\"Set exact quantity for an item in user's shopping cart.\"\"\"
+    payload = request.get_json(silent=True) or {}
+    quantity = payload.get("quantity")
+    if not isinstance(quantity, int):
+        return jsonify({"error": "quantity must be an integer"}), 400
+    cart = _store().set_cart_item_quantity(user_id, product_id, quantity)
+    return jsonify({"user_id": cart.user_id, "total_items": cart.total_items()}), 200
+
+
 @api_bp.delete("/cart/<int:user_id>/items/<int:product_id>")
 def remove_cart_item(user_id: int, product_id: int):
     \"\"\"Remove an item from user's shopping cart.\"\"\"
""",
    },
    "task_007_user_email_lookup": {
        "files_modified": ["store.py"],
        "summary": "Normalize and deduplicate user email addresses.",
        "diff": """--- a/store.py
+++ b/store.py
@@ -31,9 +31,13 @@
 
     def create_user(self, username: str, email: str, tier: str = "standard") -> User:
         \"\"\"Create and store a new user.\"\"\"
-        if not username or "@" not in email:
+        normalized_email = email.strip().lower() if isinstance(email, str) else ""
+        if not username or "@" not in normalized_email:
             raise ShopError("Invalid username or email", 400)
-        user = User(id=self._next_user_id, username=username, email=email, tier=tier)
+        for existing in self.users.values():
+            if existing.email.lower() == normalized_email:
+                raise ShopError("Email already registered", 409)
+        user = User(id=self._next_user_id, username=username, email=normalized_email, tier=tier)
         self.users[user.id] = user
         self._next_user_id += 1
         return user
""",
    },
}
_SHOP_SOLUTIONS["task_008_cart_discount_duplicate"] = _SHOP_SOLUTIONS["task_001_cart_discount"]

_SHOP_TESTS: dict[str, str] = {
    "task_001_cart_discount": '''"""Generated specification tests for task_001_cart_discount."""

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


@pytest.mark.req("R1")
def test_apply_valid_promo_code(client):
    resp = client.post("/cart/1/promo", json={"code": "SAVE10"})
    assert resp.status_code == 200
    assert resp.get_json()["discount_percent"] == 10


@pytest.mark.req("R1")
def test_apply_invalid_promo_code_rejected(client):
    resp = client.post("/cart/1/promo", json={"code": "INVALID99"})
    assert resp.status_code == 400


@pytest.mark.req("R2")
def test_cart_and_order_reflect_promo_discount(client):
    client.post("/cart/1/items", json={"product_id": 1, "quantity": 1})
    assert client.post("/cart/1/promo", json={"code": "SAVE20"}).status_code == 200

    cart_data = client.get("/cart/1").get_json()
    assert cart_data["discount_cents"] == 1780
    assert cart_data["total_cents"] == 7120

    order_resp = client.post("/orders", json={"user_id": 1})
    assert order_resp.status_code == 201
    assert order_resp.get_json()["total_cents"] == 7120

    next_cart = client.get("/cart/1").get_json()
    assert next_cart["discount_cents"] == 0
''',
    "task_002_order_history": '''"""Generated specification tests for task_002_order_history."""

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


@pytest.mark.req("R1")
def test_user_order_history_and_unknown_user(client):
    assert client.get("/users/999/orders").status_code == 404
    client.post("/cart/1/items", json={"product_id": 1, "quantity": 1})
    o1 = client.post("/orders", json={"user_id": 1}).get_json()["id"]
    client.post("/cart/1/items", json={"product_id": 2, "quantity": 1})
    o2 = client.post("/orders", json={"user_id": 1}).get_json()["id"]

    resp = client.get("/users/1/orders")
    assert resp.status_code == 200
    ids = [o["id"] for o in resp.get_json()["orders"]]
    assert ids == [o1, o2]


@pytest.mark.req("R2")
def test_user_order_history_status_filter_and_validation(client):
    client.post("/cart/1/items", json={"product_id": 1, "quantity": 1})
    o1 = client.post("/orders", json={"user_id": 1}).get_json()["id"]
    client.post(f"/orders/{o1}/cancel")

    client.post("/cart/1/items", json={"product_id": 2, "quantity": 1})
    o2 = client.post("/orders", json={"user_id": 1}).get_json()["id"]

    cancelled = client.get("/users/1/orders?status=cancelled")
    assert cancelled.status_code == 200
    assert [o["id"] for o in cancelled.get_json()["orders"]] == [o1]

    confirmed = client.get("/users/1/orders?status=confirmed")
    assert [o["id"] for o in confirmed.get_json()["orders"]] == [o2]

    bad = client.get("/users/1/orders?status=shipped")
    assert bad.status_code == 400
''',
    "task_003_product_validation": '''"""Spec tests for task_003_product_validation."""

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


@pytest.mark.req("R1")
def test_create_product_validation(client):
    bad = client.post(
        "/products",
        json={"name": "  ", "category": "tech", "price_cents": 100, "stock": 5},
    )
    assert bad.status_code == 400

    bad_price = client.post(
        "/products",
        json={"name": "Cable", "category": "tech", "price_cents": 0, "stock": 5},
    )
    assert bad_price.status_code == 400

    bad_stock = client.post(
        "/products",
        json={"name": "Cable", "category": "tech", "price_cents": 500, "stock": -1},
    )
    assert bad_stock.status_code == 400

    ok = client.post(
        "/products",
        json={"name": "  Desk Lamp  ", "category": " home ", "price_cents": 2500, "stock": 10},
    )
    assert ok.status_code == 201
    assert ok.get_json()["name"] == "Desk Lamp"
    assert ok.get_json()["category"] == "home"


@pytest.mark.req("R2")
def test_duplicate_product_name_rejected(client):
    dup = client.post(
        "/products",
        json={
            "name": "mechanical keyboard",
            "category": "electronics",
            "price_cents": 8900,
            "stock": 5,
        },
    )
    assert dup.status_code == 409
''',
    "task_004_weak_test_candidate": '''"""Spec tests for task_004_weak_test_candidate."""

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


@pytest.mark.req("R1")
def test_health_existing(client):
    assert client.get("/health").status_code == 200
''',
    "task_005_order_bulk_lookup": '''"""Spec tests for task_005_order_bulk_lookup."""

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


@pytest.mark.req("R1")
def test_price_range_filter_and_bounds(client):
    resp = client.get("/products?min_price=1000&max_price=4000")
    assert resp.status_code == 200
    names = {p["name"] for p in resp.get_json()["products"]}
    assert names == {"USB-C Hub", "Ceramic Mug"}

    bad = client.get("/products?min_price=5000&max_price=1000")
    assert bad.status_code == 400


@pytest.mark.req("R2")
def test_products_pagination_total_count(client):
    resp = client.get("/products?limit=2&offset=1")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["total_count"] == 4
    assert len(data["products"]) == 2
''',
    "task_006_fix_cart_update_qty": '''"""Spec tests for task_006_fix_cart_update_qty."""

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


@pytest.mark.req("R1")
def test_update_cart_item_zero_and_negative(client):
    client.post("/cart/1/items", json={"product_id": 1, "quantity": 2})
    assert client.put("/cart/1/items/1", json={"quantity": -1}).status_code == 400
    res = client.put("/cart/1/items/1", json={"quantity": 0})
    assert res.status_code == 200
    assert res.get_json()["total_items"] == 0


@pytest.mark.req("R2")
def test_update_cart_item_stock_guard(client):
    assert client.put("/cart/1/items/1", json={"quantity": 999}).status_code == 409
    ok = client.put("/cart/1/items/1", json={"quantity": 4})
    assert ok.status_code == 200
    assert ok.get_json()["total_items"] == 4
''',
    "task_007_user_email_lookup": '''"""Spec tests for task_007_user_email_lookup."""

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


@pytest.mark.req("R1")
def test_email_normalized_lowercase(client):
    resp = client.post("/users", json={"username": "dana", "email": " DANA@Example.COM "})
    assert resp.status_code == 201
    assert resp.get_json()["email"] == "dana@example.com"


@pytest.mark.req("R2")
def test_duplicate_email_rejected(client):
    dup = client.post("/users", json={"username": "alice2", "email": "ALICE@example.com"})
    assert dup.status_code == 409
''',
}
_SHOP_TESTS["task_008_cart_discount_duplicate"] = _SHOP_TESTS["task_001_cart_discount"]

# ---------------------------------------------------------------------------
# Second repo (todo_api) fixtures
# ---------------------------------------------------------------------------

_TODO_SPECS: list[dict] = [
    {
        "id": "task_001_todo_tag_filter",
        "title": "Add tag filtering and priority filter to GET /todos",
        "task_type": TaskType.ADD_FEATURE.value,
        "domain_entity": "todoitem",
        "difficulty": "medium",
        "requirements": [
            {
                "id": "R1",
                "description": "Support ?tag=<tag> query filter on GET /todos.",
                "acceptance_criteria": "GET /todos?tag=qa returns only todos containing tag 'qa'.",
            },
            {
                "id": "R2",
                "description": (
                    "Support ?priority=low|medium|high query filter on GET /todos and reject "
                    "unknown priority values with HTTP 400."
                ),
                "acceptance_criteria": "GET /todos?priority=urgent returns HTTP 400.",
            },
        ],
        "acceptance_criteria": [
            "GET /todos filters by tag and priority.",
            "Invalid priority returns 400.",
        ],
        "files_likely_touched": ["storage.py", "api.py"],
        "constraints": ["Keep existing GET /todos filters working."],
    },
    {
        "id": "task_002_project_summary",
        "title": "Add GET /projects/<project_id>/summary endpoint",
        "task_type": TaskType.ADD_ENDPOINT.value,
        "domain_entity": "project",
        "difficulty": "easy",
        "requirements": [
            {
                "id": "R1",
                "description": (
                    "Expose GET /projects/<project_id>/summary returning total_todos, "
                    "completed_todos, and pending_todos."
                ),
                "acceptance_criteria": (
                    "Returns 200 with accurate counts and 404 for missing project."
                ),
            },
        ],
        "acceptance_criteria": ["Project summary returns accurate todo breakdown."],
        "files_likely_touched": ["storage.py", "api.py"],
        "constraints": ["Read-only endpoint."],
    },
    {
        "id": "task_003_project_dup_validation",
        "title": "Reject duplicate project names case-insensitively",
        "task_type": TaskType.ADD_VALIDATION.value,
        "domain_entity": "project",
        "difficulty": "easy",
        "requirements": [
            {
                "id": "R1",
                "description": "POST /projects rejects duplicate project names with HTTP 409.",
                "acceptance_criteria": "Creating project 'backend' returns HTTP 409.",
            },
        ],
        "acceptance_criteria": ["Duplicate project names return 409."],
        "files_likely_touched": ["storage.py"],
        "constraints": ["Preserve seeded projects."],
    },
]

_TODO_SOLUTIONS: dict[str, dict] = {
    "task_001_todo_tag_filter": {
        "files_modified": ["storage.py", "api.py"],
        "summary": "Add tag and priority filtering to TodoRepository.list_todos and GET /todos.",
        "diff": """--- a/storage.py
+++ b/storage.py
@@ -78,12 +78,20 @@
     def list_todos(
         self,
         project_id: int | None = None,
         completed: bool | None = None,
+        tag: str | None = None,
+        priority: str | None = None,
     ) -> list[TodoItem]:
         \"\"\"List todo items with optional project_id and completed filters.\"\"\"
+        if priority is not None and priority not in self.VALID_PRIORITIES:
+            raise TodoError(f"Invalid priority filter: {priority}", 400)
         items = list(self.todos.values())
         if project_id is not None:
             items = [t for t in items if t.project_id == project_id]
         if completed is not None:
             items = [t for t in items if t.completed == completed]
+        if tag is not None:
+            items = [t for t in items if tag in t.tags]
+        if priority is not None:
+            items = [t for t in items if t.priority == priority]
         return items
--- a/api.py
+++ b/api.py
@@ -49,7 +49,14 @@
     completed: bool | None = None
     if completed_raw is not None:
         completed = completed_raw.lower() == "true"
-    todos = _repo().list_todos(project_id=project_id, completed=completed)
+    tag = request.args.get("tag")
+    priority = request.args.get("priority")
+    todos = _repo().list_todos(
+        project_id=project_id,
+        completed=completed,
+        tag=tag,
+        priority=priority,
+    )
     return jsonify({"todos": [asdict(t) for t in todos]}), 200
""",
    },
    "task_002_project_summary": {
        "files_modified": ["storage.py", "api.py"],
        "summary": "Add project_summary to TodoRepository and GET /projects/<id>/summary route.",
        "diff": """--- a/storage.py
+++ b/storage.py
@@ -47,6 +47,16 @@
     def list_projects(self) -> list[Project]:
         \"\"\"List all projects.\"\"\"
         return list(self.projects.values())
+
+    def project_summary(self, project_id: int) -> dict[str, int]:
+        \"\"\"Return total, completed, and pending todo counts for a project.\"\"\"
+        self.get_project(project_id)
+        proj_todos = [t for t in self.todos.values() if t.project_id == project_id]
+        done = sum(1 for t in proj_todos if t.completed)
+        return {
+            "project_id": project_id,
+            "total_todos": len(proj_todos),
+            "completed_todos": done,
+            "pending_todos": len(proj_todos) - done,
+        }
--- a/api.py
+++ b/api.py
@@ -30,6 +30,12 @@
     return jsonify({"projects": [asdict(p) for p in _repo().list_projects()]}), 200
 
 
+@todo_bp.get("/projects/<int:project_id>/summary")
+def project_summary(project_id: int):
+    \"\"\"Return todo completion summary for a project.\"\"\"
+    return jsonify(_repo().project_summary(project_id)), 200
+
+
 @todo_bp.post("/projects")
 def create_project():
     \"\"\"Create a project.\"\"\"
""",
    },
    "task_003_project_dup_validation": {
        "files_modified": ["storage.py"],
        "summary": "Reject duplicate project names case-insensitively with HTTP 409.",
        "diff": """--- a/storage.py
+++ b/storage.py
@@ -32,6 +32,9 @@
         clean = name.strip()
         if not clean:
             raise TodoError("Project name cannot be empty", 400)
+        for existing in self.projects.values():
+            if existing.name.lower() == clean.lower():
+                raise TodoError(f"Project '{clean}' already exists", 409)
         project = Project(id=self._next_project_id, name=clean, description=description.strip())
         self.projects[project.id] = project
""",
    },
}

_TODO_TESTS: dict[str, str] = {
    "task_001_todo_tag_filter": '''"""Spec tests for task_001_todo_tag_filter."""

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


@pytest.mark.req("R1")
def test_filter_todos_by_tag(client):
    resp = client.get("/todos?tag=qa")
    assert resp.status_code == 200
    titles = [t["title"] for t in resp.get_json()["todos"]]
    assert titles == ["Write unit tests"]


@pytest.mark.req("R2")
def test_filter_todos_by_priority_and_invalid(client):
    resp = client.get("/todos?priority=high")
    assert resp.status_code == 200
    assert len(resp.get_json()["todos"]) == 1
    assert client.get("/todos?priority=urgent").status_code == 400
''',
    "task_002_project_summary": '''"""Spec tests for task_002_project_summary."""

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


@pytest.mark.req("R1")
def test_project_summary_counts_and_404(client):
    assert client.get("/projects/999/summary").status_code == 404
    client.post("/todos/1/complete")
    resp = client.get("/projects/1/summary")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["total_todos"] == 2
    assert data["completed_todos"] == 1
    assert data["pending_todos"] == 1
''',
    "task_003_project_dup_validation": '''"""Spec tests for task_003_project_dup_validation."""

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


@pytest.mark.req("R1")
def test_duplicate_project_name_returns_409(client):
    assert client.post("/projects", json={"name": "backend"}).status_code == 409
''',
}


def synthesize_offline_response(tag: str, user_prompt: str) -> str:
    """Return deterministic, repo-aware responses without any external LLM subscription."""
    is_todo = (
        '"repo_name": "todo_api"' in user_prompt
        or "todoitem" in user_prompt
        or "project_id" in user_prompt
    )

    if tag.startswith("proposer_t"):
        m = re.search(r"proposer_t(\d+)_", tag)
        idx = int(m.group(1)) if m else 1
        specs = _TODO_SPECS if is_todo else _SHOP_SPECS
        return json.dumps(specs[(idx - 1) % len(specs)])

    if tag.startswith("solver_"):
        pool = _TODO_SOLUTIONS if is_todo else _SHOP_SOLUTIONS
        for task_id, payload in pool.items():
            if task_id in tag and not task_id.endswith("_a1"):
                if task_id == "task_002_order_history" and tag.endswith("_a1"):
                    return json.dumps(_SHOP_SOLUTIONS["task_002_order_history_a1"])
                return json.dumps(payload)

    if tag.startswith("testgen_"):
        pool = _TODO_TESTS if is_todo else _SHOP_TESTS
        for task_id, code in pool.items():
            if task_id in tag:
                return code

    if tag.startswith("baseline_"):
        # Deterministic baseline calibration simulation:
        # Easy tasks solved by baseline, medium/hard tasks fail baseline
        if '"difficulty": "easy"' in user_prompt:
            for pool in (_SHOP_SOLUTIONS, _TODO_SOLUTIONS):
                for task_id, payload in pool.items():
                    if task_id in tag:
                        return json.dumps({"diff": payload["diff"]})
        return json.dumps({"diff": ""})

    raise ValueError(f"No built-in synthesizer fixture for tag={tag!r}")
