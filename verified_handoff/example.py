"""Synthetic data for a reproducible two-step example."""
import json

from .core import digest


def sample():
    before = {"limits.py": "def fits(size):\r\n    return size < 4\r\n"}
    after = {"limits.py": "def fits(size):\r\n    return size <= 8\r\n"}
    scope = {
        "schema": "handoff-v1",
        "task": "capacity",
        "editor": "builder",
        "approved": True,
        "before_sha256": digest(before),
        "required_checks": ["boundary", "regression"],
    }
    journal = {
        "executed": True,
        "before": before,
        "after": after,
        "edits": [
            {"path": "limits.py", "old": "size < 4", "new": "size <= 4"},
            {"path": "limits.py", "old": "size <= 4", "new": "size <= 8"},
        ],
    }
    evidence = {
        "scope_sha256": digest(scope),
        "journal_sha256": digest(journal),
        "after_sha256": digest(after),
        "reviewer": "inspector",
        "reviewed": True,
        "checks": {
            "boundary": {"complete": True, "exit": 0, "passed": 2, "total": 2},
            "regression": {"complete": True, "exit": 0, "passed": 3, "total": 3},
        },
    }
    return {"scope": scope, "journal": journal, "evidence": evidence}


def sample_bytes():
    return json.dumps(sample(), indent=2).encode("utf-8")
