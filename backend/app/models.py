from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def _now() -> datetime:
    return datetime.utcnow()


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="patient")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    full_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # préférences de planning / notifications
    wake: Mapped[str] = mapped_column(String(5), default="08:00")
    bed: Mapped[str] = mapped_column(String(5), default="22:00")
    notify_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_lead_min: Mapped[int] = mapped_column(Integer, default=0)
    # consentement (RGPD) : version des conditions acceptées et date
    consent_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    allergies: Mapped[list] = mapped_column(JSON, default=list)


class LoginAttempt(Base):
    """Essai de connexion ou d'inscription : empreinte de la clé (jamais l'e-mail ni l'adresse) et date. Effacé après 24 heures."""
    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), index=True)
    at: Mapped[float] = mapped_column(Float, index=True)            # secondes depuis 1970


class Drug(Base):
    __tablename__ = "drugs"

    id: Mapped[int] = mapped_column(primary_key=True)
    brand_name: Mapped[str] = mapped_column(String(255), index=True)
    dci: Mapped[str] = mapped_column(String(255), index=True)
    strength: Mapped[str | None] = mapped_column(String(50), nullable=True)
    form: Mapped[str | None] = mapped_column(String(100), nullable=True)
    therapeutic_class: Mapped[str | None] = mapped_column(String(150), nullable=True)
    max_daily_mg: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Interaction(Base):
    __tablename__ = "interactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    dci_a: Mapped[str] = mapped_column(String(255), index=True)
    dci_b: Mapped[str] = mapped_column(String(255), index=True)
    severity: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)


class ScanSession(Base):
    """Un scan d'ordonnance. L'image n'est jamais conservée : seuls les résultats le sont."""
    __tablename__ = "scan_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="needs_review")  # needs_review | confirmed | failed
    engine: Mapped[str | None] = mapped_column(String(40), nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, default=1)
    quality: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ocr_lines: Mapped[dict | None] = mapped_column(JSON, nullable=True)   # sorties brutes de chaque moteur (traçabilité)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    items: Mapped[list["ExtractedMedication"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", order_by="ExtractedMedication.position")
    logs: Mapped[list["ProcessingLog"]] = relationship(cascade="all, delete-orphan")


