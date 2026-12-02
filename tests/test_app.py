"""Smoke test: every page runs without errors on synthetic data in a temporary schema."""

import os
import unittest
from unittest import mock
from uuid import uuid4

import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

PAGES = ["views/today.py", "views/clinic.py", "views/patient.py", "views/campaign.py", "views/import_report.py", "views/about.py"]


class AppSmokeTest(unittest.TestCase):
    def setUp(self):
        from scripts.seed_demo import seed_demo_data
        from src.db.connection import create_schema, get_engine

        schema = f"test_{uuid4().hex}"
        main = get_engine()
        with main.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))

        def drop_schema():
            with main.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))

        self.addCleanup(drop_schema)
        engine = create_engine(main.url, connect_args={"options": f"-csearch_path={schema}"})
        self.addCleanup(engine.dispose)
        create_schema(engine)
        with Session(engine) as session, session.begin():
            seed_demo_data(session)
        self.engine = engine
        self.enterContext(mock.patch("src.ui.get_engine", return_value=engine))
        st.cache_data.clear()

    def test_pages_render_without_exceptions(self):
        app = AppTest.from_file("../app.py", default_timeout=60).run()
        for page in PAGES:
            with self.subTest(page=page):
                app.switch_page(page).run()
                self.assertFalse(app.exception, [e.value for e in app.exception])

    def test_pages_render_with_saved_calls(self):
        from src.calls import save_call
        from src.db.models import Patient

        with Session(self.engine) as session:
            patient_id = session.query(Patient.id).order_by(Patient.id).first()[0]
            save_call(patient_id, "Записался", "Администратор", session=session)
            save_call(patient_id, "Перезвонить", "Администратор", session=session, message="Пациент: Позже")
        app = AppTest.from_file("../app.py", default_timeout=60)
        app.session_state["patient_id"] = patient_id
        app.run()
        for page in PAGES:
            with self.subTest(page=page):
                app.switch_page(page).run()
                self.assertFalse(app.exception, [e.value for e in app.exception])

    def test_roles_register_only_their_screens(self):
        from src import ui

        def title(app):
            heads = [element.value for element in app.html if "page-head" in element.value]
            return heads[0].split("<h1>")[1].split("</h1>")[0] if heads else None

        for role, (_, start, screens, _) in ui.ROLES.items():
            app = AppTest.from_file("../app.py", default_timeout=60)
            app.session_state["role"] = role
            app.run()
            with self.subTest(role=role):
                self.assertFalse(app.exception, [e.value for e in app.exception])
                self.assertEqual(title(app), ui.PAGES[start][0])
                for page in screens:
                    app.switch_page(page).run()
                    self.assertFalse(app.exception, [e.value for e in app.exception])
                    self.assertEqual(title(app), ui.PAGES[page][0])
                for page in set(PAGES) - set(screens):  # foreign screens are not registered at all
                    with self.assertRaises(ValueError):
                        app.switch_page(page)

    def test_today_counts_repeat_calls_even_after_another_role_calls(self):
        from src.calls import save_call
        from src.db.models import Patient

        with Session(self.engine) as session:
            patient_id = session.query(Patient.id).order_by(Patient.id).first()[0]
            save_call(patient_id, "Перезвонить", "Администратор", session=session)
            save_call(patient_id, "Записался", "Администратор", session=session)
            save_call(patient_id, "Отказ", "Маркетолог", session=session)
        app = AppTest.from_file("../app.py", default_timeout=60)
        app.session_state["role"] = "admin"
        app.run()
        html = "\n".join(element.proto.body for element in app.get("html"))
        self.assertIn("Мои звонки за сегодня: <b>2</b>, записались <b>1</b>", html)

    def test_demo_reset_requires_explicit_opt_in(self):
        app = AppTest.from_file("../app.py", default_timeout=60)
        with mock.patch.dict(os.environ, {"ILFA_DEMO_ALLOW_RESET": "0"}):
            app.run()
            self.assertNotIn("Удалить результаты звонков", [button.label for button in app.button])
        with mock.patch.dict(os.environ, {"ILFA_DEMO_ALLOW_RESET": "1"}):
            app.run()
            self.assertIn("Удалить результаты звонков", [button.label for button in app.button])

    def test_today_refreshes_outcome_after_another_session_updates_it(self):
        from src.calls import save_call

        app = AppTest.from_file("../app.py", default_timeout=60).run()
        outcome = next(widget for widget in app.selectbox if widget.label == "Результат звонка")
        patient_id = int(outcome.key.split("_")[1])
        with Session(self.engine) as session:
            save_call(patient_id, "Перезвонить", "Администратор", session=session)
        app.run()
        outcome = next(widget for widget in app.selectbox if widget.label == "Результат звонка")
        self.assertEqual(outcome.value, "Перезвонить")
