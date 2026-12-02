"""Import XLS visit cards into PostgreSQL.

Each file is one visit. A broken file is reported and skipped, a file that was
already imported (same SHA-256) is counted as a duplicate.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path

import xlrd
from sqlalchemy import Table, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.db.models import Doctor, ImportRun, Patient, Service, Visit, VisitService

CARD_HEADERS = {0: "№", 1: "дата визита", 3: "фамилия", 4: "имя", 5: "пол", 8: "комментарий"}
SERVICE_HEADERS = ["наименование", "врач", "количество", "цена", "сумма"]
FIRST_SERVICE_ROW = 12
PG_INT_MIN = -(2 ** 31)
PG_INT_MAX = 2 ** 31 - 1
MAX_MONEY = Decimal("999999999999.99")


@dataclass(frozen=True)
class ServiceLine:
    name: str
    doctor: str | None
    quantity: int
    unit_price: Decimal
    amount: Decimal


@dataclass(frozen=True)
class Card:
    number: int
    visit_date: date
    patient_name: str
    sex: str | None
    comment: str | None
    lines: list[ServiceLine]


def clean(value) -> str:
    """Collapse repeated whitespace, as names in the archive are typed by hand."""
    return " ".join(str(value).split())


def patient_key(last_name: str, first_name: str) -> str:
    # By the case statement, last name + first name identify a patient.
    return f"{clean(last_name)} {clean(first_name)}".title()


def money(value) -> Decimal:
    amount = Decimal(str(value))
    if not amount.is_finite() or abs(amount) >= MAX_MONEY + Decimal("0.01"):
        raise ValueError("денежная сумма выходит за допустимый диапазон")
    rounded = amount.quantize(Decimal("0.01"))
    if abs(rounded) > MAX_MONEY:
        raise ValueError("денежная сумма выходит за допустимый диапазон")
    return rounded


def parse_rows(rows: list[list]) -> Card:
    """Turn the cell values of one card into a Card or raise ValueError."""
    if len(rows) < FIRST_SERVICE_ROW:
        raise ValueError("в карточке меньше 12 строк")
    for index, header in CARD_HEADERS.items():
        if clean(rows[index][0]).casefold() != header:
            raise ValueError(f"в строке {index + 1} ожидается «{header}»")
    if [clean(value).casefold() for value in rows[11][:5]] != SERVICE_HEADERS:
        raise ValueError("не найдена таблица услуг")

    number = rows[0][1]
    if not isinstance(number, float) or not number.is_integer():
        raise ValueError("номер визита не целое число")
    if not PG_INT_MIN <= number <= PG_INT_MAX:
        raise ValueError("номер визита выходит за допустимый диапазон")
    visit_date = datetime.strptime(clean(rows[1][1]), "%d.%m.%Y").date()
    last_name, first_name = clean(rows[3][1]), clean(rows[4][1])
    if not last_name or not first_name:
        raise ValueError("не заполнены фамилия или имя")

    lines = []
    for row in rows[FIRST_SERVICE_ROW:]:
        name, doctor, quantity, price, amount = row[:5]
        if not all(isinstance(value, float) for value in (quantity, price, amount)):
            raise ValueError("количество, цена и сумма должны быть числами")
        if quantity <= 0 or not quantity.is_integer():
            raise ValueError("количество услуги должно быть целым и больше нуля")
        if quantity > PG_INT_MAX:
            raise ValueError("количество услуги выходит за допустимый диапазон")
        lines.append(ServiceLine(
            name=clean(name) or "Услуга без названия",
            doctor=clean(doctor) or None,
            quantity=int(quantity),
            unit_price=money(price),
            amount=money(amount),
        ))

    money(sum((line.amount for line in lines), Decimal(0)))
    return Card(
        number=int(number),
        visit_date=visit_date,
        patient_name=patient_key(last_name, first_name),
        sex=clean(rows[5][1]) or None,
        comment=str(rows[8][1]).strip() or None,
        lines=lines,
    )


def read_xls(contents: bytes) -> list[list]:
    with StringIO() as quiet:  # xlrd prints warnings with cell contents
        sheet = xlrd.open_workbook(file_contents=contents, logfile=quiet).sheet_by_index(0)
    return [sheet.row_values(index) for index in range(sheet.nrows)]


def catalog_ids(session: Session, table: Table, name_field: str, names: Iterable[str]) -> dict[str, int]:
    """Insert missing names into a lookup table and return name -> id."""
    names = sorted(set(names))
    if not names:
        return {}
    column = table.c[name_field]
    session.execute(
        insert(table).values([{name_field: name} for name in names]).on_conflict_do_nothing(index_elements=[column])
    )
    return dict(session.execute(select(column, table.c.id).where(column.in_(names))).all())


def save_cards(session: Session, cards: list[tuple[str, Card]]) -> int:
    """Save (file hash, card) pairs and return how many visits were new."""
    patients = catalog_ids(session, Patient.__table__, "full_name", (card.patient_name for _, card in cards))
    services = catalog_ids(session, Service.__table__, "name", (line.name for _, c in cards for line in c.lines))
    doctors = catalog_ids(
        session, Doctor.__table__, "full_name", (line.doctor for _, c in cards for line in c.lines if line.doctor)
    )

    inserted = 0
    for file_hash, card in cards:
        visit_id = session.scalar(
            insert(Visit)
            .values(
                patient_id=patients[card.patient_name],
                card_number=card.number,
                visit_date=card.visit_date,
                source_file_hash=file_hash,
                total_amount=sum((line.amount for line in card.lines), Decimal("0.00")),
                comment=card.comment,
            )
            .on_conflict_do_nothing()
            .returning(Visit.id)
        )
        if visit_id is None:
            continue
        inserted += 1
        if card.sex:
            session.execute(
                Patient.__table__.update().where(Patient.id == patients[card.patient_name]).values(sex=card.sex)
            )
        if card.lines:
            session.execute(VisitService.__table__.insert(), [
                {
                    "visit_id": visit_id,
                    "service_id": services[line.name],
                    "doctor_id": doctors.get(line.doctor),
                    "quantity": line.quantity,
                    "unit_price": line.unit_price,
                    "line_amount": line.amount,
                }
                for line in card.lines
            ])
    return inserted


def import_folder(folder: Path, session: Session) -> ImportRun:
    files = sorted(path for path in Path(folder).rglob("*") if path.is_file() and path.suffix.casefold() == ".xls")
    cards, errors = [], []
    for path in files:
        try:
            contents = path.read_bytes()
            cards.append((sha256(contents).hexdigest(), parse_rows(read_xls(contents))))
        except Exception as error:  # one broken file must not stop the import
            errors.append({"file": path.name, "error": str(error)})

    # Visits go in date order, so for every patient the latest filled sex wins.
    cards.sort(key=lambda item: (item[1].visit_date, item[1].number))
    imported = save_cards(session, cards)
    run = ImportRun(
        files_total=len(files),
        imported=imported,
        duplicates=len(cards) - imported,
        errors=len(errors),
        error_details=json.dumps(errors, ensure_ascii=False),
    )
    session.add(run)
    session.flush()
    return run
