"""Planning construit UNIQUEMENT à partir des médicaments confirmés par l'utilisateur."""
from datetime import date, datetime, timedelta

from .. import models
from ..scheduler import build_schedule, duration_days


def all_events(user: models.User, meds: list[models.UserMedication]):
    """Toutes les prises (chaque médicament part de sa propre date de début) + médicaments non planifiables."""
    events, rest = [], []
    for m in meds:
        if not m.active:
            continue
        prises, non = build_schedule([{"nom": m.drug_name, "dose": m.dose, "frequence": m.frequence, "duree": m.duree}],
                                     start=m.start_date, wake=user.wake, bed=user.bed)
        events += [{**p, "medication_id": m.id} for p in prises]
        rest += [{**r, "medication_id": m.id} for r in non]
    events.sort(key=lambda p: (p["date"], p["heure"], p["medicament"]))
    return events, rest


def window(view: str, anchor: date) -> tuple[date, date]:
    if view == "day":
        return anchor, anchor
    if view == "week":
        start = anchor - timedelta(days=anchor.weekday())      # semaine du lundi au dimanche
        return start, start + timedelta(days=6)
    if view == "month":
        start = anchor.replace(day=1)
        nxt = (start + timedelta(days=32)).replace(day=1)
        return start, nxt - timedelta(days=1)
    raise ValueError("view doit valoir day, week ou month")


def get_schedule(user, meds, view: str, anchor: date) -> dict:
    start, end = window(view, anchor)
    events, rest = all_events(user, meds)
    inside = [e for e in events if start.isoformat() <= e["date"] <= end.isoformat()]
    by_day: dict[str, list] = {}
    for e in inside:
        by_day.setdefault(e["date"], []).append(e)
    return {"view": view, "from": start.isoformat(), "to": end.isoformat(), "days": by_day,
            "non_planifies": rest, "total": len(inside)}


def timeline(meds: list[models.UserMedication], today: date) -> list[dict]:
    """Suivi de la durée de traitement : début, fin, jours restants (None si la durée est illisible)."""
    out = []
    for m in meds:
        days = duration_days(m.duree)
        end = m.start_date + timedelta(days=days - 1) if days else None
        if end is None:
            state = "durée inconnue"
        elif today > end:
            state = "terminé"
        elif today < m.start_date:
            state = "à venir"
        else:
            state = "en cours"
        out.append({"medication_id": m.id, "medicament": m.drug_name, "start": m.start_date.isoformat(),
                    "end": end.isoformat() if end else None, "state": state if m.active else "arrêté",
                    "days_left": max((end - today).days + 1, 0) if end and state == "en cours" else None})
    return out


def upcoming_reminders(user, meds, now: datetime, hours: int = 24) -> list[dict]:
    """Rappels des prochaines heures, décalés de `notify_lead_min` minutes. Vide si les notifications sont coupées."""
    if not user.notify_enabled:
        return []
    events, _ = all_events(user, meds)
    horizon = now + timedelta(hours=hours)
    out = []
    for e in events:
        at = datetime.fromisoformat(f"{e['date']}T{e['heure']}")
        remind = at - timedelta(minutes=user.notify_lead_min)
        if now <= remind <= horizon:
            out.append({"at": at.isoformat(), "remind_at": remind.isoformat(),
                        "medicament": e["medicament"], "dose": e["dose"]})
    return out
