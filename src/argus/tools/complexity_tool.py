"""Cyclomatic-complexity tool using radon (Python).

For non-Python files we fall back to a simple branch-counting heuristic so the
performance reviewer agent still has signal across languages.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from argus.core.logging import get_logger
from argus.schemas.finding import Finding, FindingCategory, Severity

logger = get_logger(__name__)

# Branch-introducing keywords across common languages.
_BRANCH_KW = re.compile(
    r"\b(if|elif|else if|for|while|case|catch|except|and|or|&&|\|\||\?)\b"
)


def _classify(score: int) -> tuple[Severity, str]:
    if score >= 30:
        return Severity.HIGH, "extreme"

    if score >= 20:
        return Severity.MEDIUM, "very-high"

    if score >= 10:
        return Severity.LOW, "high"

    return Severity.NIT, "moderate"


def _radon_complexity(path: Path) -> list[Finding]:
    try:
        from radon.complexity import cc_visit  # noqa: WPS433
    except Exception:
        return []

    try:
        source = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []

    findings: list[Finding] = []

    try:
        for fn in cc_visit(source):
            if fn.complexity < 10:
                continue

            severity, label = _classify(fn.complexity)

            findings.append(
                Finding(
                    file_path=str(path),
                    line_start=fn.lineno,
                    line_end=fn.endline or fn.lineno,
                    severity=severity,
                    category=FindingCategory.COMPLEXITY,
                    title=f"{label.title()} cyclomatic complexity in {fn.name}",
                    message=(
                        f"Function `{fn.name}` has cyclomatic complexity "
                        f"{fn.complexity}. Consider extracting helpers — high CC "
                        "is correlated with bug rate and slows reviewers."
                    ),
                    rule_id=f"complexity.cc.{label}",
                    tool="radon",
                    confidence=0.95,
                )
            )

    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "radon_failed",
            path=str(path),
            error=str(exc),
        )

    return findings


def _generic_complexity(path: Path) -> list[Finding]:
    """Heuristic branch-counting for non-Python files."""

    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []

    branches = len(_BRANCH_KW.findall(text))
    lines = text.count("\n") + 1

    # Rough proxy: branches per file. Flag only obvious outliers.
    if branches < 25 or lines < 50:
        return []

    severity, label = _classify(branches)

    return [
        Finding(
            file_path=str(path),
            line_start=1,
            line_end=lines,
            severity=severity,
            category=FindingCategory.COMPLEXITY,
            title=f"{label.title()} branching density",
            message=(
                f"File has {branches} branch points across {lines} lines. "
                "Consider splitting into smaller modules."
            ),
            rule_id="complexity.heuristic.branching",
            tool="argus.complexity",
            confidence=0.55,
        )
    ]


def measure(target: str) -> list[Finding]:
    path = Path(target)

    if not path.exists():
        return []

    out: list[Finding] = []

    files = (
        [path]
        if path.is_file()
        else [p for p in path.rglob("*") if p.is_file()]
    )

    for f in files:
        if f.suffix == ".py":
            out.extend(_radon_complexity(f))

        elif f.suffix in (
            ".js",
            ".ts",
            ".jsx",
            ".tsx",
            ".go",
            ".java",
            ".rs",
        ):
            out.extend(_generic_complexity(f))

    return out


class ComplexityInput(BaseModel):
    target: str = Field(..., min_length=1)


class ComplexityTool(BaseTool):
    name: str = "complexity_tool"

    description: str = (
        "Measure cyclomatic complexity. Python uses radon for precise "
        "per-function scores; other languages use a branch-density "
        "heuristic. Input JSON: `target`."
    )

    args_schema: type[BaseModel] = ComplexityInput

    def _run(self, **kwargs: Any) -> str:
        try:
            params = ComplexityInput(**kwargs)

        except Exception as exc:  # noqa: BLE001
            return json.dumps(
                {"error": f"Invalid input: {exc}"}
            )

        findings = measure(params.target)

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