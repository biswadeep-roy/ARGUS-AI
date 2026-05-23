"""Dependency vulnerability scanner.

Reads lockfile-style manifests and flags packages with known advisories. To
avoid network requirements in a portfolio demo, we ship a tiny curated set of
KNOWN-BAD entries; the file is structured so swapping in a real OSV / GHSA
client is a one-method change.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from argus.schemas.finding import Finding, FindingCategory, Severity

# Tiny curated set of pinned-vulnerable versions for demo.
# Replace with a real OSV (https://osv.dev) client in production.
KNOWN_BAD: dict[str, list[tuple[str, str, Severity]]] = {
    # package -> [(vulnerable_version, advisory_id, severity)]
    "requests": [("2.6.0", "GHSA-x84v-xcm2-53pg", Severity.HIGH)],
    "django": [("3.2.0", "CVE-2022-22818", Severity.HIGH)],
    "flask": [("0.12.2", "CVE-2018-1000656", Severity.HIGH)],
    "pyyaml": [("5.1", "CVE-2020-1747", Severity.HIGH)],
    "pillow": [("8.1.0", "CVE-2021-25287", Severity.HIGH)],
    "jinja2": [("2.10", "CVE-2019-10906", Severity.MEDIUM)],
    "lodash": [("4.17.10", "CVE-2019-10744", Severity.HIGH)],
    "axios": [("0.21.0", "CVE-2020-28168", Severity.MEDIUM)],
    "minimist": [("1.2.5", "CVE-2021-44906", Severity.HIGH)],
}


def _parse_requirements(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []

    for raw in text.splitlines():
        line = raw.strip()

        if not line or line.startswith("#"):
            continue

        for sep in ("==", "==="):
            if sep in line:
                name, _, version = line.partition(sep)

                out.append(
                    (
                        name.strip().lower(),
                        version.strip().split(";", 1)[0].strip(),
                    )
                )
                break

    return out


def _parse_package_lock(text: str) -> list[tuple[str, str]]:
    """Very small npm package-lock parser. Supports lockfile v2/v3."""

    try:
        data = json.loads(text)

    except json.JSONDecodeError:
        return []

    out: list[tuple[str, str]] = []

    for pkg_path, meta in (data.get("packages") or {}).items():
        if not pkg_path or not isinstance(meta, dict):
            continue

        name = pkg_path.split("node_modules/")[-1]
        ver = meta.get("version")

        if name and ver:
            out.append((name.lower(), ver))

    # Older lockfiles
    for name, meta in (data.get("dependencies") or {}).items():
        if isinstance(meta, dict) and "version" in meta:
            out.append((name.lower(), meta["version"]))

    return out


def scan(target: str) -> list[Finding]:
    path = Path(target)

    if not path.exists():
        return []

    findings: list[Finding] = []
    candidates: list[Path] = []

    if path.is_file():
        candidates = [path]

    else:
        for name in ("requirements.txt", "package-lock.json"):
            candidates.extend(path.rglob(name))

    for f in candidates:
        try:
            text = f.read_text(
                encoding="utf-8",
                errors="ignore",
            )

        except OSError:
            continue

        if f.name == "requirements.txt":
            deps = _parse_requirements(text)

        elif f.name == "package-lock.json":
            deps = _parse_package_lock(text)

        else:
            continue

        for name, version in deps:
            for bad_version, advisory, severity in KNOWN_BAD.get(name, []):
                if version == bad_version:
                    findings.append(
                        Finding(
                            file_path=str(f),
                            line_start=1,
                            line_end=1,
                            severity=severity,
                            category=FindingCategory.DEPENDENCY,
                            title=f"Vulnerable dependency: {name}@{version}",
                            message=(
                                f"Version {version} of `{name}` is affected by "
                                f"{advisory}. Upgrade to the latest patched "
                                "release."
                            ),
                            rule_id=advisory,
                            tool="argus.deps",
                            confidence=0.95,
                        )
                    )

    return findings


class DependencyScannerInput(BaseModel):
    target: str = Field(..., min_length=1)


class DependencyScannerTool(BaseTool):
    name: str = "dependency_scanner_tool"

    description: str = (
        "Scan dependency manifests (requirements.txt, package-lock.json) "
        "for known-vulnerable versions. Input JSON: `target` "
        "(file or directory)."
    )

    args_schema: type[BaseModel] = DependencyScannerInput

    def _run(self, **kwargs: Any) -> str:
        try:
            params = DependencyScannerInput(**kwargs)

        except Exception as exc:  # noqa: BLE001
            return json.dumps(
                {"error": f"Invalid input: {exc}"}
            )

        findings = scan(params.target)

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