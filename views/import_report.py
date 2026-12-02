import pandas as pd
import streamlit as st

from src import ui

ui.header("Импорт", "История импорта XLS-карточек и качество данных.")
ui.companion([
    {"anchor": "import-summary", "pose": "wave", "text": "Сверьте число файлов и новых визитов с выгрузкой клиники."},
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
else:
    ui.mascot_status("clipboard", "Загрузок пока нет.")

st.info("На демо доступен отчёт об импорте. XLS-карточки загружает оператор на сервере.")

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
