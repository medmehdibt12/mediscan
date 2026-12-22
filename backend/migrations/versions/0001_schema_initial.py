"""schéma historique : médicaments, interactions, utilisateurs

Reflète ce que `Base.metadata.create_all` créait avant l'introduction d'Alembic.
Base déjà existante ? `alembic stamp 0001` puis `alembic upgrade head`.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('drugs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('brand_name', sa.String(length=255), nullable=False),
    sa.Column('dci', sa.String(length=255), nullable=False),
    sa.Column('strength', sa.String(length=50), nullable=True),
    sa.Column('form', sa.String(length=100), nullable=True),
    sa.Column('therapeutic_class', sa.String(length=150), nullable=True),
    sa.Column('max_daily_mg', sa.Integer(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_drugs_brand_name'), 'drugs', ['brand_name'], unique=False)
    op.create_index(op.f('ix_drugs_dci'), 'drugs', ['dci'], unique=False)
    op.create_table('interactions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dci_a', sa.String(length=255), nullable=False),
    sa.Column('dci_b', sa.String(length=255), nullable=False),
    sa.Column('severity', sa.String(length=20), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_interactions_dci_a'), 'interactions', ['dci_a'], unique=False)
    op.create_index(op.f('ix_interactions_dci_b'), 'interactions', ['dci_b'], unique=False)
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('hashed_password', sa.String(length=255), nullable=False),
    sa.Column('role', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")
    op.drop_index(op.f("ix_interactions_dci_b"), table_name="interactions")
    op.drop_index(op.f("ix_interactions_dci_a"), table_name="interactions")
    op.drop_table("interactions")
    op.drop_index(op.f("ix_drugs_dci"), table_name="drugs")
    op.drop_index(op.f("ix_drugs_brand_name"), table_name="drugs")
    op.drop_table("drugs")
