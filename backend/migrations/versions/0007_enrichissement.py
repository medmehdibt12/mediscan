"""enrichissement : identifiants externes, cache des sources, journal de synchronisation"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "substance_xrefs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("substance_id", sa.Integer(), sa.ForeignKey("substances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("ref_sources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("id_type", sa.String(24), nullable=False),
        sa.Column("value", sa.String(80), nullable=False),
        sa.Column("source_name", sa.String(255), nullable=True),
        sa.Column("match", sa.String(12), nullable=False, server_default="exact"),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("substance_id", "source_id", "id_type", name="uq_substance_xref"),
    )
    op.create_index("ix_substance_xrefs_substance_id", "substance_xrefs", ["substance_id"])
    op.create_table(
        "source_cache",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cache_key", sa.String(64), nullable=False, unique=True),
        sa.Column("source_code", sa.String(40), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_source_cache_source_code", "source_cache", ["source_code"])
    op.create_table(
        "sync_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="running"),
        sa.Column("report", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("sync_runs")
    op.drop_index("ix_source_cache_source_code", table_name="source_cache")
    op.drop_table("source_cache")
    op.drop_index("ix_substance_xrefs_substance_id", table_name="substance_xrefs")
    op.drop_table("substance_xrefs")
