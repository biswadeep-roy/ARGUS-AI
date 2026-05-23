"""Unified-diff parser.

Walks a unified diff and yields `ChangedHunk` records that mark the **added
lines only** with their new file paths and line numbers. Static analysers
should run against the post-change file content; this helper lets us limit
findings to lines actually touched by the PR.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from unidiff import PatchSet


@dataclass(frozen=True)
class ChangedLine:
    file_path: str
    line_number: int  # in the new file
    content: str


@dataclass
class ChangedFile:
    """A file changed in a PR."""

    path: str
    is_new: bool = False
    is_deleted: bool = False
    is_renamed: bool = False
    language: str | None = None
    added_lines: list[ChangedLine] = field(default_factory=list)
    removed_count: int = 0
    added_count: int = 0


# Map common file extensions to tree-sitter language identifiers.
EXT_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".rb": "ruby",
    ".php": "php",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "c_sharp",
    ".kt": "kotlin",
    ".swift": "swift",
    ".scala": "scala",
    ".sh": "bash",
    ".bash": "bash",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".tf": "hcl",
    ".sql": "sql",
}


def _language_for(path: str) -> str | None:
    lower = path.lower()
    for ext, lang in EXT_TO_LANG.items():
        if lower.endswith(ext):
            return lang
    return None


def parse_diff(diff_text: str) -> list[ChangedFile]:
    """Parse a unified diff into structured `ChangedFile` records."""
    patch = PatchSet.from_string(diff_text)
    result: list[ChangedFile] = []
    for pf in patch:
        path = pf.target_file or pf.source_file or ""
        # Strip leading "a/" or "b/" markers and a possible "/dev/null" target.
        for prefix in ("a/", "b/"):
            if path.startswith(prefix):
                path = path[len(prefix) :]
                break
        if path in ("/dev/null", ""):
            continue

        cf = ChangedFile(
            path=path,
            is_new=pf.is_added_file,
            is_deleted=pf.is_removed_file,
            is_renamed=pf.is_rename,
            language=_language_for(path),
        )

        for hunk in pf:
            for line in hunk:
                if line.is_added:
                    cf.added_count += 1
                    if line.target_line_no is not None:
                        cf.added_lines.append(
                            ChangedLine(
                                file_path=path,
                                line_number=line.target_line_no,
                                content=str(line.value).rstrip("\n"),
                            )
                        )
                elif line.is_removed:
                    cf.removed_count += 1
                    
        result.append(cf)
        
    return result


def files_to_review(
    changes: Iterable[ChangedFile],
    *,
    skip_deleted: bool = True,
    skip_paths: tuple[str, ...] = (
        "node_modules/",
        "venv/",
        ".venv/",
        "dist/",
        "build/",
        ".git/",
        "__pycache__/",
        "vendor/",
        ".next/",
        ".nuxt/",
    ),
    max_added_lines: int = 5000,
) -> list[ChangedFile]:
    """Return only the changed files worth reviewing.

    Filters out deletions, vendored / build directories, and absurdly large
    changes (treat 5k+ added lines as a generated diff and skip).
    """
    out: list[ChangedFile] = []
    for cf in changes:
        if skip_deleted and cf.is_deleted:
            continue
        if any(p in cf.path for p in skip_paths):
            continue
        if cf.added_count > max_added_lines:
            continue
        out.append(cf)
        
    return out


def changed_line_set(changes: Iterable[ChangedFile]) -> set[tuple[str, int]]:
    """Return the set of (path, line) tuples that were added.

    Used to filter finding results: a static-analysis hit on a line that was
    not touched in this PR is interesting context but should not block the PR.
    """
    return {
        (cl.file_path, cl.line_number)
        for cf in changes
        for cl in cf.added_lines
    }