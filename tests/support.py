"""Shared PostgreSQL fixture: every test runs in its own temporary schema."""

import unittest
from datetime import date
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema


class PostgresTestCase(unittest.TestCase):
    def setUp(self):
        from src.db.connection import create_schema, get_engine

        self.connection = self.enterContext(get_engine().connect())
        transaction = self.connection.begin()
        self.addCleanup(transaction.rollback)
        self.schema = f"test_{uuid4().hex}"
        self.connection.execute(CreateSchema(self.schema))
        self.connection.execute(select(func.set_config("search_path", self.schema, True)))
        create_schema(self.connection)
        self.session = self.enterContext(Session(self.connection, join_transaction_mode="create_savepoint"))
        self._services = {}
        self._patients = {}

    def patient(self, key: int, sex: str | None = None) -> int:
        from src.db.models import Patient

        if key not in self._patients:
            patient = Patient(full_name=f"Пациент Тест {key:03d}", sex=sex)
            self.session.add(patient)
            self.session.flush()
            self._patients[key] = patient.id
        return self._patients[key]

    def add_visit(self, patient: int, visit_date: date, *lines: tuple[str, int | str],
                  comment: str | None = None, sex: str | None = None) -> int:
        """Add a visit with (service name, amount) lines and return its ID."""
        from src.db.models import Service, Visit, VisitService

        patient_id = self.patient(patient, sex)
        total = sum((Decimal(str(amount)) for _, amount in lines), Decimal("0.00"))
        visit = Visit(patient_id=patient_id, visit_date=visit_date, total_amount=total, comment=comment,
                      source_file_hash=sha256(uuid4().bytes).hexdigest())
        self.session.add(visit)
        self.session.flush()
        for name, amount in lines:
            if name not in self._services:
                service = Service(name=name)
                self.session.add(service)
                self.session.flush()
                self._services[name] = service.id
            self.session.add(VisitService(visit_id=visit.id, service_id=self._services[name], quantity=1,
                                          unit_price=Decimal(str(amount)), line_amount=Decimal(str(amount))))
        self.session.flush()
        return visit.id
