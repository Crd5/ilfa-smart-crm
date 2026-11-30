from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256

from sqlalchemy import Table, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.db.connection import get_engine
from src.db.models import Doctor, Patient, Service, Visit, VisitService


CONSULTATION = "Консультация"
HYGIENE = "Профессиональная гигиена"
XRAY = "Прицельный снимок"
FILLING = "Лечение кариеса"
CROWN = "Установка коронки"

SERVICE_PRICES = {
    CONSULTATION: Decimal("1500.00"),
    HYGIENE: Decimal("4200.50"),
    XRAY: Decimal("750.25"),
    FILLING: Decimal("6400.00"),
    CROWN: Decimal("32500.00"),
}


@dataclass(frozen=True)
class DemoVisit:
    key: str
    patient: int
    doctor: int | None
    visit_date: date
    services: tuple[tuple[str, int], ...]


DEMO_VISITS = (
    DemoVisit("01", 1, 1, date(2026, 1, 18), ((CONSULTATION, 1),)),
    DemoVisit("02", 6, 1, date(2026, 2, 3), ((CONSULTATION, 1),)),
    DemoVisit("03", 4, 2, date(2026, 2, 14), ((CONSULTATION, 1), (FILLING, 1))),
    DemoVisit("04", 4, 2, date(2026, 3, 5), ((XRAY, 2), (FILLING, 1))),
    DemoVisit("05", 1, 2, date(2026, 3, 24), ((HYGIENE, 1),)),
    DemoVisit("06", 5, 2, date(2026, 5, 19), ((HYGIENE, 1),)),
    DemoVisit("07", 1, 2, date(2026, 6, 9), ((HYGIENE, 1), (XRAY, 1))),
    DemoVisit("08", 2, 3, date(2026, 7, 16), ((CONSULTATION, 1), (XRAY, 2))),
    DemoVisit("09", 2, 3, date(2026, 8, 4), ((CROWN, 2),)),
    DemoVisit("10", 1, 2, date(2026, 9, 8), ((HYGIENE, 1),)),
    DemoVisit("11", 2, 3, date(2026, 10, 12), ((CROWN, 1), (XRAY, 1))),
    DemoVisit("12", 3, None, date(2026, 11, 18), ((CONSULTATION, 1),)),
)


def _catalog_ids(
    session: Session, table: Table, name_field: str, names: Iterable[str]
) -> dict[str, int]:
    names = sorted(set(names))
    name = table.c[name_field]
    session.execute(
        insert(table)
        .values([{name_field: value} for value in names])
        .on_conflict_do_nothing(index_elements=[name])
    )
    return {
        value: row_id
        for value, row_id in session.execute(select(name, table.c.id).where(name.in_(names)))
    }


def seed_demo_data(session: Session) -> int:
    """Загрузить синтетические записи и вернуть число новых визитов."""
    patient_names = {demo.patient: f"Пациент Демо {demo.patient:02d}" for demo in DEMO_VISITS}
    doctor_names = {
        demo.doctor: f"Врач Демо {demo.doctor:02d}"
        for demo in DEMO_VISITS
        if demo.doctor is not None
    }
    patients = _catalog_ids(session, Patient.__table__, "full_name", patient_names.values())
    doctors = _catalog_ids(session, Doctor.__table__, "full_name", doctor_names.values())
    services = _catalog_ids(session, Service.__table__, "name", SERVICE_PRICES)

    inserted = 0
    for demo in DEMO_VISITS:
        source_hash = sha256(f"ilfa-demo-visit:{demo.key}".encode()).hexdigest()
        service_lines = [
            {
                "service_id": services[name],
                "quantity": quantity,
                "unit_price": SERVICE_PRICES[name],
                "line_amount": SERVICE_PRICES[name] * quantity,
            }
            for name, quantity in demo.services
        ]
        visit_id = session.scalar(
            insert(Visit)
            .values(
                patient_id=patients[patient_names[demo.patient]],
                doctor_id=doctors[doctor_names[demo.doctor]] if demo.doctor is not None else None,
                visit_date=demo.visit_date,
                source_file_hash=source_hash,
                total_amount=sum(line["line_amount"] for line in service_lines),
            )
            .on_conflict_do_nothing(index_elements=[Visit.source_file_hash])
            .returning(Visit.id)
        )
        if visit_id is not None:
            session.execute(
                VisitService.__table__.insert(),
                [{"visit_id": visit_id, **line} for line in service_lines],
            )
            inserted += 1
    return inserted


def main() -> None:
    with Session(get_engine()) as session, session.begin():
        inserted = seed_demo_data(session)
    print(f"Добавлено синтетических визитов: {inserted}.")


if __name__ == "__main__":
    main()
