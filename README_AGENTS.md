# ALEX Local Coding Agent

This folder adds a minimal, safe local coding agent that integrates with the
existing ALEX architecture without rewriting core modules. It provides:

- `agents/coding_agent.py` — orchestrator for request -> plan -> execute -> verify.
- `agents/file_tools.py` — atomic, workspace-restricted file operations with backups.
- `agents/terminal_executor.py` — reuse `actions.shell.shell_run` for running commands and tests.
- `agents/vscode_helper.py` — open files in VS Code via `code` CLI or fallback.
- `agents/plan_executor.py` — simple step sequencing and output records.
- `agents/verifier.py` — run `py_compile` and `pytest` via the terminal executor.

Design principles:
- Do not modify existing action modules' behaviors; reuse them.
- Restrict file writes to the repository workspace to avoid path traversal or system changes.
- Use `memory.operation_guard` to register operations and avoid duplicates.
- Require explicit allow_overwrite/confirmation for destructive operations.
