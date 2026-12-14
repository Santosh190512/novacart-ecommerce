"""
Project configuration package.
Exposes celery_app so that shared tasks will always use this app.
"""
from .celery import app as celery_app

__all__ = ("celery_app",)
