"""Tests for the regex-based secret scanner."""

from __future__ import annotations

from pathlib import Path

from argus.tools.secret_scanner import scan_file


def test_detects_aws_key(tmp_path: Path) -> None:
    f = tmp_path / "config.py"
    f.write_text("AWS_KEY = 'AKIAIOSFODNN7EXAMPLE'\n")
    findings = scan_file(f)
    assert findings
    assert findings[0].severity.value == "critical"
    assert findings[0].category.value == "secret"


def test_detects_github_token(tmp_path: Path) -> None:
    f = tmp_path / "ci.py"
    f.write_text("TOKEN = 'ghp_abcdefghijklmnopqrstuvwxyzABCDEFGHIJ'\n")
    findings = scan_file(f)
    assert any(f.rule_id == "secrets.github_token" for f in findings)


def test_no_false_positive_on_clean_file(tmp_path: Path) -> None:
    f = tmp_path / "ok.py"
    f.write_text("greeting = 'hello world'\n")
    assert scan_file(f) == []