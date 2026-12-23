"""Notifications de l'utilisateur, calculées à la demande à partir de ses données réelles.

Rien n'est inventé : chaque notification correspond à un fait vérifiable (prise prévue, scan à relire, alerte d'analyse,
fin de traitement). Les clés sont stables, ce qui permet de mémoriser « lu » sans stocker le contenu.
"""
import hashlib
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from .. import models
from . import allergy_service, interaction_service, schedule_service

REMINDER_HORIZON_H = 6          # un rappel de prise apparaît dans les 6 heures qui précèdent
SCAN_CONFIRMED_DAYS = 3         # un scan confirmé reste visible 3 jours
END_SOON_DAYS = 2               # fin de traitement signalée 2 jours avant
MAX_ITEMS = 50


def _alert_key(a: dict) -> str:
    raw = f"{a['type']}|{'|'.join(sorted(a['medicaments']))}"
    return "alerte:" + hashlib.sha1(raw.encode()).hexdigest()[:16]


def _item(key, kind, importance, title, message, at, link, scan_id=None):
    return {"key": key, "kind": kind, "important": importance, "title": title, "message": message,
            "at": at.isoformat(timespec="minutes"), "link": link, "scan_id": scan_id}


def build(db: Session, user: models.User, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now()
    meds = db.query(models.UserMedication).filter_by(user_id=user.id, active=True).all()
    items: list[dict] = []

    # 1. Rappels de prise (planning construit sur les médicaments confirmés ; coupés si l'utilisateur a désactivé les notifications)
    for r in schedule_service.upcoming_reminders(user, meds, now, hours=REMINDER_HORIZON_H):
        hour = r["at"][11:16]
        items.append(_item(f"prise:{r['medicament']}:{r['at']}", "prise", False, f"Prise à {hour}",
                           f"{r['medicament']}" + (f" — {r['dose']}" if r.get("dose") else ""),
                           datetime.fromisoformat(r["remind_at"]), "/app/planning"))

    # 2. Scans : à relire (important), échoués, ou confirmés récemment
    for s in db.query(models.ScanSession).filter_by(user_id=user.id).order_by(models.ScanSession.id.desc()).limit(10).all():
        n = len(s.items)
        if s.status == "needs_review":
            n = sum(1 for i in s.items if i.status not in ("confirmed", "rejected"))
            if s.items and n == 0:            # tout a été confirmé ou écarté : plus rien à vérifier
                continue
            items.append(_item(f"scan:{s.id}:review", "scan", True, "Ordonnance à vérifier",
                               f"{n} médicament{'s' if n > 1 else ''} lu{'s' if n > 1 else ''}, en attente de votre confirmation.",
                               s.created_at, "/app/scanner", s.id))
        elif s.status == "failed":
            items.append(_item(f"scan:{s.id}:failed", "scan", True, "Scan non lisible",
                               "La lecture n'a rien donné d'exploitable. Essayez une photo plus nette.", s.created_at, "/app/scanner"))
        elif s.status == "confirmed" and s.confirmed_at and now - s.confirmed_at <= timedelta(days=SCAN_CONFIRMED_DAYS):
            items.append(_item(f"scan:{s.id}:ok", "scan", False, "Ordonnance confirmée",
                               f"{n} médicament{'s' if n > 1 else ''} ajouté{'s' if n > 1 else ''} à votre traitement.",
                               s.confirmed_at, "/app/medicaments"))

    # 3. Alertes de l'analyse (doublons, interactions, doses, allergies). Les simples informations restent dans la page Alertes.
    if meds:
        for a in interaction_service.analyze_user(user, meds)["alertes"]:
            if a["niveau"] not in ("danger", "attention") or a["type"] == "controle_partiel":      # état du contrôle, pas un danger : page Alertes
                continue
            items.append(_item(_alert_key(a), "alerte", a["niveau"] == "danger",
                               "Alerte de sécurité" if a["niveau"] == "danger" else "Point d'attention",
                               a["message"], now, "/app/alertes"))

    # 3 bis. Allergies déclarées dans le profil de santé (correspondance confirmée = important ; relation à vérifier = point d'attention).
    # L'ancienne liste d'allergies du compte est déjà couverte par l'analyse ci-dessus.
    for r in allergy_service.check_user(db, user, include_legacy=False):
        f = r["findings"][0]
        confirmed = r["level"] == "confirmed"
        raw = f"{r['product_id']}|{'|'.join(sorted({x['allergy'] for x in r['findings']}))}|{r['level']}"
        items.append(_item("allergie:" + hashlib.sha1(raw.encode()).hexdigest()[:16], "allergie", confirmed,
                           "Allergie déclarée : correspondance" if confirmed else "Allergie déclarée : à vérifier",
                           f"{r['medication']} : {f['explanation']}", now, "/app/alertes"))

    # 4. Fin de traitement proche
    for t in schedule_service.timeline(meds, now.date()):
        if t["state"] == "en cours" and t["days_left"] is not None and t["days_left"] <= END_SOON_DAYS:
            d = t["days_left"]
            items.append(_item(f"fin:{t['medication_id']}:{t['end']}", "traitement", False, "Fin de traitement proche",
                               f"{t['medicament']} : " + ("dernier jour aujourd'hui." if d <= 1 else f"encore {d} jours."),
                               datetime.combine(date.fromisoformat(t["end"]), datetime.min.time()), "/app/medicaments"))

    read = {k for (k,) in db.query(models.NotificationRead.key).filter_by(user_id=user.id).all()}
    for it in items:
        it["read"] = it["key"] in read
    # non lues d'abord, importantes d'abord, puis plus récentes
    items.sort(key=lambda i: (i["read"], not i["important"], -datetime.fromisoformat(i["at"]).timestamp()))
    return items[:MAX_ITEMS]


def mark_read(db: Session, user: models.User, keys: list[str]) -> int:
    have = {k for (k,) in db.query(models.NotificationRead.key).filter_by(user_id=user.id).all()}
    new = [k for k in dict.fromkeys(keys) if k not in have]
    for k in new:
        db.add(models.NotificationRead(user_id=user.id, key=k[:160]))
    db.commit()
    return len(new)
