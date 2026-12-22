"""produits personnels (hors catalogue, compléments alimentaires...) et statut de catalogue des médicaments de l'utilisateur"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("composition", sa.String(length=255), nullable=True),
        sa.Column("form", sa.String(length=100), nullable=True),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "key", name="uq_user_product_key"),
    )
    op.create_index("ix_user_products_user_id", "user_products", ["user_id"])
    op.add_column("user_medications", sa.Column("catalog_status", sa.String(length=12), nullable=False, server_default="catalogue"))


def downgrade() -> None:
    op.drop_column("user_medications", "catalog_status")
    op.drop_index("ix_user_products_user_id", table_name="user_products")
    op.drop_table("user_products")
