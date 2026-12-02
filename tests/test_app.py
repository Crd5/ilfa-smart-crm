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

    def test_demo_reset_requires_explicit_opt_in(self):
        app = AppTest.from_file("../app.py", default_timeout=60)
        with mock.patch.dict(os.environ, {"ILFA_DEMO_ALLOW_RESET": "0"}):
            app.run()
            self.assertNotIn("Удалить результаты звонков", [button.label for button in app.button])
        with mock.patch.dict(os.environ, {"ILFA_DEMO_ALLOW_RESET": "1"}):
            app.run()
            self.assertIn("Удалить результаты звонков", [button.label for button in app.button])

    def test_call_history_is_private_and_follows_the_patient_across_pages(self):
        from src.calls import patient_calls

        first = AppTest.from_file("../app.py", default_timeout=60).run()
        outcome = next(widget for widget in first.selectbox if widget.label == "Результат звонка")
        patient_id = int(outcome.key.split("_")[1])
        outcome.select("Записался").run()
        self.assertFalse(first.exception)
        self.assertTrue(any("Мои звонки за сегодня: <b>1</b>, записались <b>1</b>" in element.value
                            for element in first.html))

        first.button(key=f"open_{patient_id}").click().run()
        self.assertTrue(any("История звонков" in element.value and "Записался" in element.value
                            for element in first.html))
        outcome = first.selectbox(key=f"outcome_{patient_id}")
        outcome.select("Перезвонить").run()
        first.button(key=f"save_{patient_id}").click().run()
        self.assertFalse(first.exception)
        self.assertTrue(any("История звонков" in element.value and "Перезвонить" in element.value
                            for element in first.html))
        first.switch_page("views/today.py").run()
        self.assertEqual(first.selectbox(key=f"call_{patient_id}_Перезвонить").value, "Перезвонить")
        self.assertTrue(any("Мои звонки за сегодня: <b>2</b>, записались <b>1</b>" in element.value
                            for element in first.html))

        second = AppTest.from_file("../app.py", default_timeout=60).run()
        self.assertIsNone(second.selectbox(key=f"call_{patient_id}_new").value)
        second.button(key=f"open_{patient_id}").click().run()
        self.assertTrue(any("Звонков этому пациенту ещё не было" in element.value for element in second.html))
        with Session(self.engine) as session:
            self.assertTrue(patient_calls(patient_id, session=session).empty)

    def test_import_page_only_shows_report_for_demo_and_chief(self):
        for role in ("demo", "chief"):
            with self.subTest(role=role):
                app = AppTest.from_file("../app.py", default_timeout=60)
                app.session_state["role"] = role
                app.run().switch_page("views/import_report.py").run()
                self.assertFalse(app.exception)
                self.assertFalse(app.get("file_uploader"))
                self.assertTrue(any("отчёт об импорте" in info.value for info in app.info))
