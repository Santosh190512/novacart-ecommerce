"""
Abstract base models inherited by all domain models.

Architectural Pattern (Dual-ID Pattern):
1. `id` (BigAutoField): Fast 64-bit sequential integer used internally by PostgreSQL
   for B-Tree indexing and Foreign Key joins.
2. `public_id` (UUIDv4): Non-guessable identifier exposed in public API URLs to
   prevent IDOR (Insecure Direct Object Reference) enumeration attacks.
"""
import uuid
from django.db import models


class TimeStampedModel(models.Model):
    """
    Abstract base class that provides:
    - `public_id`: Public UUIDv4 identifier (indexed & unique) for safe URLs
    - `created_at` & `updated_at`: Automatic audit timestamps
    (Note: `id` BigAutoField primary key is added automatically by Django's DEFAULT_AUTO_FIELD)
    """

    public_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
        db_index=True,
        help_text="Public UUID exposed in APIs instead of sequential database ID.",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["-created_at"]
