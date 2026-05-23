"""Seed a repo's coding-standards collection in ChromaDB.

Run::

    python scripts/seed_standards.py --repo OWNER/REPO --path ./standards/
"""

from __future__ import annotations

import argparse
from pathlib import Path

from argus.core.logging import configure_logging, get_logger
from argus.tools.knowledge_base import ingest


def main() -> int:
    configure_logging()
    log = get_logger(__name__)

    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, help="OWNER/REPO")
    parser.add_argument(
        "--path",
        required=True,
        help="Directory of *.md standards files",
    )

    args = parser.parse_args()

    root = Path(args.path)

    if not root.exists():
        log.error("standards_path_missing", path=args.path)
        return 1

    docs: list[str] = []
    metas: list[dict[str, str]] = []

    for f in root.rglob("*.md"):
        docs.append(f.read_text(encoding="utf-8"))
        metas.append(
            {
                "repo": args.repo,
                "source": str(f),
            }
        )

    n = ingest(args.repo, docs, metadatas=metas)

    log.info(
        "standards_seeded",
        repo=args.repo,
        inserted=n,
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())