class ExtractedMedication(Base):
    """Un médicament lu sur l'ordonnance, avec la provenance de chaque champ."""
    __tablename__ = "extracted_medications"

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_id: Mapped[int] = mapped_column(ForeignKey("scan_sessions.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    nom_lu: Mapped[str | None] = mapped_column(String(120), nullable=True)
    drug_name: Mapped[str | None] = mapped_column(String(255), nullable=True)   # nom de la base, si reconnu
    match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    a_confirmer: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    fields: Mapped[dict] = mapped_column(JSON, default=dict)        # dose / frequence / duree -> provenance
    candidates: Mapped[list] = mapped_column(JSON, default=list)    # noms proposés (jamais confirmés d'office)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | corrected | confirmed | rejected
    corrections: Mapped[dict] = mapped_column(JSON, default=dict)   # ce que l'utilisateur a modifié

    scan: Mapped[ScanSession] = relationship(back_populates="items")


class UserMedication(Base):
    """Médicament CONFIRMÉ par l'utilisateur : seule source du planning, des alertes et du chatbot."""
    __tablename__ = "user_medications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scan_id: Mapped[int | None] = mapped_column(ForeignKey("scan_sessions.id", ondelete="SET NULL"), nullable=True)
    drug_name: Mapped[str] = mapped_column(String(255))
    dci: Mapped[str] = mapped_column(String(255), index=True)
    dose: Mapped[str | None] = mapped_column(String(60), nullable=True)
    frequence: Mapped[str | None] = mapped_column(String(60), nullable=True)
    duree: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # catalogue = médicament du catalogue (interactions vérifiées) ; personnel = produit enregistré par l'utilisateur, NON vérifié
    catalog_status: Mapped[str] = mapped_column(String(12), default="catalogue", server_default="catalogue")
    start_date: Mapped[date] = mapped_column(Date, default=date.today)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ChatConversation(Base):
    __tablename__ = "chat_conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120), default="Nouvelle conversation")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    messages: Mapped[list["ChatMessage"]] = relationship(
        cascade="all, delete-orphan", order_by="ChatMessage.id")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("chat_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(12))   # user | assistant
    content: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)   # mode (llm / extractif / garde-fou), catégorie bloquée...
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ProcessingLog(Base):
    """Journal technique du pipeline : étapes, moteurs, durées. Jamais de contenu d'ordonnance."""
    __tablename__ = "model_processing_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_id: Mapped[int] = mapped_column(ForeignKey("scan_sessions.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(40))
    engine: Mapped[str | None] = mapped_column(String(40), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CatalogProposal(Base):
    """Médicament PROPOSÉ pour le catalogue de référence. Ce n'est PAS du catalogue : rien ici n'alimente les
    interactions, le planning ni le chatbot tant qu'un relecteur n'a pas validé (statut « valide »)."""
    __tablename__ = "catalog_proposals"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(24), default="a_verifier", index=True)
    # a_verifier -> en_attente_validation -> valide | rejete
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    scan_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("extracted_medications.id", ondelete="SET NULL"), nullable=True)
    ocr_text: Mapped[str | None] = mapped_column(String(200), nullable=True)      # nom lu par l'OCR, conservé tel quel
    query: Mapped[str | None] = mapped_column(String(80), nullable=True)           # nom effectivement cherché
    brand_name: Mapped[str] = mapped_column(String(255))
    dci: Mapped[str | None] = mapped_column(String(255), nullable=True)
    strength: Mapped[str | None] = mapped_column(String(50), nullable=True)
    form: Mapped[str | None] = mapped_column(String(100), nullable=True)
    therapeutic_class: Mapped[str | None] = mapped_column(String(150), nullable=True)
    source: Mapped[str] = mapped_column(String(40))
    source_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    source_version: Mapped[str | None] = mapped_column(String(40), nullable=True)   # date du fichier source
    retrieved_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)      # champ -> {source, source_id, at}
    raw: Mapped[dict] = mapped_column(JSON, default=dict)             # enregistrement brut de la source
    notes: Mapped[list] = mapped_column(JSON, default=list)           # avertissements affichés au relecteur
    duplicates: Mapped[list] = mapped_column(JSON, default=list)      # noms proches déjà au catalogue
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    drug_id: Mapped[int | None] = mapped_column(ForeignKey("drugs.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CatalogAuditLog(Base):
    """Journal des modifications du catalogue : ajout seulement (aucune route ne modifie ni ne supprime une ligne)."""
    __tablename__ = "catalog_audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    action: Mapped[str] = mapped_column(String(30))       # create | submit | approve | reject
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)   # sans clé étrangère : le journal survit au compte
    proposal_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    drug_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    before: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class UserProduct(Base):
    """Produit de santé propre à un utilisateur : médicament absent du catalogue, complément alimentaire, parapharmacie...
    Jamais partagé, jamais vérifié : MediScan n'a aucune donnée d'interaction dessus. Sert à reconnaître le produit aux
    scans suivants et à le confirmer dans le traitement, avec la mention « non vérifié »."""
    __tablename__ = "user_products"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_user_product_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    key: Mapped[str] = mapped_column(String(120))                 # nom normalisé (sans accents ni casse) : unicité par utilisateur
    category: Mapped[str] = mapped_column(String(30), default="autre")
    composition: Mapped[str | None] = mapped_column(String(255), nullable=True)   # tel que lu ou saisi, jamais complété
    form: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="saisie")              # saisie | ordonnance
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class NotificationRead(Base):
    """État « lu » d'une notification. Les notifications elles-mêmes ne sont pas stockées : elles sont recalculées à partir
    des données réelles (planning, scans, analyse des interactions). Seule la clé stable de chacune est mémorisée ici."""
    __tablename__ = "notification_reads"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_notification_read"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(160))
    read_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# Base de connaissances (Phase 2) : importée en fin de module pour que `models.Substance` etc. existent.
from .models_knowledge import *  # noqa: E402,F401,F403
from .models_knowledge import USABLE, VALIDATED, PENDING, IMPORTED, REJECTED  # noqa: E402,F401
