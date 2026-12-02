"""Smoke test: every page runs without errors on synthetic data in a temporary schema."""

import unittest
from unittest import mock
from uuid import uuid4

import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

PAGES = ["views/today.py", "views/clinic.py", "views/patient.py", "views/campaign.py", "views/import_report.py"]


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
