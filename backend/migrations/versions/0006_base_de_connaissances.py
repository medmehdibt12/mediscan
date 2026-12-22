"""base de connaissances pharmaceutiques : sources, substances, produits, interactions documentées, profil de santé"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _prov():
    return [
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("ref_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("external_id", sa.String(120), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(), nullable=True),
        sa.Column("country", sa.String(2), nullable=True),
        sa.Column("reliability", sa.String(12), nullable=False, server_default="unverified"),
        sa.Column("validation_status", sa.String(16), nullable=False, server_default="imported"),
        sa.Column("validated_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("validated_at", sa.DateTime(), nullable=True),
    ]


def _idx(table):
    op.create_index(f"ix_{table}_source_id", table, ["source_id"])
    op.create_index(f"ix_{table}_validation_status", table, ["validation_status"])


def upgrade() -> None:
    op.create_table("ref_sources",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("country", sa.String(2), nullable=True),
        sa.Column("reliability", sa.String(12), nullable=False, server_default="unverified"),
        sa.Column("url", sa.String(255), nullable=True), sa.Column("notes", sa.Text(), nullable=True))

    op.create_table("substances",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("key", sa.String(160), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("name_en", sa.String(160), nullable=True),
        sa.Column("atc_code", sa.String(10), nullable=True), sa.Column("created_at", sa.DateTime(), nullable=False), *_prov())
    _idx("substances")

    op.create_table("substance_aliases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("substance_id", sa.Integer(), sa.ForeignKey("substances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("alias", sa.String(160), nullable=False), sa.Column("alias_key", sa.String(160), nullable=False),
        sa.Column("lang", sa.String(5), nullable=True),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("ref_sources.id", ondelete="SET NULL"), nullable=True),
        sa.UniqueConstraint("substance_id", "alias_key", name="uq_substance_alias"))
    op.create_index("ix_substance_aliases_substance_id", "substance_aliases", ["substance_id"])
    op.create_index("ix_substance_aliases_alias_key", "substance_aliases", ["alias_key"])

    op.create_table("substance_families",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("key", sa.String(160), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("kind", sa.String(20), nullable=False, server_default="therapeutic_class"),
        sa.Column("description", sa.Text(), nullable=True), *_prov())
    _idx("substance_families")

    op.create_table("family_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("family_id", sa.Integer(), sa.ForeignKey("substance_families.id", ondelete="CASCADE"), nullable=False),
        sa.Column("substance_id", sa.Integer(), sa.ForeignKey("substances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("ref_sources.id", ondelete="SET NULL"), nullable=True),
        sa.UniqueConstraint("family_id", "substance_id", name="uq_family_member"))
    op.create_index("ix_family_members_family_id", "family_members", ["family_id"])
    op.create_index("ix_family_members_substance_id", "family_members", ["substance_id"])

    op.create_table("products",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(255), nullable=False),
        sa.Column("key", sa.String(255), nullable=False), sa.Column("form", sa.String(100), nullable=True),
        sa.Column("strength", sa.String(80), nullable=True), sa.Column("route", sa.String(60), nullable=True),
        sa.Column("rx_status", sa.String(20), nullable=True), sa.Column("is_generic", sa.Boolean(), nullable=True),
        sa.Column("manufacturer", sa.String(160), nullable=True),
        sa.Column("legacy_drug_id", sa.Integer(), sa.ForeignKey("drugs.id", ondelete="SET NULL"), nullable=True),
        *_prov(), sa.UniqueConstraint("source_id", "external_id", name="uq_product_source_ext"))
    _idx("products"); op.create_index("ix_products_key", "products", ["key"]); op.create_index("ix_products_legacy_drug_id", "products", ["legacy_drug_id"])

    op.create_table("product_components",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(10), nullable=False, server_default="active"),
        sa.Column("substance_id", sa.Integer(), sa.ForeignKey("substances.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("name_key", sa.String(160), nullable=False),
        sa.Column("amount", sa.String(80), nullable=True),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("ref_sources.id", ondelete="SET NULL"), nullable=True))
    for c in ("product_id", "substance_id", "name_key"):
        op.create_index(f"ix_product_components_{c}", "product_components", [c])

    op.create_table("knowledge_facts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=True),
        sa.Column("substance_id", sa.Integer(), sa.ForeignKey("substances.id", ondelete="CASCADE"), nullable=True),
        sa.Column("kind", sa.String(24), nullable=False), sa.Column("text", sa.Text(), nullable=False),
        sa.Column("language", sa.String(5), nullable=True), sa.Column("reference_url", sa.String(255), nullable=True), *_prov())
    _idx("knowledge_facts")
    for c in ("product_id", "substance_id", "kind"):
        op.create_index(f"ix_knowledge_facts_{c}", "knowledge_facts", [c])

    op.create_table("interaction_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("substance_a_id", sa.Integer(), sa.ForeignKey("substances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("substance_b_id", sa.Integer(), sa.ForeignKey("substances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("level", sa.String(16), nullable=False), sa.Column("source_level", sa.String(60), nullable=True),
        sa.Column("description", sa.Text(), nullable=True), sa.Column("mechanism", sa.Text(), nullable=True),
        sa.Column("consequences", sa.Text(), nullable=True), sa.Column("precautions", sa.Text(), nullable=True),
        sa.Column("reference_url", sa.String(255), nullable=True), *_prov(),
        sa.UniqueConstraint("substance_a_id", "substance_b_id", "source_id", name="uq_interaction_pair_source"))
    _idx("interaction_records")
    op.create_index("ix_interaction_records_substance_a_id", "interaction_records", ["substance_a_id"])
    op.create_index("ix_interaction_records_substance_b_id", "interaction_records", ["substance_b_id"])

    op.create_table("health_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("consent_at", sa.DateTime(), nullable=False), sa.Column("consent_version", sa.String(20), nullable=False),
        sa.Column("pregnancy_status", sa.String(16), nullable=True), sa.Column("updated_at", sa.DateTime(), nullable=False))

    op.create_table("user_allergies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False), sa.Column("label", sa.String(160), nullable=False),
        sa.Column("label_key", sa.String(160), nullable=False),
        sa.Column("substance_id", sa.Integer(), sa.ForeignKey("substances.id", ondelete="SET NULL"), nullable=True),
        sa.Column("family_id", sa.Integer(), sa.ForeignKey("substance_families.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reaction", sa.String(255), nullable=True), sa.Column("declared_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "kind", "label_key", name="uq_user_allergy"))
    op.create_index("ix_user_allergies_user_id", "user_allergies", ["user_id"])


def downgrade() -> None:
    for t in ("user_allergies", "health_profiles", "interaction_records", "knowledge_facts", "product_components", "products",
              "family_members", "substance_families", "substance_aliases", "substances", "ref_sources"):
        op.drop_table(t)
