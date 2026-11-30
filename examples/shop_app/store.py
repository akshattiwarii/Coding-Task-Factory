"""In-memory data store and business logic for the shop application."""

from __future__ import annotations

from models import Cart, CartItem, Order, OrderItem, Product, User


class ShopError(ValueError):
    """Domain error with an associated HTTP status code."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class ShopStore:
    """Deterministic in-memory repository for users, products, carts, and orders."""

    def __init__(self, seed_defaults: bool = True) -> None:
        self.users: dict[int, User] = {}
        self.products: dict[int, Product] = {}
        self.carts: dict[int, Cart] = {}
        self.orders: dict[int, Order] = {}
        self._next_user_id = 1
        self._next_product_id = 1
        self._next_order_id = 1
        if seed_defaults:
            self._seed()

    def _seed(self) -> None:
        self.create_user("alice", "alice@example.com", tier="standard")
        self.create_user("bob", "bob@example.com", tier="vip")
        self.add_product("Mechanical Keyboard", "electronics", 8900, 15)
        self.add_product("USB-C Hub", "electronics", 3500, 25)
        self.add_product("Ceramic Mug", "home", 1600, 40)
        self.add_product("Notebook", "stationery", 900, 100)

    def create_user(self, username: str, email: str, tier: str = "standard") -> User:
        """Create and store a new user."""
        if not username or "@" not in email:
            raise ShopError("Invalid username or email", 400)
        user = User(id=self._next_user_id, username=username, email=email, tier=tier)
        self.users[user.id] = user
        self._next_user_id += 1
        return user

    def get_user(self, user_id: int) -> User:
        """Return user by ID or raise 404."""
        user = self.users.get(user_id)
        if user is None:
            raise ShopError(f"User {user_id} not found", 404)
        return user

    def add_product(self, name: str, category: str, price_cents: int, stock: int) -> Product:
        """Create and store a catalog product."""
        if price_cents < 0 or stock < 0:
            raise ShopError("Price and stock must be non-negative", 400)
        product = Product(
            id=self._next_product_id,
            name=name,
            category=category,
            price_cents=price_cents,
            stock=stock,
        )
        self.products[product.id] = product
        self._next_product_id += 1
        return product

    def list_products(self, category: str | None = None) -> list[Product]:
        """List catalog products, optionally filtered by category."""
        products = list(self.products.values())
        if category:
            products = [p for p in products if p.category == category]
        return products

    def get_product(self, product_id: int) -> Product:
        """Return product by ID or raise 404."""
        product = self.products.get(product_id)
        if product is None:
            raise ShopError(f"Product {product_id} not found", 404)
        return product

    def get_cart(self, user_id: int) -> Cart:
        """Return the shopping cart for an existing user."""
        self.get_user(user_id)
        if user_id not in self.carts:
            self.carts[user_id] = Cart(user_id=user_id)
        return self.carts[user_id]

    def add_to_cart(self, user_id: int, product_id: int, quantity: int) -> Cart:
        """Add quantity of product to user's cart."""
        if quantity <= 0:
            raise ShopError("Quantity must be positive", 400)
        cart = self.get_cart(user_id)
        product = self.get_product(product_id)
        existing_qty = cart.items[product_id].quantity if product_id in cart.items else 0
        if existing_qty + quantity > product.stock:
            raise ShopError("Insufficient stock for requested quantity", 409)
        cart.items[product_id] = CartItem(product_id=product_id, quantity=existing_qty + quantity)
        return cart

    def remove_from_cart(self, user_id: int, product_id: int) -> Cart:
        """Remove a product line item from user's cart."""
        cart = self.get_cart(user_id)
        if product_id not in cart.items:
            raise ShopError(f"Product {product_id} not in cart", 404)
        del cart.items[product_id]
        return cart

    def calculate_cart_total(self, cart: Cart) -> int:
        """Compute total price in cents for all items in a cart."""
        total = 0
        for item in cart.items.values():
            product = self.get_product(item.product_id)
            total += product.price_cents * item.quantity
        return total

    def create_order(self, user_id: int) -> Order:
        """Convert user's cart into a confirmed order and deduct inventory."""
        cart = self.get_cart(user_id)
        if not cart.items:
            raise ShopError("Cannot create order from empty cart", 400)

        order_items: list[OrderItem] = []
        for item in cart.items.values():
            product = self.get_product(item.product_id)
            if item.quantity > product.stock:
                raise ShopError(f"Insufficient stock for {product.name}", 409)
            order_items.append(
                OrderItem(
                    product_id=product.id,
                    product_name=product.name,
                    quantity=item.quantity,
                    unit_price_cents=product.price_cents,
                )
            )

        for item in order_items:
            self.products[item.product_id].stock -= item.quantity

        total_cents = sum(oi.subtotal_cents for oi in order_items)
        order = Order(
            id=self._next_order_id,
            user_id=user_id,
            items=order_items,
            total_cents=total_cents,
            status="confirmed",
        )
        self.orders[order.id] = order
        self._next_order_id += 1
        cart.items.clear()
        return order

    def get_order(self, order_id: int) -> Order:
        """Return order by ID or raise 404."""
        order = self.orders.get(order_id)
        if order is None:
            raise ShopError(f"Order {order_id} not found", 404)
        return order

    def cancel_order(self, order_id: int) -> Order:
        """Cancel a confirmed order and restore product stock."""
        order = self.get_order(order_id)
        if order.status == "cancelled":
            raise ShopError("Order is already cancelled", 409)
        for item in order.items:
            self.products[item.product_id].stock += item.quantity
        order.status = "cancelled"
        return order
