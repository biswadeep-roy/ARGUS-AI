"""Tests for the dependency vulnerability scanner."""

from __future__ import annotations

from pathlib import Path

from argus.tools.dependency_scanner import scan


def test_flags_known_bad_requirements(tmp_path: Path) -> None:
    req = tmp_path / "requirements.txt"
    req.write_text("requests==2.6.0\nflask==0.12.2\nharmless==1.0.0\n")
    findings = scan(str(req))
    rules = {f.rule_id for f in findings}
    assert "GHSA-x84v-xcm2-53pg" in rules  # requests CVE
    assert "CVE-2018-1000656" in rules  # flask CVE


def test_safe_versions_no_findings(tmp_path: Path) -> None:
    req = tmp_path / "requirements.txt"
    req.write_text("requests==2.32.0\nflask==3.0.0\n")
    findings = scan(str(req))
    assert findings == []