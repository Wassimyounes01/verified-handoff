"""Bounded edit replay and evidence checking, entirely in memory."""
from .core import MAX_BYTES, Unverified, digest, verify

__all__ = ["MAX_BYTES", "Unverified", "digest", "verify"]
