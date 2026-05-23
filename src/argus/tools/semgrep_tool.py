"""Semgrep static-analysis tool.

Runs the `semgrep` CLI against the changed files with either a curated
ruleset or auto-detect. Output is mapped into our :class:`Finding` schema.

Heavy dependency: the Docker image installs semgrep; the Python package is not
strictly required at import time. We invoke it as a subprocess.
"""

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


def _map_severity(sev: str | None) -> Severity:
    s = (sev or "").upper()
    return {
        "ERROR": Severity.HIGH,
        "WARNING": Severity.MEDIUM,
        "INFO": Severity.LOW,
    }.get(s, Severity.MEDIUM)


def _category_from_rule(rule_id: str) -> FindingCategory:
    rid = rule_id.lower()
    if "security" in rid or "audit" in rid:
        return FindingCategory.SECURITY
    if "performance" in rid:
        return FindingCategory.PERFORMANCE
    if "correctness" in rid or "bug" in rid:
        return FindingCategory.BUG
    return FindingCategory.STYLE


def run_semgrep(
    target: str,
    *,
    config: str = "auto",
    timeout_seconds: int = 180,
    extra_args: list[str] | None = None,
) -> list[Finding]:
    """Run semgrep on `target` (file or directory). Returns findings."""
    if shutil.which("semgrep") is None:
        logger.info("semgrep_unavailable_skipping")
        return []
        
    target_path = Path(target)
    if not target_path.exists():
        return []

    cmd = ["semgrep", f"--config={config}", "--json", "--quiet", "--no-git-ignore"]
    if extra_args:
        cmd.extend(extra_args)
    cmd.append(str(target_path))
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        logger.warning("semgrep_timeout", target=target, timeout=timeout_seconds)
        return []

    if not result.stdout:
        return []
        
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        logger.warning("semgrep_json_error", error=str(exc))
        return []

    findings: list[Finding] = []
    for hit in data.get("results", []):
        start = hit.get("start", {}) or {}
        end = hit.get("end", {}) or {}
        extra = hit.get("extra", {}) or {}
        rule_id = hit.get("check_id", "semgrep.unknown")
        message = extra.get("message") or "Semgrep rule matched."
        
        findings.append(
            Finding(
                file_path=hit.get("path", "unknown"),
                line_start=int(start.get("line", 1)),
                line_end=int(end.get("line", start.get("line", 1))),
                severity=_map_severity(extra.get("severity")),
                category=_category_from_rule(rule_id),
                title=rule_id.split(".")[-1].replace("-", " ").replace("_", " ").title(),
                message=message,
                rule_id=rule_id,
                tool="semgrep",
                confidence=0.85,
            )
        )

    return findings


class SemgrepInput(BaseModel):
    target: str = Field(..., min_length=1, description="File or directory path")
    config: str = Field("auto")


class SemgrepTool(BaseTool):
    name: str = "semgrep_tool"
    description: str = (
        "Run semgrep against a file or directory. Input JSON: `target` (path), "
        "`optional 'config'` (semgrep config, default 'auto'). Returns JSON list "
        "of findings with file/line/severity/message/rule_id."
    )
    args_schema: type[BaseModel] = SemgrepInput

    def _run(self, **kwargs: Any) -> str:
        try:
            params = SemgrepInput(**kwargs)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"error": f"Invalid input: {exc}"})
            
        findings = run_semgrep(params.target, config=params.config)
        return json.dumps(
            {
                "count": len(findings),
                "findings": [f.model_dump(mode="json") for f in findings],
            },
            indent=2,
        )