"""Celery worker package."""

from argus.workers.celery_app import celery_app

__all__ = ["celery_app"]