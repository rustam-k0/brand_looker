"""Processors module."""

from .deduplication import Deduplicator
from .whitelist_filter import WhitelistChecker

__all__ = ["WhitelistChecker", "Deduplicator"]
