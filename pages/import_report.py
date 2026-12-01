import json
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from src import ui
from src.db.connection import get_engine
from src.importer import import_folder

ui.header("Импорт", "Что загружено из XLS-карточек и насколько можно доверять данным.")

runs = ui.import_runs()
if runs:
    last = runs[0]
    st.html(f"""<div class="facts">
        <div><b>{ui.number(last.files_total)}</b><span>файлов в последней загрузке</span></div>
        <div><b>{ui.number(last.imported)}</b><span>новых визитов</span></div>
        <div><b>{ui.number(last.duplicates)}</b><span>повторов: такой файл уже был</span></div>
        <div><b>{ui.number(last.errors)}</b><span>файлов с ошибками</span></div>
    </div>""")
    if last.errors == 0:
        ui.mascot("clipboard", f"Прочитал все {ui.number(last.files_total)} карточек, ни одна не сломалась. "
                               "Повторная загрузка тех же файлов ничего не задвоит.")
    errors = json.loads(last.error_details)
    if errors:
        st.dataframe(pd.DataFrame(errors).rename(columns={"file": "Файл", "error": "Ошибка"}), hide_index=True,
                     width="stretch")

st.subheader("Загрузить новые карточки")
st.html('<p class="note">Перетащите выгрузку XLS из системы клиники. Повторная загрузка безопасна: '
        'файл с тем же содержимым или номером визита будет пропущен.</p>')
files = st.file_uploader("XLS-карточки визитов", type=["xls"], accept_multiple_files=True,
                         label_visibility="collapsed")
if files and st.button("Загрузить", type="primary"):
    with tempfile.TemporaryDirectory() as folder:
        for file in files:
            Path(folder, Path(file.name).name).write_bytes(file.getvalue())
        with Session(get_engine(), expire_on_commit=False) as session, session.begin():
            run = import_folder(Path(folder), session)
    st.cache_data.clear()
    st.success(f"Новых визитов: {run.imported}. Повторов: {run.duplicates}. Ошибок: {run.errors}.")

st.subheader("Качество данных")
lines = ui.history(ui.as_of())
visits = lines.drop_duplicates("visit_id")
no_services = int((lines.groupby("visit_id")["service"].apply(lambda v: (v == "").all())).sum())
with_comment = int((visits["comment"] != "").sum())
other_share = f'{lines["category"].eq("Прочее").mean():.1%}'.replace(".", ",")
st.html(f"""<div class="facts">
    <div><b>{ui.number(no_services)}</b><span>визитов без услуг: консультации, примерки, отмены</span></div>
    <div><b>{with_comment / max(len(visits), 1):.0%}</b><span>карточек с комментарием администратора</span></div>
    <div><b>0</b><span>телефонов: в выгрузке нет этого поля</span></div>
    <div><b>{other_share}</b><span>строк услуг без направления</span></div>
</div>""")
st.html("""<p class="note">Пациент определяется по фамилии и имени, как указано в условии кейса. Деньги считаются
по колонке «Сумма» каждой строки услуги: в части строк она меньше, чем цена × количество, это скидки.
Пол заполнен не во всех карточках, возраста нет, поэтому тон сообщения выбирается только по истории лечения.</p>""")

if len(runs) > 1:
    st.subheader("История загрузок")
    st.dataframe(pd.DataFrame([{
        "Когда": run.started_at, "Файлов": run.files_total, "Новых": run.imported,
        "Повторов": run.duplicates, "Ошибок": run.errors,
    } for run in runs]), hide_index=True, width="stretch",
        column_config={"Когда": st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm")})
