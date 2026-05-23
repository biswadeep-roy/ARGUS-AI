from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from argus.core.logging import get_logger
from argus.schemas.finding import Finding, FindingCategory, Severity

logger = get_logger(__name__)


def _category_for(code: str) -> FindingCategory:
    if code.startswith("S"):
        return FindingCategory.SECURITY
    if code.startswith(("E", "W", "PEP")):
        return FindingCategory.STYLE
    if code.startswith(("B", "BLE", "RUF")):
        return FindingCategory.BUG
    if code.startswith("C"):
        return FindingCategory.COMPLEXITY
    if code.startswith("PERF"):
        return FindingCategory.PERFORMANCE
    return FindingCategory.STYLE


def run_ruff(target: str) -> list[Finding]:
    if shutil.which("ruff") is None:
        logger.info("ruff_unavailable_skipping")
        return []
    if not Path(target).exists():
        return []

    cmd = ["ruff", "check", "--output-format=json", "--no-fix", target]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    except subprocess.TimeoutExpired:
        logger.warning("ruff_timeout")
        return []

    if not result.stdout:
        return []
    try:
        issues = json.loads(result.stdout)
    except json.JSONDecodeError:
        return []

    findings: list[Finding] = []
    for it in issues:
        code = it.get("code") or "RUF000"
        loc = it.get("location") or {}
        end = it.get("end_location") or {}
        message = it.get("message") or "Ruff lint issue"
        findings.append(
            Finding(
                file_path=it.get("filename", "unknown"),
                line_start=int(loc.get("row", 1)),
                line_end=int(end.get("row", loc.get("row", 1))),
                severity=Severity.LOW if not code.startswith("S") else Severity.MEDIUM,
                category=_category_for(code),
                title=f"{code}: {message[:80]}",
                message=message,
                rule_id=code,
                tool="ruff",
                confidence=0.95,
            )
        )

    return findings


class RuffInput(BaseModel):
    target: str = Field(..., min_length=1)


class RuffTool(BaseTool):
    name: str = "ruff_tool"
    description: str = (
        "Run ruff lint on a file or directory. Input JSON: `target`. "
        "Returns JSON list of style/bug/complexity findings."
    )
    args_schema: type[BaseModel] = RuffInput

    def _run(self, **kwargs: Any) -> str:
        try:
            params = RuffInput(**kwargs)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"error": f"Invalid input: {exc}"})
        findings = run_ruff(params.target)
        return json.dumps(
            {
                "count": len(findings),
                "findings": [f.model_dump(mode="json") for f in findings],
            },
            indent=2,
        )