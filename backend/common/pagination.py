"""
Standard pagination classes for REST API endpoints.

Provides both:
1. StandardResultsSetPagination (Offset Pagination): Easy random page jumps (`?page=3`),
   best for small/medium result sets and admin tables.
2. ProductCursorPagination (Keyset / Cursor Pagination): Constant O(1) index seek performance
   even on page 10,000+ using opaque cursors (`?pagination=cursor&cursor=...`), avoiding
   PostgreSQL's O(N) OFFSET scan overhead and duplicate-row drift during live inserts.
"""
from rest_framework.pagination import CursorPagination, PageNumberPagination


class StandardResultsSetPagination(PageNumberPagination):
    """
    Paginates querysets using SQL LIMIT and OFFSET.
    Default: 12 items per page (fits 2, 3, or 4 column responsive storefront grids).
    Clients can override via `?page_size=24` up to `max_page_size = 50`.
    """

    page_size = 12
    page_size_query_param = "page_size"
    max_page_size = 50


class ProductCursorPagination(CursorPagination):
    """
    Keyset (Cursor) Pagination ordered by (-created_at, -id) — matching our
    composite B-Tree index (`idx_prod_active_created`) for O(1) index-backed seeks.
    Activated on catalog product listings via `?pagination=cursor`.
    """

    page_size = 12
    page_size_query_param = "page_size"
    max_page_size = 50
    ordering = ("-created_at", "-id")
    cursor_query_param = "cursor"
