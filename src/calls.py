"""Call results from the call list. Every call is a new row, the latest one is shown.

`save_call` and `reset_calls` commit, so a result survives a page rerun.
The table appears through `Base.metadata.create_all()` without touching others.
"""

from datetime import datetime

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from src.db.models import CallResult

CALL_COLUMNS = ["patient_id", "outcome", "role", "called_at"]
PATIENT_CALL_COLUMNS = ["patient_id", "outcome", "role", "message", "called_at"]


def save_call(patient_id: int, outcome: str, role: str, *, session: Session, message: str | None = None) -> datetime:
    """Store a call outcome with an optional answer or note and return the saved time (timezone aware)."""
    if not outcome or not outcome.strip():
        raise ValueError("Укажите результат звонка.")
    call = CallResult(patient_id=int(patient_id), outcome=outcome.strip(), role=(role or "").strip(),
                      message=message.strip() if message and message.strip() else None)
    session.add(call)
    session.flush()
    session.refresh(call, ["called_at"])
    called_at = call.called_at
    session.commit()
    return called_at


def _frame(statement, session: Session, columns: list[str] = CALL_COLUMNS) -> pd.DataFrame:
    return pd.DataFrame(session.execute(statement).all(), columns=columns)


def latest_calls(*, session: Session) -> pd.DataFrame:
    """The latest call per patient: columns patient_id, outcome, role, called_at."""
    statement = (
        select(CallResult.patient_id, CallResult.outcome, CallResult.role, CallResult.called_at)
        .distinct(CallResult.patient_id)
        .order_by(CallResult.patient_id, CallResult.called_at.desc(), CallResult.id.desc())
    )
    return _frame(statement, session)


def call_counts(start: datetime, end: datetime, role: str, *, session: Session) -> tuple[int, int]:
    """Count call events and bookings for a role in the given time range."""
    total, booked = session.execute(
        select(func.count(), func.count().filter(CallResult.outcome == "Записался"))
        .where(CallResult.role == role, CallResult.called_at >= start, CallResult.called_at < end)
    ).one()
    return total, booked


def patient_calls(patient_id: int, *, session: Session) -> pd.DataFrame:
    """All calls of one patient, newest first: patient_id, outcome, role, message, called_at."""
    statement = (
        select(CallResult.patient_id, CallResult.outcome, CallResult.role, CallResult.message, CallResult.called_at)
        .where(CallResult.patient_id == int(patient_id))
        .order_by(CallResult.called_at.desc(), CallResult.id.desc())
    )
    return _frame(statement, session, PATIENT_CALL_COLUMNS)


def reset_calls(*, session: Session) -> int:
    """Delete every saved call (the "Сбросить демо" button) and return how many were removed."""
    removed = session.execute(delete(CallResult)).rowcount
    session.commit()
    return removed
