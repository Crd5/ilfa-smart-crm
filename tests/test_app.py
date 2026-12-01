"""Smoke test: every page runs without errors on synthetic data in a temporary schema."""

import unittest
from unittest import mock
from uuid import uuid4

import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

PAGES = ["pages/today.py", "pages/clinic.py", "pages/patient.py", "pages/campaign.py", "pages/import_report.py"]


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
        self.enterContext(mock.patch("src.ui.get_engine", return_value=engine))
        st.cache_data.clear()

    def test_pages_render_without_exceptions(self):
        app = AppTest.from_file("../app.py", default_timeout=60).run()
        for page in PAGES:
            with self.subTest(page=page):
                app.switch_page(page).run()
                self.assertFalse(app.exception, [e.value for e in app.exception])
