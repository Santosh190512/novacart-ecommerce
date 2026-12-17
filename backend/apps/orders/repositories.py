"""Repository layer for safe inventory locking and order queries."""
from typing import Iterable

from django.db.models import F

from apps.catalog.models import Product
from .models import Order


class OptimisticLockConflictError(Exception):
    """Raised when another request updated the row version first."""


class ProductRepository:
    """Handles pessimistic (FOR UPDATE) and optimistic (version) stock updates."""

    @staticmethod
    def lock_products_in_deterministic_order(product_ids: Iterable[int]) -> dict[int, Product]:
        """Lock product rows in ascending ID order to avoid deadlocks."""
        sorted_ids = sorted(set(product_ids))
        products = Product.objects.select_for_update().filter(id__in=sorted_ids).order_by("id")
        return {p.id: p for p in products}

    @staticmethod
    def update_stock_optimistically(product_id: int, expected_version: int, new_stock: int) -> Product:
        """Update stock only if version matches (prevents lost updates)."""
        if new_stock < 0:
            raise ValueError("Stock quantity cannot be negative.")

        updated = Product.objects.filter(id=product_id, version=expected_version).update(
            stock_quantity=new_stock,
            version=F("version") + 1,
        )
        if not updated:
            raise OptimisticLockConflictError(
                f"Concurrent update detected on Product(id={product_id}) at version={expected_version}."
            )
        return Product.objects.get(id=product_id)


class OrderRepository:
    """Handles order lookups with N+1-free prefetching and row/version locks."""

    @staticmethod
    def get_by_idempotency_key(idempotency_key: str) -> Order | None:
        return Order.objects.filter(idempotency_key=idempotency_key).first()

    @staticmethod
    def get_with_details(order_id: int) -> Order | None:
        return Order.objects.filter(id=order_id).select_related("user").prefetch_related("items", "payments").first()

    @staticmethod
    def lock_by_id(order_id: int) -> Order:
        return Order.objects.select_for_update().get(id=order_id)

    @staticmethod
    def update_status_optimistically(order_id: int, expected_version: int, new_status: str) -> Order:
        """Update status only if version matches (returns 409 on conflict)."""
        updated = Order.objects.filter(id=order_id, version=expected_version).update(
            status=new_status,
            version=F("version") + 1,
        )
        if not updated:
            raise OptimisticLockConflictError(
                f"Order(id={order_id}) was modified concurrently (expected version={expected_version})."
            )
        return Order.objects.get(id=order_id)
