import json
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from src import ui
from src.db.connection import get_engine
from src.importer import import_folder

ui.header("Импорт", "Загрузка XLS и качество данных.")
ui.companion([
    {"anchor": "import-summary", "pose": "wave", "text": "Сверьте число файлов и новых визитов с выгрузкой клиники."},
    {"anchor": "import-upload", "pose": "clipboard", "text": "Выберите XLS-карточки. Повторные визиты будут пропущены."},
    {"anchor": "import-quality", "pose": "think", "text": "Проверьте долю строк без направления и визитов без услуг."},
], faq=[
    ("Что будет с дублями?", "Каждый файл узнаю по SHA-256 и номеру карточки. Повторная загрузка добавит 0 визитов."),
    ("Битый файл всё сломает?", "Нет. Ошибка попадёт в отчёт, остальные файлы загрузятся."),
])
ui.anchor("import-summary")

runs = ui.import_runs()
if runs:
    last = runs[0]
    ui.facts([
        (ui.number(last.files_total), "файлов в последней загрузке", "visits"),
        (ui.number(last.imported), "новых визитов", None),
        (ui.number(last.duplicates), "повторов", None),
        (ui.number(last.errors), "файлов с ошибками", None),
    ])
    errors = json.loads(last.error_details)
    if errors:
        with st.container(key="card_import_errors"):
            st.dataframe(pd.DataFrame(errors).rename(columns={"file": "Файл", "error": "Ошибка"}), hide_index=True,
                         width="stretch")

else:
    ui.mascot_status("clipboard", "Загрузок пока нет.", "Выберите XLS-карточки в форме ниже.")

ui.anchor("import-upload")
with st.container(key="card_import_upload"):
    st.subheader("Загрузить новые карточки")
    st.html('<p class="note">Повторные файлы и номера визитов пропускаются.</p>')
    files = st.file_uploader("XLS-карточки визитов", type=["xls"], accept_multiple_files=True,
                             label_visibility="collapsed")
    if files and st.button("Загрузить", type="primary"):
        with tempfile.TemporaryDirectory() as folder:
            # A subfolder per file: two uploads with the same name must not overwrite each other.
            for index, file in enumerate(files):
                target = Path(folder, str(index), Path(file.name).name)
                target.parent.mkdir()
                target.write_bytes(file.getvalue())
            with Session(get_engine(), expire_on_commit=False) as session, session.begin():
                run = import_folder(Path(folder), session)
        st.cache_data.clear()
        st.session_state["import_result"] = (run.imported, run.duplicates, run.errors)
        st.rerun()
    if result := st.session_state.pop("import_result", None):
        imported, duplicates, errors = result
        summary = f"Новых визитов: {imported}. Повторов: {duplicates}. Ошибок: {errors}."
        if errors:
            st.warning(summary)
        else:
            ui.mascot_status("wave", "Карточки загружены.", summary)

ui.anchor("import-quality")
st.subheader("Качество данных")
lines = ui.history(ui.as_of())
visits = lines.drop_duplicates("visit_id")
no_services = int((lines.groupby("visit_id")["service"].apply(lambda v: (v == "").all())).sum())
with_comment = int((visits["comment"] != "").sum())
other_share = f'{lines["category"].eq("Прочее").mean():.1%}'.replace(".", ",")
ui.facts([
    (ui.number(no_services), "визитов без услуг", None),
    (f"{with_comment / max(len(visits), 1):.0%}", "карточек с комментарием", None),
    ("0", "телефонов в выгрузке", None),
    (other_share if len(lines) else "Нет данных", "строк услуг без направления", None),
])
st.html('<p class="note">Суммы берутся из XLS с учётом скидок. Пациенты объединяются по имени и фамилии.</p>')

if len(runs) > 1:
    with st.container(key="card_import_history"):
        st.subheader("История загрузок")
        st.dataframe(pd.DataFrame([{
            "Когда": run.started_at, "Файлов": run.files_total, "Новых": run.imported,
            "Повторов": run.duplicates, "Ошибок": run.errors,
        } for run in runs]), hide_index=True, width="stretch",
            column_config={"Когда": st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm")})
