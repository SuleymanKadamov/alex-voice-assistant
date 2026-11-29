"""Agents package for local coding agent features.

This package provides a safe, minimal coding-agent scaffold that integrates
with the existing ALEX architecture. Modules under this package reuse the
existing `actions` helpers and `memory/operation_guard` where appropriate.
"""

__all__ = [
    "coding_agent",
    "file_tools",
    "terminal_executor",
    "vscode_helper",
    "plan_executor",
    "verifier",
]
