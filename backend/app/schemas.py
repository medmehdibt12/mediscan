"""Schémas Pydantic des nouvelles routes (les routes historiques /prescriptions/* gardent leurs schémas dans main.py)."""
from datetime import date, datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from .core.security import MAX_PASSWORD_BYTES

HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"
CONSENT_VERSION = "2026-12"


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str | None = Field(None, max_length=120)
    accept_terms: bool

    @field_validator("password")
    @classmethod
    def _bytes(cls, v):
        if len(v.encode("utf-8")) > MAX_PASSWORD_BYTES:
            raise ValueError("mot de passe trop long (72 octets maximum)")
        return v

    @field_validator("accept_terms")
    @classmethod
    def _consent(cls, v):
        if not v:
            raise ValueError("le consentement au traitement des données de santé est obligatoire")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str | None
    wake: str
    bed: str
    notify_enabled: bool
    notify_lead_min: int
    allergies: list[str]
    consent_version: str | None

    model_config = {"from_attributes": True}


class SettingsIn(BaseModel):
    full_name: str | None = Field(None, max_length=120)
    wake: str | None = Field(None, pattern=HHMM)
    bed: str | None = Field(None, pattern=HHMM)
    notify_enabled: bool | None = None
    notify_lead_min: int | None = Field(None, ge=0, le=180)
    allergies: list[str] | None = None


class ProductIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    category: str = "autre"
    composition: str | None = Field(None, max_length=255)
    form: str | None = Field(None, max_length=100)
    complement_ref: str | None = Field(None, max_length=40)      # complément choisi dans la liste officielle : nom et composition viennent d'elle


class ItemCorrection(BaseModel):
    """Corrections de l'utilisateur ; un champ absent n'est pas modifié."""
    drug_name: str | None = None
    # produit hors catalogue (complément alimentaire...) : enregistré dans « mes produits » puis retenu comme nom, NON vérifié
    custom_name: str | None = Field(None, max_length=120)
    category: str | None = None
    composition: str | None = Field(None, max_length=255)
    dose: str | None = Field(None, max_length=60)
    frequence: str | None = Field(None, max_length=60)
    duree: str | None = Field(None, max_length=60)
    reject: bool | None = None


class ConfirmIn(BaseModel):
    item_ids: list[int] = Field(min_length=1)
    start_date: date | None = None


class MedicationPatch(BaseModel):
    dose: str | None = Field(None, max_length=60)
    frequence: str | None = Field(None, max_length=60)
    duree: str | None = Field(None, max_length=60)
    start_date: date | None = None
    active: bool | None = None


class ChatIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    scan_id: int | None = None      # scan déjà analysé (POST /scans) dont le résultat sert de contexte
    langue: str | None = Field(None, pattern="^(fr|ar|tn_ar|tn_lat)$")          # langue choisie à la main ; absente = détection automatique
    heure_locale: datetime | None = None                                        # heure de l'appareil, pour saluer et trouver la prochaine prise


class ConversationOut(BaseModel):
    id: int
    title: str
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------- Propositions de catalogue ----------

class LookupIn(BaseModel):
    query: str | None = Field(None, max_length=120)
    scan_item_id: int | None = None


class SubmitIn(BaseModel):
    note: str | None = Field(None, max_length=500)


class ApproveIn(BaseModel):
    brand_name: str | None = Field(None, max_length=255)
    dci: str | None = Field(None, max_length=255)
    strength: str | None = Field(None, max_length=50)
    form: str | None = Field(None, max_length=100)
    therapeutic_class: str | None = Field(None, max_length=150)
    note: str | None = Field(None, max_length=500)


class RejectIn(BaseModel):
    note: str = Field(..., min_length=3, max_length=500)


class ProposalOut(BaseModel):
    id: int
    status: str
    ocr_text: str | None
    query: str | None
    brand_name: str
    dci: str | None
    strength: str | None
    form: str | None
    therapeutic_class: str | None
    source: str
    source_id: str | None
    source_url: str | None
    source_version: str | None
    retrieved_at: datetime
    provenance: dict
    notes: list
    duplicates: list
    review_note: str | None
    reviewed_at: datetime | None
    drug_id: int | None
    created_at: datetime

    model_config = {"from_attributes": True}
