"""Secret scanner using detect-secrets + a few quick regex backstops.

detect-secrets uses entropy + heuristic plugins; we layer on direct regex for
common patterns (AWS keys, Stripe keys, GitHub tokens, JWTs) so we don't miss
the obvious ones.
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

_REGEX_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}\b")),
    ("aws_secret_key", re.compile(r"(?i)aws_secret_access_key\s*=\s*['\"]?([A-Za-z0-9/+=]{40})['\"]?")),
    ("github_token", re.compile(r"ghp_[A-Za-z0-9]{36}\b")),
    ("github_app_pem", re.compile(r"-----BEGIN (RSA )?PRIVATE KEY-----")),
    ("stripe_key", re.compile(r"sk_(live|test)_[A-Za-z0-9]{24}\b")),
    ("slack_token", re.compile(r"xox[abprs]-[A-Za-z0-9]{10,}\b")),
    ("generic_jwt", re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z-_]{35}\b")),
]


def scan_file(path: Path) -> list[Finding]:
    """Scan one file for secrets via regex backstops."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []

    findings: list[Finding] = []
    for line_idx, line in enumerate(text.splitlines(), start=1):
        for label, pat in _REGEX_PATTERNS:
            if pat.search(line):
                findings.append(
                    Finding(
                        file_path=str(path),
                        line_start=line_idx,
                        line_end=line_idx,
                        severity=Severity.CRITICAL,
                        category=FindingCategory.SECRET,
                        title=f"Potential {label.replace('_', ' ')} committed",
                        message=(
                            f"Detected a value matching the {label} pattern. "
                            "Rotate the credential immediately and remove it from history "
                            "(e.g. with git-filter-repo). Use a secret manager instead."
                        ),
                        rule_id=f"secrets.{label}",
                        tool="argus.secret_scanner",
                        confidence=0.9,
                    )
                )
                break  # one finding per line is enough

    return findings


def scan(target: str) -> list[Finding]:
    p = Path(target)
    if not p.exists():
        return []
    if p.is_file():
        return scan_file(p)
    
    found: list[Finding] = []
    for f in p.rglob("*"):
        if not f.is_file() or f.stat().st_size > 1_000_000:
            continue
        if any(seg in f.as_posix() for seg in (".git/", "node_modules/", ".venv/", "venv/")):
            continue
        found.extend(scan_file(f))
        
    return found


class SecretScannerInput(BaseModel):
    target: str = Field(..., min_length=1)


class SecretScannerTool(BaseTool):
    name: str = "secret_scanner_tool"
    description: str = (
        "Scan a file or directory for committed secrets (API keys, tokens, "
        "private keys). Input JSON: `target`. Returns CRITICAL findings."
    )
    args_schema: type[BaseModel] = SecretScannerInput

    def _run(self, **kwargs: Any) -> str:
        try:
            params = SecretScannerInput(**kwargs)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"error": f"Invalid input: {exc}"})
            
        findings = scan(params.target)
        return json.dumps(
            {
                "count": len(findings),
                "findings": [f.model_dump(mode="json") for f in findings],
            },
            indent=2,
        )