from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


Confidence = Literal["HIGH", "MEDIUM", "LOW"]


@dataclass
class ToolOutcome:
    success: bool
    verified: bool
    confidence: Confidence
    result: str
    error: str
    evidence: dict[str, Any]
    retry_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": bool(self.success),
            "verified": bool(self.verified),
            "confidence": str(self.confidence),
            "result": str(self.result or ""),
            "error": str(self.error or ""),
            "evidence": dict(self.evidence or {}),
            "retry_count": int(self.retry_count or 0),
        }


def outcome_success(
    result: str,
    evidence: dict[str, Any] | None = None,
    *,
    verified: bool = True,
    confidence: Confidence = "HIGH",
    retry_count: int = 0,
) -> dict[str, Any]:
    return ToolOutcome(
        success=True,
        verified=verified,
        confidence=confidence,
        result=result,
        error="",
        evidence=evidence or {},
        retry_count=retry_count,
    ).to_dict()


def outcome_failure(
    error: str,
    evidence: dict[str, Any] | None = None,
    *,
    result: str = "",
    verified: bool = False,
    confidence: Confidence = "LOW",
    retry_count: int = 0,
) -> dict[str, Any]:
    return ToolOutcome(
        success=False,
        verified=verified,
        confidence=confidence,
        result=result,
        error=error,
        evidence=evidence or {},
        retry_count=retry_count,
    ).to_dict()


def is_tool_outcome(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    required = {"success", "verified", "confidence", "result", "error", "evidence", "retry_count"}
    return required.issubset(set(payload.keys()))


def outcome_user_text(payload: dict[str, Any]) -> str:
    result = str(payload.get("result", "") or "").strip()
    error = str(payload.get("error", "") or "").strip()
    if error and result:
        return f"{result} ({error})"
    if error:
        return error
    if result:
        return result
    return "İşlem tamamlandı."
