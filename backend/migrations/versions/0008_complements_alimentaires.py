"""compléments alimentaires déclarés (Compl'Alim, données ouvertes)"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008"
down_revision: Union[str, Sequence[str], None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "supplements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ref", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("brand", sa.String(160), nullable=True),
        sa.Column("key", sa.String(420), nullable=False),
        sa.Column("form", sa.String(100), nullable=True),
        sa.Column("actives", sa.JSON(), nullable=True),
        sa.Column("substances", sa.JSON(), nullable=True),
        sa.Column("warnings", sa.Text(), nullable=True),
        sa.Column("risk_groups", sa.Text(), nullable=True),
        sa.Column("decided_on", sa.String(10), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_supplements_key", "supplements", ["key"])


def downgrade() -> None:
    op.drop_index("ix_supplements_key", table_name="supplements")
    op.drop_table("supplements")
