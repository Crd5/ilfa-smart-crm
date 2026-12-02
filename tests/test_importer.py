import json
import unittest
from datetime import date
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema

from src.importer import parse_rows


def card_rows(number=101.0, day="05.03.2026", last="фамилия  1", first="Имя 1", sex="Жен",
              comment="ждём работу", services=(("Гигиена", "Врач А", 1.0, 4000.0, 3600.0),)):
    rows = [
        ["№", number], ["Дата визита", day], ["Склад", ""], ["Фамилия", last], ["Имя", first],
        ["Пол", sex], ["Контрагент", ""], ["Автор", "Сотрудник"], ["Комментарий", comment],
        ["", ""], ["Товары и услуги", ""], ["Наименование", "Врач", "Количество", "Цена", "Сумма"],
    ]
    return [row + [""] * (5 - len(row)) for row in rows] + [list(line) for line in services]


class ParseRowsTest(unittest.TestCase):
    def test_parses_card_and_keeps_line_sum_with_discount(self):
        card = parse_rows(card_rows())
        self.assertEqual((card.number, card.visit_date), (101, date(2026, 3, 5)))
        self.assertEqual(card.patient_name, "Фамилия 1 Имя 1")
        self.assertEqual((card.sex, card.comment), ("Жен", "ждём работу"))
        line = card.lines[0]
        self.assertEqual((line.quantity, line.unit_price, line.amount), (1, Decimal("4000.00"), Decimal("3600.00")))

    def test_card_without_services_and_empty_fields(self):
        card = parse_rows(card_rows(sex="", comment="", services=()))
        self.assertEqual((card.lines, card.sex, card.comment), ([], None, None))

    def test_rejects_broken_cards(self):
        broken = {
            "заголовки": card_rows()[:5],
            "номер": card_rows(number="abc"),
            "дата": card_rows(day="2026-03-05"),
            "имя": card_rows(first=" "),
            "сумма": card_rows(services=(("Гигиена", "Врач", 1.0, 100.0, "сто"),)),
            "количество": card_rows(services=(("Гигиена", "Врач", 0.0, 100.0, 0.0),)),
        }
        for case, rows in broken.items():
            with self.subTest(case=case), self.assertRaises(ValueError):
                parse_rows(rows)


class SaveCardsTest(unittest.TestCase):
    def setUp(self):
        from src.db.connection import create_schema, get_engine

        self.connection = self.enterContext(get_engine().connect())
        transaction = self.connection.begin()
        self.addCleanup(transaction.rollback)
        self.connection.execute(CreateSchema(schema := f"test_{uuid4().hex}"))
        self.connection.execute(select(func.set_config("search_path", schema, True)))
        create_schema(self.connection)

    def test_import_is_repeatable_and_puts_doctor_on_each_line(self):
        from src.db.models import Patient, Visit, VisitService
        from src.importer import save_cards

        two_doctors = (("Осмотр", "Врач А", 1.0, 1000.0, 1000.0), ("Снимок", "Врач Б", 2.0, 500.0, 1000.0))
        cards = [
            (sha256(b"1").hexdigest(), parse_rows(card_rows(number=1.0, sex=""))),
            (sha256(b"2").hexdigest(), parse_rows(card_rows(number=2.0, last="ФАМИЛИЯ 1", services=two_doctors))),
        ]
        with Session(self.connection) as session:
            self.assertEqual(save_cards(session, cards), 2)
            self.assertEqual(save_cards(session, cards), 0)
            self.assertEqual(session.scalar(select(func.count()).select_from(Patient)), 1)
            self.assertEqual(session.scalar(select(Patient.sex)), "Жен")
            totals = session.scalars(select(Visit.total_amount).order_by(Visit.card_number)).all()
            self.assertEqual(totals, [Decimal("3600.00"), Decimal("2000.00")])
            doctors = session.scalars(select(func.count(func.distinct(VisitService.doctor_id)))).one()
            self.assertEqual(doctors, 2)

    def test_import_folder_skips_out_of_range_card_and_saves_valid_card(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from src.db.models import Visit
        from src.importer import import_folder

        cards = {
            b"valid": card_rows(),
            b"number": card_rows(number=2147483648.0),
            b"quantity": card_rows(services=(("Осмотр", "", 2147483648.0, 1.0, 1.0),)),
            b"price": card_rows(services=(("Осмотр", "", 1.0, 1e12, 1.0),)),
            b"total": card_rows(services=(("Осмотр", "", 1.0, 1.0, 6e11),) * 2),
        }
        with tempfile.TemporaryDirectory() as folder, Session(self.connection) as session:
            for name in cards:
                Path(folder, name.decode() + ".xls").write_bytes(name)
            with patch("src.importer.read_xls", side_effect=cards.__getitem__):
                run = import_folder(Path(folder), session)
            self.assertEqual((run.files_total, run.imported, run.errors), (5, 1, 4))
            self.assertEqual(session.scalars(select(Visit.card_number)).all(), [101])

    def test_import_folder_reports_broken_files(self):
        import tempfile
        from pathlib import Path

        from src.importer import import_folder

        with tempfile.TemporaryDirectory() as folder, Session(self.connection) as session:
            Path(folder, "Визит № 1.xls").write_bytes(b"not an xls")
            run = import_folder(Path(folder), session)
            self.assertEqual((run.files_total, run.imported, run.errors), (1, 0, 1))
            self.assertEqual(json.loads(run.error_details)[0]["file"], "Визит № 1.xls")
