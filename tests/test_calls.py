from datetime import date, datetime

import pandas as pd

from src.calls import latest_calls, patient_calls, reset_calls, save_call
from tests.support import PostgresTestCase


class CallsTest(PostgresTestCase):
    def test_calls_are_saved_listed_and_reset(self):
        self.add_visit(1, date(2026, 1, 1), ("Консультация", 1000))
        self.add_visit(2, date(2026, 1, 1), ("Консультация", 1000))
        first, second = self.patient(1), self.patient(2)
        self.assertTrue(latest_calls(session=self.session).empty)

        saved = save_call(first, "Перезвонить", "Администратор", session=self.session)
        self.assertIsInstance(saved, datetime)
        self.assertIsNotNone(saved.tzinfo)
        save_call(first, "Записан", "Администратор", session=self.session, message="Да, запишите")
        save_call(second, "Отказ", "Маркетолог", session=self.session)

        latest = latest_calls(session=self.session).set_index("patient_id")
        self.assertEqual(list(latest.columns), ["outcome", "role", "called_at"])
        self.assertEqual(latest.loc[first, "outcome"], "Записан")
        self.assertEqual(latest.loc[second, "role"], "Маркетолог")
        history = patient_calls(first, session=self.session)
        self.assertEqual(list(history.columns), ["patient_id", "outcome", "role", "message", "called_at"])
        self.assertEqual(history["outcome"].tolist(), ["Записан", "Перезвонить"])
        self.assertEqual(history["message"].iloc[0], "Да, запишите")
        self.assertTrue(pd.isna(history["message"].iloc[1]))

        with self.assertRaises(ValueError):
            save_call(first, " ", "Администратор", session=self.session)
        self.session.rollback()
        self.assertEqual(reset_calls(session=self.session), 3)
        self.assertTrue(latest_calls(session=self.session).empty)
        self.assertTrue(patient_calls(first, session=self.session).empty)

    def test_create_schema_adds_message_to_an_older_call_results_table(self):
        from sqlalchemy import inspect, text

        from src.db.connection import create_schema

        self.session.close()
        self.connection.execute(text("ALTER TABLE call_results DROP COLUMN message"))
        create_schema(self.connection)
        columns = {column["name"] for column in inspect(self.connection).get_columns("call_results", schema=self.schema)}
        self.assertIn("message", columns)
