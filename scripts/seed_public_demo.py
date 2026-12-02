"""Add reproducible, fully synthetic patient histories to the public demo database."""

import argparse
from datetime import date, timedelta
from hashlib import sha256
from random import Random

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.db.connection import get_engine
from src.db.models import Doctor, Patient, Service, Visit, VisitService
from src.importer import catalog_ids

START = date(2026, 1, 1)
PUBLIC_START = date(2025, 10, 1)
AS_OF = date(2026, 9, 30)
CHECKUP = "Консультация"
HYGIENE = "Профессиональная гигиена"
FILLING = "Лечение глубокого кариеса"
CROWN = "Коронка керамическая"
IMPLANT = "Установка импланта"
IMPLANT_CROWN = "Коронка на импланте"
CORRECTION = "Ортодонтическая коррекция"
TEMP_CROWN = "Временная коронка"
TEMP_IMPLANT_CROWN = "Временная коронка на импланте"
TEMP_FILLING = "Временная пломба"

ROUTINE = (
    (CHECKUP, 2_000),
    (HYGIENE, 8_500),
    (FILLING, 13_000),
    (CROWN, 55_000),
    (IMPLANT_CROWN, 60_000),
    ("Лечение корневых каналов", 24_000),
    ("Удаление зуба", 16_000),
    ("Установка брекетов", 90_000),
)
OPEN_CASES = (
    (8, ((IMPLANT, 72_000),), None),
    (8, ((TEMP_CROWN, 9_000),), None),
    (6, ((TEMP_FILLING, 4_500),), None),
    (3, ((CORRECTION, 6_000), (CORRECTION, 6_000)), None),
    (3, ((CHECKUP, 2_000),), "Синтетический визит: доплата 60 000 ₽."),
)

ADDITIONAL_OPEN_CASES = (
    (14, ((IMPLANT, 72_000),), None),
    (16, ((TEMP_CROWN, 9_000),), None),
    (22, ((TEMP_FILLING, 4_500),), None),
    (54, ((CORRECTION, 1_500), (CORRECTION, 1_500)), None),
    (2, ((TEMP_IMPLANT_CROWN, 12_000),), None),
    (34, ((CHECKUP, 2_000),), "Синтетический визит: доплата 1 000 ₽."),
)


def open_histories(cases, rng):
    for count, treatment, comment in cases:
        for _ in range(count):
            first_day = START + timedelta(days=rng.randrange(70, 135))
            yield [
                (first_day + timedelta(days=28 * offset), service, price,
                 comment if offset == len(treatment) - 1 else None)
                for offset, (service, price) in enumerate(treatment)
            ]

def varied_histories():
    rng = Random(20260930)
    for index in range(1_631):
        count = rng.choices((1, 2, 3, 4, 5, 6, 8, 12), weights=(30, 23, 18, 13, 8, 4, 3, 1))[0]
        recency = rng.randrange(180, 354) if index < 562 else rng.randrange(180)
        last = (AS_OF - PUBLIC_START).days - recency
        previous = rng.sample(range(max(0, last - 210), last), min(count - 1, last))
        preferred = rng.choices(ROUTINE, weights=(3, 4, 6, 5, 4, 5, 3, 3))[0]
        history = []
        for day in sorted(previous) + [last]:
            service, base_price = preferred if rng.random() < .65 else rng.choice(ROUTINE)
            if service in (FILLING, CROWN, IMPLANT_CROWN):
                # Vary around the reference price used to estimate the next treatment stage.
                multiplier = rng.uniform(.72, 1.28)
            else:
                multiplier = rng.uniform(.40, 1.28)
                if service == "Установка брекетов":
                    base_price = 45_000
            price = round(base_price * multiplier / 50) * 50
            history.append((PUBLIC_START + timedelta(days=day), service, price, None))
        yield history


def demo_histories():
    rng = Random(817)
    yield from open_histories(OPEN_CASES, rng)

    for index in range(112):
        count = rng.choices((1, 2, 3, 4, 5), weights=(3, 3, 4, 3, 2))[0]
        days = sorted(rng.sample(range((AS_OF - START).days + 1), count))
        if index == 0:
            days[-1] = (AS_OF - START).days
        for_patient = (ROUTINE[1],) if index % 13 == 0 else ROUTINE
        yield [
            (START + timedelta(days=day), service, price, None)
            for day, (service, price) in zip(days, rng.choices(for_patient, k=count))
        ]

    # Keep the first batch in its original order so previously loaded visits keep their IDs.
    yield from open_histories(ADDITIONAL_OPEN_CASES, rng)
    yield from varied_histories()


def seed_public_demo(session: Session) -> int:
    histories = list(demo_histories())
    patient_names = [f"Синтетический демопациент {index:03}" for index in range(1, len(histories) + 1)]
    doctor_names = [f"Синтетический демоврач {index}" for index in range(1, 7)]
    patients = catalog_ids(session, Patient.__table__, "full_name", patient_names)
    doctors = catalog_ids(session, Doctor.__table__, "full_name", doctor_names)
    services = catalog_ids(
        session, Service.__table__, "name",
        {service for history in histories for _, service, _, _ in history},
    )

    inserted = 0
    for index, (patient, history) in enumerate(zip(patient_names, histories)):
        for offset, (visit_date, service, price, comment) in enumerate(history):
            source_hash = sha256(f"ilfa-public-demo-v1:{index}:{offset}".encode()).hexdigest()
            visit_id = session.scalar(
                insert(Visit)
                .values(patient_id=patients[patient], visit_date=visit_date,
                        total_amount=price, comment=comment, source_file_hash=source_hash)
                .on_conflict_do_nothing(index_elements=[Visit.source_file_hash])
                .returning(Visit.id)
            )
            if visit_id is not None:
                session.add(VisitService(
                    visit_id=visit_id, service_id=services[service],
                    doctor_id=doctors[doctor_names[(index + offset) % len(doctor_names)]],
                    quantity=1, unit_price=price, line_amount=price,
                ))
                inserted += 1
    return inserted


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Calculate the demo metrics and roll back.")
    args = parser.parse_args()
    with Session(get_engine()) as session:
        if args.preview:
            from src.analytics import get_dashboard
            from src.personalization import get_offers

            inserted = seed_public_demo(session)
            kpis = get_dashboard(PUBLIC_START, AS_OF, session=session)["kpis"]
            offers = get_offers(AS_OF, session=session)
            active = offers[offers["rule"].isin(("unfinished", "stage_review"))]
            print(f"Preview: visits added={inserted}; patients={kpis['patient_count']}; "
                  f"revenue={kpis['revenue']}; open={len(active)}; "
                  f"expected={active['expected_payment'].sum()}")
            session.rollback()
        else:
            with session.begin():
                inserted = seed_public_demo(session)
            print(f"Добавлено синтетических визитов: {inserted}.")


if __name__ == "__main__":
    main()
