"""Ilfa Smart CRM: streamlit run app.py"""

import streamlit as st

from src import ui

st.set_page_config(page_title="Ильфа · пациенты", page_icon="static/mascot-wave.png", layout="wide",
                   initial_sidebar_state="collapsed")
ui.setup()

if ui.archive_range() is None:
    st.warning("База пуста. Загрузите карточки: python -m scripts.import_xls <папка с XLS>.")
else:
    ui.warm_up()

st.logo("static/logo.svg", size="large")
st.session_state.setdefault("as_of", ui.ARCHIVE_END)
_, start, screens, _ = ui.ROLES[ui.role()]

# Only the role's screens are registered: the others vanish from the menu and their links open the start screen.
page = st.navigation([st.Page(path, title=ui.PAGES[path][0], icon=ui.PAGES[path][1], default=path == start)
                      for path in screens], position="top")
ui.topbar()
ui.keep_role_in_url()
if st.session_state.pop("go_home", False):  # a new role opens its start screen
    st.switch_page(start)
page.run()
