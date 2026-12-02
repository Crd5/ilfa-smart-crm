"""Reconcile Ilfa XLS visit cards with the analytics functions in local SQLite."""

import argparse
from calendar import monthrange
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pandas as pd
from sqlalchemy import Column, Date, Integer, MetaData, Numeric, Table, Text, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.analytics import get_dashboard, get_segments
from src.personalization import get_recommendations


ZERO = Decimal("0.00")
SERVICE_HEADERS = ("наименование", "врач", "количество", "цена", "сумма")
CARD_HEADERS = {0: "№", 1: "дата визита", 3: "фамилия", 4: "имя"}


class VerificationError(ValueError):
    """A validation message suitable for an aggregate-only CLI."""


@dataclass(frozen=True)
class ServiceLine:
    service_id: int | None
    quantity: Decimal
    amount: Decimal


@dataclass(frozen=True)
class Card:
    number: int
    patient_id: int
    day: date
    lines: list[ServiceLine]


def _amount(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _label(value: str) -> str:
    return " ".join(value.split())


def _read_cards(folder: Path, xlrd):
    patients = {}
    service_ids = {}
    service_names = {}
    cards = []
    counters = Counter(dict.fromkeys((
        "cards_without_services", "positive_cards", "zero_total_cards", "missing_sex",
        "service_lines", "unnamed_service_lines", "price_quantity_mismatches",
    ), 0))
    hashes = set()
    numbers = set()
    files = sorted(path for path in folder.rglob("*")
                   if path.suffix.casefold() == ".xls" and (path.is_file() or path.is_symlink()))
    if not files:
        raise VerificationError("Во входных данных нет карточек XLS.")

    for ordinal, path in enumerate(files, start=1):
        prefix = f"XLS-карточка №{ordinal} в порядке обхода"
        if path.is_symlink():
            raise VerificationError(f"{prefix} представлена ссылкой.")
        try:
            contents = path.read_bytes()
            digest = sha256(contents).digest()
            if digest in hashes:
                raise VerificationError("Повторяется содержимое XLS.")
            hashes.add(digest)
            # xlrd errors and warnings may contain worksheet names or cell contents.
            with StringIO() as hidden_output:
                book = xlrd.open_workbook(file_contents=contents, logfile=hidden_output)
                if book.nsheets != 1:
                    raise VerificationError("Ожидается один лист.")
                sheet = book.sheet_by_index(0)
                if sheet.nrows < 12 or sheet.ncols != 5:
                    raise VerificationError("Не совпадают размеры листа.")
                read = sheet.cell_value
                if (any(_label(read(row, 0)).casefold() != header for row, header in CARD_HEADERS.items())
                        or tuple(_label(value).casefold() for value in sheet.row_values(11)) != SERVICE_HEADERS):
                    raise VerificationError("Не совпадают заголовки карточки и таблицы услуг.")

                raw_number = read(0, 1)
                number = int(raw_number)
                if sheet.cell_type(0, 1) != xlrd.XL_CELL_NUMBER or raw_number != number:
                    raise VerificationError("Ожидается целый номер визита.")
                if not -(2**63) <= number < 2**63:
                    raise VerificationError("Число вне допустимого диапазона для поля «номер визита».")
                if number in numbers:
                    raise VerificationError("Повторяется номер визита.")
                numbers.add(number)
                if sheet.cell_type(1, 1) == xlrd.XL_CELL_DATE:
                    day = xlrd.xldate_as_datetime(read(1, 1), book.datemode).date()
                else:
                    day = datetime.strptime(read(1, 1).strip(), "%d.%m.%Y").date()
                patient = tuple(_label(read(row, 1)).casefold() for row in (3, 4))
                if not all(patient):
                    raise VerificationError("Не заполнены имя или фамилия.")
                patient_id = patients.setdefault(patient, len(patients) + 1)
                counters["missing_sex"] += not bool(read(5, 1))

                lines = []
                for row_index in range(12, sheet.nrows):
                    name, _, quantity, price, amount = sheet.row_values(row_index)
                    display_name = _label(name)
                    service_id = None
                    if display_name:
                        service_id = service_ids.setdefault(display_name.casefold(), len(service_ids) + 1)
                        service_names.setdefault(service_id, display_name)
                    if any(sheet.cell_type(row_index, col) != xlrd.XL_CELL_NUMBER for col in (2, 3, 4)):
                        raise VerificationError("Ожидаются числовые количество, цена и сумма.")
                    quantity, price, amount = (Decimal(str(value)) for value in (quantity, price, amount))
                    amount = _amount(amount)
                    lines.append(ServiceLine(service_id, quantity, amount))
                    counters["service_lines"] += 1
                    counters["unnamed_service_lines"] += service_id is None
                    counters["price_quantity_mismatches"] += _amount(quantity * price) != amount

            total = sum((line.amount for line in lines), ZERO)
            counters["cards_without_services"] += not lines
            counters["positive_cards"] += total > ZERO
            counters["zero_total_cards"] += total == ZERO
            cards.append(Card(number, patient_id, day, lines))
        except VerificationError as error:
            raise VerificationError(f"{prefix}. {error}") from None
        except Exception:
            raise VerificationError(f"{prefix}. Не удалось прочитать или разобрать файл.") from None
    return cards, service_names, counters


def _month_starts(start: date, end: date):
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        yield date(year, month, 1)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def _calculate(cards, names, start, end):
    monthly = {month: [0, 0, ZERO] for month in _month_starts(start, end)}
    by_service = defaultdict(lambda: [ZERO, ZERO])
    by_patient = defaultdict(list)
    for card in cards:
        total = sum((line.amount for line in card.lines), ZERO)
        month = monthly[card.day.replace(day=1)]
        month[0] += 1
        month[1] += bool(card.lines)
        month[2] += total
        by_patient[card.patient_id].append((card.day, total))
        for line in card.lines:
            service = by_service[line.service_id]
            service[0] += line.quantity
            service[1] += line.amount

    visit_count = len(cards)
    patient_count = len(by_patient)
    visits_with_services = sum(row[1] for row in monthly.values())
    revenue = sum(row[2] for row in monthly.values())
    kpis = {
        "visit_count": visit_count,
        "visits_with_services": visits_with_services,
        "patient_count": patient_count,
        "revenue": revenue,
        "average_check": _amount(revenue / visits_with_services) if visits_with_services else ZERO,
        "average_revenue_per_visit": _amount(revenue / visit_count),
        "historical_ltv": _amount(revenue / patient_count),
        "historical_patient_count": patient_count,
    }

    complete_months = defaultdict(list)
    for month, (count, _, total) in monthly.items():
        last_day = month.replace(day=monthrange(month.year, month.month)[1])
        if start <= month and last_day <= end:
            complete_months[month.month].append((count, total))
    seasonality = []
    for month in range(1, 13):
        observations = complete_months[month]
        count = len(observations)
        visits_mean = _amount(Decimal(sum(visits for visits, _ in observations)) / count) if count else None
        revenue_mean = _amount(sum(total for _, total in observations) / count) if count else None
        seasonality.append((month, count, visits_mean, revenue_mean))

    top = [(sid, names.get(sid, "Услуга без названия"), quantity, total)
           for sid, (quantity, total) in by_service.items()]
    top.sort(key=lambda row: (-row[3], row[1], row[0] is None, row[0]))

    expenses = {pid: sum(total for _, total in events) for pid, events in by_patient.items()}
    positive = sorted(expense for expense in expenses.values() if expense > ZERO)
    percentile_index = (3 * len(positive) - 1) // 4
    threshold = positive[percentile_index] if positive else None
    segments = {}
    offers = {}
    audience = Counter(dict.fromkeys(("inactive", "inactive_one_time", "inactive_regular", "inactive_high_value"), 0))
    inactive_revenue = ZERO
    inactive_high_value_revenue = ZERO
    for pid, events in by_patient.items():
        last = max(day for day, _ in events)
        recency = (end - last).days
        frequency = len(events)
        inactive = recency >= 180
        high_value = threshold is not None and expenses[pid] >= threshold
        regular = frequency >= 2
        one_time = frequency == 1
        label = "inactive" if inactive else "high_value" if high_value else "regular" if regular else "one_time"
        segments[pid] = (last, recency, frequency, expenses[pid], label, regular, high_value, one_time, inactive)
        if inactive:
            offers[pid] = ("inactive", 40, False)
            audience["inactive"] += 1
            audience["inactive_one_time"] += one_time
            audience["inactive_regular"] += regular
            audience["inactive_high_value"] += high_value
            inactive_revenue += expenses[pid]
            if high_value:
                inactive_high_value_revenue += expenses[pid]

    audience_summary = {
        **audience,
        "inactive_historical_revenue": inactive_revenue,
        "inactive_high_value_historical_revenue": inactive_high_value_revenue,
    }
    return kpis, monthly, seasonality, top[:10], segments, offers, audience_summary


def _run_module(cards, names, start, end):
    engine = create_engine("sqlite://", hide_parameters=True)
    metadata = MetaData()
    visits = Table("visits", metadata,
                   Column("id", Integer, primary_key=True),
                   Column("patient_id", Integer), Column("visit_date", Date),
                   Column("total_amount", Numeric(14, 2), nullable=False))
    services = Table("services", metadata,
                     Column("id", Integer, primary_key=True), Column("name", Text))
    visit_services = Table("visit_services", metadata,
                           Column("visit_id", Integer), Column("service_id", Integer),
                           Column("quantity", Numeric(18, 3)), Column("line_amount", Numeric(14, 2)))
    visit_rows = [
        {"id": card.number, "patient_id": card.patient_id, "visit_date": card.day,
         "total_amount": sum((line.amount for line in card.lines), ZERO)}
        for card in cards
    ]
    service_rows = [{"id": key, "name": value} for key, value in names.items()]
    line_rows = [{"visit_id": card.number, "service_id": line.service_id,
                  "quantity": line.quantity, "line_amount": line.amount}
                 for card in cards for line in card.lines]
    try:
        with engine.begin() as connection:
            metadata.create_all(connection)
            connection.execute(visits.insert(), visit_rows)
            if service_rows:
                connection.execute(services.insert(), service_rows)
            if line_rows:
                connection.execute(visit_services.insert(), line_rows)
        with Session(engine) as session:
            return (get_dashboard(start, end, session=session), get_segments(end, session=session),
                    get_recommendations(end, session=session))
    except SQLAlchemyError:
        raise VerificationError("Не удалось выполнить расчёт модуля во временной SQLite.") from None
    finally:
        engine.dispose()


def _reconcile(folder: Path, xlrd):
    cards, names, quality = _read_cards(folder, xlrd)
    start, end = min(card.day for card in cards), max(card.day for card in cards)
    kpis, monthly, seasonality, top, segments, offers, audience = _calculate(cards, names, start, end)
    dashboard, rfm, recommendations = _run_module(cards, names, start, end)
    module_top = [(None if pd.isna(sid) else sid, name, quantity, revenue)
                  for sid, name, quantity, revenue in dashboard["top_services"].itertuples(index=False, name=None)]
    module_rfm = {row[0]: row[1:] for row in rfm.itertuples(index=False, name=None)}
    module_offers = {row.patient_id: (row.rule, row.priority, row.requires_review)
                     for row in recommendations.itertuples(index=False)}
    mismatches = [
        title for title, condition in (
            ("KPI", dashboard["kpis"] == kpis),
            ("динамика визитов", list(dashboard["monthly"].iloc[:, :4].itertuples(index=False, name=None))
             == [(month, *values) for month, values in monthly.items()]),
            ("сезонный профиль", list(dashboard["seasonality"].itertuples(index=False, name=None)) == seasonality),
            ("топ услуг", module_top == top),
            ("RFM", module_rfm == segments and len(module_rfm) == len(rfm)),
            ("приглашения", module_offers == offers and len(module_offers) == len(recommendations)),
        ) if not condition
    ]
    if mismatches:
        raise VerificationError("Результаты сверки различаются по разделам " + ", ".join(mismatches) + ".")

    return {
        "start": start.isoformat(),
        "as_of": end.isoformat(),
        "kpis": kpis,
        "quality": dict(quality),
        "checks": {
            "kpis": len(kpis),
            "monthly_rows": len(monthly),
            "seasonality_rows": len(seasonality),
            "top_service_rows": len(top),
            "rfm_rows": len(segments),
            "recommendations": len(offers),
        },
        "audience": audience,
    }


def _tar(*arguments):
    try:
        result = subprocess.run(["tar", *arguments], capture_output=True, check=False)
    except OSError:
        raise VerificationError("Не удалось запустить tar. Для RAR нужен tar с поддержкой RAR.") from None
    if result.returncode:
        raise VerificationError("Не удалось прочитать или извлечь архив через tar.")
    return result.stdout.splitlines()


def _extract_archive(archive: Path, folder: Path):
    # Keep tar diagnostics and potentially identifying member names out of the output.
    archive_path = str(archive.resolve())
    names = _tar("-tf", archive_path)
    listings = _tar("-tvf", archive_path)
    if len(names) != len(listings) or any(entry[:1] not in (b"d", b"-") for entry in listings):
        raise VerificationError("Недопустимые ссылки или типы записей в архиве.")
    paths = set()
    for name in names:
        path = name.replace(b"\\", b"/")
        parts = path.split(b"/")
        if path.startswith(b"/") or b":" in path or any(part.rstrip(b" ") == b".." for part in parts):
            raise VerificationError("Недопустимые пути внутри архива.")
        normalized = b"/".join(part for part in parts if part and part != b".")
        if not normalized:
            continue
        if normalized.lower() in paths:
            raise VerificationError("Повторяются пути внутри архива.")
        paths.add(normalized.lower())
    _tar("-xf", archive_path, "-C", str(folder), "--no-same-owner", "--no-same-permissions")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Сверка аналитики Ilfa с исходными XLS.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path, help="Путь к архиву, поддерживаемому локальным tar")
    source.add_argument("--xls-dir", type=Path, help="Папка с XLS, поиск включает вложенные папки")
    args = parser.parse_args(argv)
    try:
        import xlrd
    except ModuleNotFoundError:
        print("Для сверки установите xlrd из requirements.txt.", file=sys.stderr)
        return 2

    try:
        if args.archive is not None:
            if not args.archive.is_file():
                raise VerificationError("Указанный архив недоступен.")
            with TemporaryDirectory(prefix="ilfa-analytics-") as directory:
                folder = Path(directory)
                _extract_archive(args.archive, folder)
                summary = _reconcile(folder, xlrd)
        else:
            if not args.xls_dir.is_dir():
                raise VerificationError("Указанная папка XLS недоступна.")
            summary = _reconcile(args.xls_dir, xlrd)
    except VerificationError as error:
        print(error, file=sys.stderr)
        return 1
    except OSError:
        print("Сверка прервана из-за ошибки доступа к файлам.", file=sys.stderr)
        return 1
    print(json.dumps(summary, default=str, indent=2))
    return 0


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
