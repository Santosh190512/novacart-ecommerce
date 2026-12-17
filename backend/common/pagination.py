"""Offset pagination (page numbers) and Cursor pagination (keyset seek)."""
from rest_framework.pagination import CursorPagination, PageNumberPagination


class StandardResultsSetPagination(PageNumberPagination):
    """Standard page-number pagination (default 12 per page, max 50)."""
    page_size = 12
    page_size_query_param = "page_size"
    max_page_size = 50


class ProductCursorPagination(CursorPagination):
    """Keyset pagination ordered by (-created_at, -id) for fast deep scrolling."""
    page_size = 12
    page_size_query_param = "page_size"
    max_page_size = 50
    ordering = ("-created_at", "-id")
    cursor_query_param = "cursor"
