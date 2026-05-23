"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-22 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False, unique=True),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "is_superuser",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.create_table(
        "repositories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "full_name",
            sa.String(length=200),
            nullable=False,
            unique=True,
        ),
        sa.Column("installation_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "default_branch",
            sa.String(length=200),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.create_index(
        "ix_repositories_installation_id",
        "repositories",
        ["installation_id"],
    )

    op.create_table(
        "reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),

        sa.Column(
            "repository_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),

        sa.Column("pr_number", sa.Integer(), nullable=False),
        sa.Column("head_sha", sa.String(length=64), nullable=False),
        sa.Column("base_sha", sa.String(length=64), nullable=False),

        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
        ),

        sa.Column(
            "verdict",
            sa.String(length=20),
            nullable=True,
        ),

        sa.Column(
            "summary_text",
            sa.Text(),
            nullable=True,
        ),

        sa.Column(
            "findings_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),

        sa.Column(
            "blocking_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),

        sa.Column(
            "metrics",
            postgresql.JSONB(),
            nullable=True,
        ),

        sa.Column(
            "error",
            sa.Text(),
            nullable=True,
        ),

        sa.Column(
            "duration_seconds",
            sa.Float(),
            nullable=True,
        ),

        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),

        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.create_index(
        "ix_reviews_repository_id",
        "reviews",
        ["repository_id"],
    )

    op.create_index(
        "ix_reviews_pr_number",
        "reviews",
        ["pr_number"],
    )

    op.create_index(
        "ix_reviews_status",
        "reviews",
        ["status"],
    )

    op.create_index(
        "ix_reviews_verdict",
        "reviews",
        ["verdict"],
    )

    op.create_table(
        "findings",

        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),

        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),

            sa.ForeignKey(
                "reviews.id",
                ondelete="CASCADE",
            ),

            nullable=False,
        ),

        sa.Column(
            "file_path",
            sa.String(length=500),
            nullable=False,
        ),

        sa.Column(
            "line_start",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "line_end",
            sa.Integer(),
            nullable=False,
        ),

        sa.Column(
            "severity",
            sa.String(length=20),
            nullable=False,
        ),

        sa.Column(
            "category",
            sa.String(length=40),
            nullable=False,
        ),

        sa.Column(
            "title",
            sa.String(length=200),
            nullable=False,
        ),

        sa.Column(
            "message",
            sa.Text(),
            nullable=False,
        ),

        sa.Column(
            "rule_id",
            sa.String(length=200),
            nullable=True,
        ),

        sa.Column(
            "tool",
            sa.String(length=50),
            nullable=False,
        ),

        sa.Column(
            "confidence",
            sa.Float(),
            nullable=False,
            server_default="0.8",
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.create_index(
        "ix_findings_review_id",
        "findings",
        ["review_id"],
    )

    op.create_index(
        "ix_findings_severity",
        "findings",
        ["severity"],
    )

    op.create_index(
        "ix_findings_category",
        "findings",
        ["category"],
    )

    op.create_index(
        "ix_findings_tool",
        "findings",
        ["tool"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_findings_tool",
        table_name="findings",
    )

    op.drop_index(
        "ix_findings_category",
        table_name="findings",
    )

    op.drop_index(
        "ix_findings_severity",
        table_name="findings",
    )

    op.drop_index(
        "ix_findings_review_id",
        table_name="findings",
    )

    op.drop_table("findings")

    op.drop_index(
        "ix_reviews_verdict",
        table_name="reviews",
    )

    op.drop_index(
        "ix_reviews_status",
        table_name="reviews",
    )

    op.drop_index(
        "ix_reviews_pr_number",
        table_name="reviews",
    )

    op.drop_index(
        "ix_reviews_repository_id",
        table_name="reviews",
    )

    op.drop_table("reviews")

    op.drop_index(
        "ix_repositories_installation_id",
        table_name="repositories",
    )

    op.drop_table("repositories")

    op.drop_table("users")