"""comptes enrichis, scans, médicaments confirmés, chatbot, journal du pipeline"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER_COLUMNS = [   # nouvelles colonnes de `users` ; valeurs par défaut serveur pour les lignes existantes
    sa.Column("full_name", sa.String(length=120), nullable=True),
    sa.Column("wake", sa.String(length=5), nullable=False, server_default="08:00"),
    sa.Column("bed", sa.String(length=5), nullable=False, server_default="22:00"),
    sa.Column("notify_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    sa.Column("notify_lead_min", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("consent_version", sa.String(length=20), nullable=True),
    sa.Column("consent_at", sa.DateTime(), nullable=True),
    sa.Column("allergies", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
]


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        for col in USER_COLUMNS:
            batch.add_column(col)
    op.create_table('chat_conversations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=120), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_chat_conversations_user_id'), 'chat_conversations', ['user_id'], unique=False)
    op.create_table('scan_sessions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('engine', sa.String(length=40), nullable=True),
    sa.Column('page_count', sa.Integer(), nullable=False),
    sa.Column('quality', sa.JSON(), nullable=True),
    sa.Column('ocr_lines', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('confirmed_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_scan_sessions_user_id'), 'scan_sessions', ['user_id'], unique=False)
    op.create_table('chat_messages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('conversation_id', sa.Integer(), nullable=False),
    sa.Column('role', sa.String(length=12), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('sources', sa.JSON(), nullable=False),
    sa.Column('meta', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['conversation_id'], ['chat_conversations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_chat_messages_conversation_id'), 'chat_messages', ['conversation_id'], unique=False)
    op.create_table('extracted_medications',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('scan_id', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('nom_lu', sa.String(length=120), nullable=True),
    sa.Column('drug_name', sa.String(length=255), nullable=True),
    sa.Column('match_score', sa.Float(), nullable=True),
    sa.Column('a_confirmer', sa.Boolean(), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('fields', sa.JSON(), nullable=False),
    sa.Column('candidates', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('corrections', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['scan_id'], ['scan_sessions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_extracted_medications_scan_id'), 'extracted_medications', ['scan_id'], unique=False)
    op.create_table('model_processing_logs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('scan_id', sa.Integer(), nullable=False),
    sa.Column('stage', sa.String(length=40), nullable=False),
    sa.Column('engine', sa.String(length=40), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=False),
    sa.Column('ok', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['scan_id'], ['scan_sessions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_model_processing_logs_scan_id'), 'model_processing_logs', ['scan_id'], unique=False)
    op.create_table('user_medications',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('scan_id', sa.Integer(), nullable=True),
    sa.Column('drug_name', sa.String(length=255), nullable=False),
    sa.Column('dci', sa.String(length=255), nullable=False),
    sa.Column('dose', sa.String(length=60), nullable=True),
    sa.Column('frequence', sa.String(length=60), nullable=True),
    sa.Column('duree', sa.String(length=60), nullable=True),
    sa.Column('start_date', sa.Date(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['scan_id'], ['scan_sessions.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_user_medications_dci'), 'user_medications', ['dci'], unique=False)
    op.create_index(op.f('ix_user_medications_user_id'), 'user_medications', ['user_id'], unique=False)


def downgrade() -> None:
    for table in ("user_medications", "model_processing_logs", "extracted_medications", "chat_messages",
                  "scan_sessions", "chat_conversations"):
        op.drop_table(table)
    with op.batch_alter_table("users") as batch:
        for col in reversed(USER_COLUMNS):
            batch.drop_column(col.name)
