"""propositions de catalogue (staging) et journal d'audit du catalogue"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "catalog_proposals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("scan_item_id", sa.Integer(), nullable=True),
        sa.Column("ocr_text", sa.String(length=200), nullable=True),
        sa.Column("query", sa.String(length=80), nullable=True),
        sa.Column("brand_name", sa.String(length=255), nullable=False),
        sa.Column("dci", sa.String(length=255), nullable=True),
        sa.Column("strength", sa.String(length=50), nullable=True),
        sa.Column("form", sa.String(length=100), nullable=True),
        sa.Column("therapeutic_class", sa.String(length=150), nullable=True),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("source_id", sa.String(length=60), nullable=True),
        sa.Column("source_url", sa.String(length=300), nullable=True),
        sa.Column("source_version", sa.String(length=40), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(), nullable=False),
        sa.Column("provenance", sa.JSON(), nullable=False),
        sa.Column("raw", sa.JSON(), nullable=False),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.Column("duplicates", sa.JSON(), nullable=False),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("drug_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["scan_item_id"], ["extracted_medications.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["drug_id"], ["drugs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_catalog_proposals_status"), "catalog_proposals", ["status"], unique=False)
    op.create_table(
        "catalog_audit_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("proposal_id", sa.Integer(), nullable=True),
        sa.Column("drug_id", sa.Integer(), nullable=True),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_catalog_audit_log_at"), "catalog_audit_log", ["at"], unique=False)
    op.create_index(op.f("ix_catalog_audit_log_proposal_id"), "catalog_audit_log", ["proposal_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_catalog_audit_log_proposal_id"), table_name="catalog_audit_log")
    op.drop_index(op.f("ix_catalog_audit_log_at"), table_name="catalog_audit_log")
    op.drop_table("catalog_audit_log")
    op.drop_index(op.f("ix_catalog_proposals_status"), table_name="catalog_proposals")
    op.drop_table("catalog_proposals")
