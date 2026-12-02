import unittest
from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        from src.db.connection import create_schema, get_engine

        self.connection = self.enterContext(get_engine().connect())
        transaction = self.connection.begin()
        self.addCleanup(transaction.rollback)
        self.schema = f"test_{uuid4().hex}"
        self.connection.execute(CreateSchema(self.schema))
        self.connection.execute(select(func.set_config("search_path", self.schema, True)))
        create_schema(self.connection)

    def test_create_schema_is_repeatable(self):
        from src.db.connection import create_schema

        create_schema(self.connection)
        self.assertCountEqual(
            inspect(self.connection).get_table_names(schema=self.schema),
            ["patients", "visits", "services", "doctors", "visit_services", "import_runs", "call_results"],
        )

    def test_demo_seed_can_be_run_twice_without_duplicates(self):
        from scripts.seed_demo import seed_demo_data
        from src.db.models import Doctor, Patient, Service, Visit, VisitService

        with Session(self.connection) as session, session.begin():
            inserted = seed_demo_data(session)
            self.assertGreater(inserted, 0)
            self.assertEqual(seed_demo_data(session), 0)
            self.assertEqual(session.scalar(select(func.count()).select_from(Visit)), inserted)

            for model, column in (
                (Patient, Patient.full_name),
                (Doctor, Doctor.full_name),
                (Service, Service.name),
            ):
                with self.subTest(table=model.__tablename__):
                    count, unique_count = session.execute(
                        select(func.count(), func.count(func.distinct(column))).select_from(model)
                    ).one()
                    self.assertGreater(count, 0)
                    self.assertEqual(count, unique_count)

            visits = session.scalars(select(Visit).order_by(Visit.visit_date)).all()
            self.assertEqual(visits[-1].visit_date, date(2026, 11, 18))
            for visit in visits:
                self.assertTrue(visit.service_lines)
                self.assertIsInstance(visit.total_amount, Decimal)
                self.assertEqual(
                    visit.total_amount,
                    sum(line.line_amount for line in visit.service_lines),
                )
            self.assertGreater(
                session.scalar(select(func.count()).where(VisitService.quantity > 1)), 0
            )

    def test_schema_rejects_duplicate_import_hash(self):
        from src.db.models import Patient, Visit

        patient_id = self.connection.scalar(
            Patient.__table__.insert().values(full_name="Пациент Тест 01").returning(Patient.id)
        )
        visit = Visit.__table__.insert().values(
            patient_id=patient_id,
            visit_date=date(2026, 1, 1),
            source_file_hash="a" * 64,
            total_amount=Decimal("1200.50"),
        )
        self.connection.execute(visit)
        with self.assertRaises(IntegrityError) as raised, self.connection.begin_nested():
            self.connection.execute(visit)
        self.assertEqual(raised.exception.orig.sqlstate, "23505")

    def test_schema_rejects_a_visit_without_a_matching_patient(self):
        from src.db.models import Visit

        with self.assertRaises(IntegrityError) as raised, self.connection.begin_nested():
            self.connection.execute(
                Visit.__table__.insert().values(
                    patient_id=1,
                    visit_date=date(2026, 1, 1),
                    source_file_hash="b" * 64,
                    total_amount=Decimal("1200.50"),
                )
            )
        self.assertEqual(raised.exception.orig.sqlstate, "23503")
