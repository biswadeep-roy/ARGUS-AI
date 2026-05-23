"""Deliberately vulnerable sample file — used to demo ArgusAI's detections.

Argus should produce findings for:
- SQL injection (string-formatted query)
- Use of eval()
- Hardcoded AWS access key (regex secret scanner)
- subprocess with shell=True
- Bare except + broad exception handling (ruff B / E)
- High cyclomatic complexity in process()
"""

from __future__ import annotations

import sqlite3
import subprocess

AWS_KEY = "AKIAIOSFODNN7EXAMPLE"  # noqa - intentional for demo


def get_user(user_id):
    # Vulnerable: f-string SQL — bandit B608, semgrep should also catch this.
    return sqlite3.connect("db.sqlite").execute(
        f"SELECT * FROM users WHERE id = {user_id}"
    ).fetchone()


def run_command(user_input):
    # Vulnerable: shell injection.
    return subprocess.run(user_input, shell=True, check=False)


def calculate(expr):
    # Use of eval — bandit B307.
    return eval(expr)


def process(data, mode, opts, retries, threshold, debug):
    """High cyclomatic complexity — radon should flag this."""

    if mode == "a":
        if opts.get("x"):
            for _ in range(retries):
                if threshold > 0:
                    if debug:
                        return data[0]
                    elif data:
                        return data[-1]
        else:
            try:
                return data["k"]

            except Exception:  # noqa - intentional broad except
                return None

    elif mode == "b":
        if not data:
            return None

        for d in data:
            if d > threshold:
                if d > threshold * 2:
                    return d
                else:
                    return d * 2

            elif d < 0:
                return -d

    elif mode == "c":
        return [d for d in data if d > threshold] if data else None

    else:
        return data