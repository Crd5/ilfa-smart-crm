"""Ilfa Smart CRM: streamlit run app.py"""

import streamlit as st

from src import ui

st.set_page_config(page_title="Ильфа · пациенты", page_icon="static/mascot-wave.png", layout="wide",
                   initial_sidebar_state="auto")
ui.setup()

if ui.archive_range() is None:
    st.warning("База пуста. Загрузите карточки: python -m scripts.import_xls <папка с XLS>.")

st.logo("static/logo.svg", size="large")
st.session_state.setdefault("as_of", ui.ARCHIVE_END)
start = ui.ROLES[ui.role()][1]

PAGES = [
    ("views/today.py", "Сегодня", ":material/call:"),
    ("views/clinic.py", "Клиника", ":material/monitoring:"),
    ("views/patient.py", "Пациент", ":material/person:"),
    ("views/campaign.py", "Кампания", ":material/campaign:"),
    ("views/import_report.py", "Импорт", ":material/upload_file:"),
]
page = st.navigation([st.Page(path, title=title, icon=icon, default=path == start) for path, title, icon in PAGES],
                     position="sidebar")
ui.sidebar()
if st.session_state.pop("go_home", False):  # a new role opens its start screen
    st.switch_page(start)
page.run()
