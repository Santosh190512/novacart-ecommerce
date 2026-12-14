"""
Repository Pattern for Inventory & Order Data Access (LLD + DBMS Fundamentals).

Encapsulates PostgreSQL concurrency controls and N+1-free query patterns:
1. Pessimistic Locking (`select_for_update()` with sorted IDs to prevent deadlocks).
2. Optimistic Locking (`UPDATE ... WHERE id=X AND version=expected_version`) preventing
   Lost Updates without holding long database locks.
3. N+1 Query Prevention via `select_related` and `prefetch_related`.
"""
from typing import Dict, Iterable, Optional

from django.db.models import F

from apps.catalog.models import Product
from .models import Order


class OptimisticLockConflictError(Exception):
    """Raised when a concurrent transaction updated a row version before our write."""


class ProductRepository:
    """Data access layer for inventory locking and stock updates."""

    @staticmethod
    def lock_products_in_deterministic_order(product_ids: Iterable[int]) -> Dict[int, Product]:
        """
        Pessimistic Locking + Deadlock Prevention:
        Always acquires PostgreSQL row locks (`SELECT ... FOR UPDATE`) in ascending PK order
        so two concurrent checkouts locking overlapping products never form a circular wait.
        """
        sorted_ids = sorted(set(product_ids))
        locked_qs = Product.objects.select_for_update().filter(id__in=sorted_ids).order_by("id")
        return {product.id: product for product in locked_qs}

    @staticmethod
    def update_stock_optimistically(product_id: int, expected_version: int, new_stock: int) -> Product:
        """
        Optimistic Locking (Compare-And-Swap):
        Updates stock ONLY if the row's `version` still matches `expected_version`,
        atomically incrementing `version = version + 1`. Prevents Lost Updates.
        """
        if new_stock < 0:
            raise ValueError("Stock quantity cannot be negative.")

        updated_rows = Product.objects.filter(
            id=product_id,
            version=expected_version,
        ).update(
            stock_quantity=new_stock,
            version=F("version") + 1,
        )
        if updated_rows == 0:
            raise OptimisticLockConflictError(
                f"Concurrent update detected on Product(id={product_id}) at version={expected_version}."
            )
        return Product.objects.get(id=product_id)


class OrderRepository:
    """Data access layer for Orders with N+1 prevention and optimistic/pessimistic locking."""

    @staticmethod
    def get_by_idempotency_key(idempotency_key: str) -> Optional[Order]:
        return Order.objects.filter(idempotency_key=idempotency_key).first()

    @staticmethod
    def get_with_details(order_id: int) -> Optional[Order]:
        return (
            Order.objects.filter(id=order_id)
            .select_related("user")
            .prefetch_related("items", "payments")
            .first()
        )

    @staticmethod
    def lock_by_id(order_id: int) -> Order:
        return Order.objects.select_for_update().get(id=order_id)

    @staticmethod
    def update_status_optimistically(order_id: int, expected_version: int, new_status: str) -> Order:
        """
        Updates Order fulfillment status using Optimistic Concurrency Control.
        Raises `OptimisticLockConflictError` if another admin/worker modified the order concurrently.
        """
        updated_rows = Order.objects.filter(
            id=order_id,
            version=expected_version,
        ).update(
            status=new_status,
            version=F("version") + 1,
        )
        if updated_rows == 0:
            raise OptimisticLockConflictError(
                f"Order(id={order_id}) was modified concurrently (expected version={expected_version})."
            )
        return Order.objects.get(id=order_id)
