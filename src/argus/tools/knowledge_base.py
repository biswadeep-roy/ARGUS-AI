"""Knowledge base tool — RAG over the repo's own coding standards.

If a repository commits a `.argus/standards.md` (or any docs under
`.argus/`), the ingestion script loads them into a per-repo ChromaDB
collection. The senior synthesizer agent queries this to tailor comments to
the team's conventions.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from argus.core.config import get_settings
from argus.core.logging import get_logger

logger = get_logger(__name__)

_client_lock = threading.Lock()
_chroma_client: Any = None


def _client() -> Any:
    global _chroma_client

    with _client_lock:
        if _chroma_client is None:
            import chromadb  # noqa: WPS433

            settings = get_settings()

            persist_dir = Path(settings.chroma_persist_dir)
            persist_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

            _chroma_client = chromadb.PersistentClient(
                path=str(persist_dir)
            )

    return _chroma_client


def _collection(name: str) -> Any:
    return _client().get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )


def ingest(
    repo_full_name: str,
    documents: list[str],
    metadatas: list[dict[str, Any]] | None = None,
) -> int:
    """Bulk-load coding standards for a repo."""

    if not documents:
        return 0

    coll = _collection(
        _safe_collection_name(repo_full_name)
    )

    ids = [
        f"{repo_full_name}:doc:{i}"
        for i in range(len(documents))
    ]

    coll.upsert(
        documents=documents,
        metadatas=metadatas
        or [{"repo": repo_full_name} for _ in documents],
        ids=ids,
    )

    return len(documents)


def _safe_collection_name(
    repo_full_name: str,
) -> str:
    return (
        "repo_"
        + repo_full_name.replace("/", "_")
        .replace("-", "_")
        .lower()
    )


class KBQueryInput(BaseModel):
    repo_full_name: str = Field(
        ...,
        min_length=3,
    )

    query: str = Field(
        ...,
        min_length=2,
        max_length=1000,
    )

    top_k: int = Field(
        4,
        ge=1,
        le=10,
    )


class KnowledgeBaseTool(BaseTool):
    name: str = "knowledge_base_tool"

    description: str = (
        "Query the repository's coding standards / conventions "
        "knowledge base. Input JSON: `repo_full_name`, `query`, "
        "optional `top_k` (default 4). Returns matching passages "
        "with metadata."
    )

    args_schema: type[BaseModel] = KBQueryInput

    def _run(
        self,
        **kwargs: Any,
    ) -> str:
        try:
            params = KBQueryInput(**kwargs)

        except Exception as exc:  # noqa: BLE001
            return json.dumps(
                {"error": f"Invalid input: {exc}"}
            )

        try:
            coll = _collection(
                _safe_collection_name(
                    params.repo_full_name
                )
            )

            res = coll.query(
                query_texts=[params.query],
                n_results=params.top_k,
            )

            docs = (
                res.get("documents") or [[]]
            )[0]

            metas = (
                res.get("metadatas") or [[]]
            )[0]

            dists = (
                res.get("distances") or [[]]
            )[0]

            hits = [
                {
                    "text": d,
                    "metadata": m,
                    "distance": dist,
                }
                for d, m, dist in zip(
                    docs,
                    metas,
                    dists,
                    strict=False,
                )
            ]

            return json.dumps(
                {
                    "query": params.query,
                    "hits": hits,
                },
                indent=2,
            )

        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "kb_query_failed",
                error=str(exc),
            )

            return json.dumps(
                {
                    "error": f"KB query failed: {exc}",
                    "hits": [],
                }
            )