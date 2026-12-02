"""Ilfa Smart CRM: streamlit run app.py"""

import streamlit as st

from src.ui import ARCHIVE_END, archive_range, setup

st.set_page_config(page_title="Ильфа · пациенты", page_icon="static/mascot-wave.png", layout="wide")
setup()

if archive_range() is None:
    st.warning("База пуста. Загрузите карточки: python -m scripts.import_xls <папка с XLS>.")

st.logo("static/logo.svg", size="large")
st.session_state.setdefault("as_of", ARCHIVE_END)

page = st.navigation([
    st.Page("views/today.py", title="Сегодня", default=True),
    st.Page("views/clinic.py", title="Клиника"),
    st.Page("views/patient.py", title="Пациент"),
    st.Page("views/campaign.py", title="Кампания"),
    st.Page("views/import_report.py", title="Импорт"),
], position="top")
page.run()
