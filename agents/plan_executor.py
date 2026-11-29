from __future__ import annotations

from typing import Any, Dict, List

from core.tool_outcome import outcome_success, outcome_failure
from .error_parser import parse_python_traceback, extract_context


class PlanExecutor:
    def __init__(self):
        self.steps: List[Dict[str, Any]] = []

    def _parse_tool_evidence(self, outcome: dict) -> dict:
        evidence = outcome.get("evidence") or {}
        parsed = {
            "exit_code": evidence.get("exit_code"),
            "stdout": evidence.get("stdout"),
            "stderr": evidence.get("stderr"),
            "traceback": evidence.get("stderr") or evidence.get("stdout"),
        }
        # try to detect failing test name from stdout/stderr
        combined = (parsed.get("stdout") or "") + "\n" + (parsed.get("stderr") or "")
        # naive pytest failure extraction
        fail_line = None
        for line in (combined or "").splitlines():
            if line.strip().startswith("E ") or "FAILED" in line or "AssertionError" in line:
                fail_line = line.strip()
                break
        parsed["failing_test"] = fail_line
        return parsed

    def execute_plan(self, steps: List[Dict[str, Any]], repair_callback=None, max_retries: int = 3) -> List[Dict[str, Any]]:
        """Execute a list of plan steps with bounded repair retries.

        repair_callback(step, evidence) -> repair_proposal or None
        repair_proposal: {target_file, reason, patch, verification}
        """
        records: List[Dict[str, Any]] = []
        for idx, step in enumerate(steps):
            record = {"step": idx + 1, "action": step.get("action"), "input": step.get("args"), "status": "pending", "output": None, "error": None}
            fn = step.get("fn")
            args = step.get("args") or {}
            attempt = 0
            success = False
            last_outcome = None

            while attempt <= max_retries and not success:
                attempt += 1
                try:
                    if callable(fn):
                        out = fn(**args)
                    else:
                        out = outcome_failure("Unknown step function.", {})
                except Exception as e:
                    out = outcome_failure(f"Exception during step: {e}", {})

                record.setdefault("attempts", []).append({"attempt": attempt, "outcome": out})
                last_outcome = out
                if out and out.get("success"):
                    success = True
                    record["status"] = "success"
                    record["output"] = out
                    break

                # if failed and we have a repair callback and attempts left
                if repair_callback and attempt <= max_retries:
                    evidence = self._parse_tool_evidence(out)
                    # parse error details
                    parsed_error = parse_python_traceback((evidence.get("stderr") or "") + "\n" + (evidence.get("stdout") or ""))
                    # collect context for candidate file if available
                    target_file = parsed_error.get("file")
                    context = None
                    if target_file:
                        try:
                            context = extract_context(target_file, parsed_error.get("line"), radius=30)
                        except Exception:
                            context = None
                    try:
                        # repair_callback signature: (step, evidence, parsed_error, context)
                        repair = repair_callback(step, evidence, parsed_error, context)
                    except TypeError:
                        # backward-compat fallback
                        repair = repair_callback(step, evidence)
                    except Exception as e:
                        repair = None

                    if repair and isinstance(repair, dict):
                        # apply repair: expect keys target_file, patch (new content)
                        target = repair.get("target_file")
                        patch = repair.get("patch")
                        mode = repair.get("mode", "unified_diff")
                        verification = repair.get("verification") or step.get("verify")
                        # use file_tools to apply patch safely
                        try:
                            from .file_tools import apply_patch, restore_backup

                            # dry-run first
                            dr = apply_patch(target, patch, mode=mode, dry_run=True)
                            record.setdefault("repairs", []).append({"repair": repair, "dry_run": dr, "attempt": attempt})
                            if not (dr and dr.get("success") and (str(dr.get("result")).startswith("DRY_RUN_PASS") or dr.get("result")=="DRY_RUN_PASS")):
                                # dry-run failed — do not apply
                                record.setdefault("repair_errors", []).append({"reason": "dry_run_failed", "detail": dr})
                                break

                            # apply for real
                            ap = apply_patch(target, patch, mode=mode, dry_run=False)
                            record.setdefault("repairs", []).append({"apply_result": ap})
                            # run verification
                            verified = False
                            if verification == "py_compile":
                                from .terminal_executor import run_py_compile

                                v = run_py_compile(target)
                                verified = bool(v.get("success"))
                                record.setdefault("verifications", []).append({"method": "py_compile", "result": v})
                            elif verification == "pytest":
                                from .terminal_executor import run_pytest

                                v = run_pytest(cwd=args.get("cwd") or None)
                                verified = bool(v.get("success"))
                                record.setdefault("verifications", []).append({"method": "pytest", "result": v})
                            else:
                                # no verification requested; assume repair applied
                                verified = True

                            if verified:
                                # success after repair
                                success = True
                                record["status"] = "success_after_repair"
                                break
                            else:
                                # rollback
                                rb = restore_backup(target)
                                record.setdefault("rollbacks", []).append({"restore": rb})
                                # continue to next attempt
                                continue
                        except Exception as e:
                            record.setdefault("repair_errors", []).append(str(e))
                            # cannot repair; break and fail
                            break
                else:
                    # no repair callback or no attempts left
                    break

            if not success:
                record["status"] = "failed"
                record["output"] = last_outcome
            records.append(record)

        return records
