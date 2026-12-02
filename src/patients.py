"""Patient search and visit history for the patient card.

Names come from src.names: the real `Patient.full_name` never leaves this module.
"""

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.db.models import Patient, Service, Visit, VisitService
from src.names import display_name
from src.personalization import category, display_service, doctor_alias


SEARCH_COLUMNS = ["patient_id", "full_name", "visits", "last_visit", "total"]


def patient_names(*, session: Session) -> pd.DataFrame:
    """Display name of every patient: columns patient_id, full_name."""
    rows = session.execute(select(Patient.id, Patient.sex).order_by(Patient.id)).all()
    return pd.DataFrame([(pid, display_name(pid, sex)) for pid, sex in rows], columns=["patient_id", "full_name"])


def search_patients(query: str, *, session: Session, limit: int = 20) -> pd.DataFrame:
    """Find patients by part of the display name, most valuable first."""
    rows = session.execute(
        select(
            Patient.id,
            Patient.sex,
            func.count(Visit.id),
            func.max(Visit.visit_date),
            func.coalesce(func.sum(Visit.total_amount), 0),
        )
        .outerjoin(Visit, Visit.patient_id == Patient.id)
        .group_by(Patient.id)
        .order_by(func.sum(Visit.total_amount).desc().nulls_last(), Patient.id)
    ).all()
    words = [word.lower() for word in query.split()]
    found = []
    for patient_id, sex, visits, last_visit, total in rows:
        name = display_name(patient_id, sex)
        if all(word in name.lower() for word in words):
            found.append((patient_id, name, visits, last_visit, total))
            if len(found) == limit:
                break
    return pd.DataFrame(found, columns=SEARCH_COLUMNS)


def get_patient_history(patient_id: int, *, session: Session) -> dict | None:
    """Patient fields and one row per service line, newest visit first."""
    patient = session.get(Patient, patient_id)
    if patient is None:
        return None
    rows = session.execute(
        select(Visit.id, Visit.visit_date, Visit.total_amount, Service.name, VisitService.doctor_id,
               VisitService.quantity, VisitService.line_amount)
        .outerjoin(VisitService, VisitService.visit_id == Visit.id)
        .outerjoin(Service, Service.id == VisitService.service_id)
        .where(Visit.patient_id == patient_id)
        .order_by(Visit.visit_date.desc(), Visit.id.desc(), VisitService.id)
    ).all()
    lines = pd.DataFrame(rows, columns=["visit_id", "visit_date", "visit_total", "service", "doctor_id",
                                        "quantity", "amount"])
    has_service = lines["service"].notna()
    lines["category"] = lines["service"].where(has_service, "").map(category).where(has_service, "Без услуг")
    lines["service"] = lines["service"].where(has_service, "").map(display_service).where(has_service, "Без услуг")
    lines["doctor"] = lines["doctor_id"].map(lambda doctor_id: doctor_alias(int(doctor_id)) if pd.notna(doctor_id) else "")
    return {"patient_id": patient.id, "full_name": display_name(patient.id, patient.sex), "sex": patient.sex, "lines": lines}
