"""Bandit (Python security linter) tool.

Bandit ships as a Python library; we invoke it programmatically rather than
shelling out so we can plug it into the same Finding schema as the rest.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from argus.core.logging import get_logger
from argus.schemas.finding import Finding, FindingCategory, Severity

logger = get_logger(__name__)


def _bandit_severity(b: str) -> Severity:
    return {
        "HIGH": Severity.HIGH,
        "MEDIUM": Severity.MEDIUM,
        "LOW": Severity.LOW,
    }.get(b.upper(), Severity.LOW)


def run_bandit(target: str) -> list[Finding]:
    """Run bandit on ``target`` and convert issues into ``Finding`` records."""
    try:
        from bandit.core import config as b_config  # noqa: WPS433
        from bandit.core import manager as b_manager  # noqa: WPS433
    except Exception as exc:  # noqa: BLE001
        logger.warning("bandit_import_failed", error=str(exc))
        return []

    path = Path(target)
    if not path.exists():
        return []

    targets: list[str]

    if path.is_file() and path.suffix == ".py":
        targets = [str(path)]
    elif path.is_dir():
        targets = [str(p) for p in path.rglob("*.py")]
    else:
        return []

    if not targets:
        return []

    conf = b_config.BanditConfig()
    mgr = b_manager.BanditManager(conf, "file")
    mgr.discover_files(targets, recursive=False)
    mgr.run_tests()

    findings: list[Finding] = []

    for issue in mgr.get_issue_list():
        findings.append(
            Finding(
                file_path=getattr(issue, "fname", "unknown"),
                line_start=int(getattr(issue, "lineno", 1) or 1),
                line_end=int(getattr(issue, "lineno", 1) or 1),
                severity=_bandit_severity(
                    str(getattr(issue, "severity", "LOW"))
                ),
                category=FindingCategory.SECURITY,
                title=str(
                    getattr(issue, "test", "Bandit issue")
                )[:120],
                message=str(
                    getattr(issue, "text", "Security issue detected")
                )[:3500],
                rule_id=str(
                    getattr(issue, "test_id", "bandit.unknown")
                ),
                tool="bandit",
                confidence=0.8,
            )
        )

    return findings


class BanditInput(BaseModel):
    target: str = Field(..., min_length=1)


class BanditTool(BaseTool):
    name: str = "bandit_tool"

    description: str = (
        "Run bandit (Python security linter) on a file or directory. "
        "Input JSON: `target`. Returns JSON list of security findings."
    )

    args_schema: type[BaseModel] = BanditInput

    def _run(self, **kwargs: Any) -> str:
        try:
            params = BanditInput(**kwargs)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"error": f"Invalid input: {exc}"})

        findings = run_bandit(params.target)

        return json.dumps(
            {
                "count": len(findings),
                "findings": [
                    f.model_dump(mode="json")
                    for f in findings
                ],
            },
            indent=2,
        )