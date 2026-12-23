"""Base de connaissances pharmaceutiques (Phase 2).

Principes :
- chaque donnée garde sa PROVENANCE : source, identifiant externe, date de récupération, date de mise à jour par la source,
  pays de référence, niveau de fiabilité et statut de validation ;
- un médicament autorisé dans un pays ne l'est pas automatiquement dans un autre : le pays est porté par chaque produit ;
- rien n'est inventé : une donnée absente reste absente (NULL), jamais « complétée ».
"""
from datetime import date, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from .database import Base

# Statuts de validation. Seuls IMPORTED et VALIDATED alimentent les analyses : une donnée médicale critique créée par un
# enrichissement automatique reste PENDING_REVIEW jusqu'à la relecture d'un humain (rôle reviewer).
IMPORTED, PENDING, VALIDATED, REJECTED = "imported", "pending_review", "validated", "rejected"
USABLE = (IMPORTED, VALIDATED)
RELIABILITY = ("official", "curated", "community", "unverified")

# Niveaux d'interaction, définis par les sources (jamais par un modèle de langage).
LEVELS = ("contraindicated", "major", "moderate", "minor", "insufficient")


def _now() -> datetime:
    return datetime.now()


class Provenance:
    """Colonnes de provenance communes à toutes les données de connaissance."""

    @declared_attr
    def source_id(cls) -> Mapped[int | None]:
        return mapped_column(ForeignKey("ref_sources.id", ondelete="SET NULL"), nullable=True, index=True)

    external_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)         # récupéré chez la source
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # dernière mise à jour déclarée par la source
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)                # pays de référence (ISO 3166-1 alpha-2)
    reliability: Mapped[str] = mapped_column(String(12), default="unverified")
    validation_status: Mapped[str] = mapped_column(String(16), default=IMPORTED, index=True)
    validated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class RefSource(Base):
    """Une source de référence (BDPM, DDInter, RxNorm, openFDA...)."""
    __tablename__ = "ref_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    reliability: Mapped[str] = mapped_column(String(12), default="unverified")
    url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Substance(Provenance, Base):
    """Substance active (DCI). Une ligne par substance, quel que soit le nombre de médicaments qui la contiennent."""
    __tablename__ = "substances"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(160), unique=True)     # nom normalisé (sans accents ni casse)
    name: Mapped[str] = mapped_column(String(160))
    name_en: Mapped[str | None] = mapped_column(String(160), nullable=True)
    atc_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SubstanceAlias(Base):
    __tablename__ = "substance_aliases"
    __table_args__ = (UniqueConstraint("substance_id", "alias_key", name="uq_substance_alias"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    substance_id: Mapped[int] = mapped_column(ForeignKey("substances.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(160))
    alias_key: Mapped[str] = mapped_column(String(160), index=True)
    lang: Mapped[str | None] = mapped_column(String(5), nullable=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("ref_sources.id", ondelete="SET NULL"), nullable=True)


class SubstanceFamily(Provenance, Base):
    """Groupe de substances. `kind` précise ce que le groupe signifie, car cela change la conclusion d'une alerte :
    therapeutic_class = même usage (n'implique PAS une allergie croisée) ; chemical_family / allergen_group = groupe
    d'allergie croisée documenté par une source (donnée critique, à faire valider)."""
    __tablename__ = "substance_families"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(160), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(20), default="therapeutic_class")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class FamilyMember(Base):
    __tablename__ = "family_members"
    __table_args__ = (UniqueConstraint("family_id", "substance_id", name="uq_family_member"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("substance_families.id", ondelete="CASCADE"), index=True)
    substance_id: Mapped[int] = mapped_column(ForeignKey("substances.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("ref_sources.id", ondelete="SET NULL"), nullable=True)


class Product(Provenance, Base):
    """Médicament commercialisé (une présentation ou une marque). Le pays est celui du catalogue source."""
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("source_id", "external_id", name="uq_product_source_ext"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    key: Mapped[str] = mapped_column(String(255), index=True)
    form: Mapped[str | None] = mapped_column(String(100), nullable=True)
    strength: Mapped[str | None] = mapped_column(String(80), nullable=True)
    route: Mapped[str | None] = mapped_column(String(60), nullable=True)
    rx_status: Mapped[str | None] = mapped_column(String(20), nullable=True)   # ordonnance | libre | hospitalier | NULL = inconnu
    is_generic: Mapped[bool | None] = mapped_column(nullable=True)
    manufacturer: Mapped[str | None] = mapped_column(String(160), nullable=True)
    legacy_drug_id: Mapped[int | None] = mapped_column(ForeignKey("drugs.id", ondelete="SET NULL"), nullable=True, index=True)


class ProductComponent(Base):
    """Composition : substances actives et excipients. Un excipient peut ne pas avoir de substance associée."""
    __tablename__ = "product_components"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10), default="active")   # active | excipient
    substance_id: Mapped[int | None] = mapped_column(ForeignKey("substances.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    name_key: Mapped[str] = mapped_column(String(160), index=True)
    amount: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("ref_sources.id", ondelete="SET NULL"), nullable=True)


class KnowledgeFact(Provenance, Base):
    """Information documentaire sur un produit ou une substance : indication, contre-indication, effet indésirable,
    précaution, conservation, notice. Le texte est celui de la source, jamais reformulé par un modèle."""
    __tablename__ = "knowledge_facts"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=True, index=True)
    substance_id: Mapped[int | None] = mapped_column(ForeignKey("substances.id", ondelete="CASCADE"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(24), index=True)
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(5), nullable=True)
    reference_url: Mapped[str | None] = mapped_column(String(255), nullable=True)


class InteractionRecord(Provenance, Base):
    """Interaction documentée entre deux substances (a < b). Le niveau est celui de la source (`source_level` conserve
    le libellé d'origine) ; plusieurs sources peuvent documenter la même paire."""
    __tablename__ = "interaction_records"
    __table_args__ = (UniqueConstraint("substance_a_id", "substance_b_id", "source_id", name="uq_interaction_pair_source"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    substance_a_id: Mapped[int] = mapped_column(ForeignKey("substances.id", ondelete="CASCADE"), index=True)
    substance_b_id: Mapped[int] = mapped_column(ForeignKey("substances.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(16))
    source_level: Mapped[str | None] = mapped_column(String(60), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    mechanism: Mapped[str | None] = mapped_column(Text, nullable=True)
    consequences: Mapped[str | None] = mapped_column(Text, nullable=True)
    precautions: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_url: Mapped[str | None] = mapped_column(String(255), nullable=True)


class HealthProfile(Base):
    """Profil de santé : n'existe qu'après un consentement explicite, supprimable à tout moment."""
    __tablename__ = "health_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    consent_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    consent_version: Mapped[str] = mapped_column(String(20), default="2026-12")
    pregnancy_status: Mapped[str | None] = mapped_column(String(16), nullable=True)   # pregnant | breastfeeding | none ; NULL = non renseigné
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class UserAllergy(Base):
    """Allergie ou intolérance déclarée. Privée : toujours filtrée par user_id."""
    __tablename__ = "user_allergies"
    __table_args__ = (UniqueConstraint("user_id", "kind", "label_key", name="uq_user_allergy"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))   # substance | family | excipient | reaction_history
    label: Mapped[str] = mapped_column(String(160))
    label_key: Mapped[str] = mapped_column(String(160))
    substance_id: Mapped[int | None] = mapped_column(ForeignKey("substances.id", ondelete="SET NULL"), nullable=True)
    family_id: Mapped[int | None] = mapped_column(ForeignKey("substance_families.id", ondelete="SET NULL"), nullable=True)
    reaction: Mapped[str | None] = mapped_column(String(255), nullable=True)   # texte libre de l'utilisateur
    declared_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SubstanceXref(Base):
    """Identifiant d'une substance dans une source externe (RxCUI, CID PubChem…), avec le résultat du rapprochement."""
    __tablename__ = "substance_xrefs"
    __table_args__ = (UniqueConstraint("substance_id", "source_id", "id_type", name="uq_substance_xref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    substance_id: Mapped[int] = mapped_column(ForeignKey("substances.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("ref_sources.id", ondelete="CASCADE"))
    id_type: Mapped[str] = mapped_column(String(24))              # rxcui | pubchem_cid | spl_set_id …
    value: Mapped[str] = mapped_column(String(80))
    source_name: Mapped[str | None] = mapped_column(String(255), nullable=True)   # nom canonique donné par la source
    match: Mapped[str] = mapped_column(String(12), default="exact")               # exact | alias | none (vérification du nom)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SourceCache(Base):
    """Cache des réponses de sources externes : évite de redemander et permet de répondre si la source est indisponible."""
    __tablename__ = "source_cache"

    id: Mapped[int] = mapped_column(primary_key=True)
    cache_key: Mapped[str] = mapped_column(String(64), unique=True)
    source_code: Mapped[str] = mapped_column(String(40), index=True)
    url: Mapped[str] = mapped_column(String(500))
    status: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Supplement(Base):
    """Complément alimentaire déclaré en France (Compl'Alim, données ouvertes). Table à part des médicaments : la déclaration dit ce
    que contient le produit, elle n'est ni une autorisation de médicament ni une preuve d'efficacité ou d'innocuité."""
    __tablename__ = "supplements"

    id: Mapped[int] = mapped_column(primary_key=True)
    ref: Mapped[str] = mapped_column(String(40), unique=True)            # complalim:<identifiant officiel>
    name: Mapped[str] = mapped_column(String(255))
    brand: Mapped[str | None] = mapped_column(String(160), nullable=True)
    key: Mapped[str] = mapped_column(String(420), index=True)            # nom + marque, sans accents ni casse
    form: Mapped[str | None] = mapped_column(String(100), nullable=True)
    actives: Mapped[list | None] = mapped_column(JSON, nullable=True)    # ingrédients actifs déclarés ; NULL = composition illisible
    substances: Mapped[list | None] = mapped_column(JSON, nullable=True) # ceux dont une interaction officielle est connue
    warnings: Mapped[str | None] = mapped_column(Text, nullable=True)    # mises en garde du fabricant
    risk_groups: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_on: Mapped[str | None] = mapped_column(String(10), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SyncRun(Base):
    """Journal des synchronisations (import ou enrichissement) : ce qui a été fait, ce qui a échoué."""
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))                 # anmps | bdpm | enrich
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="running")   # running | done | partial | failed
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
