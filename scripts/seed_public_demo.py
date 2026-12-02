"""Add reproducible, fully synthetic patient histories to the public demo database."""

import argparse
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
from random import Random

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from scripts.seed_demo import DEMO_VISITS, SERVICE_PRICES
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
    count_by_patient = [1] * 711
    # Give repeat patients paired frequencies that average eight and span 2 to 14 visits.
    for _ in range(460):
        offset = rng.randrange(7)
        count_by_patient.extend((8 - offset, 8 + offset))
    for index in range(19):
        count_by_patient[711 + index] += 1
    rng.shuffle(count_by_patient)

    followups = (
        ("Плановый осмотр", 2_000),
        ("Ортодонтический осмотр", 6_000),
        ("Прицельный снимок", 1_100),
        ("Детский осмотр", 3_500),
        (HYGIENE, 8_500),
        ("Лечение кариеса молочного зуба", 7_000),
        ("Анестезия", 1_350),
    )
    histories = []
    price_references = (FILLING, CROWN, IMPLANT_CROWN)
    for index, count in enumerate(count_by_patient):
        recency = rng.randrange(180, 350) if index < 562 else rng.randrange(180)
        last = (AS_OF - PUBLIC_START).days - recency
        previous = rng.sample(range(max(0, last - 72), last), count - 1)
        preferred = rng.choice(ROUTINE)
        followup = rng.choice(followups)
        for_patient = []
        for offset, day in enumerate(sorted(previous) + [last]):
            if offset == count - 1 or (offset == count - 2 and rng.random() < .65):
                service, base_price = preferred
            else:
                service, base_price = followup if rng.random() < .82 else rng.choice(followups)
            multiplier = rng.uniform(.72, 1.28) if service in price_references else rng.uniform(.65, 1.65)
            price = round(base_price * multiplier / 50) * 50
            for_patient.append((PUBLIC_START + timedelta(days=day), service, price, None))
        histories.append(for_patient)

    # Some encounters are administrative and have no service lines.
    eligible = [(i, j) for i, history in enumerate(histories) for j, (_, service, _, _) in enumerate(history[:-1])
                if service not in price_references]
    for i, j in rng.sample(eligible, 2461):
        day, _, _, _ = histories[i][j]
        histories[i][j] = (day, None, 0, None)
    return histories


def match_monthly_scale(histories, existing):
    # Approximate monthly totals from the case deck. Only generated amounts are scaled.
    target_millions = (7.8, 9.85, 9.95, 9.45, 11.9265, 10.7, 10.744, 11.9, 11.7, 11.7, 11.7, 11.8)
    fixed = defaultdict(float)
    adjustable = defaultdict(int)
    price_references = (FILLING, CROWN, IMPLANT_CROWN)
    for visit in DEMO_VISITS:
        if visit.visit_date <= AS_OF:
            fixed[visit.visit_date.month] += float(sum(SERVICE_PRICES[name] * qty for name, qty in visit.services))
    for history in existing:
        for day, _, price, _ in history:
            fixed[day.month] += price
    for history in histories:
        for day, service, price, _ in history:
            (fixed if service in price_references else adjustable)[day.month] += price
    scaling = {
        month: (target * 1_000_000 - fixed[month]) / adjustable[month]
        for month, target in zip((10, 11, 12, *range(1, 10)), target_millions)
    }
    for history in histories:
        yield [
            (day, service, price if service in price_references else round(price * scaling[day.month] / 50) * 50, comment)
            for day, service, price, comment in history
        ]


def initial_histories():
    rng = Random(817)
    for index, history in enumerate(open_histories(OPEN_CASES, rng)):
        if index < 8:
            first = history[0][0]
            history.append((first - timedelta(days=28), CHECKUP, 2_000, None))
            if index < 4:
                history.append((first - timedelta(days=14), HYGIENE, 8_500, None))
        yield history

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



def demo_histories():
    existing = list(initial_histories())
    yield from existing
    yield from match_monthly_scale(varied_histories(), existing)


def seed_public_demo(session: Session) -> int:
    histories = list(demo_histories())
    patient_names = [f"Синтетический демопациент {index:03}" for index in range(1, len(histories) + 1)]
    doctor_names = [f"Синтетический демоврач {index}" for index in range(1, 7)]
    patients = catalog_ids(session, Patient.__table__, "full_name", patient_names)
    doctors = catalog_ids(session, Doctor.__table__, "full_name", doctor_names)
    services = catalog_ids(
        session, Service.__table__, "name",
        {service for history in histories for _, service, _, _ in history if service is not None},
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
                inserted += 1
            if visit_id is not None and service is not None:
                session.add(VisitService(
                    visit_id=visit_id, service_id=services[service],
                    doctor_id=doctors[doctor_names[(index + offset) % len(doctor_names)]],
                    quantity=1, unit_price=price, line_amount=price,
                ))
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
