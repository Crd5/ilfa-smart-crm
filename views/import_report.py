import json
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from src import ui
from src.db.connection import get_engine
from src.importer import import_folder

ui.header("Импорт", "Загрузка XLS-карточек и качество данных.")
ui.companion([
    {"anchor": "import-summary", "pose": "wave", "text": "Сверьте число файлов и новых визитов с выгрузкой клиники."},
    {"anchor": "import-upload", "pose": "clipboard", "text": "Выберите XLS-карточки. Уже загруженные визиты будут пропущены."},
    {"anchor": "import-quality", "pose": "think", "text": "Проверьте долю строк без направления и визитов без услуг."},
], faq=[
    ("Что будет с дублями?", "Каждый файл узнаю по SHA-256 и номеру карточки. Повторная загрузка добавит 0 визитов."),
    ("Битый файл всё сломает?", "Нет. Ошибка попадёт в отчёт, остальные файлы загрузятся."),
])


def run_summary(run) -> str:
    """One plain sentence about a load: what was added and why the rest was skipped."""
    if run.imported == 0 and run.duplicates and not run.errors:
        return (f"Все {ui.number(run.duplicates)} {ui.plural(run.duplicates, 'карточка', 'карточки', 'карточек')} "
                "уже были в базе, ничего не задвоилось.")
    parts = [f"Добавлено {ui.number(run.imported)} {ui.plural(run.imported, 'визит', 'визита', 'визитов')}"]
    if run.duplicates:
        parts.append(f"{ui.number(run.duplicates)} уже были в базе и пропущены")
    if run.errors:
        parts.append(f"{ui.number(run.errors)} {ui.plural(run.errors, 'файл', 'файла', 'файлов')} с ошибкой")
    return ", ".join(parts) + "."


ui.anchor("import-summary")
runs = ui.import_runs()
if runs:
    last = runs[0]
    ui.kpis([
        {"value": ui.number(last.files_total), "label": "файлов в последней загрузке"},
        {"value": ui.number(last.imported), "label": "новых визитов добавлено",
         "hint": "Визиты, которых ещё не было в базе."},
        {"value": ui.number(last.duplicates), "label": "уже были в базе",
         "hint": "Файл с тем же SHA-256 или тем же номером карточки пропускается, поэтому повторная загрузка безопасна."},
        {"value": ui.number(last.errors), "label": "файлов с ошибкой",
         "color": "#C8403D" if last.errors else None, "hint": "Файлы, которые не удалось прочитать. Остальные загружены."},
    ])
    st.html(f'<p class="note">Последняя загрузка {last.started_at:%d.%m.%Y в %H:%M}: {run_summary(last)}</p>')
    errors = json.loads(last.error_details)
    if errors:
        with st.container(key="card_import_errors"):
            ui.panel_head("Файлы с ошибкой", f"{len(errors)}")
            st.dataframe(pd.DataFrame(errors).rename(columns={"file": "Файл", "error": "Ошибка"}), hide_index=True,
                         width="stretch")
else:
    ui.mascot_status("clipboard", "Загрузок пока нет.", "Выберите XLS-карточки в форме ниже.")

ui.anchor("import-upload")
with st.container(key="card_import_upload"):
    ui.panel_head("Загрузить новые карточки", "только .xls из медицинской системы")
    st.html('<p class="note">Можно выбрать сразу всю папку выгрузки. Уже загруженные карточки пропускаются, '
            'битые файлы попадают в отчёт и не мешают остальным.</p>')
    files = st.file_uploader("XLS-карточки визитов", type=["xls"], accept_multiple_files=True,
                             label_visibility="collapsed")
    if files and st.button(f"Загрузить {len(files)} {ui.plural(len(files), 'файл', 'файла', 'файлов')}", type="primary"):
        with st.spinner("Читаю карточки…"):
            with tempfile.TemporaryDirectory() as folder:
                # A subfolder per file: two uploads with the same name must not overwrite each other.
                for index, file in enumerate(files):
                    target = Path(folder, str(index), Path(file.name).name)
                    target.parent.mkdir()
                    target.write_bytes(file.getvalue())
                with Session(get_engine(), expire_on_commit=False) as session, session.begin():
                    run = import_folder(Path(folder), session)
        st.cache_data.clear()
        st.session_state["import_result"] = (run.errors, run_summary(run))
        st.rerun()
    if result := st.session_state.pop("import_result", None):
        errors, summary = result
        if errors:
            st.warning(summary)
        else:
            ui.mascot_status("wave", "Карточки загружены.", summary)

ui.anchor("import-quality")
lines = ui.history(ui.as_of())
visits = lines.drop_duplicates("visit_id")
no_services = int((lines.groupby("visit_id")["service"].apply(lambda v: (v == "").all())).sum())
with_comment = int((visits["comment"] != "").sum())
other_share = f'{lines["category"].eq("Прочее").mean():.1%}'.replace(".", ",")
with st.container(key="card_import_quality"):
    ui.panel_head("Качество данных", f"{ui.number(len(visits))} визитов в базе")
    ui.kpis([
        {"value": ui.number(no_services), "label": "визитов без услуг",
         "hint": "Консультации без оплаты, отмены и пустые карточки. В выручку не входят, в число визитов входят."},
        {"value": f"{with_comment / max(len(visits), 1):.0%}", "label": "карточек с комментарием врача",
         "hint": "Из комментариев берём сигналы: временная пломба, открытый этап, доплата."},
        {"value": "0", "label": "телефонов в выгрузке", "hint": "Контакты в XLS не передаются, звонок идёт из системы клиники."},
        {"value": other_share if len(lines) else "нет данных", "label": "строк услуг без направления",
         "hint": "Услуги, которые справочник не отнёс ни к одному направлению. Попадают в «Прочее»."},
    ])
    st.html(f'<p class="note"><b>{ui.number(no_services)} визитов без услуг</b>: это консультации, отмены и пустые карточки: '
            'они есть в архиве, но денег не приносят. Суммы берутся из XLS с учётом скидок. '
            'Пациенты объединяются по фамилии и имени.</p>')

if runs:
    with st.container(key="card_import_history"):
        ui.panel_head("История загрузок", f"{len(runs)} {ui.plural(len(runs), 'загрузка', 'загрузки', 'загрузок')}")
        st.dataframe(pd.DataFrame([{
            "Когда": run.started_at, "Итог": run_summary(run), "Файлов": run.files_total,
            "Новых": run.imported, "Уже в базе": run.duplicates, "Ошибок": run.errors,
        } for run in runs]), hide_index=True, width="stretch",
            column_config={"Когда": st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm"),
                           "Итог": st.column_config.TextColumn(width="large")})
