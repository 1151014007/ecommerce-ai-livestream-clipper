"""Stable entry point for all paid provider submissions."""

from app.jobs.worker import CallContext

__all__ = ["CallContext"]
