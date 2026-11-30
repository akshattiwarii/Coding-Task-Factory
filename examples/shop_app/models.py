"""Domain models for the Flask shop application."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class User:
    """Registered customer account."""

    id: int
    username: str
    email: str
    tier: str = "standard"


@dataclass
class Product:
    """Sellable catalog product."""

    id: int
    name: str
    category: str
    price_cents: int
    stock: int


@dataclass
class CartItem:
    """Line item inside a shopping cart."""

    product_id: int
    quantity: int


@dataclass
class Cart:
    """User shopping cart mapping product IDs to quantities."""

    user_id: int
    items: dict[int, CartItem] = field(default_factory=dict)

    def total_items(self) -> int:
        """Return total unit count across all cart items."""
        return sum(item.quantity for item in self.items.values())


@dataclass
class OrderItem:
    """Immutable snapshot of a purchased product line item."""

    product_id: int
    product_name: str
    quantity: int
    unit_price_cents: int

    @property
    def subtotal_cents(self) -> int:
        """Return line item subtotal in integer cents."""
        return self.quantity * self.unit_price_cents


@dataclass
class Order:
    """Customer order created from a shopping cart."""

    id: int
    user_id: int
    items: list[OrderItem]
    total_cents: int
    status: str = "confirmed"
