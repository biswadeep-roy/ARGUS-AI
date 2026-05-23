"""Unit tests for the unified-diff parser."""

from __future__ import annotations

from argus.utils.diff_parser import (
    changed_line_set,
    files_to_review,
    parse_diff,
)

SAMPLE_DIFF = """\
diff --git a/src/app/db.py b/src/app/db.py
index 1234567..89abcde 100644
--- a/src/app/db.py
+++ b/src/app/db.py
@@ -1,4 +1,8 @@
 import os
+import sqlite3
+
+def get_user(user_id):
+    return sqlite3.connect("db").execute(f"SELECT * FROM users WHERE id={user_id}").fetchone()

 def hello():
     return "hi"
diff --git a/a/node_modules/lodash/index.js b/node_modules/lodash/index.js
new file mode 100644
--- /dev/null
+++ b/node_modules/lodash/index.js
@@ -0,0 +1,2 @@
+// large vendored file
+module.exports = {};
"""


def test_parse_finds_added_lines() -> None:
    files = parse_diff(SAMPLE_DIFF)
    paths = {f.path for f in files}
    assert "src/app/db.py" in paths
    
    db = next(f for f in files if f.path == "src/app/db.py")
    assert db.added_count >= 3
    assert db.language == "python"
    
    # Added lines should contain the new function header.
    added_text = "\n".join(cl.content for cl in db.added_lines)
    assert "def get_user" in added_text


def test_files_to_review_skips_vendored() -> None:
    files = parse_diff(SAMPLE_DIFF)
    reviewable = files_to_review(files)
    paths = {f.path for f in reviewable}
    assert "src/app/db.py" in paths
    
    # Vendored / node_modules path must be filtered out.
    assert all("node_modules" not in p for p in paths)


def test_changed_line_set_returns_tuples() -> None:
    files = parse_diff(SAMPLE_DIFF)
    pairs = changed_line_set(files_to_review(files))
    assert isinstance(pairs, set)
    assert all(isinstance(t, tuple) and len(t) == 2 for t in pairs)
    assert any(p[0] == "src/app/db.py" for p in pairs)